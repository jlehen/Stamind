# Build Design: Richer Strength Prescriptions

> **Temporary build doc.** Written to align and review this change in one place. Before landing on
> `main`, fold the final behaviour into the owning design docs and `docs/ARCHITECTURE.md` (§10
> below lists every place), then delete this file.

**Status:** Draft for review · **Date:** 2026-12-10 · **Branch:** `strength-prescriptions`

The **strength planner** is the model call that writes each strength session's exercises, sets,
reps and kilograms under the brief the week planner wrote (`DESIGN_strength_tracking.md` §9). A
**brief** is the week planner's prose for a strength day, with no exercise, set, rep or load. The
**gym logger** is the Telegram Mini App where the athlete ticks sets during a session
(`DESIGN_gym_logger.md`).

This change lets the strength planner faithfully generate structured strength workouts described
in an athlete's own `science/` files: following prescriptive templates and rep ranges over old
habits, honouring travel gym venues, prescribing timed holds (`s`) and distance carries (`m`),
attaching a short cue and effort target to each exercise, marking optional exercises so skipping
them carries no penalty, and showing the full session notes in a scrollable box on the gym logger.

## 1. The problem

Stamind's strength planner was first built for athletes whose `science/` files state broad
principles ("heavy, non-failure, 3+ reps in reserve") and leave exercise choice to habit. Many
athletes instead bring a structured strength manual: specific A/B templates, seasonal exercise
swaps, explicit rep ranges for accessories, timed isometric holds, distance carries, per-exercise
RIR and tempo cues, and optional ancillaries meant to be cut first when short on time.

Five gaps show up when the strength planner runs against such a file. The first and the last are
closed by one change (§3), so §2 counts four changes. Here is a real four-week `workout generate`
run from 2026-12-09 (run `7ead8c6a`, against `hybrid_season_plan.md`):

- **Habits and shipped accessory rules beat the athlete's template.** On Tuesday 5 January (Full
  Body B: Hinge + Vertical Upper), old sessions bled in. The strength planner added a seated cable
  row (Monday's horizontal pull, not in Full Body B), replaced suitcase carries with cable core
  presses even though suitcase carries were in history, and dropped the ski warm-up. On
  accessories and core it copied exact past rep counts (`3×7` leg curls, `2×10` calf raises,
  `3×10` ab wheel) instead of the file's rep ranges (`8–12`, `10–12`, `8–12`), because
  `stamind/strength/progression.md` tells it to repeat accessories at the reps last done.
- **Timed holds and distance carries have no unit.** `prescribed_sets` holds only `reps_low` and
  `reps_high`. On Monday 4 January the strength planner wrote `Squat: body weight wall squat
  2×30–45`, and on Tuesday 5 January `Plank: copenhagen plank 2×15/side`. Both look like reps in
  descriptions, in Google Calendar and on the gym logger, where the box is labelled `reps`.
- **Per-exercise instructions get crammed into notes and cut off.** Target RIR (`2–3 RIR`, `1–2
  RIR`), tempo (`3 s down`) and safety cues (`bent-knee only`) all land in one session-level
  `notes` string. `stamind/strength/logger.py` truncates `notes` at `300` characters
  (`NOTES_LIMIT = 300`). Tonight's notes ran 476 to 934 characters, so the gym logger cut off the
  split-squat tempo, wall-sit knee limit and Copenhagen plank meniscus warning mid-sentence.
- **Optional exercises cannot be marked optional.** Face pulls on Monday 4 January are marked
  "cut first if rushed" in the athlete's file. Without an optional flag, skipping them lowers the
  session's adherence share in `strength/comparison.py` (potentially turning `[DONE]` into
  `[PARTIAL]`) and puts them in `NOT DONE` in `strength/history.py`. After `strength.habit_after`
  skips (two by default) the habit rule drops them from future sessions.
- **Travel venues lose to weekday home equipment.** On Saturday 26 December (Annecy) and
  Wednesday 30 December (Paris), the Christmas constraint and the week planner's briefs both named
  gym visits. `planner_prompt.py::_equipment_for` still printed the athlete's normal Wed/Sat home
  kettlebells, so the strength planner generated home kettlebell sessions on both days and a gym
  session only on Monday 28 December.

## 2. The four changes

1. **Prompt precedence and travel equipment** (§3): when an athlete's `science/` guidelines define
   a session template, rep ranges or seasonal swaps, those govern over habits and over
   `progression.md`'s accessory default; a constraint or brief naming another venue overrides the
   usual weekday equipment list.
2. **Prescribed units (`reps`, `s`, `m`)** (§4): one `unit` column on `prescribed_sets`, printed
   everywhere prescriptions appear and shown on the gym logger cards with 5-unit steppers. Logged
   sets stay unchanged (`exercise_sets` and the log payload need no migration).
3. **Per-exercise `cue` and scrollable notes** (§5): one short `cue` column on `prescribed_sets`
   for effort target (RIR/feel) and execution cue, rendered on the exercise line and on each gym
   logger card. The gym button URL compresses with `zlib` (`#z=`) so `NOTES_LIMIT` can rise from
   300 to 800 characters and still fit Telegram's 9.9 KB keyboard limit (§5.5 gives the worst
   case), and `#head-notes` stays the same default height while scrolling.
4. **Optional exercises** (§6): one `optional` flag on `prescribed_sets`, shown on exercise lines
   and gym logger cards, excluded from the 80% `DONE` denominator in `comparison.py`, and excluded
   from `NOT DONE` in `history.py` so skipping them never becomes a refusal habit.

