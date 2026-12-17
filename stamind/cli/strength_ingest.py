"""`bot strength_ingest`: the gym log the Mini App sent, stored as an activity's sets where
Garmin's would land, so every reader takes them unchanged; the next pull hands them to that
day's Garmin activity (DESIGN_gym_logger.md §5).
"""
import argparse
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from stamind import clock, runtime
from stamind.clock import fmt_date
from stamind.db.strength import ACTIVE, ATHLETE, REST, logged_sets
from stamind.output import fail, notice
from stamind.strength import comparison, logger, sets, vocabulary
from stamind.text import capitalized, wrap_text
from stamind.types import Workout
from stamind.cli.common import simple_comparison_lines


def _duration_sec(log: logger.Log) -> float:
    """How long the session ran, from the two clock times the page sent (§4). A session
    that ended before it started ran over midnight."""
    start = datetime.strptime(f"{log.date} {log.start}", "%Y-%m-%d %H:%M")
    end = datetime.strptime(f"{log.date} {log.end}", "%Y-%m-%d %H:%M")
    if end < start:
        end += timedelta(days=1)
    return (end - start).total_seconds()


def _set_rows(log: logger.Log) -> List[Dict[str, Any]]:
    """The log as `exercise_sets` rows (§5): one active row per logged set, named by the
    athlete, and a rest row between two consecutive sets whose seconds are both known."""
    rows: List[Dict[str, Any]] = []
    previous: Optional[float] = None
    for entry in log.exercises:
        for done in entry.sets:
            if previous is not None and done.seconds is not None and done.seconds > previous:
                rows.append({
                    "seq": len(rows) + 1, "set_type": REST, "exercise": None,
                    "garmin_name": None, "reps": None, "load_kg": None,
                    "duration_sec": done.seconds - previous, "named_by": None,
                })
            rows.append({
                "seq": len(rows) + 1, "set_type": ACTIVE, "exercise": entry.name,
                "garmin_name": None, "reps": done.reps, "load_kg": done.load_kg,
                "duration_sec": None, "named_by": ATHLETE,
            })
            previous = done.seconds
    return rows


def _revision(revision_id: Optional[int]) -> Optional[Workout]:
    """The session the page was given, or None when the log carries no revision or that
    revision is gone (§5)."""
    if revision_id is None:
        return None
    found = runtime.db.hydrate_revisions([revision_id])
    return found[0] if found else None


def _done(entry: logger.Entry) -> str:
    """'5 @ 120, 6 @ 140, 5 @ 140': one exercise's sets as they were done. A set with no
    weight is its reps alone. An exercise done one side at a time says so after its reps:
    '8/side @ 30' (DESIGN_strength_tracking.md §4)."""
    side = vocabulary.side_mark(entry.name)
    parts = []
    for done in entry.sets:
        if done.load_kg is None:
            parts.append(f"{done.reps}{side}")
            continue
        parts.append(f"{done.reps}{side} @ {sets.fmt_kg(done.load_kg)}")
    return ", ".join(parts)


def _note_lines(log: logger.Log) -> List[str]:
    """The gym log's exercise and session notes for the reply, so an edit confirms they
    arrived (DESIGN_gym_logger.md §5)."""
    by_exercise: Dict[str, List[str]] = {}
    for entry in log.exercises:
        if not entry.note:
            continue
        notes = by_exercise.setdefault(entry.name, [])
        if entry.note not in notes:
            notes.append(entry.note)
    lines = [
        f"📝 {capitalized(vocabulary.words(name))} — {' '.join('; '.join(notes).split())}"
        for name, notes in by_exercise.items()
    ]
    if log.note:
        lines.append(f"📝 Session — {' '.join(log.note.split())}")
    return lines


def _summary(
    log: logger.Log, text: str, workout: Optional[Workout], replaced: bool
) -> None:
    """What was done, against what was written: the comparison the day's sheet shows
    (DESIGN_strength_planned_vs_done.md §7). Without the revision or its planned lines there
    is nothing to compare against, so the lines say only what was done. A log sent again
    for a day says so, since the athlete otherwise reads two logs (DESIGN_gym_logger.md
    §5)."""
    count = sum(len(entry.sets) for entry in log.exercises)
    head = "Updated the log of" if replaced else "Logged"
    lines = [
        f"{head} {fmt_date(log.date)}, {log.start}–{log.end}: "
        f"{len(log.exercises)} exercise{'' if len(log.exercises) == 1 else 's'}, "
        f"{count} set{'' if count == 1 else 's'}."
    ]
    planned = (workout or {}).get("prescribed_sets")
    if planned:
        compared = comparison.compare(planned, logged_sets(text))
        lines.extend(simple_comparison_lines(compared, by_sets=True))
    else:
        lines.extend(f"{capitalized(vocabulary.words(entry.name))} {_done(entry)}"
                     for entry in log.exercises)
    lines.extend(_note_lines(log))
    print(wrap_text("\n".join(lines)))


def run_strength_ingest(args: argparse.Namespace) -> None:
    """Stores a gym log as the day's sets and says what was done (§5)."""
    try:
        with open(args.file, encoding="utf-8") as handle:
            text = handle.read()
    except OSError as unreadable:
        fail(f"Could not read {args.file}: {unreadable}")
        return
    try:
        log = logger.parse_log(text)
    except logger.LogError as broken:
        fail(str(broken))
        return
    workout = _revision(log.revision_id)
    taken = runtime.db.garmin_activity_with_log(log.date)
    replaced = taken is not None or runtime.db.gym_log_for_day(log.date) is not None
    if taken:
        # Garmin's activity already holds the day's log, so the new one replaces it there.
        activity_id = taken["activity_id"]
    else:
        activity_id = runtime.db.upsert_logged_activity(
            log.date, f"{log.date} {log.start}:00", _duration_sec(log)
        )
    runtime.db.store_exercise_sets(activity_id, _set_rows(log), clock.now())
    runtime.db.save_gym_log(activity_id, log.revision_id, text)
    if log.revision_id is not None and workout is None:
        notice("The session this log was written against is gone, so the summary cannot "
               "say what it departed from.")
    _summary(log, text, workout, replaced)
