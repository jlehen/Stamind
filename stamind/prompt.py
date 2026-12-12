"""The prompt broker: a command asks yes/no (`confirm`), one-of-N (`choose`) or free text
(`ask_text`) through ``runtime.prompt``, never ``input()``, so one handler serves a terminal
and the bot. ``make_prompt()`` picks the transport from ``STAMIND_FRONTEND``.

``TtyPrompt`` reads stdin: EOF takes the default, so a piped run aborts cleanly; keys typed
before the question are dropped, and a confirm asks again on anything but yes/no/blank
(DESIGN_output_verbosity.md §8.5). ``JsonPrompt`` writes one SM-PROMPT frame
(``sentinels.py``) and reads one answer line; a cancel raises ``PromptCancelled``.

Every answer but ``ask_text``'s is journalled here (DESIGN_logging.md §5.6, §4.4). Only the
standard library is imported at load, so ``JsonPrompt`` tests on two string streams.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import Optional, Sequence

from stamind.sentinels import (
    PROMPT_PROTOCOL_VERSION, PROMPT_SENTINEL, is_json_frontend,
)

class PromptCancelled(Exception):
    """Raised when the front-end cancels a prompt (``/cancel``, idle timeout) or the answer
    channel closes. An ordinary Exception: no ``except Exception`` may enclose a prompt
    call, which `tests/test_error_boundary.py` holds."""


@dataclass(frozen=True)
class Choice:
    """One option in a ``choose()`` prompt: a stable ``value`` sent back as the
    answer and a human ``label`` rendered as the button / menu entry."""
    value: str
    label: str


def _record_answer(message: str, shown: str, **fields: Any) -> None:
    """Journals one answered question on the run that asked it, on one line without colour
    (DESIGN_logging.md §5.6). The imports are deferred to keep this module stdlib-only."""
    from stamind.journal import note
    from stamind.text import strip_ansi
    note(" ".join(strip_ansi(message).split()) + f" → {shown}", **fields)


def _yes_no(answer: bool) -> str:
    return "yes" if answer else "no"


# What a terminal confirm accepts; a blank line takes the default, anything else asks again.
_YES_NO_WORDS = {"y": True, "yes": True, "n": False, "no": False}


def _discard_typeahead() -> None:
    """Drops keys pressed before the question was printed, since they cannot answer it
    (DESIGN_output_verbosity.md §8.5). Only a terminal: piped answers are kept."""
    try:
        import termios
    except ImportError:
        return
    try:
        if sys.stdin.isatty():
            termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except (termios.error, OSError, ValueError):
        return


def _resolve_choice(ans: str, choices: Sequence[Choice], default: Optional[str]) -> str:
    """The value an entered line names: an index, a value, a label, else the default.

    Split out of `TtyPrompt.choose` so the answer is resolved once and journalled once,
    rather than at each of the four points that used to return it."""
    fallback = default if default is not None else choices[0].value
    if not ans:
        return fallback
    if ans.isdigit():
        idx = int(ans) - 1
        if 0 <= idx < len(choices):
            return choices[idx].value
    for c in choices:
        if ans == c.value.lower() or ans == c.label.lower():
            return c.value
    return fallback


class TtyPrompt:
    """Interactive-terminal transport — ``input()`` with the classic rendering.

    EOF (piped stdin, cron) falls back to the supplied default so unattended runs
    abort cleanly instead of raising."""

    def confirm(self, message: str, *, default: bool = False,
                danger: bool = False) -> bool:
        suffix = " [Y/n]: " if default else " [y/N]: "
        while True:
            _discard_typeahead()
            try:
                ans = input(message + suffix).strip().lower()
            except EOFError:
                # Piped stdin or cron: nobody answered, so the record must not say they did.
                _record_answer(message, _yes_no(default), answer=default, defaulted=True)
                return default
            if not ans:
                answer = default
                break
            if ans in _YES_NO_WORDS:
                answer = _YES_NO_WORDS[ans]
                break
            print("Please answer y or n.")
        _record_answer(message, _yes_no(answer), answer=answer)
        return answer

    def choose(self, message: str, choices: Sequence[Choice], *,
               default: Optional[str] = None) -> str:
        print(message)
        for i, c in enumerate(choices, 1):
            marker = " (default)" if c.value == default else ""
            print(f"  [{i}] {c.label}{marker}")
        eof = False
        _discard_typeahead()
        try:
            ans = input("Choice: ").strip().lower()
        except EOFError:
            ans = ""
            eof = True
        answer = _resolve_choice(ans, choices, default)
        _record_answer(message, answer, answer=answer, defaulted=eof or None)
        return answer

    def ask_text(self, message: str, *, secret: bool = False,
                 default: Optional[str] = None) -> str:
        _discard_typeahead()
        try:
            if secret:
                import getpass
                ans = getpass.getpass(message + ": ")
            else:
                ans = input(message + ": ")
        except EOFError:
            ans = ""
        ans = ans.strip()
        if not ans and default is not None:
            return default
        return ans


class JsonPrompt:
    """The transport for a chat front-end: each call writes one SM-PROMPT frame on ``out``
    and waits for the answer line with its id on ``inp`` (``sentinels.prompt_answer``)."""

    def __init__(self, out=None, inp=None) -> None:
        self._out = out if out is not None else sys.stdout
        self._inp = inp if inp is not None else sys.stdin
        self._counter = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"p{self._counter}"

    def _exchange(self, payload: dict) -> dict:
        pid = self._next_id()
        request = {"v": PROMPT_PROTOCOL_VERSION, "id": pid, **payload}
        self._out.write(PROMPT_SENTINEL + json.dumps(request) + "\n")
        self._out.flush()
        while True:
            line = self._inp.readline()
            if not line:  # answer channel closed — front-end is gone
                # Journalled so a `cancelled` run says which question was still open —
                # a morning push that timed out names the one it was waiting on (§5.6).
                _record_answer(payload.get("message", ""), "cancelled", cancelled=True)
                raise PromptCancelled()
            line = line.strip()
            if not line:
                continue
            try:
                resp = json.loads(line)
            except json.JSONDecodeError:
                continue
            if resp.get("id") != pid:  # stale / out-of-order; keep waiting
                continue
            if resp.get("cancelled"):
                _record_answer(payload.get("message", ""), "cancelled", cancelled=True)
                raise PromptCancelled()
            return resp

    def confirm(self, message: str, *, default: bool = False,
                danger: bool = False) -> bool:
        resp = self._exchange({
            "type": "confirm", "message": message,
            "default": default, "danger": danger,
        })
        # A response with no `answer` is a front-end that did not answer, not a "no":
        # `defaulted` keeps those apart in the journal exactly as EOF does on a TTY.
        answered = "answer" in resp
        answer = bool(resp.get("answer", default))
        _record_answer(message, _yes_no(answer), answer=answer,
                       defaulted=None if answered else True)
        return answer

    def choose(self, message: str, choices: Sequence[Choice], *,
               default: Optional[str] = None) -> str:
        resp = self._exchange({
            "type": "choose", "message": message,
            "choices": [{"value": c.value, "label": c.label} for c in choices],
            "default": default,
        })
        answer = resp.get("answer")
        valid = {c.value for c in choices}
        usable = answer in valid
        if usable:
            chosen = answer
        else:
            chosen = default if default is not None else choices[0].value
        _record_answer(message, chosen, answer=chosen, defaulted=None if usable else True)
        return chosen

    def ask_text(self, message: str, *, secret: bool = False,
                 default: Optional[str] = None) -> str:
        resp = self._exchange({
            "type": "text", "message": message, "secret": secret,
            "default": default,
        })
        answer = resp.get("answer")
        if answer is None:
            return default if default is not None else ""
        return str(answer)


def athlete_watching() -> bool:
    """Whether the athlete watches this run happen, so needs no message about it: every run
    the bot starts (DESIGN_change_heads_up.md §6)."""
    return is_json_frontend()


def make_prompt(frontend: Optional[str] = None, out=None, inp=None):
    """The prompt transport for ``frontend``, by default ``STAMIND_FRONTEND``: ``JsonPrompt``
    for "json", else ``TtyPrompt``."""
    if is_json_frontend(frontend):
        return JsonPrompt(out, inp)
    return TtyPrompt()