Warm-up drills (such as snap-downs and skater stick-and-holds) stay ordinary `prescribed_sets`
rows and tickable gym logger cards. Structured supersets (pair tags like `1A`/`1B`) are out of
scope and stay in session notes.

## 3. Prompt precedence, accessories and travel equipment

### 3.1 Guidelines over habits (`stamind/strength/planner_prompt.py`)

Today `CHOOSING THE EXERCISES` opens with:

> Write each session from the most comparable session under SESSIONS AS DONE: ... Take its
> exercises, their order, which ones were alternated and how many sets each got. Then change only
> what the brief, the duration, the day's equipment or HOW TO PROGRESS asks for.

That opening rule does not name the athlete's own guidelines. They come in only further down the
section: for rests, where a habit disagrees with them, and when there are no sets on record.

**New rule at the top of `CHOOSING THE EXERCISES`:**

- When the athlete's own guidelines (`ATHLETE-PROVIDED SPORTS SCIENCE GUIDELINES`) specify a
  session's structure — which exercises or movement slots belong in it, their order, set counts,
  rep ranges or seasonal swaps for that session type or phase — follow those guidelines first. Use
  `SESSIONS AS DONE` to pick the athlete's preferred exercise inside an option list (for example,
  belt squat from "back squat, belt squat, or leg press"), to size warm-up ramps, and to set loads
  from history.
- Where the athlete's own guidelines are silent on the session's template, write the session from
  the most comparable session under `SESSIONS AS DONE`, as today.
- Keep the existing precedence sentence: where a habit and the athlete's own guidelines disagree,
  the guidelines win.

One sentence of `TASK` would now contradict the new rule and is reworded: "The athlete's habits
decide the rest (CHOOSING THE EXERCISES)." becomes "The athlete's guidelines, then their habits,
decide the rest (CHOOSING THE EXERCISES)."

### 3.2 Accessories rep ranges (`stamind/strength/progression.md`)

`Accessories` today says: "Write them at the reps and the load the athlete last did them at."

Add: "When the athlete's own guidelines give a rep range for an accessory or core exercise, write
that range instead of repeating the exact reps last done. Keep the load last lifted, or step down
when moving from a lower rep count to a clearly higher range."

Under `Double progression`, add one sentence, because the history prints what was prescribed with
its unit and what the gym logger recorded without one (§8): "The history shows a hold or a carry
the athlete did as a bare number: `prescribed 2×30–45s: 2×45` is two holds of 45 seconds."

### 3.3 Travel venues and constraints (`stamind/strength/planner_prompt.py`)

Keep the session block label `Equipment that day:` unchanged so existing prompt layouts stay
familiar, and add one explicit rule in `TASK`:

- `Equipment that day` lists the athlete's usual gear for that weekday from the profile. When an
  active constraint on that day or the session's brief names a different venue or setup (such as a
  gym visit while travelling, or a hotel gym with dumbbells only), that overrides the usual
  weekday list.

No new config key or constraint column is added.

## 4. Prescribed units (`reps`, `s`, `m`)

### 4.1 Storage and schema

Add one nullable column to `prescribed_sets` (schema 34, `stamind/db/schema.py`):

| Column | Type | Notes |
|---|---|---|
| `unit` | `TEXT` | `NULL` (or `'reps'` in input) for ordinary reps; `'s'` for seconds; `'m'` for metres. |

Existing rows carry `NULL` and read as reps, so no backfill is needed. `db/workouts.py` uses
`SELECT *`, so reading a session picks the column up with no change.

`db/workout_change.py` is different: `prescribed_sets()` and `_write_prescribed()` name their
columns today. Both gain `unit`, and `cue` (§5.1) and `optional` (§6.1) with it. Then `workout
rollback`, `plan rollback` and a revision that continues a session carry all three. A column
forgotten there is dropped silently on the next rollback or re-save.

`_write_prescribed` reads the three with `row.get(...)`: a proposal or a typed session saved in
the queue before the deploy holds rows without them. `unit` and `cue` go in as read, like
`load_kg`. `optional` goes in as `light` does today (`1 if row.get("optional") else 0`): the
column is `NOT NULL`, and a missing key would otherwise insert `NULL` and fail the save.

### 4.2 Strength planner and `strength write`

- **`planner_prompt.py` (`RESPONSE FORMAT` and `TASK`):** add optional `"unit": "s" | "m"` on
  each exercise entry (omit for ordinary reps). State: for a timed hold (such as a wall sit or
  plank) set `"unit": "s"` and put the seconds in `reps_low`/`reps_high`; for a distance carry
  (such as a suitcase carry) set `"unit": "m"` and put the metres there.
- **`planner_checks.py::clean_exercise`:** keep `unit` when, stripped and lower-cased, it is `s`
  or `m`. Anything else is stored as `NULL` and reads as reps, rather than dropping the whole
  exercise. Both prompts offer exactly `"s"` and `"m"`, so there is no table of other spellings.
- **`planner_checks.py::same_rows`:** include `row.get("unit") or None` in the comparison tuple, so
  switching a row from reps to `s` or `m` counts as a real change.
- **`cli/strength_write.py` (`READ_PROMPT`):** replace the note telling the model to drop units on
  `"3x45 s"` / `"3x40 m"` with `"unit": "s" | "m"` (omitted for reps), so typed and pasted
  sessions keep their units too.

### 4.3 Text rendering (`stamind/strength/prescription.py`)

`spec(rows)` appends the unit (`"s"` or `"m"`, `""` for reps) directly after the count or range,
before `/side`:

