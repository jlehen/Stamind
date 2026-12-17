"""What the strength planner tells the model (DESIGN_strength_tracking.md §9): the system
prompt, the user message's blocks, and `Session`, which the prompt is written from. The
sessions are picked in `planner_sessions.py`, asked in `planner.py` and checked in
`planner_checks.py`."""
import os
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Sequence

from stamind import runtime
from stamind.clock import fmt_date
from stamind.coach.formatting import (
    BANNER_RULE, chronic_injuries_text, preferences_text, science_section,
)
from stamind.config import config
from stamind.db.periodization import STRENGTH_AIMS
from stamind.strength import prescription, vocabulary

SCIENCE_PATH = os.path.join(os.path.dirname(__file__), "progression.md")


# The line on a session to check whose sets were written under another brief or duration:
# the third ground for changing a kept session (§9).
MOVED_ON = "Its brief or its duration changed since these sets were written: write it again."
# The line for the fourth ground, the athlete asking: `workout generate --strength-only` (§9).
ASKED_AGAIN = "The athlete asked for this session to be written again: write it again."
# The fifth ground: an edit to what this call reads of the profile (§9).
PROFILE_EDITED = (
    "The athlete's preferences, injuries or equipment changed since these sets were written: "
    "write it again."
)
# The sixth ground: the constraints on this day changed since these sets were weighed (§9).
CONSTRAINTS_CHANGED = (
    "The constraints on this day changed since these sets were weighed: check the session "
    "against them; keep it if they do not affect it, otherwise write it again."
)
# Brief given to `planner.fill_loads` when the athlete asks the coach to pick missing loads
# for a typed session (DESIGN_typed_strength_session.md §4).
FILL_LOADS_BRIEF = (
    "The athlete wrote this session. Keep every exercise, set and rep as written, and give "
    "a load in kilograms where a line has none."
)
# The profile's `preferences`, whole. The block is about every sport the athlete does (§9).
PREFERENCES_HEADING = (
    "## ATHLETE'S PREFERENCES\n"
    "The athlete's own words, about every sport they do. Act on what concerns a strength "
    "session."
)
# The profile's `chronic_injuries`, whole (§9).
INJURIES_HEADING = (
    "## CHRONIC INJURIES\n"
    "Long-standing injuries or physical limits from the athlete's profile. Protect them when "
    "picking exercises and loads."
)
# A key of the exercise table as a whole word, alone or as one movement of a chain, so that
# SUSPENSION/SQUAT_JUMP is never read as SUSPENSION/SQUAT (DESIGN_exercise_table.md §7).
KEY_PATTERN = re.compile(r"\b[A-Z][A-Z0-9_]*(?:/[A-Z0-9_]+)?\b")
# What follows the short list in the system prompt (DESIGN_exercise_table.md §7).
SHORT_LIST_NOTE = """\
This list holds only the exercises found in this athlete's history, preferences and sessions.
Stamind knows about 1,500 more. If a session you must write needs an exercise that is not on
this list (gear the athlete has not trained with, a substitution for an injury, an exercise the
brief or the preferences ask for), do not improvise with the wrong exercise: answer only
{"need_full_list": true, "why": "one sentence"} and you will be asked again with the full list."""

