"""A strength session's description, built from its prescribed sets
(DESIGN_strength_tracking.md §9).

The kilograms the athlete reads and the kilograms stored as data cannot disagree, because
both are rendered from the same rows. The blank line after the brief is the seam: above it
the week planner's words, below them the session, and the week planner is shown only what
is above, so it never meets a kilogram and never copies one into a revision.
"""
from datetime import date as date_type
from typing import Any, Dict, List, Optional, Sequence, Set

from stamind.sports import canonical_sport
from stamind.strength import sets, vocabulary
from stamind.text import capitalized

# Opening words of a brief for a session the athlete typed; the strength planner skips a
# kept session carrying it (DESIGN_typed_strength_session.md §4, §5).
ATHLETE_WRITTEN_MARKER = "Written by the athlete:"

# Framing paragraph at the top of an exported strength session
# (DESIGN_gym_llm_export.md §4.1, DESIGN_gym_import.md §4.5).
LLM_PROMPT_HEADER = (
    "I am in a new gym and some equipment for this scheduled strength session may not be "
    "available. Suggest substitutions that keep the same training stimulus, respect my "
    "injuries and preferences, and fit the session's role in my plan. Answer with the whole "
    "session as I should do it, the exercises I keep included: its date on the first line, "
    "then one exercise per line, such as \"Goblet squat 3x10 @ 24 kg\". Put any explanation "
    "after the session."
)
_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def collapse_brief(description: Optional[str]) -> str:
    """The week planner's description as a brief, its blank lines taken out, so the first
    blank line of the stored description is the seam whatever paragraphing it wrote."""
    lines = [line.rstrip() for line in (description or "").strip().splitlines()]
    return "\n".join(line for line in lines if line.strip())


def title_line(description: Optional[str]) -> str:
    """The "[Title]" line a description opens with, or "" when it has none. A session
    written before phase 2 keeps only this line: the prose under it names sets and reps
    that the exercise lines below the seam replace (§9)."""
    first = (description or "").strip().splitlines()[:1]
    head = first[0].strip() if first else ""
    return head if head.startswith("[") and head.endswith("]") else ""


def brief_of(description: Optional[str]) -> str:
    """Everything above the seam: what the week planner wrote, and all it is shown back."""
    return (description or "").strip().split("\n\n", 1)[0].strip()


def body_of(description: Optional[str]) -> str:
    """Everything below the seam: the exercise lines and the session's notes."""
    parts = (description or "").strip().split("\n\n", 1)
    return parts[1].strip() if len(parts) == 2 else ""


def exercise_lines(rows: Sequence[Dict[str, Any]], keys: bool = False) -> List[str]:
    """One line per exercise: "🦵 Squat: belt squat 1×5 @ 120, 3×4–6 @ 140 kg". A warm-up ramp
    and the working sets are one exercise at several loads, so they share a line (§9, §10).
    The mark of the body region comes first (DESIGN_exercise_table.md §3.9). With `keys`, the
    line names the exercise by its key alone, which is how the strength planner is shown it
    (DESIGN_exercise_table.md §7)."""
    optional = optional_exercises(rows)
    lines: List[str] = []
    for run in runs(rows):
        key = run[0]["exercise"]
        unit = " kg" if any(r.get("load_kg") is not None for r in run) else ""
        name = key
        if not keys:
            name = f"{vocabulary.region_mark(key)} {capitalized(vocabulary.words(key))}".lstrip()
        opt_tail = " (optional)" if key in optional else ""
        cue = run_cue(run)
        cue_tail = f" — {cue}" if cue else ""
        lines.append(f"{name} {spec(run)}{unit}{opt_tail}{cue_tail}")
    return lines