- Reps: `3×4–6 @ 140`, `3×6–8/side @ 24` (unchanged)
- Seconds: `2×30–45s`, `2×15–25s/side`
- Metres: `2×30–40m/side @ 36`, `2×40m @ 72`

This format matches `sets.set_chunks` (which already prints `45s` for Garmin timed sets) and flows
into every surface that calls `spec()` or `exercise_lines()`: descriptions, Google Calendar,
`workout list -v`, previews, `strength_table`, `history.py`, and `strength write` read-backs.

### 4.4 Gym logger display (prescribed sets only, log payload unchanged)

- **Session payload (`stamind/strength/logger.py`):** add `"u": row["unit"]` to an entry of `x`
  only when `row.get("unit")` is `"s"` or `"m"`. Payload version stays `2`: old sessions without
  `"u"` read as reps.
- **State (`miniapp/logic.js`):** store `u: row.u || null` on each `line` inside `exercise.lines`.
  Export `TIMED_STEP = 5` and `unitOf(exercise)` (first non-null `line.u` among `exercise.lines`,
  else `null`). `STATE_VERSION` stays `4` because missing `line.u` defaults to `null`.
- **Card prescription line (`writtenLine`):** format `2×30–45s`, `2×15–25s/side`,
  `2×30–40m/side @ 36 kg`.
- **Stepper (`miniapp/app.js`):**
  - Unit label under the number box:
    - reps: `"reps"` (or `"/side"` when per-side — unchanged)
    - seconds: `"s"` (or `"s/side"`)
    - metres: `"m"` (or `"m/side"`)
  - The `aria-label` says the unit in full ("seconds per side").
  - Tap step on `−`/`+`: `TIMED_STEP` (`5`) when `unit` is `"s"` or `"m"`, `REP_STEP` (`1`) for
    reps. Tapping the number still accepts any integer from `1` to `999` (`clampReps`).
- **Card swap (`swapExercise` and `stateFromLog`),** for this section and for §5.4 and §6.2: a
  swap keeps what describes the slot (the numbers, the unit, the optional mark) and clears what
  belonged to the replaced exercise (its load, as today, and its cue). A wall sit swapped for a
  Spanish squat, another hold, still reads `2×30–45s`. Swapped for a leg press it reads wrong with
  or without the unit, and the athlete types the right number either way.
- **Markdown export (`miniapp/markdown.js`):** print `2x30s`, `2x15s/side`, `2x40m/side`.
- **Log payload back to bot:** unchanged (`[set.reps, set.kg, set.t]`). No change to `parse_log`,
  `exercise_sets`, `strength_ingest`, or `progress strength`.

## 5. Per-exercise `cue` and scrollable session notes

### 5.1 One `cue` column

Add one nullable column to `prescribed_sets` (schema 34):

| Column | Type | Notes |
|---|---|---|
| `cue` | `TEXT` | Short effort target and execution cue for this exercise (e.g. `"2 RIR; 3 s down"`, `"crisp; 2 s freeze"`). `NULL` when none. |

One field holds both effort targets (numeric RIR like `"2–3 RIR"` or qualitative cues like
`"crisp"`, `"hard burn"`) and short movement cues (`"3 s down"`, `"bent-knee only"`). Nothing in
Stamind computes on RIR, so a separate `rir` column would only split one short coaching string in
two.

- **Strength planner (`planner_prompt.py`):** add optional `"cue"` on each exercise in `RESPONSE
  FORMAT`. Instruct the model to keep it brief (a few words, up to about 60 characters): target
  RIR or feel plus any exercise-specific tempo, depth or injury cue. On a warm-up ramp for the
  same exercise, put `"cue"` on the working-sets entry and omit it on the lighter warm-up rows.
  Keep session-level instructions (superset pairings, rest times, session-wide notes, and
  explanations of new exercises) in `"notes"` so `"notes"` stays concise instead of repeating
  every exercise's cue.
- **Two places ask for cues in the notes today and are reworded,** or the prompt asks for a cue
  twice. In `THE NOTES` ("a cue where one is due") and in the `"notes"` line of `RESPONSE FORMAT`
  ("The rests, the warm-up and any cue"), the cue becomes "a cue that concerns the whole session".
- **In `TASK`, where it says how to answer for a session under `SESSIONS TO CHECK`, add:** "When
  you return a session, give each exercise its `unit`, `cue` and `optional` again: one left out is
  removed. Keep a cue in the words it has unless what it says must change." The first sentence
  arrives with step 3 of §11 naming `unit` alone, and steps 4 and 5 add `cue` and `optional`. The
  second sentence arrives with step 4 (§5.3 says why).
- **`planner_checks.py::clean_exercise`:** collapse whitespace (`" ".join(str(val).split())`) and
  store `None` when empty. Collapsing newlines guarantees each exercise stays one line in the
  description.
- **`cli/strength_write.py` (`READ_PROMPT`):** accept optional `"cue"` per line, with: "Copy what
  a line says about how to do that exercise ('2 RIR', '3 s down') into its `cue`, in the athlete's
  words." Today everything beyond the lines goes to `notes`.

### 5.2 Text rendering (`stamind/strength/prescription.py`)

`exercise_lines(rows, keys=False)` keeps one string per merged exercise:

```
🦵 Squat: belt squat 1×5 @ 120, 3×4–6 @ 140 kg — 2–3 RIR; bar speed slows
🦵 Lunge: dumbbell bulgarian split squat 3×6–8/side @ 24 kg — 2 RIR; 3 s down
🦵 Squat: body weight wall squat 2×30–45s — hard burn; just above 90°
💪 Row: face pull 2×12–15 @ 20 kg (optional) — 1–2 RIR; pull to forehead
🪵 Plank: copenhagen plank 2×15–25s/side — 1–2 RIR; bent-knee only
```

