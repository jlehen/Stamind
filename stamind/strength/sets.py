"""A strength activity's sets (DESIGN_strength_tracking.md §6, §7): read from Garmin once, the
morning after the activity, then frozen. Also the lines that show the sets under the
activity line.
"""
import time
from dataclasses import dataclass
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

from stamind import clock, runtime, settings
from stamind.config import config
from stamind.db.strength import ACTIVE, GARMIN, REST, STRENGTH_TYPE, WATCH
from stamind.strength import vocabulary
from stamind.output import Progress, step, warn
from stamind.clock import fmt_date, today_str

# `strength name` offers at most this many exercises for a line: those of the recent
# strength days, whose number is `strength.recent_days`, or those like its name (§7, §8).
MAX_ANSWERS = 9
SETS_NOT_READ = "sets not read yet"
DISCARDED_LINE = "discarded: counts as training, not for planning weights"


class SetsRead(NamedTuple):
    """What a reading pass has to report: why it stopped early, and the Garmin names the
    vocabulary lacks."""
    failure: Optional[str]
    unknown_names: List[str]


@dataclass
class Group:
    """Consecutive active sets that are one thing: the same exercise, or unnamed at one load
    (§7). `first` is the position of its first set among the activity's active sets."""
    exercise: Optional[str]
    sets: List[Dict[str, Any]]
    first: int

    @property
    def last(self) -> int:
        return self.first + len(self.sets) - 1

    @property
    def load_kg(self) -> Optional[float]:
        return self.sets[0]["load_kg"]


