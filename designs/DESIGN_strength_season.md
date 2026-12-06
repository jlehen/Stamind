# Design: Strength that knows the season

> **Written by Claude (Opus 5.5) on 2026-12-06**, from a brainstorm with the author in a
> Claude Code session. Revised twice the same day: after a Fable 5.2 sub-agent compared it
> with `DESIGN_strength_season_phase_gemini.md` (revision 2), and after a second Fable 5.2
> sub-agent checked `strength_season_gemini_catches.md` against revision 2 (revision 3). §10
> lists what came from each. Not built. The author ruled five choices (§9); the others are
> Claude's, made without asking, and are his to rule.

**Status:** Draft, revision 3 · **Date:** 2026-12-06 · **Lives in:** `designs/`, imported from
`~/Stamind_scratchpad/DESIGN_strength_season_claude.md`

The **strength planner** is the model call that writes a strength session's exercises, sets,
reps and kilograms, under the brief the week planner wrote for the day
(DESIGN_strength_tracking.md §9). A **brief** is the week planner's description of a strength
day: what the session is for, with no exercise, set, rep or load. A **light** session is one
the strength planner wrote as a light week's: its rows carry the `light` mark, and the next
session never steps up from it (`stamind/strength/history.py`).

This design makes the plan say, for each mesocycle, whether strength **builds**, **holds** or
**tapers**. The strength planner reads it as a fact and moves the kilograms accordingly.

## 1. The problem

The strength planner follows one progression rule, in `stamind/strength/progression.md`.
Each exercise keeps one rep range. In the session after every working set reached the top of
that range, the load goes up one step. The rule is the same in every mesocycle of the plan.
Only a light week changes the numbers, and only because the week planner wrote "light" into
the day's brief.

So the kilograms climb right up to a goal. A real week:

It is Monday 30 November. The last mesocycle before Alpe du Zwift (22 December) opens:
"Threshold / Alpe-Specific Durability". The belt squat is written at 140 kg. The athlete
lifts 150 kg for 3×6, the top of the 4–6 range. The sets are read the next morning, and
Monday 7 December is written at 155 kg: one step up from the load lifted, three weeks before
the goal.

The strength planner is told, for each date, the mesocycle's name, its dates and which week
of it the date is (`strength/planner_prompt.py::_mesocycle_for`). It is not shown the
mesocycle's focus, and the focus would not help. The Alpe mesocycle's focus says "strength
stays 2/week in every week including the last, per the athlete's standing year-round
longevity priority". That says how often to lift. It does not say whether the loads should
climb. Nothing in the plan says that today.

The general rule, for any athlete who lifts beside an endurance sport: strength is built in
the months before the season, kept during it, and cut back just before an event. The second
athlete of the household races the Zürcher Silvesterlauf on Sunday 13 December. Her plan's
race-week mesocycle already asks, in its focus, for "one short weekday circuit … at a lighter
load, about 10–15 min", and "no weekend circuit B this week". That works only because the
focus happens to say it and the week planner copies it into the brief. No fact in the plan
says her strength tapers, and nothing marks her race-week circuit so that her first circuit
after the race does not step up from it.

## 2. The rule

**The plan says what each mesocycle's strength is for. The brief says how hard each day is.
`progression.md` says what each of the two does to the numbers.**

The split matters. On Monday 23 November the plan had a deload, and the week planner turned
the day back into a heavy session: the athlete had been ill, and the loading weeks before the
deload never happened. The character of a day must stay the brief's. The plan's new fact
decides whether a load may step up, and in a taper it marks every session light.

The three aims:

- **Build.** The kilograms climb as the lifts allow. This is today's rule, unchanged.
- **Hold.** The kilograms stay at what the athlete lifted, even after every working set
  reached the top of the range. The lifting keeps what was built.
- **Taper.** The sessions get shorter. The kilograms stay at what the athlete lifted, unless
  the brief calls the day light. Every session is marked light, so nothing steps up from it
  after the event.

