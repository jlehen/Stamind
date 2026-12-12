# Design: Strength that knows the season

> **Written by Claude (Opus 5.5) on 2026-12-06**, from a brainstorm with the author in a
> Claude Code session, then compared with a design by Gemini and reviewed by Fable 5.2
> sub-agents (the git history of this file holds each pass). Built on 2026-12-06 as written.
> The author ruled choices 1–5, 9, 10 and 14 (§9); the others are Claude's or a reviewer's, made
> without asking, and are his to rule.

**Status:** Built, revision 3 · **Date:** 2026-12-06 · **Lives in:** `designs/`, imported from
`~/Stamind_scratchpad/DESIGN_strength_season_claude.md`

**Amended 2026-12-09:** §14 adds a fourth aim, the legs hold and the rest builds. Not built.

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
- **Hold** (also commonly called **maintenance**). The kilograms stay at what the athlete
  lifted, even after every working set reached the top of the range. The lifting keeps what
  was built.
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
the loads should climb as the athlete's lifts allow, "hold" (also commonly called
maintenance) when the lifting should keep the strength already built rather than add to it,
and "taper" when the loads should stay and the volume come down, to bring the athlete fresh
to an event. Decide from the athlete's own guidelines, the science guidelines and the goal.
Where the guidelines are silent: build far from the goal, hold while the endurance work is
hardest, taper only in a mesocycle that ends with an event.
```

The last sentence is choice 21: §1's general rule reaches no model otherwise, since no
shipped science file says anything on strength across a season.

**The response.** Each mesocycle gains one field, beside `deload_start`:

```
"strength_aim": "build", "hold" or "taper", as the TASK says
```

**A goal whose date is a training horizon.** The TASK already says, for such a goal, "Do NOT
plan a peak, taper, or race-day realization phase pinned to that date". It gains "and give no
mesocycle the strength_aim taper". Alpe du Zwift is a horizon, so its last mesocycle may hold
at most. The Silvesterlauf is an event, so its race week may taper.

**The mesocycle already under way.** The keep rule of "THE MESOCYCLE ALREADY UNDER WAY"
says to emit the kept mesocycle with "its name and its focus, all otherwise unchanged". It
becomes "its name, its focus and its strength aim (give it one if it has none), all otherwise
unchanged". The aim is already in the prompt: a mesocycle is offered for keeping only when
the plan it belongs to is shown as the previous plan, whose lines end with the aim
(`mesocycle_text`, §4). Without "give it one", a plan written before this design would leave
the mesocycle the athlete is in without an aim until it ends. A `plan feedback` note asking
for another aim wins, as every note does today ("You MUST address every note"). This is
asked of the model, not held in code as the started deload is
(`coach/service/planning.py::_keep_started_deload`): a changed aim rewrites nothing the
athlete has already done.

**The check, where the plan is saved.** `db/periodization.py::repair_mesocycle_contiguity`
already checks each mesocycle's deload (`_with_checked_deload`) and returns a note for each
drop, which `plan_apply` prints. A second check beside it strips and lower-cases the aim, and
keeps it when it is one of the three. Any other value is stored as NULL, with a note:
"Threshold / Alpe-Specific Durability: strength aim 'maintain' is not build, hold or taper;
left unstated." NULL reads as build,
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
The list gains a fourth: a different strength aim for a mesocycle (build, hold/maintenance
or taper).

## 4. Where the aim lives and who reads it

**The table.** One column on `mesocycles`, schema 32:

| Column | Type | Notes |
|---|---|---|
| `strength_aim` | TEXT | `build`, `hold` or `taper`: what the mesocycle's strength sessions are for. NULL when the plan did not say, read as `build`. Only `plan generate` writes it |

`types.py::Mesocycle` gains the field, and the INSERT of `db/periodization.py`, the only
writer of mesocycle rows, gains the column. `scripts/migrate_calendar_columns.py` adds a missing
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
A mesocycle whose strength holds is not a light one ("hold" is also commonly called strength
maintenance): write its strength days as usual, its deload apart.
In a mesocycle whose strength tapers, write the strength days shorter than the athlete's
usual ones.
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
HOW TO PROGRESS says what each aim does to the numbers. The aim is the plan's decision,
already made from the athlete's guidelines: a guideline about progressing in general does not
undo it." Without the last sentence, a guideline such as "add load when every set reaches the
top", which today outranks HOW TO PROGRESS, would beat a hold.

THE NOTES gains, for choice 10: "In a mesocycle whose strength holds, say so in one sentence:
'The plan holds your loads in this mesocycle.' In one whose strength tapers: 'The plan tapers
your strength before the event: a shorter session.'"

`strength/planner_prompt.py` stands at 498 lines, and these lines take it past 500. Its
second half, the checks a returned exercise passes, moves to `strength/planner_checks.py` at
the seam the file already marks ("# --- checking what comes back ---", line 358). The callers
import from `planner_checks.py` directly; nothing is re-exported. Three docstrings that say the
checks live in `planner_prompt.py` are updated: its own (lines 1–7), `strength/planner.py`'s
(lines 11–12) and the map in `strength/__init__.py` (line 13).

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
session ends with it: strength builds, holds or tapers. A line that says nothing, or no line,
builds.

**Strength builds.** Everything above applies as written.

**Strength holds.** Also commonly called "maintenance". The plan wants the strength already
built kept, not added to. The load holds at what the athlete lifted, even when every working
set reached the top of the range. Only the step is switched off. Every rule above that holds
or lowers a load applies as written. Where a rule adds a step, it adds none. A load the
athlete chose in the gym is still the new basis.

**Strength tapers.** The plan is bringing the athlete fresh to an event, and the week planner
writes the sessions shorter. Size each session to its duration as always, and leave the
accessories out first. The load holds at the load of the last day that was not light. A brief
that calls the day light takes a tenth off that load, not off the last taper day's. The
duration alone decides the sets.

**After a hold or a taper.** The first session where strength builds again follows the rules
above; a taper's sessions are light days.
```

