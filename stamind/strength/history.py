"""The strength history (DESIGN_strength_tracking.md §8): what the athlete recently lifted,
written for the strength planner alone. Built on read from `exercise_sets` and
`prescribed_sets`, nothing stored: what was prescribed beside what was done, per exercise
and then as whole sessions."""
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

from stamind import runtime, settings
from stamind.clock import date_range, shift
from stamind.coach.formatting import athlete_note_lines
from stamind.config import config
from stamind.db.strength import STRENGTH_TYPE, log_note
from stamind.strength import prescription, sets, vocabulary

# How many of its own days each exercise shows (§8, §12: a first guess). How many strength
# days decide which exercises appear is `strength.recent_days`.
DAYS_PER_EXERCISE = 3

CARD_NOTE_MARK = "athlete's note"
SESSION_NOTE_MARK = "The athlete noted"

# Prompt sections of their own, so each heading is a section name and the caveat its first
# line (DESIGN_prompt_structure.md §2). `{days}` is `strength.recent_days`.
HEADING = (
    "## STRENGTH HISTORY\n"
    "The exercises a person named in the last {days} strength days. Loads are in kg as\n"
    "recorded, per exercise: they are not comparable across exercises, and the smaller number\n"
    f"is often the harder lift. \"{CARD_NOTE_MARK}\" is what they typed on that exercise in their\n"
    "gym log that day."
)
NOT_DONE_HEADING = "NOT DONE"
SESSIONS_HEADING = (
    "## SESSIONS AS DONE\n"
    "The same {days} strength days, each activity as a whole: its length, how many sets were\n"
    "lifted in it, named or not, and its RPE, then its named exercises in the order they first\n"
    "came. Exercises joined by \"+\" were alternated. \"(not prescribed)\" marks an exercise the\n"
    "session planned for that day did not hold. \"(light)\" marks a session written as a light\n"
    f"one, short on purpose. \"({CARD_NOTE_MARK}: ...)\" is what they typed on that exercise in\n"
    f"their gym log. \"{SESSION_NOTE_MARK}\" is what they typed in their gym log about the whole\n"
    "session. \"The athlete said\" is their own words about that day's session, typed into the\n"
    "chat."
)
NOT_PRESCRIBED = " (not prescribed)"


@dataclass
class _Activity:
    """One strength activity of a day: when it started, how long and how hard it was, the
    sets a person named in it, and how many sets it held, named or not (§8)."""
    activity_id: str
    start: str
    rpe: Optional[float]
    duration_sec: Optional[float]
    rows: List[Dict[str, Any]] = field(default_factory=list)
    set_count: int = 0
    # What the athlete typed in the activity's gym log: per exercise, and on the session.
    notes: Dict[str, List[str]] = field(default_factory=dict)
    note: str = ""

    def of(self, exercise: str) -> List[Dict[str, Any]]:
        return [row for row in self.rows if row["exercise"] == exercise]


@dataclass
class Prescription:
    """What a planned strength session asked of one day (§9)."""
    light: bool
    by_exercise: Dict[str, List[Dict[str, Any]]]


def _day_words(day: str) -> str:
    """'Mon Sep 7', the way the entries head a line."""
    as_date = date.fromisoformat(day)
    return f"{as_date:%a %b} {as_date.day}"


def _activities_by_day(since: str) -> Dict[str, List[_Activity]]:
    """Every strength activity from `since` on that was not discarded, by day, each with
    the sets a person named in it and its count of every set."""
    by_day: Dict[str, List[_Activity]] = {}
    by_id: Dict[str, _Activity] = {}
    for row in runtime.db.strength_set_rows(since):
        activity = by_id.get(row["activity_id"])
        if activity is None:
            activity = _Activity(
                activity_id=row["activity_id"],
                start=(row["start_time"] or "")[11:16],
                rpe=row["rpe"],
                duration_sec=row["activity_duration_sec"],
            )
            by_id[row["activity_id"]] = activity
            by_day.setdefault(row["date"], []).append(activity)
        activity.set_count += 1
        if row["exercise"]:
            activity.rows.append(row)
    _attach_log_notes(since, by_id)
    return by_day