In one sentence for the athlete: in a taper, your sessions get shorter, your kilograms stay,
and nothing steps up until after the event.

## 3. How `plan generate` sets the aim

**The task.** `coach/engine/planning.py` gets one paragraph in the TASK, after the deload
paragraph:

```
For each mesocycle, say what its strength sessions are for, as strength_aim: "build" when
the loads should climb as the athlete's lifts allow, "hold" when the lifting should keep the
strength already built rather than add to it, and "taper" when the loads should stay and the
volume come down, to bring the athlete fresh to an event. Decide from the athlete's own
guidelines, the science guidelines and the goal.
```

**The response.** Each mesocycle gains one field, beside `deload_start`:

```
"strength_aim": "build", "hold" or "taper", as the TASK says
```

**A goal whose date is a training horizon.** The TASK already says, for such a goal, "Do NOT
plan a peak, taper, or race-day realization phase pinned to that date". It gains "and give no
mesocycle the strength_aim taper". Alpe du Zwift is a horizon, so its last mesocycle may hold
at most. The Silvesterlauf is an event, so its race week may taper.

**The mesocycle already under way.** "THE MESOCYCLE ALREADY UNDER WAY" shows the kept
mesocycle's aim on a line of its own, `Strength: holds`, or `Strength: none` when it has
none. The rule follows the deload's: a kept mesocycle that has an aim keeps it, and one that
has none is given one. Without that, a plan written before this design would leave the
mesocycle the athlete is in without an aim until it ends.

**The check, where the plan is saved.** `db/periodization.py::repair_mesocycle_contiguity`
already checks each mesocycle's deload (`_with_checked_deload`) and returns a note for each
drop, which `plan_apply` prints. A second check beside it keeps the aim when it is one of the
three. Any other value is stored as NULL, with a note: "Threshold / Alpe-Specific Durability:
strength aim 'maintain' is not build, hold or taper; left unstated." NULL reads as build,
which is today's behaviour. `plan_apply` prints every note after "Note: mesocycle dates
repaired —" (`coach/service/planning.py:326`), which would misname a note about an aim. The
prefix becomes "Note: plan repaired —".

**The preview.** `cli/plans/generate.py` prints each mesocycle's deload line under its head
before the athlete accepts the plan. It prints `Strength: holds` beside it, so a wrong aim
can be refused before it is saved. A mesocycle the plan gave no aim, or one the check will
drop, prints `Strength: not stated`, the way a mesocycle with no deload prints
`Deload: none`. The note itself only prints once the plan is accepted, so this line is the
athlete's one sight of it beforehand.

**The staleness verdict.** When one of the plan's inputs changes, the athlete's science
documents among them, a small model call decides whether the plan would come out different
(`coach/engine/planning.py::_plan_reshape_verdict`). It counts "exactly three things": the
mesocycle structure, the phase order and the volume ramp. So an edit to a science file that
says "keep strength through the race season" gets "keep the plan", and the aims never change.
The list gains a fourth: a different strength aim for a mesocycle.

## 4. Where the aim lives and who reads it

**The table.** One column on `mesocycles`, schema 32:

| Column | Type | Notes |
|---|---|---|
| `strength_aim` | TEXT | `build`, `hold` or `taper`: what the mesocycle's strength sessions are for. NULL when the plan did not say, read as `build`. Only `plan generate` writes it |

`types.py::Mesocycle` gains the field. `scripts/migrate_calendar_columns.py` adds a missing
column and skips one already there, so `("mesocycles", "strength_aim")` joins its `COLUMNS`
list and the script runs once on each of the two instances.

**Every prompt that lists the plan.** They all write a mesocycle through
`coach/formatting.py::mesocycle_text`. The line ends with `Strength holds.` (or `builds.` or
`tapers.`) after the deload sentence, and with nothing when the aim is NULL. So the week
planner sees it beside the focus, and the next `plan generate` sees it in the previous plan.