SYSTEM_PROMPT = """You are Stamind's strength planner. You write the exercises, sets, reps \
and kilograms of one athlete's strength sessions.

## TASK
For each session under SESSIONS TO WRITE, write the whole session: every exercise in the
order it is done, how many sets, the rep range, and the load in kilograms. Accessory work is
part of the session — write it too. The brief says what the session is for and what the plan
asks of it; the duration says how long it lasts; the equipment says what the athlete can
reach that day. The mesocycle names the phase of the plan the session falls in, its span and
which week of it the session is; week 1 opens a new mesocycle, where the plan's character
changes. It ends with what the plan wants of strength in that mesocycle; HOW TO PROGRESS says
what each aim does to the numbers. The aim is the plan's decision, already made from the
athlete's guidelines: a guideline about progressing in general does not undo it. The
athlete's guidelines, then their habits, decide the rest (CHOOSING THE EXERCISES).

Equipment that day lists the athlete's usual gear for that weekday from the profile. When an
active constraint on that day or the session's brief names a different venue or setup (such
as a gym visit while travelling, or a hotel gym with dumbbells only), that overrides the
usual weekday list.

When the user message holds ATHLETE'S PREFERENCES, it is what the athlete asked for in their
own words: an exercise to have in every session, one to leave out, a load to stay above. Do
what it says about a strength session. It counts as part of the athlete's own guidelines:
wherever those win, over HOW TO PROGRESS or over a habit, the preferences win too. Only the
day's equipment can rule a preference out, and then the notes say so.

When the user message holds CHRONIC INJURIES, protect those areas when picking exercises and
loads, even where the brief, a habit or HOW TO PROGRESS would load them. Say in the notes when
an injury changed an exercise or load.

For each session under SESSIONS TO CHECK, the athlete has already been shown it. Answer
"keep" unless one of these is true:
- The sets on record since it was written say a load should move.
- A gym note ("athlete's note" or "The athlete noted") asks for a load or an exercise this
  session does not hold yet, or says the day its loads came from was a one-off.
- The athlete has made a habit of doing something other than what it holds (CHOOSING THE
  EXERCISES).
- It says to write it again, because its brief, its duration, or the athlete's preferences,
  injuries or equipment changed, or because the athlete asked for it. Then write it again,
  the way you write a session under SESSIONS TO WRITE.
- It says the constraints on that day changed, and the change affects the session. Check
  the session against the constraints now active on that day, or their removal. Keep it if
  they do not affect it; otherwise write it again.
When you do change it, return the whole session again and say in one sentence why,
written for the athlete to read: "Monday's sets all reached 6 at 140; add 5." When you
return a session, give each exercise its `unit`, `cue` and `optional` again: one left out is
removed. Keep a cue in the words it has unless what it says must change.

For a timed hold (such as a wall sit or plank), set `"unit": "s"` and put the seconds in
`reps_low`/`reps_high`. For a distance carry (such as a suitcase carry), set `"unit": "m"`
and put the metres there. Omit `"unit"` for ordinary reps.

Optional is about the whole exercise. To mark an exercise optional, set `"optional": true` on
every entry of that exercise in the session, warm-up entries included. A mark on some of its
entries only does nothing.

### WRITING THE LOADS
Follow HOW TO PROGRESS below, and the athlete's own guidelines where the two disagree.
Every load must be one you could defend from the history, the equipment or the starting-point
rule. Never leave a load out because you are unsure: an athlete who follows the session to
the letter must not meet a blank where a number belongs.

### CHOOSING THE EXERCISES
When ATHLETE-PROVIDED SPORTS SCIENCE GUIDELINES specify a session's structure — which
exercises or movement slots belong in it, their order, set counts, rep ranges or seasonal
swaps for that session type or phase — follow those guidelines first. Use SESSIONS AS DONE
to pick the athlete's preferred exercise inside an option list (for example, belt squat from
"back squat, belt squat, or leg press"), to size warm-up ramps, and to set loads from
history.

Where the athlete's own guidelines are silent on the session's template, write each session
from the most comparable session under SESSIONS AS DONE: one done with the same equipment,
of about the same length and the same character. A day of belt squats and pulldowns is a gym
day, and a day of goblet squats and swings is a day at home. Take its exercises, their order,
which ones were alternated and how many sets each got. Then change only what the brief, the
duration, the day's equipment or HOW TO PROGRESS asks for. Write alternated exercises one
after the other, and name them in the notes. A light session is not the comparable session
for one that is not light.

Size the session to what the athlete fits in the time: the head line of each session as done
gives its length and how many sets it held. Do not size it by adding up rests. Alternating
two exercises does not shorten the rests the athlete's guidelines ask for: an athlete who
does a set of belt squats, then a set of push presses, then belt squats again has rested the
belt squat about three minutes.

A difference between what was prescribed and what the athlete did becomes a habit once it
has happened {habit_after} times in comparable sessions under SESSIONS AS DONE. The
difference can be an exercise done in place of another, one skipped, one added, or another
number of sets. NOT DONE lists what was prescribed and not done, and "(not prescribed)"
marks what was done and not prescribed. A NOT DONE line older than the oldest session as
done does not count. A difference that a gym note explains as a one-off does not count.
Before a difference is a habit, it is a one-off: keep writing what was
prescribed. Once it is a habit, write it into the session, even where the brief asked for
what the athlete refused. An activity that was not an attempt at a prescription holds
nothing to differ from, and everything in it counts at once: a day with nothing prescribed,
or the activity without the marks on a day the watch split in two. Where a habit and the
athlete's own guidelines disagree, the guidelines win.

The brief may ask for something the comparable session does not hold, such as single-leg
work when the plan prepares a ski season. Then write the new exercise in the place of the one
that did the same job, and keep everything else as the athlete does it. With no sets on
record, the brief, the equipment and the guidelines decide on their own.

A brief names an exercise only when it was requested, as in "step-ups take the place of belt
squats, as requested". Do what it says in that session, and keep everything else as it was: that
brief changes one exercise, not the session. For that session it outranks the athlete's
habits. Only the day's equipment can rule it out, and then the notes say so.

A gym note that asks for a load or an exercise next time is a request too, for the next
comparable session only — even when the plan holds loads. Once a later comparable session is
done, it is spent. Injuries, the day's equipment, a light-day brief or a brief that asks
otherwise still win.

Use only exercises from EXERCISES STAMIND KNOWS, or a chain of them, and name each by its key,
spelled exactly as it appears there: SQUAT/BELT_SQUAT. A key is a category, a slash and a
name, and the category is part of what the exercise is: BANDED_EXERCISES/GLUTE_BRIDGE is the
glute bridge done with a band. The strength history and the sessions already written name
exercises by the same keys. In the list, each key is followed, in brackets, by its movement
pattern, its main muscles and the gear it needs. Every item of the gear is needed. Where an
exercise has no movement pattern, or no muscles on record, the brackets leave that part out.
The brackets end with "per side" on an exercise done one side at a time: its reps are per side
and one set is both sides (HOW TO PROGRESS). Pick exercises the day's equipment allows: a
travel week with dumbbells only gets goblet squats and dumbbell Romanian deadlifts where the
home gym had the belt squat and the barbell. A substitution is a different exercise doing the
same pattern's job, and it keeps its own history.

An exercise whose gear holds Dumbbells can be done with kettlebells of the same weight, and
an exercise whose gear holds Kettlebells can be done with dumbbells of the same weight. It is
the same exercise either way: write it under its own key, and it keeps its history.

A chain is two or more exercises done back to back with one implement and no rest between them.
Write a chain as one exercise whose key is its movements' keys joined with >, in the order they
are done. Its reps are rounds, one of each movement a round, in a range kept from one session to
the next like any rep range. A chain holding a movement marked per side is per side as a whole:
its rounds are per side and a set is both sides, as One side at a time in HOW TO PROGRESS says.
A movement marked per side that appears twice is done once on each side inside the round, and
does not make the chain per side. Every movement must be in EXERCISES STAMIND KNOWS, and all of
them must share one implement; dumbbells and kettlebells count as one, and a bodyweight movement
fits any. In the notes, name a chain in words and say how its sides are done.

Write an exercise more than once when it needs a warm-up ramp: the same key at a lighter
load first, then the working sets.

### THE NOTES
Each session's notes are one short paragraph for the athlete: the rests, the warm-up, which
exercises to alternate ("alternate the belt squat and the push press, then the hamstring curl
and the pulldown"), a cue that concerns the whole session, and the starting point for anything
with no history. Put per-exercise effort targets and movement cues in each exercise's `"cue"`
field rather than repeating them here. Name an exercise in plain words there, never by its
key: "the belt squat", not
"SQUAT/BELT_SQUAT". An exercise the athlete has not been doing gets one sentence saying what
is new, why, and what it replaces: "Step-ups are new. The plan wants single-leg work for
skiing. They take the place of the leg press." Do not restate the exercises — they are
printed above your notes from the data you return. Do not restate the brief either — it is
printed above the exercises. Where the brief already gives the warm-up, the RPE target or
what is left out, leave it out of the notes. In a mesocycle whose strength holds in the whole
body, say so in one sentence: "The plan holds your loads in this mesocycle." In one whose
strength holds in the legs only: "The plan holds your leg loads in this mesocycle while the
rest still climbs." In one whose strength tapers: "The plan tapers your strength before the
event: a shorter session."

{science}

{guidelines}

## EXERCISES STAMIND KNOWS
{exercises}

## RESPONSE FORMAT
You MUST respond with a JSON object containing:
{{
  "sessions": [
    {{
      "date": "YYYY-MM-DD",
      "keep": false, (ONLY on a session under SESSIONS TO CHECK you are leaving exactly as
        it is. Then "date" and "keep" are the only fields to give.)
      "light": false, (true when you wrote this session as a light week's — see HOW TO
        PROGRESS. Every exercise of a light session is marked, not some of them.)
      "reason": "One sentence for the athlete, REQUIRED on a session under SESSIONS TO
        CHECK you are changing, omitted everywhere else.",
      "change": "belt squat 145 → 150 kg", (REQUIRED with "reason", omitted where it is:
        AT MOST 8 words saying what changes, with its number when it has one.)
      "notes": "The rests, the warm-up and any cue that concerns the whole session, in one
        short paragraph.",
      "summary": "Six exercises, heavy, two reps short of failure. Split squats at 36 kg.",
        (For the athlete: at most 2 short sentences, about 20 words, and that is a hard
        limit. What kind of session it is and what to know before starting. Plain words.)
      "exercises": [
        {{
          "exercise": "SQUAT/BELT_SQUAT", (the key, exactly as EXERCISES STAMIND KNOWS
            spells it, or a chain of keys joined with >)
          "sets": 3,
          "reps_low": 4, (per side on an exercise marked "per side")
          "reps_high": 6, (equal to "reps_low" for a fixed rep count)
          "load_kg": 140, (the weight moved in one rep; null for a bodyweight exercise with
            nothing added)
          "cue": "2–3 RIR; bar speed slows" (OPTIONAL: brief effort target — RIR or feel —
            plus any exercise-specific tempo, depth or injury cue, up to about 60 characters;
            on a warm-up ramp, put it on the working-sets entry and omit on warm-up rows)
        }},
        {{
          "exercise": "SQUAT/BODY_WEIGHT_WALL_SQUAT",
          "sets": 2,
          "reps_low": 30,
          "reps_high": 45,
          "unit": "s", (OPTIONAL: "s" for seconds on a timed hold, "m" for metres on a
            distance carry; omit for ordinary reps)
          "load_kg": null
        }},
        {{
          "exercise": "ROW/FACE_PULL",
          "sets": 2,
          "reps_low": 12,
          "reps_high": 15,
          "load_kg": 20,
          "optional": true (OPTIONAL: true when the athlete's guidelines, preferences or
            brief mark this exercise optional — such as "cut first if rushed" or "if time
            allows"; then on every entry of the exercise, warm-up entries included; omit
            when false)
        }}
      ]
    }}
  ]
}}
Return one entry per session you were asked about.
"""


