# Build Design: Richer Strength Prescriptions

> **Temporary build doc.** Written to align and review this change in one place. Before landing on
> `main`, fold the final behaviour into `DESIGN_strength_tracking.md`, `DESIGN_gym_logger.md`,
> `DESIGN_strength_planned_vs_done.md` and `docs/ARCHITECTURE.md` (§10), then delete this file.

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

Four gaps show up when the strength planner runs against such a file. Here is a real four-week
`workout generate` run from 2026-12-09 (run `7ead8c6a`, against `hybrid_season_plan.md`):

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
  `[PARTIAL]`) and puts them in `NOT DONE` in `strength/history.py`, so two skips trigger the
  habit rule to drop them from future sessions.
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
   logger card. The gym button URL compresses with `zlib` (`#z=`) so `NOTES_LIMIT` rises from 300
   to 1,200 characters safely inside Telegram's 9.9 KB keyboard limit, and `#head-notes` stays the
   same default height while scrolling.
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

The athlete's own guidelines are missing from that rule and appear only at the end of the habit
paragraph.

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
  the guidelines win. Add: skipping an optional exercise is not a refusal and never becomes a
  habit to drop it.

### 3.2 Accessories rep ranges (`stamind/strength/progression.md`)

`Accessories` today says: "Write them at the reps and the load the athlete last did them at."

Add: "When the athlete's own guidelines give a rep range for an accessory or core exercise, write
that range instead of repeating the exact reps last done. Keep the load last lifted, or step down
when moving from a lower rep count to a clearly higher range."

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

Existing rows carry `NULL` and read as reps, so no backfill is needed. `db/workout_change.py`
reads and inserts `unit` in `prescribed_sets()` and `_write_prescribed()`, so `workout rollback`,
`plan rollback`, moves and revisions preserve it automatically. `db/workouts.py` uses `SELECT *`,
so hydration picks it up automatically.

### 4.2 Strength planner and `strength write`

- **`planner_prompt.py` (`RESPONSE FORMAT` and `TASK`):** add optional `"unit": "s" | "m"` on
  each exercise entry (omit for ordinary reps). State: for a timed hold (such as a wall sit or
  plank) set `"unit": "s"` and put the seconds in `reps_low`/`reps_high`; for a distance carry
  (such as a suitcase carry) set `"unit": "m"` and put the metres there.
- **`planner_checks.py::clean_exercise`:** accept `unit` case-insensitively:
  - `None`, `""`, `"reps"`, `"rep"` → `None`
  - `"s"`, `"sec"`, `"secs"`, `"second"`, `"seconds"` → `"s"`
  - `"m"`, `"meter"`, `"meters"`, `"metre"`, `"metres"` → `"m"`
  - Any other value → `None` (treat as reps rather than dropping the whole exercise).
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
  - Accessible `aria-label`: `"seconds"` / `"seconds per side"` / `"metres"` / `"metres per side"`.
  - Tap step on `−`/`+`: `TIMED_STEP` (`5`) when `unit` is `"s"` or `"m"`, `REP_STEP` (`1`) for
    reps. Tapping the number still accepts any integer from `1` to `999` (`clampReps`).
- **Card swap (`swapExercise` and `stateFromLog`):** when an exercise is swapped for another,
  clear `line.u = null` alongside `line.kg = null`, so swapping a wall sit for a leg press does
  not leave the leg press in seconds.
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
- **`planner_checks.py::clean_exercise`:** collapse whitespace (`" ".join(str(val).split())`) and
  store `None` when empty. Collapsing newlines guarantees each exercise stays one line in the
  description.
- **`cli/strength_write.py`:** accept optional `"cue"` from typed/pasted notes per line.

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

One deliberate exception in `planner.py::_fold_in`: when a session to check was explicitly marked
to be written again (`session.asked_again`, `session.moved_on`, or `session.profile_edited` — such
as `workout generate --strength-only`, `--fresh`, a changed brief, or an injury edit), a changed
`cue` IS written even if the sets and kilograms stayed the same. On ordinary checks (new lifting
or constraint checks without a rewrite flag), `same_rows` keeps the session unchanged if only
`cue` wording moved.

### 5.4 Gym logger card cues

- **Session payload (`logger.py`):** add `"cue": row["cue"]` on an entry of `x` only when
  non-empty.
- **State (`miniapp/logic.js`):** store `cue: row.cue || null` on each `line`. Export
  `cueOf(exercise)` (deduplicated non-empty `line.cue`s joined with `"; "`, or `""`).
