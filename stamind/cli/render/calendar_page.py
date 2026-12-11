"""The calendar page's snapshot: the list of days in companion words, packed into the
button's address (DESIGN_calendar_miniapp.md §3, §5), and the content of the calendar's
files in the bucket (DESIGN_miniapp_storage.md §4).

`calendar_url` is what the bot calls. Every line of a day's sheet comes from a companion
line builder the chat already uses, or from the week grade's words (§5). The marks the
grid draws — icon, label, glyph, corner, a week's numbers — are facts, and the page draws
them itself. A cell's colour is against what `workout generate` wrote, its corner against
what the coach asked (DESIGN_calendar_as_written.md §2).
"""
import base64
import json
import math
import zlib
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from stamind import signals
from stamind.analytics.adherence import (
    DURATION, LOAD, MISSED, PARTIAL, REST_VIOLATION, SETS, off_plan_gaps,
)
from stamind.analytics.written_week import SESSIONS, SportGrade, changed_words, percent
from stamind.calendar_days import Calendar, Day, next_goal
from stamind.clock import day_str, month_end, parse_date, shift
from stamind.sports import canonical_sport
from stamind.strength import logger
from stamind.cli.render.plan_lines import simple_goal_line
from stamind.cli.render.session_lines import (
    simple_compare_lines, simple_day_lines, sport_emoji,
)

# The page the Pages deploy publishes beside the gym logger (§6).
PAGE_URL = "https://jlehen.github.io/Stamind/miniapp/calendar.html"

# The payload version the page checks (§5).
VERSION = 1

# The window: four weeks back and six weeks ahead of today (§5).
DAYS_BACK = 28
DAYS_AHEAD = 42

# Packed-bytes URL budget; reserves 256 B (DESIGN_progress_page.md §5) and 128 B
# (DESIGN_strength_progress.md §8) out of the 5 KB share (DESIGN_calendar_miniapp.md §8).
BUDGET_BYTES = 5 * 1024 - 256 - 128

# The keys of the messages the calendar sends back (§6, DESIGN_calendar_signals.md §5.1).
DAY_REQUEST = "calendar_day"
SIGNAL_REQUEST = "calendar_signal"
MAX_SIGNAL_SPAN_DAYS = 31

# The sheet's three headings (§1, DESIGN_calendar_signals.md §4.2).
PLANNED, DONE, CONSTRAINTS = "Planned", "Done", "Constraints"

# The colour a session gets, from its `classify_adherence` grade (§3.2).
OK, LESS, MORE, MISS, AHEAD = "ok", "less", "more", "miss", "ahead"


def window(today: str) -> Tuple[str, str]:
    """The snapshot's first and last day (§5)."""
    return shift(today, -DAYS_BACK), shift(today, DAYS_AHEAD)


def glyph(result: Dict[str, Any], day: str, today: str) -> str:
    """Green as planned, blue less, orange more, red missed, none for a day still ahead
    (§3.2). A kept rest day is only kept once the day is over; a rest day trained through
    is more than it asked for at once."""
    status = result["status"]
    if status == "done":
        return OK
    if status == PARTIAL:
        return LESS if gap_ratio(result) < 1 else MORE
    if status == MISSED:
        return MISS
    if status == REST_VIOLATION:
        return MORE
    if status == "rest_ok" and day < today:
        return OK
    return AHEAD


def gap_ratio(result: Dict[str, Any]) -> float:
    """Actual over planned for a partial session, in the measure its colour follows: the
    sets when a gym log grades it, else the load when it is off the plan, else the length
    (§3.2)."""
    gaps = {g.measure: g for g in off_plan_gaps(result["planned"], result["completed"])}
    return (gaps.get(SETS) or gaps.get(LOAD) or gaps[DURATION]).ratio


def length_label(minutes: Optional[int]) -> Optional[str]:
    """A session's planned length as the cell shows it: "90′" under 100 minutes, "1h40"
    or "2h" from there (§3.1)."""
    if not minutes:
        return None
    if minutes < 100:
        return f"{minutes}′"
    hours, rest = divmod(int(minutes), 60)
    return f"{hours}h{rest:02d}" if rest else f"{hours}h"


