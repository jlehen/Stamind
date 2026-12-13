"""The calendar's files in the bucket (DESIGN_miniapp_storage.md §4): one per month, and the
index file.

A month's file holds every day with its marks, its whole sheet, its gym log, its items still
ahead and its short coach-change notes (DESIGN_calendar_list_view.md §4.2); the numbers of
every ended week touching the month; and the sheet of every begun week touching it, the
week's grade then one card per session (DESIGN_calendar_week_sheet.md §2, §3, §6). A card
compares with what the coach last asked, in the colours the calendar's cells use.

This module reads `calendar_page` for those colours and the day's sheet; `calendar_page`
never reads it.
"""
import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from stamind.analytics.adherence import MISSED, REST_VIOLATION, graded_by_sets, off_plan_gaps
from stamind.analytics.load import activity_load
from stamind.calendar_days import Calendar, Day
from stamind.clock import month_end, shift, week_start
from stamind.sports import canonical_sport
from stamind.strength import comparison, logger, prescription
from stamind.strength.sets import SETS_NOT_READ, activity_lines
from stamind.cli.common import simple_comparison_lines
from stamind.cli.render import calendar_page, progress_page
from stamind.cli.render.session_lines import (
    gap_words, simple_activity_line, simple_activity_minutes,
)

# The four words a card has that no line of the chat has (§3).
AS_ASKED, MISSED_WORD, TRAINED, EXTRA_WORD = "As asked", "Missed", "Trained", "Extra"
REST_TITLE = "Rest day"
# The grade of an activity no session asked for: grey, beside the cells' own (§6).
EXTRA = "extra"
# Minimum climb shown as an elevation chip (DESIGN_calendar_list_view.md §4.2, choice 3).
MIN_ELEVATION_CHIP_M = 50
LOGGED_SETS_HEADING = "Logged sets"


def gym_log(day: Day) -> Optional[Dict[str, Any]]:
    """The day's gym log beside the session it was written against, the two things the gym
    logger opens a past log from (DESIGN_gym_logger.md §8). Both name an exercise by its key
    (DESIGN_exercise_table.md §8). None on a day without a log, and when the log was written
    against another revision than the session the day shows."""
    for r in day.results:
        log = (r["completed"] or {}).get("gym_log")
        if log and log["revision_id"] == r["planned"].get("revision_id"):
            return {"s": logger.session_payload(r["planned"]), "l": json.loads(log["payload"])}
    return None