def _attach_log_notes(since: str, by_id: Dict[str, _Activity]) -> None:
    """Puts on each activity what the athlete typed in its gym log: the notes on its
    exercises and the note on the session (DESIGN_gym_logger.md §4)."""
    logged = [a for a in runtime.db.strength_activities(since) if a["activity_id"] in by_id]
    runtime.db.attach_lifted(logged)
    for one in logged:
        if not one.get("gym_log"):
            continue
        activity = by_id[one["activity_id"]]
        activity.note = log_note(one["gym_log"]["payload"])
        for lifted in one["lifted"]:
            notes = activity.notes.setdefault(lifted["exercise"], [])
            if lifted["note"] and lifted["note"] not in notes:
                notes.append(lifted["note"])


def _notes_by_day(since: str, until: str) -> Dict[str, List[str]]:
    """Per date, what the athlete said about that day's strength session
    (DESIGN_session_notes.md §4)."""
    workouts = runtime.db.get_workouts(
        start_date=since, end_date=until, sport_type=STRENGTH_TYPE
    )
    return {
        w["date"]: athlete_note_lines(w, indent="    ")
        for w in workouts if w["athlete_notes"]
    }


def prescriptions(since: str, until: str) -> Dict[str, Prescription]:
    """Per date, the prescribed exercises of the strength session the day stood for: on a
    logged day the revision its log names, so a light session done a day early is still light;
    on any other day the live session of its date (DESIGN_strength_progress.md §5, D12). A
    session with no prescribed sets, one written before phase 2 or the athlete's own, gives no
    entry."""
    workouts = runtime.db.get_workouts(
        start_date=since, end_date=until, sport_type=STRENGTH_TYPE
    )
    revision_of = {w["date"]: w["revision_id"] for w in workouts}
    revision_of.update(runtime.db.gym_log_revisions(since, until))
    rows_by_revision = runtime.db.prescribed_sets_for_revisions(
        sorted(set(revision_of.values()))
    )
    found: Dict[str, Prescription] = {}
    for day, revision_id in revision_of.items():
        rows = rows_by_revision.get(revision_id, [])
        if not rows:
            continue
        by_exercise: Dict[str, List[Dict[str, Any]]] = {}
        for row in rows:
            by_exercise.setdefault(row["exercise"], []).append(row)
        found[day] = Prescription(
            light=any(row["light"] for row in rows), by_exercise=by_exercise,
        )
    return found


def _days_to_show(
    exercise: str, days: Sequence[str], by_day: Dict[str, List[_Activity]],
    prescriptions: Dict[str, Prescription],
) -> List[str]:
    """An exercise's last three days that were not light, plus every light day since the oldest
    of them, so a light week does not hide the days before it (§8)."""
    shown: List[str] = []
    counted = 0
    for day in days:
        if not any(activity.of(exercise) for activity in by_day.get(day, [])):
            continue
        light = day in prescriptions and prescriptions[day].light
        if not light:
            counted += 1
        shown.append(day)
        if counted == DAYS_PER_EXERCISE:
            break
    return shown


def _day_lines(
    exercise: str, day: str, activities: Sequence[_Activity],
    prescribed: Optional[Prescription],
) -> List[str]:
    """One day of one exercise: what was prescribed on the day, then what was done. A day
    the watch split into two activities shows each on its own line, with its start time and
    its own RPE, because merging them reads as the morning's work fading (§8)."""
    head = _day_words(day)
    if prescribed is not None and exercise in prescribed.by_exercise:
        entries = prescription.spec(prescribed.by_exercise[exercise])
        head += f", prescribed {entries}" + (" (light)" if prescribed.light else "")
    lifted = [(a, a.of(exercise)) for a in activities]
    lifted = [(a, rows) for a, rows in lifted if rows]
    if len(lifted) == 1:
        activity, rows = lifted[0]
        return [f"    {head}: {sets.set_chunks(rows)}{_rpe(activity)}{_noted(activity, exercise)}"]
    lines = [f"    {head}:"]
    for activity, rows in lifted:
        lines.append(f"      {activity.start}: {sets.set_chunks(rows)}{_rpe(activity)}"
                     f"{_noted(activity, exercise)}")
    return lines


def _rpe(activity: _Activity) -> str:
    return f" | RPE {activity.rpe:g}" if activity.rpe is not None else ""


