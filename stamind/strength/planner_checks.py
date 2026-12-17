"""What the strength planner accepts back (DESIGN_strength_tracking.md §9): the checks a
returned exercise passes, the answer they make, and the load-jump check.
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from stamind.strength import prescription, sets, vocabulary

# The longest cue kept: it rides in the gym button's address (DESIGN_strength_tracking.md §9).
CUE_LIMIT = 120

# Each spelling of a unit a model may return, and the unit it stands for; any other spelling
# fails the check (§9).
UNITS = {
    "": None, "rep": None, "reps": None,
    "s": "s", "sec": "s", "secs": "s", "second": "s", "seconds": "s",
    "m": "m", "meter": "m", "meters": "m", "metre": "m", "metres": "m",
}


def _resolved(said: str) -> Optional[List[str]]:
    """The keys of a returned name's movements, or None when the table lacks one. A Garmin
    name of the table that is not a key is taken as the key of its class
    (DESIGN_exercise_table.md §7)."""
    resolved = [vocabulary.key_of(part.strip()) for part in vocabulary.parts(said)]
    if None in resolved:
        return None
    return resolved


def _known_key(said: str) -> Optional[str]:
    """The key a returned name stands for, or None when it fails the check. A chain's
    movements must share an implement unless the athlete has done that chain
    (DESIGN_strength_combos.md §4)."""
    resolved = _resolved(said)
    if resolved is None:
        return None
    key = vocabulary.CHAIN_JOINER.join(resolved)
    if vocabulary.shared_load(resolved) or key in sets.own_exercises():
        return key
    return None


def clean_exercise(raw: Any) -> Optional[Dict[str, Any]]:
    """One returned exercise as a row, or None when it fails a check (§9,
    DESIGN_typed_strength_session.md §3)."""
    if not isinstance(raw, dict):
        return None
    name = _known_key(str(raw.get("exercise") or "").strip().upper())
    if name is None:
        return None
    try:
        count = int(raw.get("sets"))
        low = int(raw.get("reps_low"))
        high = int(raw.get("reps_high", raw.get("reps_low")))
    except (TypeError, ValueError):
        return None
    if count < 1 or low < 1 or high < low:
        return None
    load = raw.get("load_kg")
    if load is not None:
        try:
            load = float(load)
        except (TypeError, ValueError):
            return None
        if load < 0:
            return None
    raw_unit = raw.get("unit")
    said = str(raw_unit).strip().lower() if raw_unit is not None else ""
    if said not in UNITS:
        return None
    raw_cue = raw.get("cue")
    cue = " ".join(raw_cue.split()) if isinstance(raw_cue, str) else ""
    cue = cue[:CUE_LIMIT].rstrip()
    return {"exercise": name, "sets": count, "reps_low": low, "reps_high": high,
            "unit": UNITS[said], "load_kg": load, "cue": cue or None,
            "optional": raw.get("optional") is True}


@dataclass
class Answer:
    """One returned session, checked (§9)."""
    rows: List[Dict[str, Any]]
    keep: bool
    reason: str
    notes: str
    summary: str = ""   # the short line (DESIGN_short_messages.md §7)
    change: str = ""    # what changes, in at most 8 words, on a checked session (§7)


def clean_session(raw: Dict[str, Any], dropped: List[str]) -> Answer:
    """One returned session as an answer, the exercises that fail a check left out with a
    line for the preview (§9)."""
    rows = []
    for entry in raw.get("exercises") or []:
        cleaned = clean_exercise(entry)
        if cleaned is None:
            name = (entry or {}).get("exercise") if isinstance(entry, dict) else entry
            dropped.append(
                f"{raw.get('date')}: '{name}' is not an exercise Stamind knows or a chain it "
                "accepts, or its unit is not one Stamind reads, left out"
            )
            continue
        rows.append(cleaned)
    if raw.get("light"):
        for row in rows:
            row["light"] = True
    return Answer(
        rows=rows, keep=bool(raw.get("keep")),
        reason=str(raw.get("reason") or "").strip(),
        notes=str(raw.get("notes") or "").strip(),
        summary=str(raw.get("summary") or "").strip(),
        change=str(raw.get("change") or "").strip(),
    )


def _unknown_names(reply: Dict[str, Any]) -> List[str]:
    """The exercises a reply names that the table lacks, alone or in a chain: the ones that
    send a reply to the short list back with the full list (DESIGN_exercise_table.md §7)."""
    found = []
    for raw in reply.get("sessions") or []:
        if not isinstance(raw, dict):
            continue
        for entry in raw.get("exercises") or []:
            if not isinstance(entry, dict):
                continue
            said = str(entry.get("exercise") or "").strip().upper()
            if said and _resolved(said) is None:
                found.append(said)
    return found


def full_list_wanted(reply: Dict[str, Any], short_list: Sequence[str]) -> str:
    """The step line saying why a reply to the short list is asked again with the full list,
    or "" (DESIGN_exercise_table.md §7). A key off the short list is known and stands."""
    if not short_list:
        return ""
    if reply.get("need_full_list"):
        why = str(reply.get("why") or "no reason given").strip()
        return f"The strength planner asked for the full exercise list: {why}"
    unknown = _unknown_names(reply)
    if unknown:
        return ("The strength planner named an exercise Stamind does not know "
                f"({', '.join(dict.fromkeys(unknown))}); asking again with the full exercise list")
    return ""


def mark_taper_light(answers: Dict[str, Answer], mesocycles: Dict[str, Any]) -> None:
    """Marks light every row of an answer for a session in a mesocycle whose strength tapers,
    whatever the answer said, so nothing steps up from it (DESIGN_strength_season.md §5). A
    "keep" carries no rows: the stored rows stand."""
    for day, answer in answers.items():
        if (mesocycles.get(day) or {}).get("strength_aim") != "taper":
            continue
        for row in answer.rows:
            row["light"] = True


def same_rows(
    written: Sequence[Dict[str, Any]], stored: Sequence[Dict[str, Any]],
    compare_cue: bool = False,
) -> bool:
    """Whether an answer prescribes exactly what the session already holds. Read from the
    sets and not from the words, so wording alone never touches the kilograms (§9).
    `optional` and `cue` are compared as the exercise lines print them, so a mark moved
    between rows of one exercise is no change. `cue` is compared only when the session's block
    explicitly gave a ground to look again."""
    def keys(rows):
        optional = prescription.optional_exercises(rows)
        return [(row["exercise"], row["sets"], row["reps_low"], row["reps_high"],
                 row.get("unit") or None, row.get("load_kg"), row["exercise"] in optional,
                 bool(row.get("light"))) for row in rows]
    if keys(written) != keys(stored):
        return False
    if not compare_cue:
        return True
    cues = [prescription.run_cue(run) for run in prescription.runs(written)]
    return cues == [prescription.run_cue(run) for run in prescription.runs(stored)]


# A load is a jump when it is more than half again, and more than 2 kg, above the heaviest
# the athlete lifted on the last day they did the exercise (§9, "Checking the output").
JUMP_RATIO = 1.5
JUMP_KG = 2.0

REFUSED_HEADING = (
    "## LOADS REFUSED\n"
    "Your last answer was refused for the loads below: each is more than half again what the\n"
    "athlete last lifted. A step starts from the load they lifted, not from the one that was\n"
    "written (HOW TO PROGRESS). Answer again, every session in full."
)


@dataclass
class Jump:
    """A returned row whose load is a jump over what the athlete last lifted."""
    day: str
    row: Dict[str, Any]
    lifted_on: str
    lifted_kg: float

    def refused(self) -> str:
        return (f"- {self.day}: {self.row['exercise']} at {self.row['load_kg']:g} kg; "
                f"lifted {self.lifted_kg:g} kg on {self.lifted_on}")

    def hold(self) -> str:
        """Puts the row back at the load lifted, and says so for the preview."""
        line = (f"{self.day}: '{self.row['exercise']}' at {self.row['load_kg']:g} kg is more "
                f"than half again the {self.lifted_kg:g} kg lifted on {self.lifted_on}, held "
                f"at {self.lifted_kg:g} kg")
        self.row["load_kg"] = self.lifted_kg
        return line


def jumps(
    answers: Dict[str, Answer], lifted: Dict[str, Tuple[str, float]],
    ceilings: Optional[Dict[str, float]] = None,
) -> List[Jump]:
    """Every row of the answers whose load is a jump. A "keep" has no rows that count. When
    `ceilings` names an exercise (its last day carried a gym log note), loads up to that
    ceiling pass without a 1.5x margin on top (§9, "Checking the output")."""
    found = []
    for day, answer in answers.items():
        if answer.keep:
            continue
        for row in answer.rows:
            load = row.get("load_kg")
            if load is None or row["exercise"] not in lifted:
                continue
            on, kg = lifted[row["exercise"]]
            ceiling = ceilings.get(row["exercise"]) if ceilings else None
            if ceiling is not None and load <= ceiling:
                continue
            if load > kg * JUMP_RATIO and load - kg > JUMP_KG:
                found.append(Jump(day, row, on, kg))
    return found


def refused_section(found: Sequence[Jump]) -> str:
    return "\n\n" + "\n".join([REFUSED_HEADING] + [jump.refused() for jump in found])
