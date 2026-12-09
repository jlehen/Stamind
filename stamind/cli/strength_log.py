"""`strength log` and `strength exercises`: the athlete's record of what was lifted, now
`progress strength --by movement` (DESIGN_strength_progress.md §7), and the exercise table
behind it, read back (DESIGN_strength_tracking.md §7, DESIGN_exercise_table.md §7). The commands
that change a day's sets are in `strength.py`.
"""
import argparse
from typing import Dict

import stamind.cli.progress_strength as _progress_strength
from stamind.strength import sets, vocabulary
from stamind.text import bold, cmd, gray, wrap_text
from stamind.output import notice

# The heading for a lift with no movement pattern: a class the table gives none, or a Garmin
# name the table lacks (DESIGN_exercise_table.md §3.4, §6).
NO_PATTERN = "no pattern"


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _pattern_of(key: str) -> str:
    """A lift's movement pattern, or the heading for one that has none."""
    known = vocabulary.get(key)
    if known is None or not known.pattern:
        return NO_PATTERN
    return known.pattern


def _muscles_and_gear(known: vocabulary.Exercise) -> str:
    """'quads, glutes · Barbell, Squat Rack': a class's main muscles and its gear, as the
    exercise listing shows them (DESIGN_exercise_table.md §7). A class with no muscles shows
    its gear alone, and one people call by another name says it first: 'also pallof press'."""
    parts = [f"also {name}" for name in known.also_words]
    parts.append(", ".join(muscle.lower().replace("_", " ") for muscle in known.muscles))
    parts.append(", ".join(known.gear))
    return " · ".join(part for part in parts if part)


def run_strength_log(args: argparse.Namespace) -> None:
    """`strength log` is `progress strength --by movement` over the whole record, with the
    same exercise and pattern (DESIGN_strength_progress.md §7, D9)."""
    print(gray("`strength log` is now `progress strength --by movement`."))
    _progress_strength.run_progress_strength(argparse.Namespace(
        exercise=args.exercise, pattern=args.pattern, by="movement", weeks="all",
    ))


def _pattern_index(mine: Dict[str, int]) -> None:
    """The nine movement patterns and the group with none, what the table holds for each,
    and what the athlete has done in it (§4, DESIGN_exercise_table.md §7)."""
    catalog = vocabulary.all_exercises()
    print(bold(f"MOVEMENT PATTERNS — {_plural(len(catalog), 'exercise')} Stamind can name"))
    print()
    for pattern in vocabulary.PATTERNS + (NO_PATTERN,):
        known = [e for e in catalog if (e.pattern or NO_PATTERN) == pattern]
        yours = mine.get(pattern, 0)
        mine_here = gray(f"{yours} on your record") if yours else ""
        print(f"  {pattern:<16} {_plural(len(known), 'exercise'):<16} {mine_here}".rstrip())
    print()
    notice("One pattern's exercises: " + cmd("strength exercises --pattern squat")
           + ", by name: " + cmd("strength exercises row") + ".")


def run_strength_exercises(args: argparse.Namespace) -> None:
    """The shipped table: which movement patterns exist and which exercises are in them
    (§4). It ships with the code and nobody configures it. An exercise is listed and searched
    by its words, with its main muscles and its gear on a line under them
    (DESIGN_exercise_table.md §7)."""
    mine = sets.own_exercises()
    if not args.pattern and not args.search:
        done: Dict[str, int] = {}
        for name in mine:
            done[_pattern_of(name)] = done.get(_pattern_of(name), 0) + 1
        _pattern_index(done)
        return
    listed = vocabulary.all_exercises()
    if args.pattern:
        listed = [e for e in listed if e.pattern == args.pattern]
    if args.search:
        wanted = args.search.strip().lower()
        listed = [e for e in listed if wanted in vocabulary.searched(e.key)]
    if not listed:
        notice(f"No {args.pattern or ''} exercise Stamind knows is called "
               f"'{args.search}'.".replace("  ", " "))
        return
    title = args.pattern.upper() if args.pattern else f"'{args.search}'"
    print(bold(f"{title} — {_plural(len(listed), 'exercise')}"))
    width = max(len(e.words) for e in listed)
    for exercise in sorted(listed, key=lambda e: e.words):
        mark = "•" if exercise.key in mine else " "
        pattern = "" if args.pattern else f"  {exercise.pattern}"
        print(f"  {mark} {exercise.words:<{width}}{pattern}".rstrip())
        print(gray(wrap_text(f"      {_muscles_and_gear(exercise)}")))
    if mine & {e.key for e in listed}:
        print()
        print(gray("• on your record."))


def add_log_parsers(strength_subparsers) -> None:
    """Wires `strength log` and `strength exercises` under the strength command (§7)."""
    s_log = strength_subparsers.add_parser(
        "log",
        help="Now 'progress strength --by movement', over the whole record",
        description=(
            "Your lifts by movement over the whole record: 'progress strength --by "
            "movement -w all' with the same exercise and pattern. With no exercise, one "
            "line per group; with one, its days under its groups."
        ),
    )
    s_log.add_argument(
        "exercise", metavar="EXERCISE", nargs="?",
        help="An exercise on your record: its full name, or a part of one",
    )
    s_log.add_argument(
        "-p", "--pattern", choices=vocabulary.PATTERNS,
        help="Every lift of one movement pattern, each with its own sessions",
    )
    s_log.set_defaults(func=run_strength_log)

    s_exercises = strength_subparsers.add_parser(
        "exercises",
        help="The exercises Stamind can name, and the movement patterns they sit in",
        description=(
            "The shipped table: every exercise Stamind can name, each with its movement "
            "pattern when it has one, its main muscles and the gear it needs. It ships with "
            "the code and nobody configures it. With no argument, the patterns and how many "
            "exercises each holds."
        ),
    )
    s_exercises.add_argument(
        "search", metavar="TEXT", nargs="?",
        help="Only exercises whose name contains this",
    )
    s_exercises.add_argument(
        "-p", "--pattern", choices=vocabulary.PATTERNS,
        help="Only exercises of this movement pattern",
    )
    s_exercises.set_defaults(func=run_strength_exercises)