When consecutive rows of the same exercise merge (warm-up ramp + working sets), collect unique
non-empty `cue` values in order and join with `"; "`. Because each merged exercise still occupies
exactly one line, `logger._notes(workout)` (`body[len(written):]`) keeps slicing the session notes
cleanly with zero change to the description seam.

With `keys=True` (`Written now as:` in `planner_prompt.py`), `(optional)` and `— {cue}` print too,
so the strength planner sees what cues and optional marks are already on a session it is checking.
`spec(rows)` itself does not include `cue`, keeping `strength_table` and `history.py` compact.

### 5.3 Check stability (`planner_checks.py` and `planner.py`)

`same_rows` compares `(exercise, sets, reps_low, reps_high, unit, load_kg, optional, light)` and
deliberately leaves `cue` out, preserving the invariant that wording drift alone never rewrites a
kept session (`DESIGN_strength_tracking.md` §9).

One deliberate exception in `planner.py::_fold_in`: **the cue is compared when the session's block
told the strength planner why to look at the session again.** Today four grounds print such a
line: a changed brief or duration (`moved_on`), a profile edit (`profile_edited`), a changed
constraint on that day (`constraints_changed`), and the athlete asking (`asked_again`: `workout
generate --strength-only`, `--fresh`). Then a changed `cue` IS written even if the sets and
kilograms stayed the same. On an ordinary check (new lifting, no such line in the block),
`same_rows` keeps the session unchanged if only `cue` wording moved.

The cost. Under one of these lines the strength planner writes the session again, and a cue it
words differently is then written and proposed with every number unchanged. A profile edit, about
any sport, puts the line on every strength session in the range. The athlete says "I bought a 28
kg kettlebell" on Wednesday, and Thursday's proposal could list eight sessions where only words
moved. So `TASK` asks the strength planner to keep a cue's words unless what it says must change
(§5.1). `Written now as:` already shows it the cues (§5.2).

Build it from one place, so a fifth ground added later cannot be forgotten. A `Session` property
returns the ground's line or nothing, taking over the `if`/`elif` chain that `_session_block`
holds today. `_session_block` prints it, and `_fold_in` asks whether it is set.

Example. It is Wednesday. The athlete says "my left knee is sore until Sunday". Thursday's session
is checked again under `constraints_changed`. The strength planner keeps the split squats at the
same sets and load and changes their cue from "2 RIR; 3 s down" to "pain-free depth; stop at 90°".
Thursday's card shows the new cue.

### 5.4 Gym logger card cues

- **Session payload (`logger.py`):** add `"cue": row["cue"]` on an entry of `x` only when
  non-empty.
- **State (`miniapp/logic.js`):** store `cue: row.cue || null` on each `line`. Export
  `cueOf(exercise)` (deduplicated non-empty `line.cue`s joined with `"; "`, or `""`).
- **Display (`miniapp/app.js`, `style.css`):** render the cue directly under `.card-pres`
  whenever `cueOf(exercise)` is non-empty, in the same muted text as the prescription line.
- **Card swap:** the cue is cleared (§4.4), so "3 s down" or "bent-knee only" does not stay on the
  movement the athlete swapped in.

### 5.5 Compressing the gym button URL and raising `NOTES_LIMIT`

Telegram refuses a reply keyboard past about **9.9 KB** across all buttons together
(`DESIGN_calendar_miniapp.md` §8: 9,921 bytes accepted, 9,984 refused). Today the non-gym buttons
and labels reserve up to ~7.5 KB (Calendar 4.7 KB + Plan 2.1 KB + Progress 0.25 KB + labels),
leaving about **2.0–2.3 KB** for the gym button including its ~128-byte storage params.

Measured on a realistic 12-row session from tonight's `workout generate` run with 10 per-exercise
cues, units, an optional mark and a 796-byte session note:

- Uncompressed JSON + base64url (`#s=`): **2,748 bytes** (+ URL prefix and storage params = ~2,920
  bytes — exceeds the budget).
