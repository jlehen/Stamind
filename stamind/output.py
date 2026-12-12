"""What the app says, in which tier, and so who sees it (DESIGN_output_verbosity.md §3):
`aside` and `step` reach a terminal and not the chat, `warn` and `fail` always print and are
journalled, `notice` always prints and is never journalled. `Progress` and `Spinner` draw
self-erasing lines. Colour and wrapping are `text.py`.
"""
import logging
import sys
import threading
import time
from typing import Optional

from stamind import journal
from stamind.text import (
    asides_enabled, dim, red, strip_ansi, wrap_text, yellow,
)


def aside(text: str, color_fn=None) -> None:
    """Prints one piece of side information — progress, cache reuse, a next-step hint.
    The answer, warnings and errors use `print` and reach every front-end
    (DESIGN_output_verbosity.md §3)."""
    if not asides_enabled():
        return
    print((color_fn or dim)(text))


def step(text: str, color_fn=None) -> None:
    """Prints what the app is doing right now, as `aside` does, and journals it
    (DESIGN_logging.md §5.1)."""
    aside(text, color_fn)
    journal.note(strip_ansi(text))


class _LibraryLog(logging.Handler):
    """A library's log record, such as garminconnect's "retrying in 0.5s": side information
    in the journal, where Python's fallback handler would print it to stderr, and the bot
    sends stderr to the chat. A failure that matters reaches the caller as an exception."""

    def emit(self, record: logging.LogRecord) -> None:
        text = f"{record.name}: {record.getMessage()}"
        aside(text)
        journal.note(text, lvl="warn" if record.levelno < logging.ERROR else "error")


def route_library_logs() -> None:
    """Sends every library's log records through `_LibraryLog`; called once per process."""
    logging.getLogger().addHandler(_LibraryLog())


def warn(text: str) -> None:
    """An operational warning: something outside the app did not work, and it changes
    what the answer means (DESIGN_logging.md §5.3). Always prints, wrapped after a
    `Warning: ` prefix; journals the unwrapped text. A domain refusal is a `notice`."""
    print(yellow(wrap_text("Warning: " + text)))
    journal.note(strip_ansi(text), lvl="warn")


def fail(text: str) -> None:
    """The command could not do its job, for a reason outside the app (§5.3). Prints in
    red with an `Error: ` prefix, wrapped like `warn`, and lands in the journal at
    `error`."""
    print(red(wrap_text("Error: " + text)))
    journal.note(strip_ansi(text), lvl="error")


def notice(text: str, color_fn=None) -> None:
    """The athlete's own data reported back, such as no plan yet or a selector that
    matched nothing: always printed and wrapped, with no prefix and no journal entry
    (DESIGN_output_verbosity.md §3.5). `red` for a refusal."""
    print((color_fn or yellow)(wrap_text(text)))


class Progress:
    """A self-erasing '[####....] 7/28' line for a loop of slow network round-trips, drawn
    only when stdout is a terminal. As a context manager it erases the line on the way out."""

    BAR_WIDTH = 24

    def __init__(self, total: int) -> None:
        self.total = total
        self.done_count = 0
        self.active = total > 0 and sys.stdout.isatty()
        self._draw()

    def __enter__(self) -> "Progress":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def step(self, n: int = 1) -> None:
        self.done_count = min(self.total, self.done_count + n)
        self._draw()

    def close(self) -> None:
        """Erases the bar, leaving the surrounding output as if it never drew."""
        if self.active:
            sys.stdout.write("\r\033[K")
            sys.stdout.flush()
            self.active = False

    def _draw(self) -> None:
        if not self.active:
            return
        filled = round(self.BAR_WIDTH * self.done_count / self.total)
        bar = "#" * filled + "." * (self.BAR_WIDTH - filled)
        sys.stdout.write(f"\r\033[K  [{bar}] {self.done_count}/{self.total}")
        sys.stdout.flush()


class Spinner:
    """A self-erasing '⠹ 1:23 elapsed' line that ticks while one blocking call runs: the
    LLM wait (DESIGN_output_verbosity.md §8.5).

    Silent unless stdout is a terminal, like `Progress`. A daemon thread redraws it, so a
    Ctrl-C in the wrapped call still exits; leaving the context erases the line."""

    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    INTERVAL = 0.1

    def __init__(self) -> None:
        self.active = sys.stdout.isatty()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._started = 0.0

    def __enter__(self) -> "Spinner":
        if self.active:
            self._started = time.monotonic()
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        if not self.active:
            return
        self._stop.set()
        self._thread.join()
        sys.stdout.write("\r\033[K")
        sys.stdout.flush()

    def _run(self) -> None:
        frame = 0
        while not self._stop.is_set():
            elapsed = int(time.monotonic() - self._started)
            glyph = self.FRAMES[frame % len(self.FRAMES)]
            sys.stdout.write(f"\r\033[K  {glyph} {elapsed // 60}:{elapsed % 60:02d} elapsed")
            sys.stdout.flush()
            frame += 1
            self._stop.wait(self.INTERVAL)
