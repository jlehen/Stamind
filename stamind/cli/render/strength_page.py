"""The lifts file (DESIGN_strength_progress.md §8): every lift on record with its groups, its sets
and its marks, for the Progress page's Strength tab and the gym page's 🕘 sheet and Done before.

Built from `strength/progress.py`, in the terminal's words; the pages count days and lifts and
format nothing else.
"""
from datetime import datetime
from typing import Any, Dict

from stamind.clock import fmt_day
from stamind.cli.render.calendar_page import VERSION
from stamind.strength import progress, sets, vocabulary


def strength_file(today: str, at: datetime) -> Dict[str, Any]:
    """The file's content: the lifts oldest first, the strength days, and every group of both
    groupings in the fixed order, those with no lift included (§8)."""
    days = progress.record()
    return {
        "v": VERSION, "at": at.strftime("%Y-%m-%dT%H:%M"), "today": today,
        "lifts": [{
            "date": lift.date, "key": lift.key, "words": vocabulary.words(lift.key),
            "icon": vocabulary.region_mark(lift.key), "groups": vocabulary.groups(lift.key),
            "sets": sets.set_chunks(lift.sets), "watch": lift.watch,
            "marks": [[mark.text, mark.way] for mark in lift.marks], "note": lift.note,
        } for day in days for lift in day.lifts],
        "days": [{"date": day.date, "day": fmt_day(day.date), "light": day.light,
                  "note": day.note} for day in days],
        # A muscle's group under By movement holds isolation work, and its row says so (§3.4).
        "groups": {by: [{"id": group, "name": vocabulary.group_name(group),
                         "icon": vocabulary.group_mark(group),
                         "isolation": by == "movement" and group in vocabulary.MUSCLE_REGIONS}
                        for group in vocabulary.group_order(by)]
                   for by in vocabulary.GROUPINGS},
    }
