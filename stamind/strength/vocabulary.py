"""The exercise table (DESIGN_exercise_table.md §3, §4).

`exercises.tsv` beside this module holds one class of exercises per line: the Garmin names
whose kilograms compare, the class's movement pattern, its muscles, the gear it needs, the
Free Exercise DB entry whose photos show it, and whether its reps are per side. The first name
of a line is the class's key, and the key is what the database stores. The words a person reads
are worked out from the key by `words`. The table ships with the code and nobody configures it;
a name Garmin adds later is added to the file by hand.
"""
import os
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import Collection, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

PATTERNS = (
    "squat", "hinge", "single_leg", "push_horizontal", "push_vertical", "pull_horizontal",
    "pull_vertical", "core_carry", "accessory",
)

# The 46 gear words (§3.6). An exercise none of whose gear is a load is a bodyweight one.
NOT_LOADS = (
    "Nothing", "Bench", "Adjustable Bench", "Decline Bench", "Preacher Bench", "Roman Chair",
    "Box", "Mat", "Pull-up Bar", "Dip Device", "Parallettes", "Rings", "Suspension Trainer",
    "Anchor", "Squat Rack", "Blocks", "Swiss Ball", "Sliding Discs", "Foam Roller",
    "Balance Trainer", "Jump Rope", "Agility Ladder", "Ab Wheel", "Climbing Rope", "Pole",
    "Cable Attachment",
)
LOADS = (
    "Barbell", "EZ Bar", "Trap Bar", "Safety Squat Bar", "Body Bar", "Dumbbells",
    "Kettlebells", "Weight Plates", "Medicine Ball", "Sandbag", "Ruck", "Band",
    "Cable Machine", "Machine", "Smith Machine", "Landmine", "Sled", "Tire", "Sledge Hammer",
    "Battle Rope",
)
GEAR = NOT_LOADS + LOADS

# Above the 20–40 kg a strong athlete adds to dips and pull-ups (DESIGN_strength_tracking.md
# §6).
BODYWEIGHT_CEILING_KG = 50.0

# The mark on a name Garmin does not have: at the start of a line, an exercise Garmin has no
# name for (§3.3); on a later name, one people use for the line's exercise (§3.2).
ADDED_MARK = "+"

# Words of a Garmin name that say nothing about the exercise, and what a leading underscore
# leaves behind.
LINK_WORDS = {"", "A", "AND", "AT", "FROM", "IN", "ON", "THE", "TO", "WITH"}

# The table's word for an exercise done one side at a time, and what follows its reps wherever
# they are printed: "3×8/side" (DESIGN_strength_tracking.md §4).
PER_SIDE = "per side"
SIDE_MARK = "/side"

# The sign between the keys of a chain, several movements done as one set, and what a person
# reads between their words (DESIGN_strength_combos.md §3). No key of the table holds it.
CHAIN_JOINER = ">"
CHAIN_ARROW = " → "

# The body region an exercise works, read off its pattern, else off its main muscles, and the
# mark shown before its name so the pairs of a superset show (§3.9).
PATTERN_REGIONS = {
    "squat": "lower", "hinge": "lower", "single_leg": "lower", "push_horizontal": "upper",
    "push_vertical": "upper", "pull_horizontal": "upper", "pull_vertical": "upper",
    "core_carry": "core",
}
MUSCLE_REGIONS = {
    "BICEPS": "upper", "CHEST": "upper", "FOREARM": "upper", "LATS": "upper",
    "SHOULDERS": "upper", "TRAPS": "upper", "TRICEPS": "upper", "ABDUCTORS": "lower",
    "ADDUCTORS": "lower", "CALVES": "lower", "GLUTES": "lower", "HAMSTRINGS": "lower",
    "HIPS": "lower", "QUADS": "lower", "ABS": "core", "LOWER_BACK": "core", "OBLIQUES": "core",
}
REGION_MARKS = {"upper": "💪", "lower": "🦵", "core": "🪵"}
# A chain's movements share one implement, and a kettlebell does what a dumbbell does
# (DESIGN_strength_combos.md §4).
SAME_LOAD = {"Kettlebells": "Dumbbells"}

TABLE_PATH = os.path.join(os.path.dirname(__file__), "exercises.tsv")