**The week planner.** Its instruction for a strength day (`coach/engine/sessions.py::
_STRENGTH_BRIEF_TASK`) already says "When the week is a light one, say so in the brief". Read
beside "Strength holds.", that invites it to call every week of a hold light, which would take
a tenth off every week. It gains two sentences:

```
A mesocycle whose strength holds is not a light one: write its strength days as usual. In a
mesocycle whose strength tapers, write the strength days shorter than the athlete's own.
```

How much shorter is the athlete's guidelines' to say, or the week planner's judgment. No
number is shipped.

**The strength planner.** The mesocycle line of each session gains the aim:

```
  Mesocycle: Threshold / Alpe-Specific Durability (2026-11-30 to 2026-12-22), week 2 of 4,
  strength holds
```

The TASK's sentence about the mesocycle ("The mesocycle names the phase of the plan the
session falls in…") gains: "It ends with what the plan wants of strength in that mesocycle;
HOW TO PROGRESS says what each aim does to the numbers."

`strength/planner_prompt.py` stands at 498 lines, and these lines take it past 500. Its
second half, the checks a returned exercise passes, moves to `strength/planner_checks.py` at
the seam the file already marks ("# --- checking what comes back ---", line 358). The callers
import from `planner_checks.py` directly; nothing is re-exported. Two docstrings that say the
checks live in `planner_prompt.py` are updated: `strength/planner.py`'s (lines 11–12) and the
map in `strength/__init__.py` (line 13).

`strength/planner.py` stands at 496 lines, and this design adds to it too. It must stay at or
under 500, so it gets calls and no logic. The taper's light mark is the case in point (§5):
the answers are turned into rows in `planner.py::_ask`, which is not given the mesocycles,
while `planner.py::run` already looks each date's mesocycle up. So the marking is a function
in `planner_checks.py`, and `run` calls it once on the answers, with the mesocycles it holds.

**`plan diff`.** `plan_versions.py` compares `phase` and `deload_start` per mesocycle. It
compares `strength_aim` too, so a new plan that turns a mesocycle from build to hold says so.

## 5. What the strength planner does with it

`stamind/strength/progression.md` gains a section after "A light week":

```
## Build, hold or taper

The plan says what each mesocycle's strength sessions are for. The "Mesocycle:" line of each
session ends with it: strength builds, holds or tapers. A line that says nothing builds.

**Strength builds.** Everything above applies as written.

**Strength holds.** The plan wants the strength already built kept, not added to. The load
holds at what the athlete lifted, even when every working set reached the top of the range.
Everything else above still applies: a working set under the range holds the load, a second
such day in a row takes a step off, a light week takes a tenth off and one set, and a load the
athlete chose in the gym is the new basis.

**Strength tapers.** The plan is bringing the athlete fresh to an event, and the week planner
writes the sessions shorter. Size each session to its duration as always, and leave the
accessories out first. The load holds at what the athlete lifted. A brief that calls the day
light still gets the light week's tenth off.

**After a hold or a taper.** The first session in a mesocycle where strength builds again
resumes like the week after a light week: from the last day that was not light, at that day's
load, plus a step if that day's working sets all reached the top of the range.
```

**Code marks a taper light, not the model.** Once the strength planner's answers are turned
into rows, every row of a session in a mesocycle that tapers is marked light, whatever the
answer said. A function in `planner_checks.py` does it, called once from `planner.py::run`
(§4). The mark is a fact the code knows, so it does not wait on the model to repeat it.

**Why a taper is marked light.** The mark already means "do not step up from this day": the
strength history shows an exercise's last three days that were not light, plus every light
day since (`strength/history.py`). A taper session is short, so its few sets reach the top of
the range more easily than a full session's. Marked light, it is never the day the next build
steps up from.

