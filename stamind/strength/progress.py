"""The lifts as lines (DESIGN_strength_progress.md): each strength day's lifts with their sets,
their card notes and their marks against the previous time, and the two groupings.

Read from `strength_activities` through `attach_lifted`, so a logged day comes from its log and
any other day from `exercise_sets` (§6). Discarded activities and unnamed sets are left out, and
no first day is applied. The marks (§5) and the grouping (§3) are pure functions over the days.
"""
import json
from dataclasses import dataclass, field
from typing import Any, Collection, Dict, List, NamedTuple, Optional, Sequence

from stamind import runtime
from stamind.db.strength import WATCH
from stamind.strength import history, sets, vocabulary

UP = "up"
DOWN = "down"
NEW = "new"


class Mark(NamedTuple):
    """'▲ 5 kg', '▼ 7% vol' or 'new', and its way: UP, DOWN, or "" for a grey one (§5)."""
    text: str
    way: str


@dataclass
class Lift:
    """One exercise on one day: its sets in the order they were done, the card notes of its
    entries, each once, and its marks."""
    date: str
    key: str
    sets: List[Dict[str, Any]]
    notes: List[str] = field(default_factory=list)
    marks: List[Mark] = field(default_factory=list)

    @property
    def note(self) -> str:
        """The card notes joined as the page joins them (`logic.js::mergeAdjacent`, §6)."""
        return "; ".join(self.notes)

    @property
    def watch(self) -> bool:
        """A name only the watch guessed (§5, D11)."""
        return any(one["named_by"] == WATCH for one in self.sets)

    @property
    def done(self) -> str:
        """'1×8 @ 80, 3×5 @ 140', '(watch)' after a name only the watch guessed."""
        return sets.set_chunks(self.sets) + sets.watch_mark(self.sets)


@dataclass
class Day:
    """A strength day: light or not, the gym log's session note, its lifts in order."""
    date: str
    light: bool
    note: str
    lifts: List[Lift]


class Group(NamedTuple):
    """A group with lifts: its id (`vocabulary.groups`) and its days newest first, each holding
    the group's lifts of that day (§3.4)."""
    id: str
    days: List[Day]

    @property
    def exercises(self) -> int:
        return len({lift.key for day in self.days for lift in day.lifts})


def record() -> List[Day]:
    """Every strength day on record, oldest first, each lift marked (§5). Two activities of one
    day are one day."""
    activities = [a for a in runtime.db.strength_activities("") if not a["discarded"]]
    runtime.db.attach_lifted(activities)
    days: Dict[str, Day] = {}
    for activity in activities:
        lifted = [one for one in activity.get("lifted") or [] if one["exercise"]]
        if not lifted:
            continue
        day = days.setdefault(activity["date"], Day(activity["date"], False, "", []))
        if activity.get("gym_log"):
            day.note = json.loads(activity["gym_log"]["payload"]).get("note") or ""
        lifts = {lift.key: lift for lift in day.lifts}
        for one in lifted:
            lift = lifts.get(one["exercise"])
            if lift is None:
                lift = lifts[one["exercise"]] = Lift(activity["date"], one["exercise"], [])
                day.lifts.append(lift)
            lift.sets.append(one)
            if one.get("note") and one["note"] not in lift.notes:
                lift.notes.append(one["note"])
    if not days:
        return []
    asked = history.prescriptions(min(days), max(days))
    ordered = [days[date] for date in sorted(days)]
    for day in ordered:
        day.light = day.date in asked and asked[day.date].light
    mark(ordered)
    return ordered


def mark(days: Sequence[Day]) -> None:
    """Puts on each lift its marks against the same exercise's previous time: the last earlier
    day that was not light, not named by the watch alone, and whose sets all count reps and,
    on a loaded lift, carry a load (§5). An exercise's first day is "new"; a day the watch
    named carries nothing. `days` are oldest first."""
    previous: Dict[str, Lift] = {}
    seen = set()
    for day in days:
        for lift in day.lifts:
            if lift.watch:
                continue
            comparable = not day.light and _comparable(lift)
            if lift.key not in seen:
                seen.add(lift.key)
                lift.marks = [Mark(NEW, "")]
            elif comparable and lift.key in previous:
                lift.marks = _against(lift, previous[lift.key])
            if comparable:
                previous[lift.key] = lift