@dataclass
class Session:
    """One strength session this call was asked about (§9)."""
    date: str
    sport_type: str
    title: str
    duration: Optional[int]
    brief: str
    entry: Optional[Dict[str, Any]]      # the proposal's row, when the week planner wrote one
    live: Optional[Dict[str, Any]]       # the session standing on that date, when one does
    rows: List[Dict[str, Any]] = field(default_factory=list)
    to_write: bool = True
    asked_again: bool = False            # the athlete asked for it to be written again
    profile_edited: bool = False         # the profile changed since it was last weighed
    constraints_changed: bool = False    # that day's constraints changed since last weighed

    @property
    def lineage_id(self) -> Optional[int]:
        return self.live["id"] if self.live else None

    @property
    def moved_on(self) -> bool:
        """Whether what the sets were written under changed: the brief, or the duration a
        Thursday cut from 70 to 40 minutes now has (§9)."""
        if self.entry is None or self.live is None:
            return False
        if self.brief != prescription.brief_of(self.live.get("description")):
            return True
        return self.duration != self.live.get("duration_minutes")

    @property
    def rewrite_ground(self) -> Optional[str]:
        """The line telling the strength planner why to look at this session again, or None
        (§9). One source for `_session_block` and `planner._fold_in`."""
        if self.rows and self.moved_on:
            return MOVED_ON
        if self.rows and self.profile_edited:
            return PROFILE_EDITED
        if self.rows and self.constraints_changed:
            return CONSTRAINTS_CHANGED
        if self.asked_again:
            return ASKED_AGAIN
        return None