def session_label(workouts: List[Dict[str, Any]]) -> Optional[str]:
    """The label under the day's icon: the short name, else the planned length, else none.
    A rest day and a day with two sessions have none (§3.1)."""
    if len(workouts) != 1:
        return None
    w = workouts[0]
    if canonical_sport(w.get("sport_type")) == "rest":
        return None
    return w.get("short_name") or length_label(w.get("duration_minutes"))


def icon(sport_type: Optional[str]) -> str:
    return sport_emoji(canonical_sport(sport_type))


def signal_icons(day_signals: List[Dict[str, Any]]) -> List[str]:
    """Distinct signal emojis for a day's tile, in the order the day lists them."""
    return list(dict.fromkeys(signals.signal_emoji(s["metric"]) for s in day_signals))


def _grade(result: Dict[str, Any], day: str, today: str) -> Dict[str, Any]:
    """A grade as the page's tint reads it: the glyph, and the ratio when off the plan."""
    grade = {"g": glyph(result, day, today)}
    if result["status"] == PARTIAL:
        grade["r"] = round(gap_ratio(result), 2)
    return grade


def corner(day: Day, today: str) -> List[Dict[str, Any]]:
    """The grades against what the coach asked, which colour the corner of a day the coach
    changed; none on another day, nor before the day has a grade
    (DESIGN_calendar_as_written.md §2)."""
    if not day.changed:
        return []
    grades = [_grade(r, day.date, today) for r in day.results]
    if all(grade["g"] == AHEAD for grade in grades):
        return []
    return grades


def dropped_count(day: Day, today: str) -> int:
    """The written sessions the day shows as dropped: none until the day is over (§2)."""
    return len(day.dropped) if day.date < today else 0


def _signal_entry(row: Dict[str, Any]) -> Dict[str, Any]:
    """One compact signal record for `day.sig` (DESIGN_calendar_signals.md §4.2)."""
    metric = row["metric"]
    value = row.get("value")
    entry: Dict[str, Any] = {"m": metric}
    if value is not None:
        entry["v"] = int(value) if float(value).is_integer() else value
    text = row.get("text")
    if text and text != signals.signal_summary(metric, value):
        entry["t"] = text
    return entry


def _marks(day: Day, today: str) -> Dict[str, Any]:
    """The cell: sessions with their fill's grade, faded icons, whether a constraint covers
    it, its distinct signal emojis (`s`) and structured signals (`sig`) when non-empty
    (DESIGN_calendar_signals.md §4.2), dropped sessions (`d`) and coach grades (`k`)
    (DESIGN_calendar_as_written.md §6)."""
    planned = [r["planned"] for r in day.results]
    label = session_label(planned)
    sessions = []
    for r in day.results:
        mark = {"i": icon(r["planned"].get("sport_type"))}
        if r["fill"] is not None:
            mark.update(_grade(r["fill"], day.date, today))
        if label:
            mark["l"] = label
        sessions.append(mark)
    marks: Dict[str, Any] = {
        "x": sessions,
        "u": [icon(act.get("activity_type")) for act in day.worth_showing()],
        "c": int(bool(day.constraints)),
    }
    if day.signals:
        marks["s"] = signal_icons(day.signals)
        marks["sig"] = [_signal_entry(s) for s in day.signals]
    dropped = dropped_count(day, today)
    if dropped:
        # No ratio: the page draws a gap without one at full depth.
        marks["d"] = [{"g": LESS}] * dropped
    coach = corner(day, today)
    if coach:
        marks["k"] = coach
    return marks


def _has_marks(marks: Dict[str, Any]) -> bool:
    return any(marks.get(key) for key in ("x", "u", "c", "s", "d"))


