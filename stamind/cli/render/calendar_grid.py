"""`sm calendar`'s month grid in expert marks (DESIGN_calendar_miniapp.md §7), from the list of
days the calendar page uses (`stamind/calendar_days.py`): icon and label as the page draws them
(§3.1), the marks as its colour and corner (DESIGN_calendar_as_written.md §4).
"""
import calendar as month_calendar
import unicodedata
from typing import List

from stamind import calendar_days
from stamind.analytics.adherence import MISSED, PARTIAL, REST_VIOLATION
from stamind.analytics.written_week import week_line
from stamind.clock import day_str, fmt_date, fmt_day, parse_date
from stamind.text import bold, cyan, gray
from stamind.cli.common import deload_span, in_deload
from stamind.cli.render.calendar_page import (
    corner, dropped_count, icon, session_label, signal_icons,
)

# Each column's width, in terminal columns (§7).
CELL = 11
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# The grade against what was written, in expert marks; a grade with no mark prints nothing
# (§7). A written session dropped is never a miss (DESIGN_calendar_as_written.md §4).
MARKS = {"done": "✓", PARTIAL: "½", MISSED: "✗", REST_VIOLATION: "✗"}
DROPPED, CHANGED = "–", "*"
CONSTRAINT, DELOAD = "◆", "🔋"


def columns(text: str) -> int:
    """How many terminal columns `text` takes: an emoji or a wide character takes two, an
    emoji variation selector widens the character before it, a joiner takes none.
    A terminal that draws an emoji one column wide shifts the row (§11)."""
    width = 0
    last = 0
    for ch in text:
        if ch == "️":
            width += 2 - last if last == 1 else 0
            last = 2
            continue
        if unicodedata.combining(ch) or ch == "‍":
            continue
        last = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        width += last
    return width


def fit_cell(text: str, width: int = CELL) -> str:
    """`text` cut to `width` columns, then padded to it."""
    out = ""
    for ch in text:
        if columns(out + ch) > width:
            # Drop a narrow base glyph rather than leaving it bare without its U+FE0F.
            if ch == "\ufe0f" and out:
                out = out[:-1]
            break
        out += ch
    # Never leave a dangling "+" when its unplanned icon did not fit.
    if out.endswith("+"):
        out = out[:-1]
    return out + " " * (width - columns(out))


def cell_lines(day: calendar_days.Day, today: str, deload: bool = False) -> List[str]:
    """A day's two lines: the number with its markers, then its sessions (§7): a mark per
    standing session, a – per written session dropped, and * on a day the coach changed
    (DESIGN_calendar_as_written.md §4)."""
    number = f" {parse_date(day.date).day:>2} "
    if day.constraints:
        number += CONSTRAINT
    if deload:
        number += DELOAD
    number += "".join(signal_icons(day.signals))
    planned = [r["planned"] for r in day.results]
    icons = "".join(icon(w.get("sport_type")) for w in planned)
    marks = "".join(MARKS.get(r["fill"]["status"], "") for r in day.results if r["fill"])
    marks += DROPPED * dropped_count(day, today)
    if corner(day, today):
        marks += CHANGED
    shown = day.worth_showing()
    extra = f"+{''.join(icon(act.get('activity_type')) for act in shown)}" if shown else ""
    body = " " + " ".join(p for p in [icons, session_label(planned), marks, extra] if p)
    if columns(body) > CELL:
        # No room for the label beside an activity nobody planned: the label goes first.
        body = " " + " ".join(p for p in [icons, marks, extra] if p)
    return [fit_cell(number), fit_cell(body)]


def month_lines(cal: calendar_days.Calendar, year: int, month: int) -> List[str]:
    """The month's grid: a header with the nearest goal, the weekday names, then two lines
    per week, a line under an ended week with its numbers (DESIGN_calendar_as_written.md §4)
    and a line under a week in which a mesocycle or a deload starts (§7)."""
    lines = [bold(cyan(f"=== {month_calendar.month_name[month]} {year} ==="))]
    goal = calendar_days.next_goal(cal.goals, cal.today)
    if goal:
        lines.append(gray(f"Next goal: {goal['title']} ({fmt_date(str(goal['target_date']))})"))
    lines.append("".join(fit_cell(f" {name}") for name in WEEKDAYS).rstrip())
    by_date = {day.date: day for day in cal.days}
    weeks = dict(cal.weeks)
    for week in month_calendar.Calendar(firstweekday=0).monthdatescalendar(year, month):
        rows = ["", ""]
        for date in week:
            day = by_date.get(day_str(date)) if date.month == month else None
            cells = [" " * CELL, " " * CELL]
            if day:
                deload = any(in_deload(m, day.date) for m in cal.mesocycles)
                cells = cell_lines(day, cal.today, deload)
            rows = [rows[0] + cells[0], rows[1] + cells[1]]
        lines.extend(row.rstrip() for row in rows)
        grade = weeks.get(day_str(week[0]))
        if grade:
            lines.append(gray(f"── {week_line(grade)}"))
        for meso in cal.mesocycles:
            start = parse_date(str(meso["start_date"]))
            if start in week and start.month == month:
                lines.append(gray(f"── {meso['name']} starts {fmt_day(str(meso['start_date']))}"))
            if not meso.get("deload_start"):
                continue
            # A week that crosses two months prints it in both (DESIGN_deload_weeks.md §11.1).
            if (parse_date(meso["deload_start"]) in week
                    and any(d.month == month and in_deload(meso, day_str(d)) for d in week)):
                lines.append(cyan(f"── {deload_span(meso)}"))
    return lines