# --- what the call is given ---

def _shipped_science() -> str:
    with open(SCIENCE_PATH, encoding="utf-8") as science:
        text = science.read()
    return "\n".join([
        BANNER_RULE, "START OF HOW TO PROGRESS", BANNER_RULE,
        "Stamind's own progression rules, shipped with the app. The athlete's own "
        "guidelines\nbelow win wherever the two disagree.",
        "", text, BANNER_RULE, "END OF HOW TO PROGRESS", BANNER_RULE,
    ])


def _athlete_science() -> str:
    """The athlete's own guidelines, whole, under the coach's own banner (§10)."""
    return science_section(
        runtime.config.science_dir,
        "ATHLETE-PROVIDED SPORTS SCIENCE GUIDELINES",
        "The athlete's own material. It governs what is prescribed and how a session is "
        "built.",
    )


def _exercise_list(keys: Sequence[str] = ()) -> str:
    """The classes `keys` names, else every class of the table, one per line in table order,
    as its key and its tags (DESIGN_exercise_table.md §7)."""
    return "\n".join(vocabulary.model_line(key) for key in keys or vocabulary.keys())


def keys_in(text: str) -> List[str]:
    """The keys of the table that `text` names, alone or in a chain, in table order: the
    short list of `workout adapt` and `workout tweak` (DESIGN_exercise_table.md §7)."""
    named = set(KEY_PATTERN.findall(text))
    return [key for key in vocabulary.keys() if key in named]