**Code marks a taper light, not the model.** Every answer that carries rows for a session in
a mesocycle that tapers has all its rows marked light, whatever the answer said. A function
in `planner_checks.py` does it, called once from `planner.py::run` on the answers (§4). An
answer of "keep" carries no rows: the stored rows stand, marked or not (§8). Every path that
writes exercise rows goes through `run`: `workout generate`, `--strength-only`, `workout
adapt` and `workout tweak`. The mark is a fact the code knows, so it does not wait on the
model to repeat it.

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
rewrite the sessions already written. A step written before the mesocycle turned to hold may
stand: the hold starts from the load the athlete next lifts. `workout generate
--strength-only` applies it at once. A plan that makes a mesocycle taper reaches its
sessions through the week planner, which writes them shorter: a changed duration is already a
reason for the strength planner to write a session again (the third ground of §9 there). The
rep range does not change with the aim (§9, ruling 4).

## 6. What the athlete sees

- **The `plan generate` preview** prints `Strength: holds` beside each mesocycle's deload
  line (§3).
- **`plan show`** prints the same line under each mesocycle that has an aim.
- **The "Goals & plan" page.** `cli/render/plan_page.py::snapshot` adds the key `a` to each
  mesocycle it sends: its aim, or `build` when it has none (choice 6).
  `miniapp/plan_logic.js::planRows` carries it into the mesocycle's row, and
  `miniapp/plan.js` writes "🏋️ strength builds", "🏋️ strength holds" or "🏋️ strength
  tapers" under the mesocycle's name, for every mesocycle. 🏋️ already means strength in the
  app (the calendar's "🏋️ Open the gym log"); 💪 is taken by upper-body exercises
  (`strength/vocabulary.py::REGION_MARKS`). The key goes in the plan page's snapshot only:
  `meso_entry` also feeds the calendar page, which has no use for it.
- **The notes of a new session.** A session the strength planner writes in a mesocycle that
  holds or tapers says so in its notes, in one sentence: "The plan holds your loads in this
  mesocycle.", or in a taper "The plan tapers your strength before the event: a shorter
  session." THE NOTES asks for it (§4).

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
- Which exercises fill a session in each phase. That is the strength rotation design's
  subject (branch `worktree-strength-rotation`, not built). This design does not touch it.
- A session already written when its mesocycle turns to taper keeps its length and its sets
  until the week planner shortens it. The next time the strength planner weighs it on new
  grounds and returns its rows, code marks them light at whatever length, and the session is
  written again with the new answer's notes, even when its kilograms did not move. The next
  build resumes from the day before it, a step later at most.
- After a taper of two weeks or more, the week planner may write the next plan's first
  strength days short. The 15 days of activities it sets a duration from then hold only
  taper sessions, and nothing marks them. The `workout generate` preview shows the minutes.
- Setting an aim by hand. A wrong aim is refused at the `plan generate` preview, or corrected
  by a `plan feedback` note and the next `plan generate`.
- An athlete who does no strength training gets an aim anyway. The preview, `plan show`
  and the plan page print it, and it changes no session.
- The jump check is unchanged (choice 18). It reads the last day lifted, light or not; this
  design makes no day that trips it, since a taper holds the load and a light day takes a
  tenth off.
- `sm status` and the morning message show no aim. Nor does the web dashboard's plan page,
  as it shows no deload (DESIGN_deload_weeks.md §11).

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
   left is the session already written of §8.
8. The words: the column `strength_aim`, the values `build`, `hold`, `taper`, and the athlete
   reads "Strength: holds". "Maintenance" is also defined as alternative common vocabulary for
   `hold` in `progression.md` and the prompts, while the stored value stays `hold`.
9. The plan page shows every mesocycle's aim, build included, with 🏋️ before it (§6).
   Ruled by the author on 2026-12-06, replacing Claude's "hold and taper only, no emoji" and
   rejecting the pragmatic review's objection (drop the aim from the page). 🏋️ is Claude's
   pick within the ruling.
10. A new session in a mesocycle that holds or tapers says so in its notes, in one sentence.
    The first design review objected (say it in the mesocycle's first week only), then
    withdrew: a withheld step is a "keep", so the session is not rewritten, and the sentence
    must already be on it. The review dropped the example's second half, "lift what you lifted
    last week", which is wrong after a missed week. Ruled by the author on 2026-12-07, after
    the code review found the hold's sentence false on a taper day the brief calls light,
    whose load drops a tenth: a taper gets its own sentence, "The plan tapers your strength
    before the event: a shorter session."
11. Code marks a taper session light; the model is not trusted to.
12. A kept mesocycle under way keeps its aim, and one with none is given one. The review
    folded both into the keep rule (§3). A `plan feedback` note asking for another aim wins,
    as every note does, so a wrong first aim is not stuck until the mesocycle ends.
13. A session's head line in the history says "(light)", only on the activity that attempted
    the prescription when the watch split the day, and a light session is not the comparable
    session for a full one. Objection from the pragmatic review: move it to a change of its
    own. The kilograms are already safe without it: the per-exercise lines carry "(light)" and
    the load resumes from the last day that was not light. It guards only which session's
    content is copied, and CHOOSING THE EXERCISES already asks for one "of about the same
    length", with minutes and sets on each head line. It mends today's light weeks as much as
    a taper, which is why Gemini's jump-check fix was kept apart (choice 18). Without it, on the
    Monday after a deload, a 70-minute session may copy a 48-minute light one and get a set
    fewer per exercise, at the right kilograms; that can happen today. Not applied: the
    author rules.
14. The staleness verdict counts a changed strength aim as reshaping. Objection from the
    second design review: the verdict only sets the default of the question the athlete still
    answers (`cli/staleness.py::confirm_regenerate`), so this buys a default and costs a soft
    item in a strict rubric. The pragmatic review supports the objection. The author kept the
    choice on 2026-12-06.
15. A value other than the three is stored as NULL with a printed note.
16. The page key goes in the plan page's snapshot only.
17. `planner_prompt.py`'s output checks move to `planner_checks.py`, and `planner.py` gets
    calls and no logic, to stay at or under 500 lines.
18. The jump check after a light day stays as it is (§8). Gemini's fix, reading the last day
    that was not light as well, is not taken.
19. The web dashboard's plan page shows no aim (§8).
20. `plan_apply`'s note prefix becomes "Note: plan repaired —", and the preview prints
    `Strength: not stated` for a mesocycle with no aim (§3).
21. Added by the first design review: where the guidelines are silent, `plan generate`'s TASK
    says to build far from the goal, hold while the endurance work is hardest, and taper only
    in a mesocycle that ends with an event (§3). A coaching rule; the alternative is a line in
    `stamind/science/periodization.md`, where the deload's rule lives.

Two choices of the first draft fell with ruling 5: "in a taper, a brief that calls the day
light takes nothing more off", and the halving as a number shipped in `progression.md`.

## 10. Alternatives not taken

From a design by Gemini (`~/Stamind_scratchpad/DESIGN_strength_season_phase_gemini.md`): a
fourth aim ("ramp"), rep ranges that shift between mesocycles, the mesocycle's focus and the
goal's date in every session block, a "(deload week)" tag from the deload date, the aim
stored on every prescribed set and every check, the looser jump check, and a layoff read
from gaps between history dates.

## 11. Amendments to other documents

- **DESIGN_strength_tracking.md §9**, the paragraph on the mesocycle line: the line now ends
  with the plan's aim for strength; CHOOSING THE EXERCISES skips light sessions as models.
  **§10**, "The plan decides when a week is light": a sentence pointing at this design for
  the mesocycles that hold or taper.
- **DESIGN_deload_weeks.md §4.2**: `mesocycle_text` also ends with the aim. Its example note
  (line 178) takes the new prefix, "Note: plan repaired —".
- **DESIGN_plan_staleness.md §10**: the verdict's list gains the strength aim.
- **docs/ARCHITECTURE.md**: the `strength_aim` row of the `mesocycles` table, the `light` row
  of the exercise rows ("1 on every row of a light week's or a taper's session"),
  `planner_checks.py` in the module map, and the files of the "What a strength session
  prescribes" change recipe.

## 12. Build order

1. This design, in `designs/`, committed alone and read before any code. Done.
2. The `planner_prompt.py` split, with its three docstrings, on its own, behaviour unchanged.
3. The column, the INSERT, the migration entry, the plan's field, check and preview, the
   mesocycle under way, the staleness verdict, `mesocycle_text`, the week planner's two
   sentences, `plan diff` and the display, as one commit. The week planner's sentences come
   here, with `mesocycle_text`, so it never reads "Strength holds." without them.
4. The strength planner's line, TASK sentences and NOTES sentence, `progression.md`'s
   section, the taper's light mark and the "(light)" head line, as one commit.
   `WorkoutChange._write`'s docstring gains a clause: a light mark can differ under the
   same description (§8).
5. The amendments of §11, each inside the commit whose code it describes.

Steps 3 and 4 land the same day: alone, step 3 would show "Strength: holds" while the next
Monday still steps up.

## 13. Tests

A new `tests/test_strength_aim.py`, after `tests/test_deload_weeks.py`:

- A plan's `strength_aim` survives parsing and saving. A value other than the three is stored
  as NULL, and the note names it under "Note: plan repaired —".
- The preview prints `Strength: not stated` for a mesocycle with no aim or a dropped one.
- `mesocycle_text` ends with the aim, and with nothing when it is NULL.
- The strength planner's mesocycle line carries the aim.
- Every row of an answer for a session in a taper is marked light, whatever the answer's
  `light` says.
- A session's head line in the history says "(light)". On a day the watch split in two, only
  the attempt's head line does.
- `plan diff` names a changed aim.
- The plan page's snapshot carries `a` on every mesocycle, `build` for one with no aim.

`tests/test_prompt_gates.py` pins the week planner's strength region; its two new sentences
go in there. `test_db_lifecycle.py` already fails on an unbumped schema. Run the suite under
the memory cap (AGENTS.md).

Live, the operator's call: run the migration on both instances before landing, since
`plan generate` fails at the save on a missing column. Deploy Pages for the plan page. Then
`plan generate --force`. The preview prints the aims. After it is applied, `plan show` shows
them, and `workout generate --strength-only` previews a mesocycle that holds at the load
lifted, not a step above it.

## 14. Amendment: the legs hold, the rest builds

> **Written by Claude (Fable 5.2) on 2026-12-09**, from the author's ruling in a Claude Code
> session. **Not built.** Only the rule of §14.2 is the author's; every other choice is listed
> in §14.7 and is his to rule. Until this is built, §2 to §13 describe the code as it runs.

### 14.1 The problem

An aim covers the whole body. Many endurance athletes want something else in season: the legs
keep the strength they built, because the legs carry the sport and must stay fresh for it. The
upper body costs the sport nothing, so it goes on climbing. A cyclist, a runner or a ski
tourer in season all fit this.

The athlete's guidelines can say it. The plan cannot. A real week, in a mesocycle of summer
road riding:

- With the aim **hold**: on Monday 14 June 2027 the athlete bench-presses 8, 8 and 8 at 60 kg,
  the top of the 6–8 range. The next Monday is written at 60 kg again, and every Monday until
  the mesocycle ends. The upper body stands still for a season.
- With the aim **build**: the bench press goes to 62.5 kg, as wanted. But on Wednesday 16 June
  the athlete belt-squats 6, 6 and 6 at 140 kg, and the next Wednesday is written at 145 kg.
  The legs climb in the weeks the hardest rides need them fresh.

A sentence in the athlete's guidelines does not mend either case. The strength planner's TASK
says the aim "is the plan's decision" and that "a guideline about progressing in general does
not undo it" (§4). Under hold it is told to ignore "the upper body still progresses". Under
build it gets "the legs hold" from the guidelines and "strength builds" from the plan.

### 14.2 The rule

**A fourth aim: the legs hold, the rest builds.** It is stored as `hold_legs`. A lower-body
exercise follows "Strength holds" of §5. Every other exercise follows "Strength builds". The
aim changes nothing else: not the rep ranges, not the number of sessions, not the sets.

In one sentence for the athlete: your leg loads stay where they are in this mesocycle, and
everything else still goes up when you earn it.

### 14.3 The words

Four places print an aim by adding an "s" to the stored value: `coach/formatting.py::
mesocycle_text`, `cli/common.py::strength_line`, `strength/planner_prompt.py::_mesocycle_for`
and `miniapp/plan.js`. `hold_legs` cannot be printed that way.
`db/periodization.py::STRENGTH_AIMS` becomes a mapping from each aim to its words:

| Aim | Words |
|---|---|
| `build` | builds |
| `hold` | holds |
| `hold_legs` | holds in the legs, builds elsewhere |
| `taper` | tapers |

The three Python readers (`mesocycle_text`, `_mesocycle_for` and `strength_line`) look up
`STRENGTH_AIMS.get(aim)` and treat a missing or unknown value as unstated: `strength_line`
returns `""`, `cli/plans/generate.py` prints `strength_line(m) or "Strength: not stated"`,
and `cli/plans/show.py` prints the line only when `strength_line(m)` is non-empty.

So the week planner reads "Strength holds in the legs, builds elsewhere.", the preview and
`plan show` print "Strength: holds in the legs, builds elsewhere", and the strength planner's
mesocycle line ends with "strength holds in the legs, builds elsewhere".

### 14.4 What changes, reader by reader

**`plan generate`.** The paragraph of §3 becomes:

```
For each mesocycle, say what its strength sessions are for, as strength_aim: "build" when
the loads should climb as the athlete's lifts allow, "hold" (also commonly called
maintenance) when the lifting should keep the strength already built rather than add to it,
"hold_legs" when only the legs should keep what was built while the upper body and the core
go on climbing, and "taper" when the loads should stay and the volume come down, to bring the
athlete fresh to an event. Decide from the athlete's own guidelines, the science guidelines
and the goal. Give "hold_legs" only where the athlete's guidelines or feedback keep the legs
and let the rest progress. Where the guidelines are silent: build far from the goal, hold
while the endurance work is hardest, taper only in a mesocycle that ends with an event.
```

The response format lists the four values. The staleness verdict's fourth item becomes "a
different strength aim for a mesocycle (build, hold/maintenance, hold in the legs while the
rest builds, or taper)".

**The check.** `repair_mesocycle_contiguity` keeps `hold_legs`. The note for any other value
names the four, written from the mapping.

**The week planner.** Its sentence of §4 becomes: "A mesocycle whose strength holds, in the
whole body or in the legs only, is not a light one ("hold" is also commonly called strength
maintenance): write its strength days as usual, its deload apart."

**The strength planner.** In `progression.md`, the opening of "Build, hold or taper" lists all
four endings (`strength builds`, `holds`, `holds in the legs, builds elsewhere` or `tapers`),
and a paragraph joins after "Strength holds.":

```
**Strength holds in the legs, builds elsewhere.** A lower-body exercise — movement pattern
squat, hinge or single_leg, or a lower-body accessory — follows Strength holds. Every other
exercise (upper body and core) follows Strength builds. A chain with a lower-body movement in
it holds.
```

THE NOTES becomes: "In a mesocycle whose strength holds in the whole body, say so in one
sentence: 'The plan holds your loads in this mesocycle.' In one whose strength holds in the
legs only: 'The plan holds your leg loads in this mesocycle while the rest still climbs.' In
one whose strength tapers: 'The plan tapers your strength before the event: a shorter
session.'"

**The plan page.** `cli/render/plan_page.py::snapshot` stays unchanged: its key `a` keeps
carrying the stored aim (`build`, `hold`, `hold_legs` or `taper`). `miniapp/plan_logic.js`
maps `a` to the words of §14.3 through a four-entry lookup table (omitting unknown or missing
values), and `miniapp/plan.js` prints `"🏋️ strength "` plus those words without adding `"s"`.

**No schema change.** The column is TEXT and holds the new value as it is. No migration.

### 14.5 The same week, after the change

`plan generate` reads, in the athlete's guidelines, "In a Maintenance phase, lower-body loads
hold. Upper-body loads keep following double progression." It gives the summer mesocycle the
aim `hold_legs`. The preview prints "Strength: holds in the legs, builds elsewhere", and the
athlete accepts it.

Monday 14 June: bench press 8, 8 and 8 at 60 kg. Monday 21 June is written at 62.5 kg.
Wednesday 16 June: belt squat 6, 6 and 6 at 140 kg. Wednesday 23 June is written at 140 kg.
Its notes say "The plan holds your leg loads in this mesocycle while the rest still climbs."
On 23 June the athlete feels strong and takes 145 kg anyway. The next Wednesday starts from
145 kg, as under any hold.

The second athlete's plan is untouched: her guidelines do not keep the legs apart, so
`plan generate` never gives her this aim.

### 14.6 Not handled

- The mirror, where the upper body holds and the legs build. No athlete here asks for it.
- A taper for part of the body. A taper covers the whole session.
- How many leg sessions or leg sets a week such a mesocycle has. The athlete's guidelines say
  it and the week planner writes it into the brief, as today.
- `plan diff` prints the stored value: "strength_aim: build => hold_legs".

### 14.7 Choices

Ruled by the author on 2026-12-09:

1. In a phase his guidelines call Maintenance, the lower body holds and the upper body builds.
   A plain hold for the whole body was offered and refused.

Made by Claude without asking:

2. A fourth value of the one field, not a second field. Two fields, one for the legs and one
   for the rest, give nine pairs, and most of them mean nothing.
3. The stored value is `hold_legs`, and the athlete reads "holds in the legs, builds
   elsewhere".
4. The core builds. Only lower-body exercises hold.
5. A chain holds when any of its movements is a lower-body one.
6. `plan generate` gives this aim only where the athlete's guidelines or feedback keep the legs
   apart. The rule for silent guidelines stays "hold while the endurance work is hardest". The
   other way, making this aim the default in season, would change the second athlete's plan
   with no word from her.
7. "Maintenance" stays the other name of `hold` alone. A guideline that means the legs only
   has to say so.
8. `progression.md` names the three lower-body movement patterns (`squat`, `hinge`,
   `single_leg`) and lower-body accessories in plain prose. Accessories and exercises with no
   pattern already hold under `## Accessories` in `progression.md`, and `vocabulary.py`'s
   lower-body patterns are static anatomy, so generating lists from code or tagging all 1,528
   lines of EXERCISES STAMIND KNOWS is unnecessary.
9. No code checks that a held load did not step, as none checks it under hold today.
10. The plan page's key `a` stays the stored aim value, and `miniapp/plan_logic.js` holds a
    four-entry lookup table to the display words. Changing `a` on the wire breaks
    compatibility between GitHub Pages and `vm` (producing `"strength buildss"` in one deploy
    order and `"strength hold"` on stale keyboard buttons or bucket files in the other).
    Duplicating four short strings avoids breaking existing plans on deploy or forcing a
    refresh.

### 14.8 Alternative not taken

No new aim: let the athlete's guidelines narrow a hold, by a TASK sentence such as "the
athlete's guidelines may say a hold covers part of the body". It needs no new value. It is not
taken for two reasons. The preview, `plan show` and the plan page would print "Strength:
holds" over a mesocycle whose bench press climbs. And each strength planner call would read
the guidelines again to decide what the hold covers, which is the guessing that ruling 1 of §9
refused.

### 14.9 Build order and tests

One commit, since nothing here can land in halves:

1. The mapping of §14.3, its three Python readers, and the two `strength_line` callers
   (`cli/plans/generate.py`, `cli/plans/show.py`).
2. The `plan generate` paragraph, the response format, the staleness verdict and the check.
3. The week planner's sentence.
4. `progression.md`'s opening and paragraph, and the NOTES sentences.
5. `miniapp/plan_logic.js` and `miniapp/plan.js`.
6. §2 to §6 of this document, both mentions in `docs/ARCHITECTURE.md` (the Change Recipes
   table and the `mesocycles.strength_aim` row), and the comments that still say three aims.
   This section then shrinks to its choices.

Tests:

- In `tests/test_strength_aim.py`: `hold_legs` survives the check, the updated repair-note
  test checks that another value names the four, and `mesocycle_text`, `strength_line` and the
  strength planner's mesocycle line print the words of §14.3 for each of the four.
- In `tests/test_prompt_gates.py`: update `STRENGTH_HOLD_IS_NOT_LIGHT` for the week planner's
  sentence.
- In `miniapp/tests/plan.test.mjs`: all four aims map to the words of §14.3.

Live, the operator's call: push, pull on `vm` and restart both bots, then — once GitHub Pages
has deployed — run `plan generate` where the guidelines ask for the new aim.