def _noted(activity: _Activity, exercise: str) -> str:
    """' | athlete's note: "lighter on purpose"', what the gym log says of the exercise."""
    notes = activity.notes.get(exercise)
    if not notes:
        return ""
    return f' | {CARD_NOTE_MARK}: "{_one_line("; ".join(notes))}"'


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _not_done_lines(
    oldest_shown: Optional[str], by_day: Dict[str, List[_Activity]],
    prescriptions: Dict[str, Prescription], since: str, today: str,
) -> List[str]:
    """What was prescribed and not done, one line per day from the oldest day the entries show
    through yesterday: a session planned today can still be done (§8)."""
    if oldest_shown is None:
        return []
    unread = _days_with_unread_sets(since, today)
    lines: List[str] = []
    for this_day in reversed(date_range(oldest_shown, shift(today, -1))):
        prescribed = prescriptions.get(this_day)
        if prescribed is None:
            continue
        if this_day in unread:
            lines.append(f"  {_day_words(this_day)}: {sets.SETS_NOT_READ}")
            continue
        activities = by_day.get(this_day, [])
        whole = ", ".join(
            f"{name} {prescription.spec(rows)}"
            for name, rows in prescribed.by_exercise.items()
        )
        if not activities:
            lines.append(f"  {_day_words(this_day)}: no strength activity ({whole})")
            continue
        missed = [
            f"{name} {prescription.spec(rows)}"
            for name, rows in prescribed.by_exercise.items()
            if not all(r.get("optional") for r in rows)
            and not any(activity.of(name) for activity in activities)
        ]
        if missed:
            lines.append(f"  {_day_words(this_day)}: {', '.join(missed)}")
    return lines


def _days_with_unread_sets(since: str, today: str) -> set:
    """The days holding a strength activity whose sets are not read yet (§6). Such a day is
    not a day the athlete skipped: Stamind simply does not know yet."""
    return {
        activity["date"]
        for activity in runtime.db.strength_activities(since, before=today)
        if not activity["sets_read_at"] and not activity["discarded"]
    }


def _alternated(activity: _Activity) -> List[List[str]]:
    """The activity's named exercises in the order they first came, grouped where their runs of
    sets overlap, which is how alternating shows (§8)."""
    runs: Dict[str, List[int]] = {}
    for row in activity.rows:
        runs.setdefault(row["exercise"], [row["seq"], row["seq"]])[1] = row["seq"]
    joined: List[List[str]] = []
    end = 0
    for exercise, (first, last) in runs.items():
        if joined and first < end:
            joined[-1].append(exercise)
            end = max(end, last)
            continue
        joined.append([exercise])
        end = last
    return joined


def _attempt(
    activities: Sequence[_Activity], prescribed: Optional[Prescription]
) -> Optional[_Activity]:
    """The activity that gets the "(not prescribed)" marks: the one holding the most of the
    day's prescribed exercises, the earlier on a tie. None on a day with no prescription,
    where everything was the athlete's own choice (§8)."""
    if prescribed is None:
        return None
    return max(
        activities,
        key=lambda activity: sum(1 for name in prescribed.by_exercise if activity.of(name)),
    )


def _session_head(day: str, activity: _Activity, split: bool, light: bool) -> str:
    """'Thu Sep 17, 53 min, 23 sets, RPE 7', with the start time on a day the watch split
    into two activities (§8), and "(light)" on the attempt at a light session
    (DESIGN_strength_season.md §5)."""
    parts = [_day_words(day)]
    if split:
        parts.append(activity.start)
    if activity.duration_sec:
        parts.append(f"{round(activity.duration_sec / 60)} min")
    parts.append(f"{activity.set_count} set{'' if activity.set_count == 1 else 's'}")
    if activity.rpe is not None:
        parts.append(f"RPE {activity.rpe:g}")
    return "  " + ", ".join(parts) + (" (light)" if light else "")


def _session_lines(
    recent: Sequence[str], by_day: Dict[str, List[_Activity]],
    prescriptions: Dict[str, Prescription], notes: Dict[str, List[str]],
) -> List[str]:
    """The recent strength days as whole sessions, newest first (§8): each activity's head
    line, then one line per group of alternated exercises, then what the athlete said
    about the day's session."""
    lines: List[str] = []
    for day in recent:
        activities = by_day[day]
        prescribed = prescriptions.get(day)
        attempt = _attempt(activities, prescribed)
        for activity in activities:
            marked = prescribed if activity is attempt else None
            light = marked is not None and marked.light
            lines.append(_session_head(day, activity, len(activities) > 1, light))
            for group in _alternated(activity):
                lines.append("    " + " + ".join(_done(activity, name, marked) for name in group))
            if activity.note:
                lines.append(f'    {SESSION_NOTE_MARK}: "{_one_line(activity.note)}"')
        lines.extend(notes.get(day, []))
    return lines