- `zlib.compress(..., 9)` + base64url (`#z=`): **1,374 bytes** (+ URL prefix and storage params =
  ~1,546 bytes — smaller than today's 1,787-byte gym button).

The worst case fits with a little room. A 16-row session with cues and a full 800-character note
measures 1,631 bytes with the URL prefix and storage params, and 1,846 bytes when the note
compresses badly. That leaves about 150 to 450 bytes of the 2.0–2.3 KB left when the Calendar and
Plan buttons are both at their caps. A note past 800 characters is cut on the gym logger and
stays whole in the chat and in Google Calendar. The cue is the one part with no cap in code (§8).
Past the limit, Telegram refuses the keyboard, the bot sends its text without one and journals an
error, and the athlete keeps the previous keyboard.

**Design:**

- **`stamind/strength/logger.py`:**
  - Raise `NOTES_LIMIT` from `300` to `800`.
  - In `session_url(workout, storage="")`, encode with `zlib.compress(blob, 9)` (stdlib `zlib`,
    matching `calendar_page.py::pack` without importing `stamind.cli`) then base64url without
    padding, under `#z=`: `{PAGE_URL}#z={packed}{storage}`.
- **`miniapp/logic.js` and `miniapp/app.js`:**
  - Export async `readSession(hash)`: if the hash carries `z=`, base64url-decode and inflate it
    using `base64urlBytes` and `inflate` from `./calendar_logic.js?v=dev` (already imported by
    `storage.js`; `calendar_logic.js` has no imports, so no cycle); otherwise fall back to
    synchronous `sessionFromHash(hash)` (`s=`).
  - Keep `sessionFromHash` and `encodeSession` (`#s=`) untouched. `#s=` is a live path, not a
    leftover: the calendar page builds such an address itself to open a past log (`loggedAddress`,
    called from `calendar.js`). A button drawn before the deploy still opens too.
  - In `app.js`, decode `initialSession = await sessionFromUrl()` once in `start()` and reuse
    `initialSession` in `startOver()`.

### 5.6 Scrollable notes box (`miniapp/style.css`)

`#head-notes` grows with its text up to about four and a half lines, the height a 300-character
note takes today. Past that it scrolls inside itself. It keeps the note's line breaks.
`#opened-note` (the short banner on past logs) is unchanged.

## 6. Optional exercises

### 6.1 Storage and planner

Add one column to `prescribed_sets` (schema 34):

| Column | Type | Notes |
|---|---|---|
| `optional` | `INTEGER NOT NULL DEFAULT 0` | `1` when the guidelines or brief mark this exercise optional ("cut first if rushed", "if time allows"). |

- **`scripts/migrate_calendar_columns.py`:** allow each entry of `COLUMNS` to specify an optional
  SQL type (default `"TEXT"`), so `("prescribed_sets", "unit")`, `("prescribed_sets", "cue")` and
  `("prescribed_sets", "optional", "INTEGER NOT NULL DEFAULT 0")` migrate both live databases in
  one pass.
- **`planner_prompt.py`:** add optional `"optional": true` (omit when false) in `RESPONSE FORMAT`,
  and instruct the strength planner to set it when the athlete's guidelines, preferences or brief
  mark an exercise optional.
- **`planner_checks.py`:** parse `bool(raw.get("optional"))` in `clean_exercise` and include it in
  `same_rows`.
- **`cli/strength_write.py` (`READ_PROMPT`):** accept optional `"optional"` on typed lines too,
  with: "Set `optional` to true on a line the athlete calls optional ('optional', 'if time')."

### 6.2 Display and gym logger

- **`prescription.py::exercise_lines`:** mark a merged exercise `(optional)` after the kilograms
  (before `— {cue}`) when all rows of the run have `optional` set. An exercise marked on its
  working entry only shows no `(optional)` and is graded as required.
- **`logger.py::session_payload`:** include `"opt": True` on an entry of `x` only when `optional`
  is set.
- **`miniapp/logic.js` + `app.js`:** store `opt: Boolean(row.opt)` on each `line`; export
  `isOptional(exercise)` (`lines.length > 0 && lines.every((l) => l.opt)`). An optional card ends
  its prescription line with `· optional` (`2×12–15 @ 20 kg · optional`): no new element and no
  new CSS. A swap keeps the mark (§4.4).

### 6.3 Planned vs done grading (`stamind/strength/comparison.py`, `cli/common.py`)

- Add constant `OPTIONAL = "optional"` and property `Row.optional`
  (`bool(self.lines) and all(line.get("optional") for line in self.lines)`).
- **`Row.mark`** keeps today's order of tests (not planned, swapped, done, not done, lighter,
  short) with one test added right after "not planned": an optional exercise with
  `row.counted < row.planned` is `OPTIONAL`, swapped or not. So an optional exercise done in full
  is `DONE` (or `SWAPPED` when another exercise was done in its place, as today), and one skipped,
  cut short or done lighter is `OPTIONAL`. Without the early test, a swapped optional exercise cut
  short would print `❌ X instead of face pull, 1 of 2 sets` in chat.
- **Totals and grading (`Comparison`):**
  - `required_rows` is the planned rows that are not optional. `counted`, `planned` and the
    exercise count of `totals_line` sum over `required_rows`, so `share = counted / planned`
    grades **required exercises only**. Skipping an optional exercise — or doing only 1 of 2
    optional sets — can never drop a session below the 80% `DONE` bar. Conversely, doing optional
    exercises cannot cover for skipping required compounds.
  - `optional_counted` is the counted sets of the optional rows.
  - `totals_line`: `"18 of 18 planned sets · 6 of 6 exercises"`, with `" (+2 optional sets)"`
    appended only when `optional_counted > 0`. Counted over every planned row as today, a skipped
    face pull would print `6 of 7 exercises` beside a full count of sets. Sessions with no
    optional exercises print identically to today.
  - `reasons`: unchanged shape, using `counted`, `planned`, `share`, so the numbers always match
    `totals_line`.
  - A session whose every exercise is optional has nothing required, and `share` is already 1.0
    when nothing is planned: it grades as done (§8).
- **Renderers (`cli/common.py`):**
  - `strength_table` (`_mark`): for `OPTIONAL`, render `gray("optional" + counts)`, one branch
    like the other marks: `optional 0/2` for one skipped, `optional 1/2` for one cut short.
  - `simple_comparison_lines` (`_difference_line`): return `None` for `OPTIONAL` (no red `❌` for
    a skipped or partial optional exercise; if all its sets counted, its mark is `DONE` and it
    appears on the `✅` line).

### 6.4 Strength history (`stamind/strength/history.py`)

In `_not_done_lines`, exclude an exercise from the per-day `missed` list when every prescribed row
for it on that day has `optional` set. When the athlete skips face pulls because they are rushed,
it does not show under `NOT DONE`, so its skips never add up to the habit that drops it.
When the athlete does lift it, its sets still appear normally in `STRENGTH HISTORY` and `SESSIONS
AS DONE`, so its load is tracked and remembered.

