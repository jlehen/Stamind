"""The calendar page's snapshot: the list of days in companion words, packed into the
button's address (DESIGN_calendar_miniapp.md §3, §5), and what the calendar's files in the
bucket share with it: a day's marks and sheet, a week's numbers. The files themselves are
`calendar_files.py`, which reads this module and is never read by it.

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
from stamind.analytics.baselines import NORMAL, UNKNOWN
from stamind.analytics.written_week import SESSIONS, SportGrade, changed_words, percent
from stamind.calendar_days import Calendar, Day, next_goal
from stamind.clock import day_str, month_end, month_start, parse_date, shift
from stamind.sports import canonical_sport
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
# Where published, 🎯 (Plan) and 📈 (Progress) carry only bucket params (~256 B each;
# Progress is already reserved in BUDGET_BYTES), leaving the rest of Plan's 2 KB snapshot
# budget to Calendar so `&gym=` fits inside it (DESIGN_page_navigation.md §3.3, §3.6).
PUBLISHED_BUDGET_BYTES = BUDGET_BYTES + 2 * 1024 - 256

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
    """Actual over planned for a partial session, in the measure its colour follows: sets,
    else load, else length (§3.2)."""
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


def recovery_entry(day: Day) -> Optional[Dict[str, Any]]:
    """Compact recovery metrics for `day.m`: `{"r": [52, "bad", 46.2], "h": [41, "bad", 58.0]}`.
    A reading without a baseline packs as `[value]`; an absent reading is omitted."""
    if not day.recovery:
        return None
    entry: Dict[str, Any] = {}
    for key, kind in (("r", "rhr"), ("h", "hrv")):
        reading = day.recovery.get(kind)
        if reading is None:
            continue
        if reading.status == UNKNOWN or reading.baseline is None:
            entry[key] = [reading.value]
            continue
        code = "ok" if reading.status == NORMAL else "bad"
        entry[key] = [reading.value, code, round(reading.baseline, 1)]
    return entry


def day_marks(day: Day, today: str) -> Dict[str, Any]:
    """The cell: sessions with their fill's grade, faded icons, whether a constraint covers
    it, its distinct signal emojis (`s`) and structured signals (`sig`) when non-empty
    (DESIGN_calendar_signals.md §4.2), dropped sessions (`d`), coach grades (`k`)
    (DESIGN_calendar_as_written.md §6), and recovery readings (`m`)."""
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
    rec = recovery_entry(day)
    if rec:
        marks["m"] = rec
    return marks


def has_marks(marks: Dict[str, Any]) -> bool:
    return any(marks.get(key) for key in ("x", "u", "c", "s", "d", "m"))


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


def week_numbers(cal: Calendar, first: str, last: str) -> Dict[str, List[List[Any]]]:
    """The numbers of each ended week of `cal` that touches `first` to `last`, by Monday."""
    return {monday: week_marks(grade) for monday, grade in cal.weeks
            if monday <= last and first <= shift(monday, 6)}


def _done_lines(day: Day, today: str) -> List[str]:
    """That day's lines (§5). A session still ahead has none."""
    behind = [r for r in day.results if glyph(r, day.date, today) != AHEAD]
    return simple_compare_lines(behind, day.worth_showing())


def _constraint_lines(day: Day) -> List[str]:
    """Each constraint as title and optional description (DESIGN_calendar_signals.md §4.2)."""
    lines = []
    for c in day.constraints:
        line = c["title"]
        if c.get("description"):
            line += f" — {c['description']}"
        lines.append(line)
    return lines


def in_schedule(cal: Calendar, day: str) -> bool:
    """Whether the written schedule covers `day`: inside a mesocycle, and not past the
    schedule's last day. An empty day there is a rest day, as the chat says (§5), with a
    rest day's card on the week's sheet (DESIGN_calendar_week_sheet.md §3)."""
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
    if planned or in_schedule(cal, day.date):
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


def window_mesocycles(cal: Calendar) -> Tuple[List[Dict[str, Any]], int]:
    """Window-sliced mesocycles and colour-slot offset for button URL snapshots
    (DESIGN_keep_past_plans.md §4.1)."""
    meso_from = month_start(cal.start)
    last_goal = max((str(g["target_date"]) for g in cal.goals), default=cal.end)
    meso_to = max(month_end(cal.end), last_goal)
    sliced = [
        m for m in cal.mesocycles
        if str(m["end_date"]) >= meso_from and str(m["start_date"]) <= meso_to
    ]
    offset = sum(1 for m in cal.mesocycles if str(m["end_date"]) < meso_from)
    return sliced, offset


def header(cal: Calendar, at: datetime, all_mesocycles: bool = False) -> Dict[str, Any]:
    """Everything the payload holds but its days (§5). `all_mesocycles=True` emits the full
    mesocycle timeline without `mo`, for the bucket's index file (DESIGN_keep_past_plans.md
    §4.1)."""
    goal = next_goal(cal.goals, cal.today)
    if all_mesocycles:
        mesos, offset = cal.mesocycles, 0
    else:
        mesos, offset = window_mesocycles(cal)
    payload: Dict[str, Any] = {
        "v": VERSION,
        "at": at.strftime("%Y-%m-%dT%H:%M"),
        "today": cal.today,
        "from": cal.start,
        "to": cal.end,
        "goal": simple_goal_line(goal, cal.today) if goal else None,
        "goals": [{"t": simple_goal_line(g, cal.today), "d": str(g["target_date"])}
                  for g in cal.goals],
        "meso": [meso_entry(m) for m in mesos],
        "sig": list(cal.signal_metrics),
    }
    if offset > 0:
        payload["mo"] = offset
    if cal.schedule_end and cal.schedule_end <= cal.end:
        payload["end"] = cal.schedule_end
    return payload


def snapshot(cal: Calendar, at: datetime) -> Tuple[Dict[str, Any], Dict[str, list]]:
    """The payload without its sheets, and the sheets by date (§5); its `weeks` are the
    numbers of the window's ended weeks (DESIGN_calendar_as_written.md §6)."""
    payload = {**header(cal, at), "weeks": week_numbers(cal, cal.start, cal.end), "days": {}}
    sheets: Dict[str, list] = {}
    for day in cal.days:
        marks = day_marks(day, cal.today)
        if has_marks(marks):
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
    if not has_marks(marks):
        del payload["days"][day]


def calendar_url(cal: Calendar, at: datetime, storage: str = "", gym: str = "") -> str:
    """The page URL carrying `#c=`, optional `storage` params (DESIGN_miniapp_storage.md §8)
    and the coming gym session (`gym=`) where published (DESIGN_page_navigation.md §3.3)."""
    payload, sheets = snapshot(cal, at)
    tail = storage + (f"&gym={gym}" if storage and gym else "")
    budget = PUBLISHED_BUDGET_BYTES if storage else BUDGET_BYTES
    return f"{PAGE_URL}#c={fit(payload, sheets, budget - len(tail))}{tail}"


def month_label(month: str) -> str:
    """The label of a month's file, such as `calendar/2026-09`."""
    return f"calendar/{month}"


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
