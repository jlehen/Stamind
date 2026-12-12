"""The line protocol between the CLI and a chat front-end, both ends of every frame: the CLI
writes with `emit_*`, the bot reads with `parse_frame` and answers with `prompt_answer`. A
control line in a command's stdout starts with ``\\x1e``, which normal output never holds,
then a tag and one JSON object:

    \\x1eSM-PROMPT  {"v": 1, "id": …, "type": "confirm", "message": …}   answer expected
    \\x1eSM-PHOTO   {"path": …, "caption": …}                            one-way
    \\x1eSM-BUTTONS {"buttons": [{"label": …, "send"|"ack"|"menu": …}]}   one-way
    \\x1eSM-FLUSH   {}                                                   one-way
    \\x1eSM-QUEUE   {"id": …, "text": …, "buttons": […]}                   one-way
                   and, on the morning's proposal only, "offer": a SM-BUTTONS list

Standard library only. `prompt.py` is the question broker on top.
"""
import json
import os
import sys
from typing import Any, Dict, Optional, Sequence, Tuple

# Any \x1e-prefixed line is framing, whether or not this build knows the tag. A bot that
# meets a tag from a newer CLI drops the line rather than posting raw protocol bytes as
# chat text, so a stale front-end degrades to a missing feature (DESIGN_progress_timeline.md
# §7.2).
SENTINEL_PREFIX = "\x1e"

PROMPT_PROTOCOL_VERSION = 1

# A question, and the only frame that expects an answer back on the process's stdin.
PROMPT_SENTINEL = "\x1eSM-PROMPT "
# Where a rendered chart landed. The caption travels in the payload because the
# front-end must not re-parse forwarded chat text (DESIGN_progress_timeline.md §7.2).
PHOTO_SENTINEL = "\x1eSM-PHOTO "
# A non-blocking inline-button row attached to the output just flushed. Prompts ask and
# wait; buttons offer and exit — the CLI keeps deciding WHAT to offer, the front-end only
# renders (DESIGN_bot_simple_frontend.md §4.4).
BUTTONS_SENTINEL = "\x1eSM-BUTTONS "
# A payload-free "send what you have buffered" marker. The others flush the chat as a
# side effect of doing something else; this one exists only to flush, so a command about
# to go quiet for an LLM call can deliver its setup first instead of letting it arrive
# glued to the answer (DESIGN_output_verbosity.md §7).
FLUSH_SENTINEL = "\x1eSM-FLUSH "
# One item of the athlete queue, sent as a message of its own whose buttons carry the
# item id. It replaces no button row and no row replaces it, so the bot remembers nothing
# about it (DESIGN_athlete_queue.md §6.2). An `offer` it brings along is a SM-BUTTONS row
# and lives as one (DESIGN_waiting_proposal.md §5).
QUEUE_SENTINEL = "\x1eSM-QUEUE "

_SENTINELS = (
    PROMPT_SENTINEL, PHOTO_SENTINEL, BUTTONS_SENTINEL, FLUSH_SENTINEL, QUEUE_SENTINEL,
)


def is_json_frontend(frontend: Optional[str] = None) -> bool:
    """Whether a front-end that speaks this protocol drives this run:
    `STAMIND_FRONTEND=json`, which the bot sets on the commands it spawns."""
    if frontend is None:
        frontend = os.environ.get("STAMIND_FRONTEND", "")
    return frontend.lower() == "json"


def _write(sentinel: str, payload: Dict[str, Any], out) -> None:
    """One frame, on a line of its own, flushed — the front-end reads line by line."""
    if out is None:
        out = sys.stdout
    out.write(sentinel + json.dumps(payload) + "\n")
    out.flush()


def emit_photo(path: str, caption: Optional[str] = None, out=None) -> None:
    """Tells the front-end a chart is ready at `path`, with the caption to post above it."""
    _write(PHOTO_SENTINEL, {"path": path, "caption": caption}, out)


def emit_buttons(buttons: Sequence[dict], out=None, page: Optional[dict] = None) -> None:
    """Offers a row of buttons, each ``{"label": …}`` plus one of ``send`` (an utterance run
    as if typed), ``ack`` (a reply text; nothing runs) or ``menu`` (nested send/ack buttons)
    (DESIGN_bot_simple_frontend.md §4.4). `page`, ``{"label", "url"}``, opens a page from a
    row of its own that stays under the message, never journalled (DESIGN_short_messages.md
    §5); a row may hold it alone."""
    payload = {"buttons": list(buttons)}
    if page:
        payload["page"] = dict(page)
    _write(BUTTONS_SENTINEL, payload, out)


def emit_flush(out=None) -> None:
    """Ends the message being buffered, so what follows arrives as a new one; nothing on a
    terminal (DESIGN_output_verbosity.md §7)."""
    if not is_json_frontend():
        return
    _write(FLUSH_SENTINEL, {}, out)


def emit_queue_item(
    item_id: int, text: str, buttons: Sequence[dict], out=None, offer: Sequence[dict] = (),
    page: Optional[dict] = None,
) -> None:
    """Sends one queued item. Its buttons are ``{"label", "action"}``
    (DESIGN_athlete_queue.md §6.2). `offer` is buttons shaped as `emit_buttons` takes
    them, drawn under the item's own (DESIGN_waiting_proposal.md §5). `page` is
    ``{"label", "url"}``, a button that opens a page and stays under the item for good; the
    bot never journals its address, which holds the page key (DESIGN_short_messages.md §5)."""
    payload = {"id": item_id, "text": text, "buttons": list(buttons)}
    if offer:
        payload["offer"] = list(offer)
    if page:
        payload["page"] = dict(page)
    _write(QUEUE_SENTINEL, payload, out)


def parse_frame(line: str) -> Optional[Tuple[str, Any]]:
    """One line of CLI output as `(tag, payload)`, the tag being the sentinel constant; None
    for prose and for a frame whose JSON does not parse, which the caller drops by its
    `SENTINEL_PREFIX`. A pair, because SM-FLUSH's payload ``{}`` is falsy."""
    for sentinel in _SENTINELS:
        if not line.startswith(sentinel):
            continue
        try:
            return sentinel, json.loads(line[len(sentinel):])
        except json.JSONDecodeError:
            return None
    return None


def prompt_answer(
    prompt_id: Any, *, answer: Any = None, cancelled: bool = False
) -> Dict[str, Any]:
    """The reply to a SM-PROMPT that `JsonPrompt` reads back: the athlete's `answer`, or
    `cancelled` when they walked away, the bot restarted or the question timed out."""
    frame: Dict[str, Any] = {"v": PROMPT_PROTOCOL_VERSION, "id": prompt_id}
    if cancelled:
        frame["cancelled"] = True
    else:
        frame["answer"] = answer
    return frame