def parse_sets(payload: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Garmin's `exerciseSets` as rows to store, and the Garmin names the table lacks.

    The weight comes in grams; a negative or missing one means nothing was entered. The
    watch's guess of a bodyweight exercise at a heavy load is stored unnamed, its Garmin
    name kept (§6). A set stores the key of its Garmin name's class, and a name the table
    lacks is its own key (DESIGN_exercise_table.md §6)."""
    rows: List[Dict[str, Any]] = []
    unknown: List[str] = []
    for seq, entry in enumerate((payload or {}).get("exerciseSets") or [], 1):
        row: Dict[str, Any] = {
            "seq": seq, "set_type": REST, "exercise": None, "garmin_name": None,
            "reps": None, "load_kg": None, "duration_sec": entry.get("duration"),
            "named_by": None,
        }
        rows.append(row)
        if entry.get("setType") != "ACTIVE":
            continue
        weight = entry.get("weight")
        row.update(
            set_type=ACTIVE, reps=entry.get("repetitionCount"),
            load_kg=weight / 1000.0 if weight is not None and weight >= 0 else None,
        )
        top = (entry.get("exercises") or [{}])[0]
        category = top.get("category")
        if not category:
            continue
        said = vocabulary.garmin_name(category, top.get("name"))
        row["garmin_name"] = said
        if category == "UNKNOWN":
            continue
        exercise = vocabulary.key_of(said)
        if exercise is None:
            exercise = said
            if said not in unknown:
                unknown.append(said)
        named_by = GARMIN if (top.get("probability") or 0) >= 100 else WATCH
        if named_by == WATCH and vocabulary.implausible(exercise, row["load_kg"]):
            continue
        row.update(exercise=exercise, named_by=named_by)
    return rows, unknown


def groups(sets: Sequence[Dict[str, Any]]) -> List[Group]:
    """An activity's active sets as groups: consecutive sets with the same name, or unnamed
    at the same load, reps ignored (§7)."""
    found: List[Group] = []
    position = 0
    for s in sets:
        if s["set_type"] != ACTIVE:
            continue
        position += 1
        last = found[-1] if found else None
        if last and last.exercise == s["exercise"] and (
            s["exercise"] is not None or last.load_kg == s["load_kg"]
        ):
            last.sets.append(s)
            continue
        found.append(Group(s["exercise"], [s], position))
    return found


class Line(NamedTuple):
    """What an activity shows on one line (§7): an exercise's sets wherever they came, or one
    unnamed group. `positions` are those of its sets among the activity's active sets."""
    exercise: Optional[str]
    sets: List[Dict[str, Any]]
    positions: List[int]


def exercise_lines(sets: Sequence[Dict[str, Any]]) -> List[Line]:
    """An activity's groups as lines, in the order the exercises first came, so alternating
    two exercises still reads as two lines (§7)."""
    found: Dict[Any, Line] = {}
    for group in groups(sets):
        line = found.setdefault(group.exercise or group.first, Line(group.exercise, [], []))
        line.sets.extend(group.sets)
        line.positions.extend(range(group.first, group.last + 1))
    return list(found.values())


def fmt_kg(load_kg: float) -> str:
    """A load as the athlete writes it: '60', '62.5'."""
    return f"{round(load_kg, 2):g}"


def positions(first: int, last: int) -> str:
    return str(first) if first == last else f"{first}–{last}"


def reps_and_load(reps: Sequence[Optional[int]], load_kg: Optional[float]) -> str:
    """'10, 10, 8, 8 reps @ 60 kg'. A group at 0 kg says so, and a group with no weight
    entered says that (§7)."""
    counts = ", ".join("?" if r is None else str(r) for r in reps)
    unit = "rep" if list(reps) == [1] else "reps"
    if load_kg is None:
        return f"{counts} {unit}, no weight entered"
    return f"{counts} {unit} @ {fmt_kg(load_kg)} kg"


def set_chunks(sets: Sequence[Dict[str, Any]]) -> str:
    """'1×5 @ 40, 4×4 @ 80': one exercise's sets as they were done, consecutive equal ones
    collapsed. A set with no reps is a timed one and shows its seconds (§7, §8). An exercise
    done one side at a time says so after its reps: '3×8/side @ 30' (§4)."""
    side = vocabulary.side_mark(sets[0].get("exercise")) if sets else ""
    chunks: List[List[Any]] = []
    for s in sets:
        key = (s["reps"], s["load_kg"],
               None if s["reps"] is not None else s.get("duration_sec"))
        if chunks and chunks[-1][0] == key:
            chunks[-1][1] += 1
            continue
        chunks.append([key, 1])
    parts = []
    for (reps, load_kg, duration), count in chunks:
        amount = str(reps) if reps is not None else f"{round(duration or 0)}s"
        weight = f" @ {fmt_kg(load_kg)}" if load_kg else ""
        parts.append(f"{count}×{amount}{side}{weight}")
    return ", ".join(parts)


def watch_mark(sets: Sequence[Dict[str, Any]]) -> str:
    """The mark on a name only the watch guessed (§7)."""
    return " (watch)" if any(s["named_by"] == WATCH for s in sets) else ""


def named_line(line: Line) -> str:
    """'deadlift 1×5 @ 40, 4×4 @ 80 (watch)': what was lifted, with a mark on a name only
    the watch guessed (§7)."""
    return (f"{vocabulary.words(line.exercise)} {set_chunks(line.sets)}"
            f"{watch_mark(line.sets)}")


def done_text(lifted: Sequence[Dict[str, Any]], exercise: str) -> str:
    """'1×6 @ 95, 2×6 @ 110', or 'squat: leg press 1×5 @ 55, 2×7 @ 65' when another exercise
    was lifted in its place: the sets lifted for one exercise of a session, each run under
    another name headed by that name (DESIGN_strength_planned_vs_done.md §2)."""
    runs: List[List[Dict[str, Any]]] = []
    for one in lifted:
        if runs and runs[-1][0]["exercise"] == one["exercise"]:
            runs[-1].append(one)
            continue
        runs.append([one])
    parts = []
    for run in runs:
        name = run[0]["exercise"]
        head = "" if name == exercise else f"{vocabulary.words(name)} "
        parts.append(f"{head}{set_chunks(run)}{watch_mark(run)}")
    return ", ".join(parts)


def position_list(numbers: Sequence[int]) -> str:
    """'set 5', 'sets 1, 3, 7–9': positions among the activity's active sets, runs joined."""
    runs: List[List[int]] = []
    for number in numbers:
        if runs and runs[-1][1] == number - 1:
            runs[-1][1] = number
            continue
        runs.append([number, number])
    word = "set" if len(numbers) == 1 else "sets"
    return f"{word} " + ", ".join(positions(first, last) for first, last in runs)


def activity_lines(activity: Dict[str, Any]) -> List[str]:
    """What was lifted, for under the activity line (§7): one line per exercise, in the order
    the exercises first came, so alternating two exercises still reads as two lines; then
    the unnamed sets. An activity whose sets are still to be read says so; an activity whose
    sets are never read, or that returned none, gets no line."""
    if activity.get("activity_type") != STRENGTH_TYPE:
        return []
    since = settings.strength_sets_since()
    if not since or activity["date"] < since:
        return []
    if not activity.get("sets_read_at"):
        return [SETS_NOT_READ]
    lines: List[str] = []
    unnamed: List[int] = []
    for line in exercise_lines(runtime.db.get_exercise_sets(activity["activity_id"])):
        if line.exercise is None:
            unnamed.extend(line.positions)
            continue
        lines.append(named_line(line))
    if unnamed:
        lines.append(f"{position_list(unnamed)} unnamed")
    if lines and activity.get("discarded"):
        lines.append(DISCARDED_LINE)
    return lines


def recent_exercises() -> List[str]:
    """The exercises named in the recent strength days, discarded activities skipped, the
    ones done on the most days first (§7). How many days is `strength.recent_days` (§8)."""
    days: List[str] = []
    done_on: Dict[str, set] = {}
    last_seen: Dict[str, int] = {}
    for row in runtime.db.activity_exercises_by_day():
        if row["date"] not in days:
            if len(days) == config.strength_recent_days:
                break
            days.append(row["date"])
        if not row["exercise"]:
            continue
        done_on.setdefault(row["exercise"], set()).add(row["date"])
        last_seen.setdefault(row["exercise"], len(days))
    ranked = sorted(done_on, key=lambda name: (-len(done_on[name]), last_seen[name], name))
    return ranked[:MAX_ANSWERS]


def own_exercises() -> Set[str]:
    """Every exercise a person named on the athlete's record, discarded activities skipped."""
    return {row["exercise"] for row in runtime.db.activity_exercises_by_day()
            if row["exercise"]}


def take_over_logs(pending: Sequence[Dict[str, Any]]) -> List[str]:
    """Hands each day's gym log to the pending activity it belongs to, and returns the
    activity ids the log now covers (DESIGN_gym_logger.md §5).

    A day the watch split in two gives the log to the longer activity; the other is read
    from Garmin as usual."""
    by_day: Dict[str, List[Dict[str, Any]]] = {}
    for activity in pending:
        by_day.setdefault(activity["date"], []).append(activity)
    covered: List[str] = []
    for day, activities in by_day.items():
        placeholder = runtime.db.gym_log_for_day(day)
        if not placeholder:
            continue
        longest = max(activities, key=lambda a: a.get("duration_sec") or 0)
        runtime.db.move_gym_log(placeholder["activity_id"], longest["activity_id"])
        step(f"{fmt_date(day)}: took the sets from the gym log.")
        covered.append(longest["activity_id"])
    return covered


def read_new_activities(client: Any = None) -> SetsRead:
    """Reads the sets of every strength activity from `strength-sets-since` on, dated before
    today and never read, and freezes each (§6). An activity a gym log covers takes the
    logged sets instead, today's included, since that moves rows and asks Garmin nothing
    (DESIGN_gym_logger.md §5, DESIGN_strength_planned_vs_done.md §5). Logs into Garmin only
    when there is something left to read."""
    since = settings.strength_sets_since()
    if not since:
        return SetsRead(None, [])
    today = today_str()
    unread = [a for a in runtime.db.strength_activities(since, unread=True)
              if a["date"] <= today]
    covered = take_over_logs(unread)
    pending = [a for a in unread if a["activity_id"] not in covered and a["date"] < today]
    if not pending:
        return SetsRead(None, [])
    client = client or runtime.garmin.connect()
    count = len(pending)
    step(f"Reading the sets of {count} strength activit{'y' if count == 1 else 'ies'}...")
    unknown: List[str] = []
    with Progress(count) as bar:
        for activity in pending:
            try:
                payload = client.get_activity_exercise_sets(activity["activity_id"])
            except Exception as e:
                return SetsRead(f"{activity['date']}: {e}", unknown)
            rows, new_names = parse_sets(payload)
            unknown.extend(name for name in new_names if name not in unknown)
            if not any(row["set_type"] == ACTIVE for row in rows):
                rows = []
            runtime.db.store_exercise_sets(activity["activity_id"], rows, clock.now())
            bar.step()
            if config.garmin_throttle_seconds:
                time.sleep(config.garmin_throttle_seconds)
    return SetsRead(None, unknown)


def report(result: SetsRead) -> None:
    """What `data pull` says about a reading pass (§4, §6)."""
    if result.failure:
        warn(f"Could not read the strength sets of {result.failure}. "
             "The rest are read on the next pull.")
    if result.unknown_names:
        warn("Garmin exercise names not in the table, stored as they came: "
             + ", ".join(result.unknown_names)
             + ". Add them to stamind/strength/exercises.tsv.")


def read_again(activity: Dict[str, Any], client: Any) -> List[Group]:
    """Reads an activity's sets again, replacing the rows and the names given on them,
    freezes them and returns every group (§6, §7).

    The watch's guesses still standing become the athlete's, because this runs when the
    athlete has just said the names in Garmin are right (§6). Garmin's errors propagate,
    and then nothing has changed."""
    payload = client.get_activity_exercise_sets(activity["activity_id"])
    rows, _ = parse_sets(payload)
    runtime.db.store_exercise_sets(activity["activity_id"], rows, clock.now())
    runtime.db.confirm_watch_names(activity["activity_id"])
    return groups(rows)

