"""The payloads the gym logger moves (DESIGN_gym_logger.md §3, §4; DESIGN_gym_import.md §4).

`session_payload` and `session_url` encode today's session into the address the Mini App
button carries; `parse_log` reads back the message the page sends when the athlete taps
"Finish"; `import_action` validates a `gym_import` message into `strength write` argv. Pure
functions: nothing here touches the database.
"""
import base64
import json
import zlib
from datetime import date as date_type
from typing import Any, Dict, List, NamedTuple, Optional

from stamind.strength import prescription, vocabulary

# The page .github/workflows/pages.yml publishes (DESIGN_gym_logger.md §2).
PAGE_URL = "https://jlehen.github.io/Stamind/miniapp/"
from stamind.types import Workout

# The payload version both sides write and check (§3, §4). Version 2 names an exercise by
# its key (DESIGN_exercise_table.md §8).
VERSION = 2

# How much of the session's notes the button's address carries (§3).
NOTES_LIMIT = 800

# Top-level key for Import from text messages (DESIGN_gym_import.md §4.1); pinned to
# `miniapp/logic.js::IMPORT_REQUEST` by `tests/test_miniapp.py`.
IMPORT_REQUEST = "gym_import"


class LogError(ValueError):
    """A log the page should never have sent: the wrong shape, or an exercise the table
    does not know (§5)."""


class LoggedSet(NamedTuple):
    """One set as it was done. `seconds` is the time since the session started (§4)."""
    reps: int
    load_kg: Optional[float]
    seconds: Optional[float]


class Entry(NamedTuple):
    """One exercise of a log. `name` is its key. `position` is the prescribed row it stands
    for, and None for an exercise the session did not ask for (§4)."""
    name: str
    position: Optional[int]
    sets: List[LoggedSet]
    note: str


class Log(NamedTuple):
    """A whole log: when the session ran, what was done, and the revision the page was
    given (§4). `revision_id` is None when the page had no session to show."""
    revision_id: Optional[int]
    date: str
    start: str
    end: str
    note: str
    exercises: List[Entry]


def _notes(workout: Workout) -> str:
    """The text under the exercise lines of the description, cut to NOTES_LIMIT chars (§3)."""
    return prescription.notes_of(workout)[:NOTES_LIMIT]


def session_payload(workout: Workout) -> Dict[str, Any]:
    """Today's session as the page reads it (§3): the revision id, the day, the title, the
    prescribed exercises in position order, and the notes under them."""
    rows = workout.get("prescribed_sets") or []
    optional = prescription.optional_exercises(rows)
    exercises = []
    for row in rows:
        entry: Dict[str, Any] = {
            "n": row["exercise"], "s": row["sets"], "lo": row["reps_low"],
            "hi": row["reps_high"], "kg": row.get("load_kg"),
        }
        if row.get("unit") in ("s", "m"):
            entry["u"] = row["unit"]
        if row.get("cue"):
            entry["cue"] = row["cue"]
        if row["exercise"] in optional:
            entry["opt"] = True
        exercises.append(entry)
    return {
        "v": VERSION,
        "r": workout.get("revision_id"),
        "d": workout["date"],
        "t": workout["title"],
        "x": exercises,
        "notes": _notes(workout),
    }


