"""`sm progress strength`: the lifts by date, by movement or by muscle, the Strength tab's twin
(DESIGN_strength_progress.md §7). The lines, the marks and the groups are
`strength/progress.py`'s; this file words them for the terminal."""
import argparse
from typing import List, Optional, Sequence

from stamind import settings
from stamind.clock import fmt_day, shift, today_str, week_start
from stamind.output import notice
from stamind.strength import progress, vocabulary
from stamind.text import blue, bold, cmd, gray, red, visible_len, wrap_text, yellow

BYS = ("date", "movement", "muscle")
# The widest name the lines pad to; a longer one pushes its sets right.
NAME_WIDTH = 32
# Orange is more and blue is less, as the calendar colours them (§5); the terminal's nearest
# orange is yellow.
COLOURS = {progress.UP: yellow, progress.DOWN: blue}


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _matches(text: str, keys: Sequence[str]) -> List[str]:
    """The lifts `text` names: the one whose words are exactly it, else every one whose
    words, or the name people use for it, contain it, case ignored (DESIGN_exercise_table.md
    §7)."""
    wanted = text.strip().lower()
    exact = [key for key in keys if vocabulary.words(key) == wanted]
    if exact:
        return exact
    return [key for key in keys if wanted in vocabulary.searched(key)]


def _of_pattern(key: str, pattern: str) -> bool:
    """Whether a movement of the lift is of `pattern`."""
    return any(getattr(vocabulary.get(part), "pattern", "") == pattern
               for part in vocabulary.parts(key))


def _empty() -> None:
    """No lift on record at all: what fills it, in the operator's commands (D20)."""
    since = settings.strength_sets_since()
    if not since:
        notice("Strength sets are not read. Set the first day to read them from with "
               + cmd("settings set strength-sets-since YYYY-MM-DD") + ".", red)
        return
    notice(f"No named sets on record since {since}. They are read the morning after a "
           "session, and " + cmd("strength name DATE") + " names what the watch could not.")


def _span_words(weeks) -> str:
    if weeks == "all":
        return "whole record"
    if int(weeks) == 1:
        return "this week"
    return f"last {weeks} weeks"


def _marks(lift: progress.Lift) -> str:
    return " ".join(COLOURS.get(one.way, gray)(one.text) for one in lift.marks)


def _lift_lines(lift: progress.Lift, width: int, indent: str) -> List[str]:
    """'squat: belt squat   1×5 @ 120, 3×5 @ 140   ▼ 10 kg', the card note under it."""
    name = vocabulary.words(lift.key)
    line = f"{indent}{name}{' ' * max(1, width - visible_len(name) + 2)}{lift.done}"
    if lift.marks:
        line += f"   {_marks(lift)}"
    lines = [line]
    if lift.note:
        lines.append(gray(wrap_text(f"{indent}    {lift.note}")))
    return lines


def _day_lines(day: progress.Day, width: int, indent: str, session_note: bool) -> List[str]:
    """A day's heading, light days marked, its session note in By date only (§3.1, choice
    16), then its lifts."""
    lines = [indent + bold(fmt_day(day.date)) + (gray(" · light") if day.light else "")]
    if session_note and day.note:
        lines.append(gray(wrap_text(f"{indent}  {day.note}")))
    for lift in day.lifts:
        lines.extend(_lift_lines(lift, width, indent + "  "))
    return lines


def _group_head(group: progress.Group, by: str, width: int) -> str:
    """'💪 Vertical pull   5 sessions, 3 exercises · last Mon 7 Dec', "isolation · " before a
    muscle's count under By movement (§3.4)."""
    isolation = ""
    if by == "movement" and group.id in vocabulary.MUSCLE_REGIONS:
        isolation = "isolation · "
    name = vocabulary.group_name(group.id)
    return (f"{vocabulary.group_mark(group.id) or '  '} {bold(name)}{' ' * (width - len(name))}"
            + gray(f"   {isolation}{_plural(len(group.days), 'session')}, "
                   f"{_plural(group.exercises, 'exercise')} · last "
                   f"{fmt_day(group.days[0].date)}"))


def _named(days: Sequence[progress.Day], exercise: Optional[str],
           pattern: Optional[str]) -> Optional[List[str]]:
    """The lifts EXERCISE and `-p` name among those on record, None when neither is given."""
    if not exercise and not pattern:
        return None
    keys = list(dict.fromkeys(lift.key for day in days for lift in day.lifts))
    if pattern:
        keys = [key for key in keys if _of_pattern(key, pattern)]
    if exercise:
        keys = _matches(exercise, keys)
    return keys


def run_progress_strength(args: argparse.Namespace) -> None:
    """The lifts over the window, by date in full, or one row per group; with an exercise or
    a pattern, the groups' days (§7)."""
    days = progress.record()
    if not days:
        _empty()
        return
    named = _named(days, args.exercise, args.pattern)
    if named is not None and not named:
        what = f" {args.pattern}" if args.pattern else ""
        called = f" is called '{args.exercise}'" if args.exercise else ""
        notice(f"No{what} lift on record{called}. "
               + cmd("progress strength --by movement -w all") + " lists yours, "
               + cmd("strength exercises") + " every name Stamind knows.")
        return
    shown = days
    if args.weeks != "all":
        start = shift(week_start(today_str()), -7 * (int(args.weeks) - 1))
        shown = [day for day in days if day.date >= start]
    if named is not None:
        shown = progress.narrowed(shown, named)
    print(bold(f"YOUR LIFTS — {_span_words(args.weeks)}, by {args.by}"))
    if not shown:
        print(gray("No lift in this window. " + cmd("progress strength -w all")
                   + " shows the whole record."))
        return
    width = min(NAME_WIDTH, max(visible_len(vocabulary.words(lift.key))
                                for day in shown for lift in day.lifts))
    if args.by == "date":
        for day in reversed(shown):
            print("\n".join(_day_lines(day, width, "", True)))
        return
    groups = progress.grouped(shown, args.by)
    names = max(len(vocabulary.group_name(group.id)) for group in groups)
    for group in groups:
        print(_group_head(group, args.by, names))
        if named is None:
            continue
        for day in group.days:
            print("\n".join(_day_lines(day, width, "  ", False)))
