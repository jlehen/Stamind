"""The calendar's files in the bucket (DESIGN_miniapp_storage.md §4): one per month, and the
index file.

A month's file holds every day with its marks, its whole sheet and its gym log; the numbers
of every ended week touching the month; and the sheet of every begun week touching it, the
week's grade then one card per session (DESIGN_calendar_week_sheet.md §2, §3, §6). A card
compares with what the coach last asked, in the colours the calendar's cells use.

This module reads `calendar_page` for those colours and the day's sheet; `calendar_page`
never reads it.
"""
import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from stamind.analytics.adherence import MISSED, REST_VIOLATION, graded_by_sets, off_plan_gaps
from stamind.calendar_days import Calendar, Day
from stamind.clock import month_end, shift, week_start
from stamind.sports import canonical_sport
from stamind.strength import logger, prescription
from stamind.cli.render import calendar_page, progress_page
from stamind.cli.render.session_lines import (
    gap_words, simple_activity_line, simple_activity_minutes,
)

# The four words a card has that no line of the chat has (§3).
AS_ASKED, MISSED_WORD, TRAINED, EXTRA_WORD = "As asked", "Missed", "Trained", "Extra"
REST_TITLE = "Rest day"
# The grade of an activity no session asked for: grey, beside the cells' own (§6).
EXTRA = "extra"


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


def _km(act: Dict[str, Any]) -> str:
    """' · 26.9 km', or nothing when Garmin recorded less than a tenth: an indoor ride's 0 is
    not printed (§3)."""
    km = round(act.get("distance_km") or 0, 1)
    return f" · {km:.1f} km" if km else ""


def _rest(grade: str) -> Dict[str, Any]:
    return {"i": calendar_page.icon("rest"), "t": REST_TITLE, "w": AS_ASKED, "g": grade}


def _extra(act: Dict[str, Any]) -> Dict[str, Any]:
    """An activity no session asked for: its name, "Extra", grey, what was done (§3)."""
    name = act.get("activity_name") or act.get("activity_type") or "Activity"
    return {"i": calendar_page.icon(act.get("activity_type")), "t": name, "w": EXTRA_WORD,
            "g": EXTRA, "n": f"{simple_activity_minutes(act)} min{_km(act)}"}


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
        return card
    # A gym session whose exercises are all optional asked for no set: no bar.
    if asked and compared is None:
        card.update(b=[minutes, asked], n=f"{minutes} of {asked} min{_km(act)}")
        return card
    card["n"] = f"{minutes} min{_km(act)}"
    return card


def cards(cal: Calendar, day: Day) -> List[Dict[str, Any]]:
    """The day's cards (§3): one per session behind us, then one per activity worth a line,
    as the day's sheet lists them. An empty day inside the schedule is a rest day and gets
    the rest day's card once it is over (choice 23)."""
    found = [_card(r, day.date, cal.today) for r in day.results
             if calendar_page.glyph(r, day.date, cal.today) != calendar_page.AHEAD]
    found += [_extra(act) for act in day.worth_showing()]
    if (not found and not day.results and day.date < cal.today
            and calendar_page.in_schedule(cal, day.date)):
        found = [_rest(calendar_page.OK)]
    return found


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
    whole sheet, workout text included, its gym log, and `llm` on scheduled gym days from today
    onward (DESIGN_gym_llm_export.md §5.1); the numbers of every ended week touching the month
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
            llm = prescription.day_llm_export(
                [r["planned"] for r in day.results], day.date, goals=cal.goals,
                mesocycles=cal.mesocycles, constraints=day.constraints,
            )
            if llm:
                entry["llm"] = llm
        files[label]["days"][day.date] = entry
    return files


def index_file(cal: Calendar, at: datetime, window_days: Tuple[str, str], first: str,
               last: str) -> Dict[str, Any]:
    """The index file: the payload without its days, for the window, with the full mesocycle
    timeline and the first and last month that have a file (DESIGN_miniapp_storage.md §4,
    DESIGN_keep_past_plans.md §4.1)."""
    head = calendar_page.header(cal, at)
    head.pop("mo", None)
    head["meso"] = [calendar_page.meso_entry(m) for m in cal.all_mesocycles]
    return {**head, "from": window_days[0], "to": window_days[1],
            "first": first, "last": last}