@dataclass(frozen=True)
class Exercise:
    """One class of the table (§3.1). `names` are its Garmin names, the key first."""
    key: str
    names: Tuple[str, ...]
    # "" when the class has no pattern (§3.4).
    pattern: str
    # The main muscles, then the secondary ones (§3.5).
    muscles: Tuple[str, ...]
    secondary: Tuple[str, ...]
    gear: Tuple[str, ...]
    # Free Exercise DB id whose photos the gym logger shows (§3.7).
    photos: Optional[str] = None
    # An exercise Garmin has no name for (§3.3).
    added: bool = False
    # One side does the rep, then the other: its reps are per side and a set is both sides
    # (DESIGN_strength_tracking.md §4).
    per_side: bool = False
    # The other names an athlete may type for it, among `names`: Garmin's doubles and the
    # names people use that Garmin lacks (§3.2).
    also: Tuple[str, ...] = ()

    @property
    def bodyweight(self) -> bool:
        """Whether its load is a weight added to the body: none of its gear is a load (§3.6)."""
        return not any(word in LOADS for word in self.gear)

    @property
    def words(self) -> str:
        return words(self.key)

    @property
    def region(self) -> str:
        """'upper', 'lower' or 'core'; "" when its main muscles span two regions or none is
        listed (§3.9)."""
        if self.pattern in PATTERN_REGIONS:
            return PATTERN_REGIONS[self.pattern]
        regions = {MUSCLE_REGIONS[muscle] for muscle in self.muscles}
        return regions.pop() if len(regions) == 1 else ""

    @property
    def also_words(self) -> Tuple[str, ...]:
        """The other names as they are read, the category left out: 'pallof press'."""
        return tuple(_bare(name) for name in self.also)


def _listed(text: str, separator: str) -> Tuple[str, ...]:
    return tuple(item for item in text.split(separator) if item)


def _typed(name: str) -> bool:
    """Whether a later name of a line is one an athlete may type: a name people use, or a
    double. Not a weighted twin, the bare category or the category's general name (§3.2)."""
    if name.startswith(ADDED_MARK):
        return True
    category, _, exercise = name.partition("/")
    return bool(exercise) and exercise != category and "WEIGHTED" not in exercise


@lru_cache(maxsize=None)
def _table() -> Tuple[Dict[str, Exercise], Dict[str, str]]:
    """(classes by key, key by Garmin name), read once per process. A line may stop after its
    last filled column (§3.1)."""
    classes: Dict[str, Exercise] = {}
    keys: Dict[str, str] = {}
    with open(TABLE_PATH, encoding="utf-8") as table:
        for line in table:
            if not line.strip() or line.startswith("#"):
                continue
            fields = (line.rstrip("\n").split("\t") + [""] * 5)[:6]
            listed, pattern, muscles, gear, photos, reps = fields
            written = listed.split()
            names = tuple(name.lstrip(ADDED_MARK) for name in written)
            main, _, secondary = muscles.partition("|")
            exercise = Exercise(
                key=names[0], names=names, pattern=pattern, muscles=_listed(main, ","),
                secondary=_listed(secondary, ","), gear=_listed(gear, ", "),
                photos=photos or None, added=listed.startswith(ADDED_MARK),
                per_side=reps == PER_SIDE,
                also=tuple(name.lstrip(ADDED_MARK) for name in written[1:] if _typed(name)),
            )
            classes[exercise.key] = exercise
            for name in names:
                keys[name] = exercise.key
    return classes, keys


def get(key: Optional[str]) -> Optional[Exercise]:
    """The class a key names, or None when the table has no such key."""
    return _table()[0].get(key) if key else None


def keys() -> List[str]:
    """Every key, in table order."""
    return list(_table()[0])


def all_exercises() -> List[Exercise]:
    """Every class the table holds, in table order."""
    return list(_table()[0].values())


def garmin_name(category: str, name: Optional[str]) -> str:
    """A Garmin name as the table and `exercise_sets.garmin_name` write it: CATEGORY/NAME, or
    the bare CATEGORY for a set tagged with a category and no exercise (§2)."""
    return f"{category}/{name}" if name else category