def week_marks(grade: List[SportGrade]) -> List[List[Any]]:
    """An ended week's numbers as the eighth column shows them, one `[icon, words, short]`
    per sport: `["🚴", "82%", 1]`, `["🏋️", "1/2", 1]` (DESIGN_calendar_as_written.md §6)."""
    marks = []
    for sport in grade:
        share = percent(sport)
        if sport.measure == SESSIONS:
            words = f"{sport.done:.0f}/{sport.written:.0f}"
        elif share is None:
            words = f"{sport.done:.0f}"
        else:
            words = f"{share}%"
        marks.append([icon(sport.sport), words, int(sport.short)])
    return marks


def _weeks(cal: Calendar, first: str, last: str) -> Dict[str, List[List[Any]]]:
    """The numbers of each ended week of `cal` that touches `first` to `last`, by Monday."""
    return {monday: week_marks(grade) for monday, grade in cal.weeks
            if monday <= last and first <= shift(monday, 6)}


def _done_lines(day: Day, today: str) -> List[str]:
    """That day's lines from "✅ Done lately", without its heading, its tally and the day
    word each line opens with (§5). A session still ahead has none."""
    behind = [r for r in day.results if glyph(r, day.date, today) != AHEAD]
    extra = day.worth_showing()
    if not behind and not extra:
        return []
    lines = simple_compare_lines([(day.date, behind, extra)], day.date, day.date, today)
    lead = datetime.strptime(day.date, "%Y-%m-%d").strftime("%a %d") + " · "
    return [line[len(lead):] if line.startswith(lead) else line
            for line in lines[1:] if not line.startswith("\n")]


def _constraint_lines(day: Day) -> List[str]:
    """Each constraint as title and optional description (DESIGN_calendar_signals.md §4.2)."""
    lines = []
    for c in day.constraints:
        line = c["title"]
        if c.get("description"):
            line += f" — {c['description']}"
        lines.append(line)
    return lines


def _in_schedule(cal: Calendar, day: str) -> bool:
    """Whether the written schedule covers `day`: inside a mesocycle, and not past the
    schedule's last day. An empty day there is a rest day, as the chat says (§5)."""
    if cal.schedule_end is None or day > cal.schedule_end:
        return False
    return any(str(m["start_date"]) <= day <= str(m["end_date"]) for m in cal.mesocycles)


def sheet(cal: Calendar, day: Day, texts: bool = False) -> List[Any]:
    """The day's sheet as [heading, lines] pairs; empty when there is nothing to say.
    `texts` adds each workout's text as stored, for the month files
    (DESIGN_miniapp_storage.md §4): its short line on a day that is over
    (DESIGN_short_messages.md §4, D6); and what became of each session written for the day
    that the coach changed, its reason whole (DESIGN_calendar_as_written.md §3)."""
    parts: List[Any] = []
    planned = [r["planned"] for r in day.results]
    lines: List[str] = []
    if planned or _in_schedule(cal, day.date):
        lines = simple_day_lines(planned, day.date, descriptions=texts, wrap=False,
                                 short=day.date < cal.today, fall_back=False)
    if texts:
        lines = lines + [f"{c.written['title']}: {changed_words(c)}" for c in day.changes]
    if lines:
        parts.append([PLANNED, lines])
    done = _done_lines(day, cal.today)
    if done:
        parts.append([DONE, done])
    constraints = _constraint_lines(day)
    if constraints:
        parts.append([CONSTRAINTS, constraints])
    return parts


def meso_entry(mesocycle: Dict[str, Any]) -> Dict[str, Any]:
    """One mesocycle of either page's payload; `d` is the first day of its deload, when it has
    one (§5)."""
    entry = {"n": mesocycle["name"], "s": str(mesocycle["start_date"]),
             "e": str(mesocycle["end_date"])}
    if mesocycle.get("deload_start"):
        entry["d"] = str(mesocycle["deload_start"])
    return entry