## 7. The same week after the change

It is Monday 4 January 2027 (Full Body A) and Tuesday 5 January (Full Body B) in the Pre-Winter
Ski Prep build.

- **Monday 4 January** reads:
  - `🦵 Plyo: snap down 2×5 — crisp; 2 s freeze, silent landing`
  - `🦵 Plyo: skater stick and hold 2×4/side — crisp; 2 s freeze, knee over mid-foot` (or a
    knee-friendly swap with its cue)
  - `🦵 Squat: belt squat 1×5 @ 120, 3×4–6 @ 140 kg — 2–3 RIR; bar speed slows`
  - `💪 Bench press 1×5 @ 55, 4×6–8 @ 65 kg — 1–2 RIR`
  - `🦵 Lunge: dumbbell bulgarian split squat 3×6–8/side @ 24 kg — 2 RIR; 3 s down`
  - `💪 Row: single arm cable row 3×6–8/side @ 60 kg — 1–2 RIR`
  - `🦵 Squat: body weight wall squat 2×30–45s — hard burn; ~90°, pain-free depth`
  - `💪 Row: face pull 2×12–15 @ 20 kg (optional) — 1–2 RIR; pull to forehead, cut first if rushed`
  - `🪵 Core: kneeling ab wheel 3×8–12 — 1–2 RIR; 1 s pause near extension`
  - `🪵 Core: cable core press 2×8–10/side @ 35 kg — 1–2 RIR; zero hip sway`
- **Tuesday 5 January** follows Full Body B without Monday's seated cable row bleeding in, keeps
  suitcase carries at `2×30–40m/side @ 36 kg`, leg curls at `3×8–12 @ 60 kg`, calf raises at
  `3×10–12 @ 26 kg`, and Copenhagen planks at `2×15–25s/side — 1–2 RIR; bent-knee only`.
- **In the gym logger:** the session URL is ~1.5 KB compressed (`#z=`). `#head-notes` holds the
  superset pairs and rest cues in a scrollable 4.5-line box with nothing cut off. Each card shows
  its cue directly under its prescription line. The wall sit stepper reads `s` and steps by 5; the
  suitcase carry reads `m/side` and steps by 5; face pulls show `optional`.
- **After the session:** the athlete is short on time and skips face pulls, finishing all required
  sets. The summary grades `[DONE]` (`26 of 26 planned sets · 9 of 9 exercises`), shows `optional`
  in grey in `workout compare`, prints no `❌` in chat, and leaves face pulls out of `NOT DONE` so
  next Monday still offers them.
- **Saturday 26 December (Annecy):** the constraint says gym visit and the brief says Gym Session,
  so the strength planner writes a gym deload instead of a home kettlebell workout.

## 8. Not handled

- **Units on logged sets (`exercise_sets`, `gym_logs`, `progress strength`):** the gym logger
  sends `[number, kg, seconds]` unchanged. Logged holds and carries still appear in `STRENGTH
  HISTORY` and `progress strength` without `s`/`m` beside the done number (though the `prescribed`
  side in `STRENGTH HISTORY` does print `s`/`m`).
- **Hard validation of `cue` length in Python:** guided by the prompt (~60 characters); only
  newlines and extra whitespace are collapsed.
- **Retroactively upgrading existing `prescribed_sets` rows:** rows written before deploy keep
  `unit = NULL`, `cue = NULL`, `optional = 0`. Running `workout generate --strength-only` fills
  them for upcoming sessions.
- **A typed set with its unit glued on ("plank 3x45s"):** the chat's shortcut to `strength write`
  counts `3x45 s` as a set count and not `3x45s` (`chat/routing.py::_SET_COUNT`). A session typed
  mostly that way goes to the router, like any other message.
- **A session the watch recorded alone** is graded by time and load
  (`DESIGN_strength_planned_vs_done.md` §6), so skipping an optional exercise still shortens it.
- **A session whose every exercise is optional** grades as done whatever was lifted (§6.3). Its
  totals line reads `0 of 0 planned sets · 0 of 0 exercises`, with `(+N optional sets)` when some
  were done.

## 9. Choices

Ruled by the author on 2026-12-10:

1. Scope: prompt precedence + travel equipment, prescribed units (`reps`/`s`/`m`), per-exercise
   cues/RIR + raised scrollable notes box, and optional exercises. Out of scope: structured
   supersets; Spanish squat (handled in another session, already on `main`).
2. Units stop at prescribed sets and gym logger display; no `exercise_sets` or log-payload
   migration.
3. Warm-up drills stay regular exercise lines and gym logger cards.
4. One `cue` field combining effort target (RIR/feel) and movement cue.
5. Gym logger `−`/`+` buttons step by `5` on `s` and `m` cards (typing accepts any integer).
6. Temporary build doc for review and implementation, folded into the three owning design docs
   plus `docs/ARCHITECTURE.md` and deleted before landing. (§10 lists a fourth since the review:
   choice 10 makes one line of `DESIGN_typed_strength_session.md` false.)