def key_of(name: Optional[str]) -> Optional[str]:
    """The key of the class holding a name, or None when the table lacks the name. A weighted
    twin gives the key of its class, and so does a name people use (§3.2, §6, §7)."""
    return _table()[1].get(name) if name else None


def parts(key: str) -> List[str]:
    """The keys of a chain's movements in the order they are done, or the key alone for one
    exercise (DESIGN_strength_combos.md §3)."""
    return key.split(CHAIN_JOINER)


def words(key: str) -> str:
    """A key as a person reads it (§4): 'SQUAT/BELT_SQUAT' is 'squat: belt squat'. A name equal
    to its category, and a bare category, show once. A chain is its movements' words joined by
    an arrow, each without its category unless that bare name is shared
    (DESIGN_strength_combos.md §3)."""
    if CHAIN_JOINER in key:
        return CHAIN_ARROW.join(_movement_words(part) for part in parts(key))
    halves = [half.lower().strip("_").replace("_", " ") for half in key.split("/", 1)]
    if len(halves) == 1 or halves[0] == halves[1]:
        return halves[0]
    return f"{halves[0]}: {halves[1]}"


def _bare(key: str) -> str:
    """A key's words after the category, or all of them when it has none: 'goblet squat'."""
    return words(key).rpartition(": ")[2]


def _movement_words(key: str) -> str:
    bare = _bare(key)
    return words(key) if bare in shared_names() else bare


@lru_cache(maxsize=None)
def shared_names() -> FrozenSet[str]:
    """The words after the category that more than one class reads as: 'face pull' is a row
    and a band exercise (DESIGN_strength_combos.md §3)."""
    counts = Counter(_bare(key) for key in keys())
    return frozenset(name for name, count in counts.items() if count > 1)


def shared_load(chain: Sequence[str]) -> bool:
    """Whether known movements can be done with one implement: the load words of their gear
    have one in common, a movement with none fitting any (DESIGN_strength_combos.md §4)."""
    loads = []
    for key in chain:
        held = {SAME_LOAD.get(word, word) for word in get(key).gear if word in LOADS}
        if held:
            loads.append(held)
    return not loads or bool(set.intersection(*loads))


def searched(key: str) -> str:
    """What a typed name is matched against: the key's words, then the words of the names
    people use for it (§3.2), then all of it respelled when that differs (§7)."""
    known = get(key)
    text = " ".join((words(key),) + (known.also_words if known else ()))
    other = respelled(text)
    if other == text:
        return text
    return f"{text} {other}"


# Garmin writes "one arm" and "single arm", "one leg" and "single leg", for the same thing (§7).
_ONE_OR_SINGLE = re.compile(r"\b(one|single) (arm|leg)\b")
_OTHER_SPELLING = {"one": "single", "single": "one"}


def respelled(text: str) -> str:
    """The text with "one arm" written "single arm" and "single arm" written "one arm", and the
    same for legs, so a search finds either spelling under the other (§7)."""
    return _ONE_OR_SINGLE.sub(lambda found: f"{_OTHER_SPELLING[found[1]]} {found[2]}", text)


def _name_words(key: str) -> Set[str]:
    """The words of a key's name that its category does not already say: GOBLET for
    SQUAT/GOBLET_SQUAT, nothing for a bare category."""
    category, _, name = key.partition("/")
    return set(name.split("_")) - set(category.split("_")) - LINK_WORDS


def similar(key: str, own: Collection[str], most: int) -> List[str]:
    """The exercises like `key`, `most` at the most (DESIGN_strength_tracking.md §7): its
    Garmin category when all of it fits, otherwise only those among `own`, the athlete's, or
    whose name shares a word with its name. The athlete's come first, then the names sharing
    the most words."""
    category = key.partition("/")[0]
    mine = _name_words(key)
    family = [other for other in keys()
              if other != key and other.partition("/")[0] == category]
    found = []
    for other in family:
        shared = len(mine & _name_words(other))
        if len(family) > most and not shared and other not in own:
            continue
        found.append((other not in own, -shared, words(other), other))
    return [other for *_, other in sorted(found)][:most]