- **Display (`miniapp/app.js`, `style.css`):** render `<div class="card-cue">` directly under
  `.card-pres` whenever `cueOf(exercise)` is non-empty, in subtle muted text (`13px`,
  `var(--hint)`).
- **Card swap (`swapExercise` and `stateFromLog`):** clear `line.cue = null` on swap, so a cue
  meant for the replaced exercise (like `"3 s down"` or `"bent-knee only"`) disappears when the
  athlete swaps in another movement.

### 5.5 Compressing the gym button URL and raising `NOTES_LIMIT`

Telegram refuses a reply keyboard past about **9.9 KB** across all buttons together
(`DESIGN_calendar_miniapp.md` §8: 9,921 bytes accepted, 9,984 refused). Today the non-gym buttons
and labels reserve up to ~7.5 KB (Calendar 4.7 KB + Plan 2.1 KB + Progress 0.25 KB + labels),
leaving about **2.0–2.3 KB** for the gym button including its ~128-byte storage params.

Measured on a realistic 12-row session from tonight's plan with 10 per-exercise cues, units, an
optional mark and a 796-byte session note:

- Uncompressed JSON + base64url (`#s=`): **2,748 bytes** (+ URL prefix and storage params = ~2,920
  bytes — exceeds the budget).
- `zlib.compress(..., 9)` + base64url (`#z=`): **1,374 bytes** (+ URL prefix and storage params =
  ~1,546 bytes — smaller than today's 1,787-byte gym button).

**Design:**

- **`stamind/strength/logger.py`:**
  - Raise `NOTES_LIMIT` from `300` to `1200`.
  - In `session_url(workout, storage="")`, encode with `zlib.compress(blob, 9)` (stdlib `zlib`,
    matching `calendar_page.py::pack` without importing `stamind.cli`) then base64url without
    padding, under `#z=`: `{PAGE_URL}#z={packed}{storage}`.
- **`miniapp/logic.js` and `miniapp/app.js`:**
  - Export async `readSession(hash)`: if the hash carries `z=`, base64url-decode and inflate it
    using `base64urlBytes` and `inflate` from `./calendar_logic.js?v=dev` (already imported by
    `storage.js`; `calendar_logic.js` has no imports, so no cycle); otherwise fall back to
    synchronous `sessionFromHash(hash)` (`s=`).
  - Keep `sessionFromHash` and `encodeSession` (`#s=`) untouched, so existing buttons in Telegram,
    past logs opened from the calendar (`loggedAddress`), and existing tests keep working.
  - In `app.js`, decode `initialSession = await sessionFromUrl()` once in `start()` and reuse
    `initialSession` in `startOver()`.

### 5.6 Scrollable notes box (`miniapp/style.css`)

Keep `#head-notes` at the same compact default visual height as today's 300-character note while
making longer notes scrollable and preserving line breaks:

```css
#head-notes {
  max-height: 6.5em;
  overflow-y: auto;
  white-space: pre-line;
  resize: vertical;
  -webkit-overflow-scrolling: touch;
  padding: 6px 8px;
  border: 1px solid var(--line);
  border-radius: 8px;
}
```

Short notes (1–3 lines) size to their text; longer notes stay about 4.5 lines tall and scroll
inside the box; `#opened-note` (the short banner on past logs) keeps plain `.head-notes` styling.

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
  and instruct the strength planner to set it when the athlete's guidelines or brief mark an
  exercise optional.
- **`planner_checks.py`:** parse `bool(raw.get("optional"))` in `clean_exercise` and include it in
  `same_rows`.
- **`cli/strength_write.py`:** accept optional `"optional"` on typed lines too.

### 6.2 Display and gym logger

- **`prescription.py::exercise_lines`:** mark a merged exercise `(optional)` after the spec/unit
  (before `— {cue}`) when all rows of the run have `optional` set.
- **`logger.py::session_payload`:** include `"opt": True` on an entry of `x` only when `optional`
  is set.
- **`miniapp/logic.js` + `app.js` + `style.css`:** store `opt: Boolean(row.opt)` on each `line`;
  export `isOptional(exercise)` (`lines.length > 0 && lines.every((l) => l.opt)`). On an optional
  card, render a small muted `optional` badge beside `.card-pres` (or inline at the end of the
  prescription line: `2×12–15 @ 20 kg · optional`). On a swap (`swapExercise`), keep `line.opt`
  because the slot itself is still optional.

### 6.3 Planned vs done grading (`stamind/strength/comparison.py`, `cli/common.py`)

- Add constant `OPTIONAL = "optional"` and property `Row.optional`
  (`bool(self.lines) and all(line.get("optional") for line in self.lines)`).
- **`Row.mark`:**
  - If `row.optional` and `row.counted >= row.planned` → `DONE` (`✓` / `✅`).
  - If `row.optional` and `row.swapped` → `SWAPPED` (as today).
  - If `row.optional` and `row.counted < row.planned` (skipped, or done partially/lighter) →
    `OPTIONAL`.
- **Totals and grading (`Comparison`):**
  - `required_rows = [r for r in self.planned_rows if not r.optional]`.
  - `graded_rows = required_rows or self.planned_rows` (fallback only if every exercise in the
    session is optional).
  - `counted` and `planned` sum over `graded_rows`, so `share = counted / planned` grades
    **required exercises only**. Skipping an optional exercise — or doing only 1 of 2 optional
    sets — can never drop a session below the 80% `DONE` bar. Conversely, doing optional
    exercises cannot cover for skipping required compounds.
  - `optional_counted = sum(r.counted for r in self.planned_rows if r.optional)` (0 when every
    exercise is optional and `graded_rows` already includes them).
  - `totals_line`: `"18 of 18 planned sets · 6 of 6 exercises"`, with `" (+2 optional)"` appended
    only when `optional_counted > 0`. Sessions with no optional exercises print identically to
    today.
  - `reasons`: unchanged shape, using `counted`, `planned`, `share` (all from `graded_rows`), so
    the numbers always match `totals_line`.
- **Renderers (`cli/common.py`):**
  - `strength_table` (`_mark`): for `OPTIONAL`, render `gray("optional")` when no sets were lifted,
    or `gray(f"optional {row.counted}/{row.planned}")` when some sets were lifted.
  - `simple_comparison_lines` (`_difference_line`): return `None` for `OPTIONAL` (no red `❌` for
    a skipped or partial optional exercise; if all its sets counted, its mark is `DONE` and it
    appears on the `✅` line).

### 6.4 Strength history (`stamind/strength/history.py`)

In `_not_done_lines`, exclude an exercise from the per-day `missed` list when every prescribed row
for it on that day has `optional` set. When the athlete skips face pulls because they are rushed,
it does not show under `NOT DONE`, so skipping it twice never triggers the habit rule to drop it.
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
  suitcase carries at `2×30–40m/side @ 36 kg`, leg curls at `2–3×8–12 @ 60 kg`, calf raises at
  `2–3×10–12 @ 26 kg`, and Copenhagen planks at `2×15–25s/side — 1–2 RIR; bent-knee only`.
- **In the gym logger:** the session URL is ~1.5 KB compressed (`#z=`). `#head-notes` holds the
  superset pairs and rest cues in a scrollable 4.5-line box with nothing cut off. Each card shows
  its cue directly under its prescription line. The wall sit stepper reads `s` and steps by 5; the
  suitcase carry reads `m/side` and steps by 5; face pulls show `optional`.
- **After the session:** the athlete is short on time and skips face pulls, finishing all required
  sets. The summary grades `[DONE]` (`20 of 20 planned sets`), shows `optional` in grey in
  `workout compare`, prints no `❌` in chat, and leaves face pulls out of `NOT DONE` so next
  Monday still offers them.
- **Saturday 26 December (Annecy):** the constraint says gym visit and the brief says Gym Session,
  so the strength planner writes a gym deload instead of a home kettlebell workout.

## 8. Not handled

- **Units on logged sets (`exercise_sets`, `gym_logs`, `progress strength`):** the gym logger
  sends `[number, kg, seconds]` unchanged. Logged holds and carries still appear in `STRENGTH
  HISTORY` and `progress strength` without `s`/`m` beside the done number (though the `prescribed`
  side in `STRENGTH HISTORY` does print `s`/`m`).
- **Structured supersets / pair tags (`1A`/`1B`):** pairs stay in session notes.
- **Separate warm-up / non-counted block on `prescribed_sets`:** warm-up drills in the workout
  table remain regular tickable cards.
- **Hard validation of `cue` length in Python:** guided by the prompt (~60 characters); only
  newlines and extra whitespace are collapsed.
- **Retroactively upgrading existing `prescribed_sets` rows:** rows written before deploy keep
  `unit = NULL`, `cue = NULL`, `optional = 0`. Running `workout generate --strength-only` fills
  them for upcoming sessions.
- **Automatic re-check on `science/` edits:** unchanged (`DESIGN_strength_tracking.md` §9: run
  `workout generate --strength-only`).
- **Per-region strength aims (`hold_legs`):** stays in `DESIGN_strength_season.md` §14 (branch
  `strength-aim-legs`).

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
   plus `docs/ARCHITECTURE.md` and deleted before landing.

Proposed defaults (for author confirmation):

7. Compress `logger.session_url` with `zlib` under `#z=` while keeping `#s=` readable, and raise
   `NOTES_LIMIT` from `300` to `1200`.
8. `same_rows` ignores `cue` on ordinary checks, except when a session was explicitly marked to be
   written again (`asked_again`, `moved_on`, `profile_edited`).
9. `comparison.py` grades the 80% `DONE` share on required exercises only, renders skipped/partial
   optional exercises as grey `optional` (no `❌` in chat), and appends `(+N optional)` to
   `totals_line` only when optional sets counted.
10. `strength write` also accepts `unit`, `cue` and `optional` on typed sessions.

## 10. Fold-in plan (before landing)

In the final commit on `strength-prescriptions`, before landing on `main`:

- **`designs/DESIGN_strength_tracking.md`:**
  - §8 (`NOT DONE`): note that skipped optional exercises are left out.
  - §9: update `prescribed_sets` DDL (`unit`, `cue`, `optional`), add guidelines-over-habits and
    travel-venue precedence, document `cue` in `same_rows` / `asked_again`, and note `unit`/`cue`/
    `optional` rendering.
  - §10: note that guideline rep ranges win over repeating last accessory reps.
- **`designs/DESIGN_gym_logger.md`:**
  - §1: document card cues, `s`/`m` units with 5-unit steppers, `optional` badge, and scrollable
    `#head-notes`.
  - §3: document `#z=` zlib-compressed gym button URL (with `#s=` fallback), `u`/`cue`/`opt`
    fields in `x`, and `NOTES_LIMIT = 1200`.
- **`designs/DESIGN_strength_planned_vs_done.md`:**
  - §2, §3, §6: document the `optional` mark, required-only 80% grading, and `(+N optional)` in
    `totals_line`.
- **`docs/ARCHITECTURE.md`:**
  - §5 `prescribed_sets` table: add `unit`, `cue` and `optional` rows.
  - §16 Gym Logger: note `#z=` compression and card cues/units/optional display if relevant.
- Delete `designs/DESIGN_strength_prescriptions.md`.

## 11. Build order and tests

1. **Schema & migration:** bump `SCHEMA_VERSION` to `34` in `db/schema.py`; add `unit`, `cue`,
   `optional` to `prescribed_sets`; update `db/workout_change.py` (`prescribed_sets`,
   `_write_prescribed`) and `scripts/migrate_calendar_columns.py` (typed column specs). Update
   `tests/test_db_lifecycle.py` if schema fingerprint checks pin the DDL.
2. **Strength planner, prescription, history, comparison & `strength write`:**
   - `strength/planner_prompt.py`, `strength/progression.md`, `strength/planner_checks.py`,
     `strength/planner.py`, `strength/prescription.py`, `strength/history.py`,
     `strength/comparison.py`, `cli/common.py`, `cli/strength_write.py`.
   - Unit tests in `tests/test_strength_planner.py`, `tests/test_strength_comparison.py`,
     `tests/test_strength_history.py`, `tests/test_strength_write.py`, `tests/test_strength.py`.
3. **Gym logger payload & Mini App:**
   - `strength/logger.py` (`u`, `cue`, `opt`, `NOTES_LIMIT = 1200`, `#z=` zlib URL).
   - `miniapp/logic.js`, `miniapp/app.js`, `miniapp/markdown.js`, `miniapp/style.css`.
   - Update Python tests (`tests/test_strength_ingest.py`, `tests/test_chat_process.py`) and add
     Node tests in `miniapp/tests/logic.test.mjs`, `miniapp/tests/markdown.test.mjs`, and
     `miniapp/tests/sendData.test.mjs` (covering `#z=` round-trip, `s`/`m` stepper labels and
     step-by-5, card cue + swap clear, optional badge, and scrollable `#head-notes`).
4. **Full test run:** run both the full Python `unittest` suite under the 1 GB memory cap and
   `node --test miniapp/tests/*.test.mjs`.
5. **Fold-in commit:** update the three owning design docs + `docs/ARCHITECTURE.md` (§10) and
   remove this temporary build design doc.

**Deploy note (once approved and landed):** push `main` first so GitHub Pages serves the updated
`miniapp/` (which reads both `#z=` and `#s=`), then run `scripts/migrate_calendar_columns.py` on
`vm` for both primary and `piupiu`, then `git pull --ff-only` and restart both bots.