def _done(activity: _Activity, name: str, marked: Optional[Prescription]) -> str:
    """'SQUAT/LEG_PRESS 3×12 @ 70 (not prescribed) (athlete's note: "rack busy")': one
    exercise as the activity held it, named by its key and marked when `marked` is the day's
    session and did not hold it (§8, DESIGN_exercise_table.md §7)."""
    text = f"{name} {sets.set_chunks(activity.of(name))}"
    if marked is not None and name not in marked.by_exercise:
        text += NOT_PRESCRIBED
    notes = activity.notes.get(name)
    if notes:
        text += f' ({CARD_NOTE_MARK}: "{_one_line("; ".join(notes))}")'
    return text


def last_lifted() -> Dict[str, Tuple[str, float]]:
    """Per exercise, the last day it was lifted and the heaviest load of that day: what a new
    load is weighed against (§9, "Checking the output"). An exercise whose last day carried
    no load is left out."""
    since = settings.strength_sets_since()
    if not since:
        return {}
    found: Dict[str, Tuple[str, float]] = {}
    seen_on: Dict[str, str] = {}
    for row in runtime.db.strength_set_rows(since):   # newest day first
        exercise = row["exercise"]
        if not exercise:
            continue
        day = seen_on.setdefault(exercise, row["date"])
        if day != row["date"] or not row["load_kg"]:
            continue
        if exercise not in found or row["load_kg"] > found[exercise][1]:
            found[exercise] = (day, row["load_kg"])
    return found


def note_ceilings(today: str) -> Dict[str, float]:
    """Per exercise whose last day carried a gym log note (on the exercise or on its session),
    the heaviest load lifted across the days shown in its history: the ceiling `jumps()`
    accepts without a 1.5x margin on top (§9, "Checking the output")."""
    since = settings.strength_sets_since()
    if not since:
        return {}
    by_day = _activities_by_day(since)
    days = sorted(by_day, reverse=True)
    if not days:
        return {}
    asked = prescriptions(since, today)
    seen: set = set()
    ceilings: Dict[str, float] = {}
    for day in days:
        for activity in by_day[day]:
            for row in activity.rows:
                exercise = row["exercise"]
                if exercise in seen:
                    continue
                seen.add(exercise)
                if not any(
                    a.notes.get(exercise) or a.note
                    for a in by_day[day] if a.of(exercise)
                ):
                    continue
                loads = [
                    r["load_kg"]
                    for shown_day in _days_to_show(exercise, days, by_day, asked)
                    for a in by_day[shown_day]
                    for r in a.of(exercise)
                    if r["load_kg"]
                ]
                if loads:
                    ceilings[exercise] = max(loads)
    return ceilings


def build(today: str) -> str:
    """The whole history as the strength planner is shown it (§8), or "" when no sets are
    read."""
    since = settings.strength_sets_since()
    if not since:
        return ""
    by_day = _activities_by_day(since)
    days = sorted(by_day, reverse=True)
    if not days:
        return ""
    asked = prescriptions(since, today)
    recent_days = config.strength_recent_days
    recent = days[:recent_days]

    # Which exercises appear: the ones a person named in the recent days, in the order they
    # are met walking those days from the newest. The recent days decide which exercises
    # appear, not how much of each is shown (§8).
    listed: List[str] = []
    for day in recent:
        for activity in by_day[day]:
            for row in activity.rows:
                if row["exercise"] not in listed:
                    listed.append(row["exercise"])

    lines = [HEADING.format(days=recent_days)]
    shown: List[str] = []
    for exercise in listed:
        lines.append(f"  {vocabulary.model_line(exercise)}")
        for day in _days_to_show(exercise, days, by_day, asked):
            shown.append(day)
            lines.extend(_day_lines(exercise, day, by_day[day], asked.get(day)))

    not_done = _not_done_lines(
        min(shown) if shown else None, by_day, asked, since, today
    )
    if not_done:
        lines.append("")
        lines.append(NOT_DONE_HEADING)
        lines.extend(not_done)

    lines.append("")
    lines.append(SESSIONS_HEADING.format(days=recent_days))
    lines.extend(_session_lines(recent, by_day, asked, _notes_by_day(since, today)))
    return "\n".join(lines)