7. Compress `logger.session_url` with `zlib` under `#z=` while keeping `#s=` readable, and raise
   `NOTES_LIMIT` from `300` to `800`. The draft proposed 1,200 and the pragmatic review objected.
   At 1,200 the worst measured gym button takes 1,872 bytes, and 2,198 with a note that
   compresses badly, which leaves nothing to spare (§5.5 gives the figures at 800). The author
   ruled 800 after the review.
   - *Thorough review:* a `#z=` button opened by a page from before the deploy draws the demo
     session, so the deploy note (§11) orders the steps. By the caps in code the other buttons
     take about 7.1 KB, so the room for the gym button may be nearer 2.5 KB than the 2.0–2.3 KB
     of §5.5. Not measured on a live keyboard.
   - *Pragmatic review:* no objection to the compression. 16 rows with cues and no note at all
     already measure 2.3 KB without it.

Proposed defaults (for author confirmation). A review pass may object to one and may close a hole
inside it, but never removes it. What each pass did is written under the choice.

8. `same_rows` ignores `cue` on ordinary checks, except when a session was explicitly marked to be
   written again (`asked_again`, `moved_on`, `profile_edited`, `constraints_changed`).
   - *Thorough review, pass 1:* objection. The exception left out `constraints_changed`, the
     fourth ground whose prompt line says "write it again". A knee constraint that changes only a
     cue would not reach the card. Closed inside the choice: the list gained it (§5.3).
   - *Pragmatic review, pass 1:* no objection to the choice or to the fourth ground. Never
     comparing the cue would leave `workout generate --strength-only` unable to fill cues on a
     session whose numbers stand. Always comparing it would rewrite Thursday for a reworded cue
     after Monday's gym. Closed inside the choice: the four flags became one rule read from one
     place (§5.3), so the list cannot drift.
   - *Thorough review, pass 2:* no objection. One cost is now stated in §5.3: under one of the
     four lines, a reworded cue alone rewrites the session and is proposed. One sentence in `TASK`
     asks the strength planner to keep a cue's words (§5.1).
   - *Pragmatic review, pass 2:* keeps the sentence and the cost paragraph, and found no cheaper
     fix in code. Without the sentence, a preference edited on Wednesday gives a Thursday
     proposal of up to eight strength sessions where only cue words moved.
9. `comparison.py` grades the 80% `DONE` share on required exercises only, renders skipped/partial
   optional exercises as grey `optional` (no `❌` in chat), and appends `(+N optional sets)` to
   `totals_line` only when optional sets counted.
   - *Thorough review, pass 1:* no objection. Three holes closed inside the choice (§6.3). The
     optional test comes before the swapped test. `totals_line` counts its exercises over the
     required ones too. The suffix says "sets", since it follows the word "exercises".
   - *Pragmatic review, pass 1:* objection to the suffix. It would drop `optional_counted` and
     `(+N optional sets)`: when the athlete does the face pulls, the ✅ line in chat already names
     them. That saves one property, one string and about three tests. **Not applied: the author
     rules.** Closed inside the choice (§6.3): the table prints one shape (`optional 0/2`).
   - *Thorough review, pass 2:* it would keep the suffix. Without it the totals line says "9 of 9
     exercises" above a ✅ line of ten names: the chat lists every exercise marked done, the
     optional ones too.
   - *Pragmatic review, pass 2:* objection withdrawn, for that reason. One property and one
     string are a fair price for the two lines to agree.
10. `strength write` also accepts `unit`, `cue` and `optional` on typed sessions.
    - *Thorough review, pass 1:* no objection. `READ_PROMPT` is now told what a cue and an
      optional line are (§5.1, §6.1). A typed "3x45s" with no space is left as not handled (§8).
    - *Pragmatic review, pass 1:* no objection. `strength write` shares `clean_exercise`, so the
      cost is two sentences in `READ_PROMPT` and about three tests. With the unit alone, a pasted
      "face pulls 2x15 optional" would print a red cross when skipped.

Made during the review (for author confirmation):

11. An optional card ends its prescription line with `· optional` (§6.2). The first draft offered
    that or a separate badge and did not pick. The inline form needs no new element.
12. A card swap keeps the unit, as it keeps the numbers today (§4.4). The first draft cleared the
    unit and kept the numbers, which turned a swapped hold back into reps.
13. The deploy stops both bots during the pull and the migration (§11). The first draft ran the
    migration script before the pull that brings its new columns.
14. A typed set with its unit glued on ("3x45s") is not handled (§8). The other way is one token
    in `chat/routing.py::_SET_COUNT` (`[sm]?` before the word boundary).
    - *Pragmatic review, pass 1,* on 11 to 14: no objection. 11 and 12 are the options that need
      no code. 13 has no cheaper safe order. 14 is fine either way; the token costs one test.
15. The build goes one change at a time, Python and page together, and the prompt change of §3
    comes first and can land alone (§11). The first draft built by layer: all the Python, then
    the page.
16. `clean_exercise` accepts `s` and `m` only (§4.2). The first draft also accepted seven other
    spellings ("sec", "seconds", "metres"). A unit spelled another way reads as reps, as today.
17. A session whose every exercise is optional grades as done (§6.3, §8). The first draft graded
    such a session on all its exercises through a fallback.
    - *Thorough review, pass 2,* on 15 to 17: no objection. For 15 it moved one prompt sentence
      to the step that needs it and said what landing step 1 alone takes (§11). For 17 it added
      what the totals line prints (§8).

## 10. Fold-in plan (before landing)

In the final commit on `strength-prescriptions`, before landing on `main`:

- **`designs/DESIGN_strength_tracking.md`:**
  - §8 (`NOT DONE`): note that skipped optional exercises are left out.
  - §9: update `prescribed_sets` DDL (`unit`, `cue`, `optional`), add guidelines-over-habits and
    travel-venue precedence, document that `same_rows` leaves `cue` out and when `_fold_in`
    compares it, and note `unit`/`cue`/`optional` rendering.
  - §10: note that guideline rep ranges win over repeating last accessory reps.