def side_mark(key: Optional[str]) -> str:
    """What follows the reps of this exercise where they are printed: '/side' when it is done
    one side at a time, nothing otherwise (DESIGN_strength_tracking.md §4). A one-sided movement
    makes it so when it appears an odd number of times: twice is once on each side inside a
    chain's round (DESIGN_strength_combos.md §3)."""
    counts = Counter(parts(key)) if key else Counter()
    if not any(count % 2 and _one_sided(part) for part, count in counts.items()):
        return ""
    return SIDE_MARK


def region_mark(key: str) -> str:
    """The marks of a key's movements, each once, in the order they are done: '🦵💪' for a
    squat chained to a press; "" when none has a region (§3.9)."""
    marks: List[str] = []
    for part in parts(key):
        known = get(part)
        mark = REGION_MARKS.get(known.region) if known else None
        if mark and mark not in marks:
            marks.append(mark)
    return "".join(marks)


# The two groupings of the lifts and their groups' names (DESIGN_strength_progress.md §3). A
# group's id is the word it is named for: a pattern, a Garmin muscle, or OTHER.
GROUPINGS = ("movement", "muscle")
OTHER = "other"
MAIN_PATTERNS = tuple(pattern for pattern in PATTERNS if pattern != "accessory")
PATTERN_NAMES = {
    "squat": "Squat", "hinge": "Hinge", "single_leg": "Single leg",
    "push_horizontal": "Horizontal push", "push_vertical": "Vertical push",
    "pull_horizontal": "Horizontal pull", "pull_vertical": "Vertical pull",
    "core_carry": "Core and carry",
}


def groups(key: str) -> Dict[str, List[str]]:
    """The exercise's groups under each grouping, each once, in the order of its movements
    (DESIGN_strength_progress.md §3.2, §3.3, §8). By movement, a movement of a main pattern goes
    under it and any other under each of its main muscles; by muscle, under each main muscle.
    A movement with no main muscle, a key the table lacks among them, goes under OTHER."""
    found: Dict[str, List[str]] = {by: [] for by in GROUPINGS}
    for part in parts(key):
        known = get(part)
        muscles = list(known.muscles) if known and known.muscles else [OTHER]
        movement = [known.pattern] if known and known.pattern in MAIN_PATTERNS else muscles
        for by, ids in (("movement", movement), ("muscle", muscles)):
            found[by].extend(one for one in ids if one not in found[by])
    return found


def group_name(group: str) -> str:
    """'Vertical pull', 'Lower back', 'Other'."""
    return PATTERN_NAMES.get(group) or group.capitalize().replace("_", " ")


def group_mark(group: str) -> str:
    """The group's region mark (§3.9); none for OTHER."""
    region = PATTERN_REGIONS.get(group) or MUSCLE_REGIONS.get(group)
    return REGION_MARKS.get(region, "")


def group_order(by: str) -> List[str]:
    """Every group of a grouping in the fixed order: upper, core, lower, the patterns of a region
    before its muscles, OTHER last (DESIGN_strength_progress.md §3.4, D22)."""
    ordered: List[str] = []
    for region in ("upper", "core", "lower"):
        if by == "movement":
            ordered += [p for p in MAIN_PATTERNS if PATTERN_REGIONS[p] == region]
        ordered += [m for m, where in MUSCLE_REGIONS.items() if where == region]
    return ordered + [OTHER]


def _one_sided(key: str) -> bool:
    known = get(key)
    return bool(known and known.per_side)


def model_line(key: str) -> str:
    """A class as the strength planner is shown it (§7): 'SQUAT/BELT_SQUAT (squat; QUADS,
    GLUTES; Machine)', with 'per side' last on an exercise done one side at a time. A key the
    table lacks is the key alone."""
    known = get(key)
    if known is None:
        return key
    tags = [known.pattern, ", ".join(known.muscles), ", ".join(known.gear)]
    if known.per_side:
        tags.append(PER_SIDE)
    return f"{key} ({'; '.join(tag for tag in tags if tag)})"


def implausible(key: Optional[str], load_kg: Optional[float]) -> bool:
    """A bodyweight exercise at more added load than anyone adds to one
    (DESIGN_strength_tracking.md §6)."""
    known = get(key)
    return bool(
        known and known.bodyweight and load_kg is not None and load_kg > BODYWEIGHT_CEILING_KG
    )