def header(cal: Calendar, at: datetime) -> Dict[str, Any]:
    """Everything the payload holds but its days (§5)."""
    goal = next_goal(cal.goals, cal.today)
    payload: Dict[str, Any] = {
        "v": VERSION,
        "at": at.strftime("%Y-%m-%dT%H:%M"),
        "today": cal.today,
        "from": cal.start,
        "to": cal.end,
        "goal": simple_goal_line(goal, cal.today) if goal else None,
        "goals": [{"t": simple_goal_line(g, cal.today), "d": str(g["target_date"])}
                  for g in cal.goals],
        "meso": [meso_entry(m) for m in cal.mesocycles],
        "sig": list(cal.signal_metrics),
    }
    if cal.schedule_end and cal.schedule_end <= cal.end:
        payload["end"] = cal.schedule_end
    return payload


def snapshot(cal: Calendar, at: datetime) -> Tuple[Dict[str, Any], Dict[str, list]]:
    """The payload without its sheets, and the sheets by date (§5); its `weeks` are the
    numbers of the window's ended weeks (DESIGN_calendar_as_written.md §6)."""
    payload = {**header(cal, at), "weeks": _weeks(cal, cal.start, cal.end), "days": {}}
    sheets: Dict[str, list] = {}
    for day in cal.days:
        marks = _marks(day, cal.today)
        if _has_marks(marks):
            payload["days"][day.date] = marks
        parts = sheet(cal, day)
        if parts:
            sheets[day.date] = parts
    return payload, sheets


def pack(payload: Dict[str, Any]) -> str:
    """The payload as the address carries it: zlib, then base64url without padding (§5)."""
    blob = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    packed = base64.urlsafe_b64encode(zlib.compress(blob, 9)).decode("ascii")
    return packed.rstrip("=")


def unpack(packed: str) -> Dict[str, Any]:
    """`pack`, undone."""
    padded = packed + "=" * (-len(packed) % 4)
    return json.loads(zlib.decompress(base64.urlsafe_b64decode(padded)).decode("utf-8"))


def outward(today: str, start: str, end: str) -> List[str]:
    """The window's days from today outward: today, tomorrow, yesterday, the day after,
    two days ago… (§5)."""
    order = []
    first, last = parse_date(start), parse_date(end)
    centre = parse_date(today)
    reach = max((centre - first).days, (last - centre).days)
    for step in range(reach + 1):
        for sign in ((1,) if step == 0 else (1, -1)):
            day = centre + timedelta(days=sign * step)
            if first <= day <= last:
                order.append(day_str(day))
    return order


def fit(payload: Dict[str, Any], sheets: Dict[str, list], budget: int = BUDGET_BYTES) -> str:
    """Packs `payload` with as many sheets as fit in `budget`, nearest today first (§5)."""
    walked: List[str] = []
    packed = pack({**payload, "fit": None})
    for day in outward(payload["today"], payload["from"], payload["to"]):
        if day in sheets:
            payload["days"].setdefault(day, {"x": [], "u": [], "c": 0})
            payload["days"][day]["sheet"] = sheets[day]
        span = sorted(walked + [day])
        trial = pack({**payload, "fit": [span[0], span[-1]]})
        if len(trial) > budget:
            _drop_sheet(payload, day)
            break
        walked.append(day)
        packed = trial
    return packed


def _drop_sheet(payload: Dict[str, Any], day: str) -> None:
    marks = payload["days"].get(day)
    if marks is None:
        return
    marks.pop("sheet", None)
    if not _has_marks(marks):
        del payload["days"][day]


def calendar_url(cal: Calendar, at: datetime, storage: str = "") -> str:
    """The page URL carrying `#c=` and optional `storage` params (DESIGN_miniapp_storage.md §8)."""
    payload, sheets = snapshot(cal, at)
    return f"{PAGE_URL}#c={fit(payload, sheets, BUDGET_BYTES - len(storage))}{storage}"


def month_label(month: str) -> str:
    """The label of a month's file, such as `calendar/2026-09`."""
    return f"calendar/{month}"