def pack_session(workout: Workout) -> str:
    """The session payload compressed with zlib and base64url-encoded without padding, for
    `#z=` on the gym button and `&gym=` on the calendar button (DESIGN_page_navigation.md §3.3)."""
    blob = json.dumps(
        session_payload(workout), separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return base64.urlsafe_b64encode(zlib.compress(blob, 9)).decode("ascii").rstrip("=")


def session_url(workout: Workout, storage: str = "") -> str:
    """The page's address with the zlib-compressed session in its hash fragment (`#z=`),
    which a browser never sends to the host serving the page (§3), then `storage`, the way
    to the lifts file (`page_files.sync.button_params`, DESIGN_strength_progress.md §8)."""
    return f"{PAGE_URL}#z={pack_session(workout)}{storage}"


def parse_log(text: str) -> Log:
    """The page's message as a `Log`, or `LogError` (§4, §5).

    Strict on purpose: the page builds the shape itself and offers the table's keys only,
    so anything else is a bug on that side rather than an athlete's typo."""
    try:
        payload = json.loads(text)
    except ValueError as broken:
        raise LogError(f"The log is not JSON: {broken}") from None
    if not isinstance(payload, dict):
        raise LogError("The log is not a JSON object.")
    if payload.get("v") != VERSION:
        raise LogError(f"The log says version {payload.get('v')!r}, and this is version "
                       f"{VERSION}.")
    listed = payload.get("x")
    if not isinstance(listed, list) or not listed:
        raise LogError("The log has no exercises.")
    exercises = [_entry(entry, place) for place, entry in enumerate(listed, 1)]
    unknown: List[str] = []
    for entry in exercises:
        # A chain passes when every movement is known (DESIGN_strength_combos.md §6).
        known = all(vocabulary.get(part) for part in vocabulary.parts(entry.name))
        if not known and entry.name not in unknown:
            unknown.append(entry.name)
    if unknown:
        raise LogError("The log names exercises Stamind does not know: "
                       + ", ".join(vocabulary.words(name) for name in unknown) + ".")
    return Log(
        revision_id=_revision(payload.get("r")),
        date=_day(payload.get("d")),
        start=_clock(payload.get("st"), "st"),
        end=_clock(payload.get("en"), "en"),
        note=_text(payload.get("note"), "the log's note"),
        exercises=exercises,
    )


def _revision(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise LogError(f"The log's revision id is {value!r}, not a number.")
    return value


def _day(value: Any) -> str:
    try:
        return date_type.fromisoformat(str(value)).isoformat()
    except (TypeError, ValueError):
        raise LogError(f"The log's date is {value!r}, not a YYYY-MM-DD day.") from None


def _clock(value: Any, field: str) -> str:
    """'18:02' as the page writes it: a local clock time, with no date and no seconds."""
    parts = str(value).split(":")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise LogError(f"The log's '{field}' is {value!r}, not a HH:MM time.")
    hours, minutes = int(parts[0]), int(parts[1])
    if hours > 23 or minutes > 59:
        raise LogError(f"The log's '{field}' is {value!r}, not a HH:MM time.")
    return f"{hours:02d}:{minutes:02d}"


def _text(value: Any, what: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise LogError(f"{what} is {value!r}, not text.")
    return value.strip()


def _entry(entry: Any, place: int) -> Entry:
    if not isinstance(entry, dict):
        raise LogError(f"Exercise {place} of the log is {entry!r}, not an object.")
    name = entry.get("n")
    if not isinstance(name, str) or not name.strip():
        raise LogError(f"Exercise {place} of the log has no name.")
    name = name.strip()
    # What the error texts call the exercise (DESIGN_exercise_table.md §4).
    shown = vocabulary.words(name)
    done = entry.get("sets")
    if not isinstance(done, list) or not done:
        raise LogError(f"'{shown}' has no sets.")
    _check_warmups(entry.get("w"), len(done), shown)
    return Entry(
        name=name,
        position=_position(entry.get("p"), shown),
        sets=[_set(one, shown) for one in done],
        note=_text(entry.get("note"), f"the note on '{shown}'"),
    )


def _check_warmups(value: Any, count: int, name: str) -> None:
    """`w`, the positions of the entry's warm-up sets, counted from 0, or absent on a log sent
    before the page wrote it. `logged_sets` reads it from the stored log
    (DESIGN_strength_progress.md §6)."""
    if value is None:
        return
    if not isinstance(value, list) or not all(
        isinstance(at, int) and not isinstance(at, bool) and 0 <= at < count for at in value
    ):
        raise LogError(f"The warm-ups of '{name}' are {value!r}, not positions of its sets.")


def _position(value: Any, name: str) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise LogError(f"'{name}' stands for prescribed row {value!r}, which is not a "
                       "position.")
    return value


def _set(one: Any, name: str) -> LoggedSet:
    """One set as `[reps, kg, seconds]`, `kg` null on a bodyweight exercise (§4)."""
    if not isinstance(one, list) or len(one) != 3:
        raise LogError(f"A set of '{name}' is {one!r}, not [reps, kg, seconds].")
    reps, load_kg, seconds = one
    if isinstance(reps, bool) or not isinstance(reps, int) or reps < 0:
        raise LogError(f"A set of '{name}' says {reps!r} reps.")
    return LoggedSet(reps, _number(load_kg, name, "weight"), _number(seconds, name, "time"))


def _number(value: Any, name: str, what: str) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LogError(f"A set of '{name}' has {value!r} for its {what}.")
    return float(value)


def import_action(data: str) -> Optional[List[str]]:
    """Validates a `gym_import` message into `strength write -d DATE -- TEXT` argv, or None
    for another message; raises ValueError on malformed import payloads
    (DESIGN_gym_import.md §4.2)."""
    try:
        message = json.loads(data)
    except ValueError:
        return None
    if not isinstance(message, dict) or set(message) != {IMPORT_REQUEST}:
        return None
    body = message[IMPORT_REQUEST]
    if not isinstance(body, dict):
        raise ValueError("import payload must be an object")
    raw_day = body.get("d")
    if not isinstance(raw_day, str):
        raise LogError("The import's date is not a YYYY-MM-DD string.")
    day = _day(raw_day)
    raw_text = body.get("text")
    if not isinstance(raw_text, str) or "\x00" in raw_text or not raw_text.strip():
        raise ValueError("import text must be non-empty text")
    return ["strength", "write", "-d", day, "--", raw_text.strip()]