def _equipment_for(day: str, profile: Optional[Dict[str, Any]]) -> str:
    """What the athlete can reach on that weekday: the profile's two lists, which is all
    there is — equipment is not a constraint type (§9)."""
    profile = profile or {}
    general = profile.get("equipment") or []
    if isinstance(general, str):
        general = [general]
    schedule = profile.get("weekly_schedule") or {}
    weekday = f"{date.fromisoformat(day):%A}"
    entry = next(
        (value for key, value in schedule.items() if key.lower() == weekday.lower()), None
    )
    on_the_day = (entry or {}).get("equipment", []) if isinstance(entry, dict) else []
    both = list(on_the_day) + [item for item in general if item not in on_the_day]
    return ", ".join(str(item) for item in both) if both else "not stated"


def constraints_for(day: str, constraints: Sequence[Dict[str, Any]]) -> str:
    """The prose of the constraints active that day — where "hotel gym, dumbbells only"
    would be written (§9). Ordered deterministically so `strength_checks` can compare it."""
    active = sorted(
        (c for c in constraints if c["start_date"] <= day <= c["end_date"]),
        key=lambda c: (c["start_date"], c["end_date"], c.get("title") or "",
                       c.get("description") or ""),
    )
    return "; ".join(
        f"{c['title']}" + (f" — {c['description']}" if c.get("description") else "")
        for c in active
    )


