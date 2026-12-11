"""A strength session's description, built from its prescribed sets
(DESIGN_strength_tracking.md §9).

The kilograms the athlete reads and the kilograms stored as data cannot disagree, because
both are rendered from the same rows. The blank line after the brief is the seam: above it
the week planner's words, below them the session, and the week planner is shown only what
is above, so it never meets a kilogram and never copies one into a revision.
"""
from typing import Any, Dict, List, Optional, Sequence, Set

from stamind.strength import sets, vocabulary
from stamind.text import capitalized

# Opening words of a brief for a session the athlete typed; the strength planner skips a
# kept session carrying it (DESIGN_typed_strength_session.md §4, §5).
ATHLETE_WRITTEN_MARKER = "Written by the athlete:"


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