**A light session is not the comparable session.** The strength planner writes each session
from the most comparable session the athlete did (DESIGN_strength_tracking.md §9): its
exercises, its order and its set counts. After a taper, the newest sessions as done are short
ones. Today the head line of a session as done never says it was light
(`history.py::_session_head`); only the per-exercise lines do. The head line gains "(light)"
when the activity was the attempt at a light session. On a day the watch split into two
activities, only the one that attempted the prescription carries it: the one the "(not
prescribed)" marks already go on (`history.py::_session_lines`, `marked`). The other activity
of that day was not the light session. `SESSIONS_HEADING`, which explains each mark of that
section, gains a sentence: "\"(light)\" marks a session written as a light one, short on
purpose." CHOOSING THE EXERCISES gains: "A light session is not the comparable session for
one that is not light." This also mends today's light weeks, whose short sessions can be
copied the same way.

**What does not change.** Kept sessions still change on new evidence only
(DESIGN_strength_tracking.md §9). A plan that turns a mesocycle from build to hold does not
rewrite the sessions already written: the first check after the athlete lifts applies the
hold. A plan that makes a mesocycle taper reaches its sessions through the week planner,
which writes them shorter: a changed duration is already a reason for the strength planner
to write a session again (the third ground of §9 there). The rep range does not change with
the aim (§9, ruling 4).

## 6. What the athlete sees

- **The `plan generate` preview** prints `Strength: holds` beside each mesocycle's deload
  line (§3).
- **`plan show`** prints the same line under each mesocycle that has an aim.
- **The "Goals & plan" page.** `cli/render/plan_page.py::snapshot` adds the key `a` to each
  mesocycle it sends, and `miniapp/plan.js` writes "strength holds" or "strength tapers"
  under the mesocycle's name. The key goes in the plan page's snapshot only: `meso_entry` also
  feeds the calendar page, which has no use for it. A mesocycle that builds shows nothing,
  since building is what the athlete expects. No emoji: 💪 already marks upper-body exercises
  (`strength/vocabulary.py::REGION_MARKS`).
- **The notes of a new session.** A session the strength planner writes in a mesocycle that
  holds or tapers says so in its notes, in one sentence: "The plan holds your loads in this
  mesocycle: lift what you lifted last week."

## 7. The same weeks, after the change

Say this design had been built, and `plan generate` run on Sunday 29 November had given the
Alpe mesocycle the aim hold. On Monday 30 November the athlete lifts 150 kg for 3×6 on the
belt squat. The sets are read the next morning. The strength planner weighs Monday 7 December
with "strength holds" on its mesocycle line, and writes 150 kg: the load lifted, and no step.
On 7 December the athlete feels strong and takes 155 kg anyway. The next session starts from
155 kg.

Whether this athlete's plan would say hold there is `plan generate`'s call. His own
guidelines call strength "a year-round priority", and it may well say build. The example
shows what hold does, not what his plan should say.

The second athlete's plan says "Race Week Taper & Race" (7 to 13 December) tapers. The week
planner writes Wednesday 9 December as a 12-minute circuit, and the brief says "lighter
load", as her focus asks. Her 5 December circuit was written as 23 sets in 20 minutes. The
strength planner sizes the 9 December circuit to 12 minutes from how many sets she fits in
that time, and leaves the accessories out first. The brief calls the day light, so the
light week's tenth comes off, rounded to the bells she has. Code marks every row light. Her
plan ends with the race. When her next plan's first mesocycle builds, her first circuit
starts from her last circuit that was not light, not from the short one of 9 December.

## 8. Not handled

- An athlete who starts lifting inside a mesocycle that holds stays at the starting load
  until a mesocycle that builds. A plan for an athlete new to lifting would normally build.
- A comeback after a layoff keeps today's handling: the brief says "light re-entry", and the
  existing rules hold or lower the load.
- Which exercises fill a session in each phase. That is the strength rotation design's
  subject (branch `worktree-strength-rotation`, not built). This design does not touch it.
- A kept session inside the committed days, whose duration the week planner keeps, when its
  mesocycle turns to taper. It keeps its length and its sets, and is not marked light. The
  athlete has planned around it (DESIGN_plan_change_continuity.md).