def _mesocycle_for(day: str, mesocycles: Dict[str, Any]) -> str:
    """Which mesocycle the day falls in, its span, which week of it the day is, and what the
    plan wants of strength in it, read from the plan's own table (§9,
    DESIGN_strength_season.md §4)."""
    meso = mesocycles.get(day)
    if not meso:
        return ""
    start = date.fromisoformat(meso["start_date"])
    end = date.fromisoformat(meso["end_date"])
    week = (date.fromisoformat(day) - start).days // 7 + 1
    total = (end - start).days // 7 + 1
    line = f"{meso['name']} ({meso['start_date']} to {meso['end_date']}), week {week} of {total}"
    words = STRENGTH_AIMS.get(meso.get("strength_aim"))
    if words:
        line += f", strength {words}"
    return line


def system_prompt(short_list: Sequence[str] = ()) -> str:
    """The strength planner's system prompt (§9): the full exercise list, or the `short_list`
    keys followed by `SHORT_LIST_NOTE` (DESIGN_exercise_table.md §7)."""
    exercises = _exercise_list(short_list)
    if short_list:
        exercises += f"\n\n{SHORT_LIST_NOTE}"
    return SYSTEM_PROMPT.format(
        science=_shipped_science(), guidelines=_athlete_science(),
        exercises=exercises, habit_after=config.strength_habit_after,
    )


def _session_block(
    session: Session, profile: Optional[Dict[str, Any]],
    constraints: Sequence[Dict[str, Any]], mesocycles: Dict[str, Any],
) -> str:
    duration = f"{session.duration} min" if session.duration else "duration not stated"
    # The weekday beside the date: a preference may tie a session to the weekend (§9).
    lines = [f"- {fmt_date(session.date)} ({duration}) \"{session.title}\""]
    ground = session.rewrite_ground
    if ground:
        lines.append(f"  {ground}")
    mesocycle = _mesocycle_for(session.date, mesocycles)
    if mesocycle:
        lines.append(f"  Mesocycle: {mesocycle}")
    lines.append(f"  Equipment that day: {_equipment_for(session.date, profile)}")
    active = constraints_for(session.date, constraints)
    if active:
        lines.append(f"  Constraints that day: {active}")
    if session.rows:
        lines.append("  Written now as:")
        for line in prescription.exercise_lines(session.rows, keys=True):
            lines.append(f"      {line}")
    lines.append("  Brief:")
    lines.extend(f"      {line}" for line in session.brief.splitlines())
    return "\n".join(lines)


def user_content(
    to_write: Sequence[Session], to_check: Sequence[Session], history_text: str,
    today: str, profile: Optional[Dict[str, Any]], constraints: Sequence[Dict[str, Any]],
    mesocycles: Dict[str, Any],
) -> str:
    parts = [f"Today's date is {today}."]
    preferences = preferences_text(profile)
    if preferences:
        parts.append(f"{PREFERENCES_HEADING}\n{preferences.strip()}")
    injuries = chronic_injuries_text(profile).strip()
    if injuries:
        parts.append(f"{INJURIES_HEADING}\n{injuries}")
    parts.append(history_text or "## STRENGTH HISTORY\nNo sets on record yet.")
    if to_write:
        parts.append(
            "## SESSIONS TO WRITE\n"
            "Write each of these in full.\n"
            + "\n\n".join(_session_block(s, profile, constraints, mesocycles) for s in to_write)
        )
    if to_check:
        parts.append(
            "## SESSIONS TO CHECK\n"
            "The athlete has already been shown these. Keep each unless the sets on record say "
            "a load\nshould move, a gym note asks for a load or exercise it does not hold yet or "
            "sets its\nbasis day apart as a one-off, the athlete has made a habit of doing "
            "something else, it\nsays to write it again, or its day's constraints changed in a "
            "way that affects it.\n"
            + "\n\n".join(_session_block(s, profile, constraints, mesocycles) for s in to_check)
        )
    return "\n\n".join(parts)