def runs(rows: Sequence[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """The rows cut where the exercise changes: one run per printed exercise line (§9)."""
    cut: List[List[Dict[str, Any]]] = []
    for row in rows:
        if cut and cut[-1][0]["exercise"] == row["exercise"]:
            cut[-1].append(row)
            continue
        cut.append([row])
    return cut


def run_cue(run: Sequence[Dict[str, Any]]) -> str:
    """A run's cues, each once, joined with "; ": what its line prints after "—" (§9)."""
    cues = (cue for r in run if (cue := (r.get("cue") or "").strip()))
    return "; ".join(dict.fromkeys(cues))


def optional_exercises(rows: Sequence[Dict[str, Any]]) -> Set[str]:
    """The exercises optional in a session: every one of their rows is marked optional
    (DESIGN_strength_tracking.md §9)."""
    required = {row["exercise"] for row in rows if not row.get("optional")}
    return {row["exercise"] for row in rows} - required


def render_description(brief: str, rows: Sequence[Dict[str, Any]], notes: str) -> str:
    """The whole description: the brief, the seam, the exercise lines, then the notes."""
    body = exercise_lines(rows)
    if notes.strip():
        body.append(notes.strip())
    return f"{brief.strip()}\n\n" + "\n".join(body)


def rebrief(description: Optional[str], brief: str) -> str:
    """The same session under a new brief. The rows did not change, so everything below the
    seam still stands and only the words above it are replaced — which is what a session the
    week planner revised while its kilograms held gets (§9)."""
    body = body_of(description)
    return f"{brief.strip()}\n\n{body}" if body else brief.strip()


def spec(rows: Sequence[Dict[str, Any]]) -> str:
    """'1×5 @ 120, 3×4–6 @ 140': one exercise's entries, in the order they are done. An
    exercise written at several loads prints every entry, warm-up and working sets alike. A
    unit ('s' or 'm') follows the count before '/side': '2×30–45s', '2×15–25s/side',
    '2×30–40m/side @ 36' (DESIGN_strength_tracking.md §4, §9)."""
    parts = []
    for row in rows:
        low, high = row["reps_low"], row["reps_high"]
        reps = f"{low}–{high}" if low != high else str(low)
        unit = row.get("unit") if row.get("unit") in ("s", "m") else ""
        side = vocabulary.side_mark(row.get("exercise"))
        load = f" @ {sets.fmt_kg(row['load_kg'])}" if row.get("load_kg") is not None else ""
        parts.append(f"{row['sets']}×{reps}{unit}{side}{load}")
    return ", ".join(parts)


def notes_of(workout: Dict[str, Any]) -> str:
    """The untrimmed text below the exercise lines of the description
    (DESIGN_gym_llm_export.md §4.2, DESIGN_exercise_table.md §8)."""
    body = body_of(workout.get("description")).splitlines()
    written = exercise_lines(workout.get("prescribed_sets") or [])
    return "\n".join(body[len(written):]).strip()


def _brief_text(description: Optional[str]) -> str:
    """The brief without a leading `[Title]` line so the title is not printed twice."""
    brief = brief_of(description)
    if not title_line(brief):
        return brief
    return "\n".join(brief.splitlines()[1:]).strip()


def _is_warmup(
    rows: Sequence[Dict[str, Any]], exercise: str, load_kg: Optional[float],
) -> bool:
    """True when another row of `exercise` in the session prescribes a heavier load."""
    if load_kg is None:
        return False
    return any(
        row["exercise"] == exercise and row.get("load_kg") is not None
        and row["load_kg"] > load_kg
        for row in rows
    )


def _llm_exercise_line(
    run: Sequence[Dict[str, Any]], all_rows: Sequence[Dict[str, Any]], optional: Set[str],
) -> str:
    """One exercise bullet for the LLM export (DESIGN_gym_llm_export.md §4.2)."""
    key = run[0]["exercise"]
    name = capitalized(vocabulary.words(key))
    side = vocabulary.side_mark(key)
    entries = []
    for row in run:
        low, high = row["reps_low"], row["reps_high"]
        reps = f"{low}–{high}" if low != high else str(low)
        unit = row.get("unit") if row.get("unit") in ("s", "m") else ""
        load_kg = row.get("load_kg")
        load = f" @ {sets.fmt_kg(load_kg)} kg" if load_kg is not None else " (bodyweight)"
        warm = " (warm-up)" if _is_warmup(all_rows, key, load_kg) else ""
        entries.append(f"{row['sets']}×{reps}{unit}{side}{load}{warm}")
    opt_tail = " (optional)" if key in optional else ""
    cue = run_cue(run)
    cue_tail = f" — {cue}" if cue else ""
    return f"- {name} — {', '.join(entries)}{opt_tail}{cue_tail}"


def _profile_text(value: Any) -> str:
    """Formats a profile string or list without importing `coach.formatting` (circular)."""
    if value is None:
        return ""
    if isinstance(value, list):
        parts = [str(item).strip() for item in value if item is not None]
        return ", ".join(part for part in parts if part)
    return str(value).strip()


def llm_export(
    workout: Dict[str, Any],
    *,
    goal: Optional[Dict[str, Any]] = None,
    mesocycle: Optional[Dict[str, Any]] = None,
    constraints: Sequence[Dict[str, Any]] = (),
    profile: Optional[Dict[str, Any]] = None,
) -> str:
    """Formats a scheduled strength session as a prompt for an external LLM
    (DESIGN_gym_llm_export.md §4)."""
    day_date = str(workout["date"])
    weekday = _WEEKDAYS[date_type.fromisoformat(day_date).weekday()]
    title = (workout.get("title") or "Gym session").strip()
    duration = workout.get("duration_minutes")
    dur_tail = f" ({duration} min)" if duration else ""

    session_parts = [f"## Session\n{day_date} ({weekday}) — {title}{dur_tail}"]
    brief = _brief_text(workout.get("description"))
    if brief:
        session_parts.append(f"### Brief\n{brief}")
    rows = workout.get("prescribed_sets") or []
    if rows:
        optional = optional_exercises(rows)
        bullets = [_llm_exercise_line(run, rows, optional) for run in runs(rows)]
        session_parts.append("### Exercises\n" + "\n".join(bullets))
    note_lines: List[str] = []
    notes = notes_of(workout)
    if notes:
        note_lines.append(notes)
    for note in workout.get("athlete_notes") or ():
        text = str(note.get("text") or "").strip() if isinstance(note, dict) else ""
        if text:
            note_lines.append(f"Athlete note: {text}")
    if note_lines:
        session_parts.append("### Session notes\n" + "\n".join(note_lines))

    sections = [LLM_PROMPT_HEADER, "\n\n".join(session_parts)]

    context_bullets: List[str] = []
    if goal:
        horizon = ", training horizon" if goal.get("date_type") == "horizon" else ""
        context_bullets.append(f"- Goal: {goal['title']} ({goal['target_date']}){horizon}")
    if mesocycle:
        aim = mesocycle.get("strength_aim") or "build"
        start, end = str(mesocycle["start_date"]), str(mesocycle["end_date"])
        context_bullets.append(
            f"- Mesocycle: {mesocycle['name']} ({start} to {end}) — strength aim: {aim}"
        )
        deload = mesocycle.get("deload_start")
        if deload and str(deload) <= day_date:
            context_bullets.append(f"- Deload week: {deload} to {end}")
        focus = (
            (mesocycle.get("summary") or "").strip()
            or (mesocycle.get("focus") or "").strip()
        )
        if focus:
            context_bullets.append(f"- Mesocycle focus: {focus}")
    for constraint in constraints or ():
        desc = (constraint.get("description") or "").strip()
        tail = f" — {desc}" if desc else ""
        context_bullets.append(f"- Constraint: {constraint['title']}{tail}")
    if context_bullets:
        sections.append("## Training context\n" + "\n".join(context_bullets))

    profile = profile or {}
    profile_bullets: List[str] = []
    injuries = _profile_text(profile.get("chronic_injuries"))
    if injuries:
        profile_bullets.append(f"- Chronic injuries: {injuries}")
    preferences = _profile_text(profile.get("preferences"))
    if preferences:
        profile_bullets.append(f"- Preferences: {preferences}")
    if profile_bullets:
        sections.append("## Injuries & preferences\n" + "\n".join(profile_bullets))

    return "\n\n".join(sections)


def day_llm_export(
    workouts: Sequence[Dict[str, Any]],
    day_date: str,
    *,
    goals: Sequence[Dict[str, Any]] = (),
    mesocycles: Sequence[Dict[str, Any]] = (),
    constraints: Sequence[Dict[str, Any]] = (),
    profile: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """The day's scheduled strength session as `{"r", "text"}` for the calendar month file,
    or None when the day has none (DESIGN_gym_llm_export.md §5.1)."""
    target = None
    for workout in workouts:
        if workout.get("removed"):
            continue
        if canonical_sport(str(workout.get("sport_type") or "")) != "strength_training":
            continue
        if not workout.get("prescribed_sets"):
            continue
        target = workout
        break
    if target is None:
        return None
    goal = min(
        (g for g in goals
         if g.get("status") != "archived" and str(g["target_date"]) >= day_date),
        key=lambda g: str(g["target_date"]),
        default=None,
    )
    meso = next(
        (m for m in mesocycles if str(m["start_date"]) <= day_date <= str(m["end_date"])),
        None,
    )
    return {
        "r": target.get("revision_id"),
        "text": llm_export(
            target, goal=goal, mesocycle=meso, constraints=constraints, profile=profile,
        ),
    }