- Setting an aim by hand. A wrong aim is refused at the `plan generate` preview, or corrected
  by a `plan feedback` note and the next `plan generate`.
- A light or taper day the athlete lifts at under two thirds of their usual load, by their
  own choice. The jump check refuses a load more than half again, and more than 2 kg, above
  the last one lifted (DESIGN_strength_tracking.md §9). It reads the last day lifted, light
  or not, so the next session is held at that load until the athlete lifts more. This design
  makes no such day: a taper holds the load, and a light day takes a tenth off. The live data
  has three, all the first athlete's choice: the farmer's carry from 72 to 36 kg on a light
  21 September, the Russian twist from 35 to 20 kg on a light 24 September, and the cable flye
  from 60 to 20 kg on the deload of 2 November. Gemini's fix, the jump check also reading the
  last day that was not light, would be a change to today's light weeks, apart from this
  design.
- The web dashboard's plan page shows no aim, as it shows no deload: DESIGN_deload_weeks.md
  §11 kept it out when it made the deload visible everywhere else.

## 9. Choices

Ruled by the author on 2026-12-06:

1. The plan states the aim, as a field per mesocycle. Rejected: the strength planner reading
   the mesocycle's focus and guessing, and code working out the phase from the goal's date.
2. Three aims: build, hold and taper. Confirmed again after the review called taper thin.
3. In a mesocycle that holds, the load holds even when every working set reaches the top.
4. The rep range does not change with the aim. It changes only when the brief or the
   athlete's guidelines ask for it, as today.
5. In a taper, the week planner's shorter duration sizes each session, the load holds unless
   the brief calls the day light, and every session is marked light. This replaces the first
   draft's "half the working sets", which sized one session with two numbers and overrode a
   brief that asked for a lighter load.

Made by Claude without asking:

6. NULL reads as build. No backfill: the next `plan generate` writes the aims, and until then
   every instance behaves as today.