- **`designs/DESIGN_gym_logger.md`:**
  - §1: document card cues, `s`/`m` units with 5-unit steppers, the `· optional` mark, and
    scrollable `#head-notes`.
  - §3: document `#z=` zlib-compressed gym button URL (`#s=` stays for a past log opened from the
    calendar), `u`/`cue`/`opt` fields in `x`, and `NOTES_LIMIT = 800`.
- **`designs/DESIGN_strength_planned_vs_done.md`:**
  - §2, §3, §6: document the `optional` mark, required-only 80% grading, and `(+N optional sets)`
    in `totals_line`.
- **`designs/DESIGN_typed_strength_session.md`:**
  - "Not handled", the line "Seconds and metres ... The lines hold reps only": replace it, since
    `strength write` now keeps `s` and `m`.
- **`docs/ARCHITECTURE.md`:**
  - §5 `prescribed_sets` table: add `unit`, `cue` and `optional` rows.
  - §16 Gym Logger: note `#z=` compression and card cues/units/optional display if relevant.
- Delete `designs/DESIGN_strength_prescriptions.md`.

## 11. Build order and tests

One commit per step, each after the full Python suite under the 1 GB memory cap and
`node --test miniapp/tests/*.test.mjs`. Steps 3 to 5 each change the Python and the page together.
Built by layer instead, the Python step would move the cues out of the notes before the page
showed them, and Tuesday's Copenhagen plank card would say "bent-knee only" nowhere.

1. **Prompt precedence and travel equipment (§3):** `strength/planner_prompt.py` and
   `strength/progression.md`, tests in `tests/test_strength_planner.py`. Leave out the history
   sentence (§3.2): it goes with step 3. This step needs no schema, no page and no bot stop. It
   fixes the two gaps where the session itself is wrong (another day's exercises, home kettlebells
   in Annecy), so it can land ahead of the rest: its commit alone goes onto `main` with its
   fold-in lines (§10: the precedence lines of `DESIGN_strength_tracking.md` §9, and its §10), and
   this document stays on the branch. A plain pull deploys it. Then run `workout generate
   --strength-only` on each instance: a session already written keeps its exercises until then,
   and the Annecy session of Saturday 26 December stays a home kettlebell session.
2. **Schema and migration:** bump `SCHEMA_VERSION` to `34` in `db/schema.py`; add `unit`, `cue`,
   `optional` to `prescribed_sets`; update `db/workout_change.py` (`prescribed_sets`,
   `_write_prescribed`) and `scripts/migrate_calendar_columns.py` (typed column specs, and its
   docstring: the columns and schema versions it names, and its sentence on when to run it, which
   becomes "with the bots stopped, after the pull"). Update
   `tests/test_db_lifecycle.py` (it pins the version and a fingerprint of the columns) and
   `tests/test_migrate_calendar_columns.py` (it pins the list the script returns).
3. **Units (§4):** `strength/planner_prompt.py`, `strength/progression.md`,
   `strength/planner_checks.py`, `strength/prescription.py`, `cli/strength_write.py`,
   `strength/logger.py` (`u`), `miniapp/logic.js`, `miniapp/app.js`, `miniapp/markdown.js`.
4. **Cue, notes and the compressed address (§5):** `strength/planner_prompt.py`,
   `strength/planner_checks.py`, `strength/planner.py`, `strength/prescription.py`,
   `cli/strength_write.py`, `strength/logger.py` (`cue`, `NOTES_LIMIT = 800`, `#z=`),
   `miniapp/logic.js`, `miniapp/app.js`, `miniapp/style.css`. `strength/planner.py` is 486 lines
   and the file-size rule of `AGENTS.md` asks for a split past 500: the exception of §5.3 is about
   three lines there.
5. **Optional exercises (§6):** `strength/planner_prompt.py`, `strength/planner_checks.py`,
   `strength/prescription.py`, `strength/history.py`, `strength/comparison.py`, `cli/common.py`,
   `cli/strength_write.py`, `strength/logger.py` (`opt`), `miniapp/logic.js`, `miniapp/app.js`.
6. **Fold-in commit:** update the owning design docs and `docs/ARCHITECTURE.md` as §10 lists, and
   remove this temporary build design doc.

Tests are written with the step that needs them. Two existing tests pin what step 4 changes:
`tests/test_chat_process.py` (`#s=`) and `tests/test_strength_ingest.py` (`#s=` and the 300
characters). The Node tests cover the `#z=` round trip, the `s`/`m` stepper labels and the step
of 5, the card cue, what a swap keeps and clears, and the `· optional` mark.

**Deploy note (once approved and landed).** Deploy when neither athlete is in the gym.

1. Push `main` and wait until the Pages run is green. The new page reads both `#z=` and `#s=`. The
   old page reads only `#s=`: for a `#z=` button it finds no session and draws its demo session,
   which the athlete could tick and send as a real log. So the bots must not send `#z=` before
   the new page is served.
2. On `vm`: stop both bots, `git pull --ff-only`, run `scripts/migrate_calendar_columns.py` for
   both the primary instance and `piupiu`, start both bots.

The script that knows the three new columns arrives with the pull, so it cannot run before it.
The bots are stopped because the bot runs each command from the checkout: after the pull the new
code is live, and its first save of a session that continues an existing one, of any sport, fails
with `no such column: unit` until the columns exist. Nothing is written by that failure. The
other order is safe: the old code on a migrated database fills the three columns with their
defaults.