def bodyweight(key: str) -> bool:
    """A chain is bodyweight when every movement is; a key the table lacks is loaded (§5)."""
    known = [vocabulary.get(part) for part in vocabulary.parts(key)]
    return all(one is not None and one.bodyweight for one in known)


def _comparable(lift: Lift) -> bool:
    """Every set counted in reps, and on a loaded lift every load entered (§5)."""
    if any(one["reps"] is None for one in lift.sets):
        return False
    return bodyweight(lift.key) or all(one["load_kg"] is not None for one in lift.sets)


def _top(lift: Lift) -> float:
    """The heaviest load of the day; on a bodyweight lift the heaviest added, 0 for none."""
    return max(one["load_kg"] or 0.0 for one in lift.sets)


def _counted(lift: Lift, one: Dict[str, Any]) -> float:
    """A set's volume: its reps on a bodyweight lift, else reps × kg (D13)."""
    if bodyweight(lift.key):
        return float(one["reps"])
    return one["reps"] * one["load_kg"]


def _volume(lift: Lift, main_only: bool) -> float:
    """The volume of the main sets, or of every set when `main_only` is off (§5, §6)."""
    return sum(_counted(lift, one) for one in lift.sets
               if not (main_only and one.get("warmup")))


def _arrow(more: bool) -> Mark:
    return Mark("▲", UP) if more else Mark("▼", DOWN)


def _against(lift: Lift, before: Lift) -> List[Mark]:
    """The kg mark, then the vol mark; nothing for equal loads or a change that rounds to 0%.
    Volume counts every set on both days unless every set of both carries its W tag (§6)."""
    marks: List[Mark] = []
    change = round(_top(lift) - _top(before), 2)
    if change:
        arrow = _arrow(change > 0)
        marks.append(Mark(f"{arrow.text} {sets.fmt_kg(abs(change))} kg", arrow.way))
    main_only = all(one.get("warmup") is not None for one in lift.sets + before.sets)
    then = _volume(before, main_only)
    if then:
        percent = (_volume(lift, main_only) - then) / then * 100
        shown = int(abs(percent) + 0.5)
        if shown:
            arrow = _arrow(percent > 0)
            marks.append(Mark(f"{arrow.text} {shown}% vol", arrow.way))
    return marks


def in_span(days: Sequence[Day], start: Optional[str]) -> List[Day]:
    """The days from `start` on; every day for None."""
    return [day for day in days if start is None or day.date >= start]


def narrowed(days: Sequence[Day], keys: Collection[str]) -> List[Day]:
    """The days holding a lift of `keys`, each with those lifts only."""
    found = []
    for day in days:
        lifts = [lift for lift in day.lifts if lift.key in keys]
        if lifts:
            found.append(Day(day.date, day.light, day.note, lifts))
    return found


def grouped(days: Sequence[Day], by: str) -> List[Group]:
    """The groups with a lift among `days` under the grouping `by`, the most recently trained
    first; groups last trained the same day keep the fixed order (§3.4, D22)."""
    found: Dict[str, List[Day]] = {}
    for day in sorted(days, key=lambda one: one.date, reverse=True):
        for lift in day.lifts:
            for group in vocabulary.groups(lift.key)[by]:
                held = found.setdefault(group, [])
                if not held or held[-1].date != day.date:
                    held.append(Day(day.date, day.light, day.note, []))
                held[-1].lifts.append(lift)
    order = vocabulary.group_order(by)
    groups = sorted((Group(group, held) for group, held in found.items()),
                    key=lambda one: order.index(one.id))
    return sorted(groups, key=lambda one: one.days[0].date, reverse=True)