def gym_session(workouts: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The day's upcoming strength session as the gym logger reads it, or None when absent
    (DESIGN_gym_logger.md §8)."""
    workout = prescription.scheduled_gym(workouts)
    return logger.session_payload(workout) if workout else None


def _km(act: Dict[str, Any]) -> str:
    """' · 26.9 km', or nothing when Garmin recorded less than a tenth: an indoor ride's 0 is
    not printed (§3)."""
    km = round(act.get("distance_km") or 0, 1)
    return f" · {km:.1f} km" if km else ""


def metric_chips(act: Dict[str, Any]) -> List[str]:
    """Garmin stats shown under a card in the List tab (DESIGN_calendar_list_view.md §4.2).
    Distance already sits on the card's numbers, so it has no chip."""
    chips: List[str] = []
    elev = act.get("elevation_gain_m")
    if elev is not None and elev >= MIN_ELEVATION_CHIP_M:
        chips.append(f"↑ {round(elev)} m")
    avg_hr = act.get("avg_hr")
    if avg_hr and avg_hr > 0:
        chips.append(f"HR {int(avg_hr)}")
    watts = act.get("bike_avg_watts")
    if watts and watts > 0:
        chips.append(f"{int(watts)} W")
    rpe = act.get("rpe")
    if rpe and rpe > 0:
        chips.append(f"RPE {int(rpe)}")
    load = round(activity_load(act))
    if load > 0:
        chips.append(f"Load {load}")
    return chips


def strength_sets(
    w: Optional[Dict[str, Any]], act: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """Collapsible sets block for a strength card: planned-vs-done comparison when `w` has
    prescribed sets and `act` has lifted sets, else logged sets from `activity_lines`
    (DESIGN_calendar_list_view.md §4.2). Omitted when unread or empty."""
    compared = comparison.compare_session(w, act) if w else None
    if compared is not None:
        lines = simple_comparison_lines(compared, comparison.carries_gym_log(act))
        return {"h": lines[0], "rows": lines[1:]}
    lines = activity_lines(act)
    if not lines or lines == [SETS_NOT_READ]:
        return None
    return {"h": LOGGED_SETS_HEADING, "rows": lines}


def _attach_activity(
    card: Dict[str, Any], w: Optional[Dict[str, Any]], act: Dict[str, Any]
) -> Dict[str, Any]:
    """Attaches recorded metric chips (`m`) and strength sets (`sets`) to a card with an
    activity (DESIGN_calendar_list_view.md §4.2)."""
    chips = metric_chips(act)
    if chips:
        card["m"] = chips
    sets = strength_sets(w, act)
    if sets:
        card["sets"] = sets
    return card


def _rest(grade: str) -> Dict[str, Any]:
    return {"i": calendar_page.icon("rest"), "t": REST_TITLE, "w": AS_ASKED, "g": grade,
            "rest": 1}


def _rest_ahead() -> Dict[str, Any]:
    return {"i": calendar_page.icon("rest"), "t": REST_TITLE, "g": calendar_page.AHEAD,
            "rest": 1}


def _extra(act: Dict[str, Any]) -> Dict[str, Any]:
    """An activity no session asked for: its name, "Extra", grey, what was done (§3)."""
    name = act.get("activity_name") or act.get("activity_type") or "Activity"
    card = {"i": calendar_page.icon(act.get("activity_type")), "t": name, "w": EXTRA_WORD,
            "g": EXTRA, "n": f"{simple_activity_minutes(act)} min{_km(act)}"}
    return _attach_activity(card, None, act)


def _card(result: Dict[str, Any], day: str, today: str) -> Dict[str, Any]:
    """One session behind us, against what the coach last asked: §3's table, row by row.
    The colour is the one the day's corner would have (`calendar_page.glyph`); the bar
    counts the sets a gym log grades, else the minutes, and is left out when nothing was
    asked."""
    w, act, status = result["planned"], result["completed"], result["status"]
    grade = calendar_page.glyph(result, day, today)
    if canonical_sport(w.get("sport_type")) == "rest":
        card = _rest(grade)
        if status == REST_VIOLATION:
            card.update(w=TRAINED, n=simple_activity_line(act))
            return _attach_activity(card, w, act)
        return card
    card = {"i": calendar_page.icon(w.get("sport_type")),
            "t": w.get("title") or w.get("sport_type") or "Session"}
    asked = w.get("duration_minutes")
    if status == MISSED:
        card.update(w=MISSED_WORD, g=grade)
        if asked:
            card["n"] = f"{asked} min asked"
        return card
    word = AS_ASKED
    gaps = off_plan_gaps(w, act)
    if gaps:
        word = gap_words(gaps).capitalize()
    card.update(w=word, g=grade)
    minutes = simple_activity_minutes(act)
    compared = graded_by_sets(w, act)
    if compared is not None and compared.planned:
        card.update(b=[compared.counted, compared.planned],
                    n=f"{compared.counted} of {compared.planned} sets · {minutes} min")
        return _attach_activity(card, w, act)
    # A gym session whose exercises are all optional asked for no set: no bar.
    if asked and compared is None:
        card.update(b=[minutes, asked], n=f"{minutes} of {asked} min{_km(act)}")
        return _attach_activity(card, w, act)
    card["n"] = f"{minutes} min{_km(act)}"
    return _attach_activity(card, w, act)


def cards(cal: Calendar, day: Day) -> List[Dict[str, Any]]:
    """The day's cards (§3): one per session behind us, then one per activity worth showing,
    as the day's sheet lists them. An empty day inside the schedule is an unwritten rest day:
    once past, it gets its Rest day card unless an unmatched activity reached the coaching
    cutoff, so a light activity keeps Rest day beside it like a written rest day."""
    found = [_card(r, day.date, cal.today) for r in day.results
             if calendar_page.glyph(r, day.date, cal.today) != calendar_page.AHEAD]
    if (not day.results and day.date < cal.today
            and calendar_page.in_schedule(cal, day.date)
            and not day.has_unplanned_training()):
        found.append(_rest(calendar_page.OK))
    found += [_extra(act) for act in day.worth_showing()]
    return found


def ahead(cal: Calendar, day: Day) -> List[Dict[str, Any]]:
    """Items still ahead on `day`, for the List tab's Planned list
    (DESIGN_calendar_list_view.md §4.2). Empty before today; an empty day inside the
    schedule with no activity reaching the coaching cutoff gets one rest item."""
    if day.date < cal.today:
        return []
    found: List[Dict[str, Any]] = []
    for r in day.results:
        if calendar_page.glyph(r, day.date, cal.today) != calendar_page.AHEAD:
            continue
        w = r["planned"]
        if canonical_sport(w.get("sport_type")) == "rest":
            found.append(_rest_ahead())
            continue
        item: Dict[str, Any] = {
            "i": calendar_page.icon(w.get("sport_type")),
            "t": w.get("title") or w.get("sport_type") or "Session",
            "g": calendar_page.AHEAD,
        }
        asked = w.get("duration_minutes")
        if asked and asked > 0:
            item["n"] = f"{asked} min"
        summary = (w.get("summary") or "").strip()
        if summary:
            item["sub"] = summary
        found.append(item)
    if (not day.results and not day.has_unplanned_training()
            and calendar_page.in_schedule(cal, day.date)):
        return [_rest_ahead()]
    return found


def change_notes(day: Day) -> List[str]:
    """Short coach-change lines for the List tab, without the reason the day sheet quotes
    (DESIGN_calendar_list_view.md §4.2)."""
    return [f"{c.written['title']}: {c.what}" for c in day.changes]


def week_sheets(cal: Calendar) -> Dict[str, Dict[str, Any]]:
    """The sheet of every week of `cal` that has begun, by Monday (§2, §6): the grade of an
    ended week, `now` on the week under way, its days from Monday to the earlier of Sunday
    and today (each day that has a card with its cards), and `metrics` for any of those days
    with recovery readings."""
    grades = dict(cal.weeks)
    under_way = week_start(cal.today)
    sheets: Dict[str, Dict[str, Any]] = {}
    for day in cal.days:
        if day.date > cal.today:
            break
        monday = week_start(day.date)
        if monday not in sheets:
            sheets[monday] = {"days": []}
            if monday == under_way:
                sheets[monday]["now"] = 1
            elif monday in grades:
                sheets[monday]["grade"] = [progress_page.sport(one) for one in grades[monday]]
        found = cards(cal, day)
        if found:
            sheets[monday]["days"].append([day.date, found])
            rec = calendar_page.recovery_entry(day)
            if rec:
                sheets[monday].setdefault("metrics", {})[day.date] = rec
    return sheets


def month_files(cal: Calendar) -> Dict[str, Dict[str, Any]]:
    """Each month `cal` spans as its file's content, by label: every day with its marks, its
    whole sheet, workout text included, its gym log, its items still ahead, its coach-change
    notes (DESIGN_calendar_list_view.md §4.2), and on scheduled gym days from today onward
    both `llm` (DESIGN_gym_llm_export.md §5.1) and `gym_session` when unlogged
    (DESIGN_gym_logger.md §8); the numbers of every ended week touching the month
    (DESIGN_calendar_as_written.md §6); the sheet of every begun week touching it. A month with
    nothing on it still has a file (DESIGN_miniapp_storage.md §4): `cal.days` holds every date
    of the range. A month whose first day `cal` does not hold has none: `cal` reaches into it
    only for its next month's first week."""
    files = {}
    sheets = week_sheets(cal)
    for month in dict.fromkeys(day.date[:7] for day in cal.days):
        first = f"{month}-01"
        if first < cal.start:
            continue
        last = month_end(first)
        files[calendar_page.month_label(month)] = {
            "v": calendar_page.VERSION,
            "weeks": calendar_page.week_numbers(cal, first, last),
            "sheets": {monday: sheet for monday, sheet in sheets.items()
                       if monday <= last and first <= shift(monday, 6)},
            "days": {},
        }
    for day in cal.days:
        label = calendar_page.month_label(day.date[:7])
        if label not in files:
            continue
        entry = calendar_page.day_marks(day, cal.today)
        parts = calendar_page.sheet(cal, day, texts=True)
        if parts:
            entry["sheet"] = parts
        elif not calendar_page.has_marks(entry):
            continue
        logged = gym_log(day)
        if logged:
            entry["gym"] = logged
        if day.date >= cal.today:
            planned = [r["planned"] for r in day.results]
            llm = prescription.day_llm_export(
                planned, day.date, goals=cal.goals,
                mesocycles=cal.mesocycles, constraints=day.constraints,
            )
            if llm:
                entry["llm"] = llm
            if not logged:
                upcoming_gym = gym_session(planned)
                if upcoming_gym:
                    entry["gym_session"] = upcoming_gym
        upcoming = ahead(cal, day)
        if upcoming:
            entry["ahead"] = upcoming
        notes = change_notes(day)
        if notes:
            entry["changes"] = notes
        files[label]["days"][day.date] = entry
    return files


def index_file(cal: Calendar, at: datetime, window_days: Tuple[str, str], first: str,
               last: str) -> Dict[str, Any]:
    """The index file: the payload without its days, for the window, with the full mesocycle
    timeline and the first and last month that have a file (DESIGN_miniapp_storage.md §4,
    DESIGN_keep_past_plans.md §4.1)."""
    payload = {**calendar_page.header(cal, at, all_mesocycles=True),
               "from": window_days[0], "to": window_days[1], "first": first, "last": last}
    if cal.schedule_end and cal.schedule_end <= month_end(f"{last}-01"):
        payload["end"] = cal.schedule_end
    else:
        payload.pop("end", None)
    return payload