def gym_log(day: Day) -> Optional[Dict[str, Any]]:
    """The day's gym log beside its matching revision (DESIGN_gym_logger.md §8), or None."""
    for r in day.results:
        log = (r["completed"] or {}).get("gym_log")
        if log and log["revision_id"] == r["planned"].get("revision_id"):
            return {"s": logger.session_payload(r["planned"]), "l": json.loads(log["payload"])}
    return None


def month_files(cal: Calendar) -> Dict[str, Dict[str, Any]]:
    """Each month `cal` spans as its file content (DESIGN_miniapp_storage.md §4,
    DESIGN_calendar_as_written.md §6)."""
    files = {}
    for month in dict.fromkeys(day.date[:7] for day in cal.days):
        first = f"{month}-01"
        files[month_label(month)] = {"v": VERSION, "weeks": _weeks(cal, first, month_end(first)),
                                     "days": {}}
    for day in cal.days:
        entry = _marks(day, cal.today)
        parts = sheet(cal, day, texts=True)
        if parts:
            entry["sheet"] = parts
        elif not _has_marks(entry):
            continue
        logged = gym_log(day)
        if logged:
            entry["gym"] = logged
        files[month_label(day.date[:7])]["days"][day.date] = entry
    return files


def index_file(cal: Calendar, at: datetime, window_days: Tuple[str, str], first: str,
               last: str) -> Dict[str, Any]:
    """The index file: the payload without its days, for the window, plus the first and
    the last month that have a file (DESIGN_miniapp_storage.md §4)."""
    return {**header(cal, at), "from": window_days[0], "to": window_days[1],
            "first": first, "last": last}

_ABSENT = object()


def _unwrap_request(data: str, key: str) -> Any:
    try:
        message = json.loads(data)
    except ValueError:
        return _ABSENT
    if not isinstance(message, dict) or set(message) != {key}:
        return _ABSENT
    return message[key]


def requested_day(data: str) -> Optional[str]:
    """The date "💬 Full day in chat" asks for, or None for any other message (§6)."""
    raw = _unwrap_request(data, DAY_REQUEST)
    if raw is _ABSENT:
        return None
    try:
        return day_str(parse_date(raw))
    except (TypeError, ValueError):
        return None


def _iso_date(raw: Any) -> str:
    if not isinstance(raw, str):
        raise ValueError("date must be an ISO string")
    return day_str(parse_date(raw))


def signal_action(data: str) -> Optional[List[str]]:
    """Validates a `calendar_signal` message into `signal add|rm` argv, or None for another
    message; raises ValueError on malformed signal payloads (DESIGN_calendar_signals.md §5.2)."""
    body = _unwrap_request(data, SIGNAL_REQUEST)
    if body is _ABSENT:
        return None
    if not isinstance(body, dict):
        raise ValueError("signal payload must be an object")
    raw_metric = body.get("metric")
    if not isinstance(raw_metric, str):
        raise ValueError("metric must be a string")
    metric = signals.normalize_metric(raw_metric)
    if not metric or metric.startswith("-"):
        raise ValueError("invalid metric")
    op = body.get("op")
    if op == "rm":
        return ["signal", "rm", f"--metric={metric}", "-d", _iso_date(body.get("date")), "-y"]
    if op != "add":
        raise ValueError("unknown signal op")
    start = _iso_date(body.get("start"))
    end = start if body.get("end") is None else _iso_date(body.get("end"))
    span_days = (parse_date(end) - parse_date(start)).days + 1
    if not (1 <= span_days <= MAX_SIGNAL_SPAN_DAYS):
        raise ValueError("invalid signal span")
    value = body.get("value")
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
    ):
        raise ValueError("invalid signal value")
    raw_note = body.get("note")
    if raw_note is not None and not isinstance(raw_note, str):
        raise ValueError("note must be a string")
    note = (raw_note or "").strip()
    span = start if end == start else f"{start}..{end}"
    argv = ["signal", "add", metric, "-d", span]
    if value is not None:
        argv.append(f"--value={value}")
    if note:
        argv.append(f"--label={note}")
    return argv