7. A change of aim is not a new reason to rewrite a kept session (§5, "What does not
   change"). The review proposed reusing the profile-edit path instead: bump the strength
   history when an aim changes, and give every weighed session a "write it again" line. Not
   taken, because a hold is applied at the next lift, and a taper reaches the sessions through
   their shorter duration, which already makes the strength planner write them again. The gap
   left is the committed-days case of §8.
8. The words: the column `strength_aim`, the values `build`, `hold`, `taper`, and the athlete
   reads "Strength: holds".
9. The plan page shows hold and taper in words, not build, and no emoji.
10. A new session in a mesocycle that holds or tapers says so in its notes, in one sentence.
11. Code marks a taper session light; the model is not trusted to.
12. A kept mesocycle under way keeps its aim, and one with none is given one.
13. A session's head line in the history says "(light)", only on the activity that attempted
    the prescription when the watch split the day, and a light session is not the comparable
    session for a full one.
14. The staleness verdict counts a changed strength aim as reshaping.
15. A value other than the three is stored as NULL with a printed note.
16. The page key goes in the plan page's snapshot only.
17. `planner_prompt.py`'s output checks move to `planner_checks.py`, and `planner.py` gets
    calls and no logic, to stay at or under 500 lines.
18. The jump check after a light day stays as it is (§8). Gemini's fix, reading the last day
    that was not light as well, is not taken.
19. The web dashboard's plan page shows no aim (§8).
20. `plan_apply`'s note prefix becomes "Note: plan repaired —", and the preview prints
    `Strength: not stated` for a mesocycle with no aim (§3).

Two choices of the first draft fell with ruling 5: "in a taper, a brief that calls the day
light takes nothing more off", and the halving as a number shipped in `progression.md`.

## 10. What came from where

From the Gemini design (`DESIGN_strength_season_phase_gemini.md`), as the review recommended:
the check with a note where the plan is saved (§3), the aim in the `plan generate` preview
(§3), the page key in the plan page's snapshot only (§6), the `planner_checks.py` split (§4),
the `types.py` field (§4), and "(light)" on the history's session heads (§5).

From the review, gaps both designs had: the mesocycle under way with no aim (§3), the
staleness verdict that cannot see a changed aim (§3), and the week planner reading hold as
light (§4). Its fourth gap, kept sessions after a change of aim, is choice 7. It also found
three wrong examples in the first draft, now gone: the hip thrust (lifted 3×5 at 170 kg, the
athlete's own load, not a step), the companion's race week (her focus already asks for a
lighter circuit), and a hold given to a mesocycle already under way.

Not taken from the Gemini design: a fourth aim ("ramp"), rep ranges that shift between
mesocycles, the mesocycle's focus and the goal's date in every session block, a "(deload
week)" tag from the deload date, the aim stored on every prescribed set and every check, the
looser jump check, and a layoff read from gaps between history dates.

Revision 3 comes from `strength_season_gemini_catches.md`, five catches taken from the
comparison, as a second Fable 5.2 review checked them against revision 2. Four were already
in revision 2. Taken from it: the split-day rule and the heading sentence for "(light)"
(§5). Turned down by the review, and written under §8 instead: the jump check reading the
last day that was not light (catch 2, whose story needs Gemini's taper, which ruling 5
excludes), and the aim on the web dashboard (catch 4). Found by the review itself: the note
prefix and the preview line for an aim not stated (§3), and `planner.py`'s room, where the
taper mark is called from, and the two docstrings (§4).

## 11. Amendments to other documents

- **DESIGN_strength_tracking.md §9**, the paragraph on the mesocycle line: the line now ends
  with the plan's aim for strength; CHOOSING THE EXERCISES skips light sessions as models.
  **§10**, "The plan decides when a week is light": a sentence pointing at this design for
  the mesocycles that hold or taper.
- **DESIGN_deload_weeks.md §4.2**: `mesocycle_text` also ends with the aim.
- **DESIGN_plan_staleness.md §10**: the verdict's list gains the strength aim.
- **docs/ARCHITECTURE.md**: the `strength_aim` row of the `mesocycles` table,
  `planner_checks.py` in the module map, and the files of the "What a strength session
  prescribes" change recipe.

## 12. Build order

1. This design, moved to `designs/`, committed alone, and read before any code.
2. The `planner_prompt.py` split, with its two docstrings, on its own, behaviour unchanged.
3. The column, the migration entry, the plan's field, check and preview, the mesocycle under
   way, the staleness verdict, `mesocycle_text`, `plan diff` and the display, as one commit.
4. The strength planner's line and TASK sentences, the week planner's two sentences,
   `progression.md`'s section, the taper's light mark and the "(light)" head line, as one
   commit.
5. The amendments of §11, each inside the commit whose code it describes.

## 13. Tests

A new `tests/test_strength_aim.py`, after `tests/test_deload_weeks.py`:

- A plan's `strength_aim` survives parsing and saving. A value other than the three is stored
  as NULL, and the note names it under "Note: plan repaired —".
- The preview prints `Strength: not stated` for a mesocycle with no aim or a dropped one.
- A kept mesocycle under way keeps its aim, and the prompt asks for one when it has none.
- `mesocycle_text` ends with the aim, and with nothing when it is NULL.
- The horizon paragraph forbids a taper.
- The strength planner's mesocycle line carries the aim.
- Every row of a session in a taper is marked light, whatever the answer's `light` says.
- A session's head line in the history says "(light)". On a day the watch split in two, only
  the attempt's head line does.
- `plan diff` names a changed aim.

`tests/test_prompt_gates.py` pins the week planner's strength region; its two new sentences
go in there. `test_db_lifecycle.py` already fails on an unbumped schema. Run the suite under
the memory cap (AGENTS.md).

Live, the operator's call: run the migration on both instances, then `plan generate
--force`. The preview prints the aims. After it is applied, `plan show` shows them, and
`workout generate --strength-only` previews a mesocycle that holds at the load lifted, not a
step above it.
