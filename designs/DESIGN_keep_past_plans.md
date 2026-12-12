# Design: Keep past goals and mesocycles

**Status:** Implemented · **Date:** 2026-12-12 · **Branch:** `keep-past-plans`

When an athlete calls a goal off (`goal rm`) or replaces a plan mid-way (`plan generate`), keep
the past mesocycles that governed the weeks already trained, and show called-off goals on the
"Goals & plan" timeline. Builds on `DESIGN_backward_evaluation.md` (§12, §14),
`DESIGN_plan_rollback.md`, `DESIGN_cycle_retrospective.md`, `DESIGN_calendar_miniapp.md` (§3.7,
§5), `DESIGN_miniapp_storage.md` (§4), and `DESIGN_progress_page.md`.

The author's rulings of 2026-12-12:

- Both calling a goal off (`goal rm` / `goal edit --status archived`) and replacing a plan
  mid-way (`plan generate`) keep their past mesocycles (D1).
- A called-off goal itself appears only on "Goals & plan", marked as called off on its last
  trained day; Calendar and Progress show its past mesocycles only (D2).
- The cutoff is fixed at the day before the goal was called off or the plan was replaced,
  regardless of whether today's session was already completed (D3).
- Before migrating the live databases on `vm`, back up both instances first (D4).

Every other choice is listed in §7 for the author's ruling.

---

## 1. The problem

Stamind stores each training periodization as a **macrocycle** (one plan version for a goal)
holding a sequence of **mesocycles** (multi-week training phases). When an athlete calls a goal
off (`goal rm`) or writes a new plan version mid-way (`plan generate`), the database already
keeps the old rows so the action can be undone (`goal edit --status active`, `plan rollback`).
The views that look back at past training do not read them.

Two real weeks show what goes missing.

**Story 1 — calling a goal off (primary instance, Wednesday 9 December 2026).**
The goal "Alpe du Zwift" was set for 22 December, with four mesocycles running from 1 October
to 22 December. Three mesocycles finished (1 Oct–18 Oct, 19 Oct–8 Nov, 9 Nov–29 Nov) and the
fourth was under way (30 Nov–22 Dec). On Wednesday 9 December the athlete ran `goal rm 4`, then
ran `plan generate -g 2` for the spring ski goal starting 9 December.

Afterwards:

- In the Calendar (`calendar.html`, `sm calendar`) and on "Goals & plan" (`plan.html`), all
  four mesocycles from 1 October to 8 December vanished, because `calendar_days.gather` reads
  active goals only.
- On the Progress Fitness chart (`progress.html`, `sm progress`, `/api/timeline.png`), every
  earlier mesocycle vanished, because `timeline_rows` reads only the single governing
  macrocycle.
- On Progress Intensity (`sm progress intensity --mesocycles` and `progress.html`), the fourth
  mesocycle still claimed 30 November through 22 December, overlapping the new ski mesocycle
  that started on 9 December.
- Adherence coverage (`get_mesocycle_ranges`) kept claiming 9–22 December under the called-off
  plan, because it did not filter out archived goals or clip at the call-off date.
- On "Goals & plan", "Alpe du Zwift" vanished completely.

**Story 2 — replacing a plan mid-way (second athlete `piupiu`, Wednesday 4 November 2026).**
The plan for "Zürcher Sylvesterlauf" (13 December) started on 30 August. Two mesocycles
finished (30 Aug–26 Sep, 27 Sep–24 Oct) and a third was under way (25 Oct–28 Nov). On
4 November `plan generate` wrote a new plan version starting 4 November and marked the older
macrocycle `superseded`.

Afterwards, 66 trained days (30 August to 3 November) lost their mesocycles on Calendar,
"Goals & plan", Progress Fitness, Progress Intensity, and adherence coverage, because every
reader ignores superseded plan versions.

A related gap already affects completed goals too: `calendar_days.gather` trims its mesocycle
list at the first day of the calendar button's 10-week window (`month_start(start)`). On
12 December that cut sits at 1 November. Even after keeping past plans, mesocycles that ended
in August, September, or October would still be missing from "Goals & plan" and show grey
strips when swiping back on Calendar (§4.1).

---

## 2. The rule

> Every plan version keeps the past days it governed, through the day before it was called off
> or replaced. Nothing stored in `mesocycles` or `objectives` is overwritten; calling a goal
> off records the date it happened, and historical views read one non-overlapping timeline
> built from the stored rows.

### 2.1 Where each plan version ends

Each plan version (a macrocycle) keeps its stored dates, cut at the last day it governed:

- **The active version of a goal not called off** (upcoming or completed): not cut.
- **The active version of a called-off goal** (`objectives.status = 'archived'` with
  `archived_on` set): cut at `archived_on - 1 day`, the day before the goal was called off.
- **A replaced version** (`macrocycles.status = 'superseded'` with `superseded_at` set): cut at
  `clock.local_day(superseded_at) - 1 day`, the day before it was replaced, on the athlete's
  clock. When its goal was also called off, it is cut at whichever of the two days comes first.

An archived goal whose `archived_on` is `NULL` has no authoritative call-off date on record.
Every version of it is left out. Stamind never guesses a call-off date from activities or
session timestamps.

**Why the fixed `day - 1` cutoff (D3).** Calling a goal off or running `plan generate` on
Wednesday 9 December starts the new direction on Wednesday 9 December. Both
`cycle_records.py` (`record_call_off`, `_record_cut_short`) and `constraint rm`
(`DESIGN_constraint_ending.md §6.2`) already end a cut-short stretch on `day - 1`. Checking
whether Wednesday's session was completed would introduce ambiguous cases (two-session days,
rest days, late Garmin syncs), whereas `workout generate` on Wednesday typically keeps or
replaces Wednesday's session cleanly anyway. Keeping `day - 1` everywhere guarantees that
retrospective records, Progress, Calendar, and "Goals & plan" agree on every boundary date. The
records and the timeline find the day a version was replaced through the same function,
`clock.local_day`; `cycle_records._replaced_on`, a copy of it, goes (§8).

### 2.2 One order, then cut and subtract

A single database reader, `db.get_mesocycle_timeline(start_date=None, end_date=None)`, builds
the non-overlapping list of `Mesocycle` rows. It reads every plan version and its mesocycles in
one query, because the write path calls it once per new session (§4.4).

1. Order the plan versions: active versions before replaced ones, and the newest
   `macrocycle_id` first within each group. This is the "newest plan wins" tiebreak every
   reader already makes (`_get_covering_mesocycles`, `get_covering_mesocycle`), with one
   addition: an active version always beats a replaced one, so after `plan rollback` the
   restored version owns its dates (§2.3).
2. Maintain a list of date intervals `claimed` (inclusive `(start, end)` pairs) already owned
   by versions earlier in that order.
3. For each version, in that order, take its cut date `cutoff` (`None` when it is not cut, else
   the date from §2.1). For each of its mesocycles (in `start_date` order):
   - Clip the mesocycle's upper end to `min(end_date, cutoff)` when `cutoff` is set. If
     `start_date > clipped_end`, skip it.
   - Subtract `claimed` from `(start_date, clipped_end)` using inclusive date-interval
     subtraction (`clock.subtract_spans`).
   - For each surviving piece `(piece_start, piece_end)`:
     - Adjust `deload_start` (the first day of the mesocycle's deload week, which runs through
       `end_date` per `DESIGN_deload_weeks.md §5.1`):
       - if `deload_start` is `None`, keep `None`;
       - if `deload_start > piece_end`, set `deload_start = None` (the deload had not started
         before the cutoff);
       - if `deload_start < piece_start`, clamp `deload_start = piece_start` (the surviving
         piece starts inside the deload, matching `repair_mesocycle_contiguity`);
       - otherwise keep `deload_start` unchanged.
     - Emit a copy of the mesocycle dict with `start_date = piece_start`,
       `end_date = piece_end`, and the adjusted `deload_start`.
     - Append `(piece_start, piece_end)` to `claimed`.
4. Sort all emitted mesocycles by `start_date` ascending. If `start_date` or `end_date` bounds
   were passed to `get_mesocycle_timeline`, filter to mesocycles overlapping `[start_date,
   end_date]` (keeping each returned mesocycle's full clipped dates, not slicing at the query
   window).

The output is guaranteed strictly non-overlapping, duplicate-free, and ordered by `start_date`.

### 2.3 Walkthrough of edge cases

- **Goal called off before its plan started (or on day 1).** A goal's first mesocycle starts on
  Monday 15 December, and the athlete calls it off on 15 December (or 10 December). The cutoff
  is 14 December (or 9 December), which is before 15 December. Zero mesocycles survive, and the
  goal leaves no trace on any view.
- **Running `plan generate` twice on the same day.** Version 1 starts on 9 December and is
  superseded on 9 December by Version 2. Version 1's cutoff is 8 December (`< 9 December`), so
  Version 1 drops completely.
- **`plan rollback`.** Version 1 (`1 Oct–22 Dec`) was superseded on 4 November by Version 2
  (`4 Nov–22 Dec`). On 6 November the athlete rolls back to Version 1 (`set_active_macrocycle`).
  Version 1 is active again, so it comes first and claims `1 Oct–22 Dec`. Version 2 is now a
  replaced version, cut at 5 November. All its days are claimed, so it produces zero rows. The
  strip on 4 and 5 November is Version 1's mesocycle.
- **Reinstating a called-off goal (`goal edit <id> --status active`).** `archived_on` clears to
  `NULL` (§3). Because `mesocycles.end_date`, `mesocycles.deload_start`, and
  `objectives.target_date` were never mutated, the goal's active version is no longer cut and
  all original mesocycles return untouched. If a newer goal's plan already started on
  9 December, newest first keeps the newer plan from 9 December onward while the reinstated goal
  covers the uncovered days before it, still without overlap.
- **Plan superseded once, then goal called off.** Version 1 (`30 Aug–22 Dec`, superseded
  15 Oct) and Version 2 (`15 Oct–22 Dec`, active) belong to Goal A, which is called off on
  4 November. Version 2 is active, so it comes first: cut at 3 November, it claims
  `15 Oct–3 Nov`. Version 1 is cut at `min(14 Oct, 3 Nov) = 14 Oct` and claims `30 Aug–14 Oct`.
  Result: `30 Aug–14 Oct` then `15 Oct–3 Nov`.
- **A called-off plan newer than an overlapping one.** Goal A's plan (macrocycle 7) runs
  1 September to 30 November. Goal B's plan (macrocycle 9) was written later and starts on
  1 November, over A's last month. Until goal B is called off on Sunday 15 November, every view
  shows B on 1–30 November, the newest plan. After the call-off, B is cut at 14 November and
  still comes first: it keeps 1–14 November, the days trained under it, and A gets
  15–30 November back. Calling a goal off never redraws the days already trained.

### 2.4 Worked result on the two live instances (as of 12 December 2026)

**Primary instance** (16 mesocycles, 31 July 2026 to 9 April 2027, 84 previously orphaned
workout days recovered):

| Dates | Mesocycle | Plan / Goal | Version |
|---|---|---|---|
| `2026-07-31..2026-08-10` | M5 | Mac 2 (superseded 13 Aug) | replaced |
| `2026-08-11..2026-08-12` | M6 (clipped) | Mac 2 (superseded 13 Aug) | replaced |
| `2026-08-13..2026-08-16` | M12 (clipped) | Mac 4 (superseded 17 Aug) | replaced |
| `2026-08-17..2026-09-30` | M18, M19, M20 | Mac 6 · Fällanden - Witikon climb (reached) | active |
| `2026-10-01..2026-11-29` | M31, M32, M33 | Mac 10 · Alpe du Zwift (called off 9 Dec) | called off |
| `2026-11-30..2026-12-08` | M34 (clipped) | Mac 10 · Alpe du Zwift (called off 9 Dec) | called off |
| `2026-12-09..2027-04-09` | M35–M40 | Mac 11 · Final ski mountaineering session | active |

**Second athlete `piupiu`** (6 mesocycles, 30 August to 13 December 2026, 66 previously
orphaned workout days recovered):

| Dates | Mesocycle | Plan / Goal | Version |
|---|---|---|---|
| `2026-08-30..2026-09-26` | M13 (deload 20 Sep) | Mac 4 (superseded 4 Nov) · Sylvesterlauf | replaced |
| `2026-09-27..2026-10-24` | M14 (deload 18 Oct) | Mac 4 (superseded 4 Nov) · Sylvesterlauf | replaced |
| `2026-10-25..2026-11-03` | M15 (clipped) | Mac 4 (superseded 4 Nov) · Sylvesterlauf | replaced |
| `2026-11-04..2026-12-13` | M17, M18, M19 | Mac 5 (active) · Sylvesterlauf | active |

---

## 3. Storage and reversibility

- **Schema (`stamind/db/schema.py`).** Add one nullable column to `objectives`:
  `archived_on TEXT` — the athlete's local `YYYY-MM-DD` date on which the goal was called off
  (`NULL` while active or completed). Bump `SCHEMA_VERSION` from `34` to `35`.
- **Type (`stamind/types.py`).** Add `archived_on: Optional[str]` to `Objective` in column
  order (matching `PRAGMA table_info`, which `tests/test_types.py` pins).
- **Objective writes (`stamind/db/objectives.py`).** `update_objective` maintains
  `archived_on` automatically whenever `status` is passed and `archived_on` is not passed
  explicitly:
  - setting `status = 'archived'` stamps `today_str()` when the stored row's `archived_on` is
    `NULL` (preserving an existing date if already archived);
  - setting `status = 'active'` clears `archived_on = None`.

  This covers every call-off and reinstatement path (`goal rm`, `goal edit --status archived`,
  `goal edit --status active`, and chat pickers that call `goal rm`) in one place.
  `add_objective` is unchanged: no command adds a goal already called off.
- **Plan version timestamps (`stamind/db/periodization.py`).** `save_macrocycle` and
  `set_active_macrocycle` currently stamp `created_at` and `superseded_at` with
  `datetime.now(timezone.utc).isoformat()`. Switch both to
  `clock.now().astimezone(timezone.utc).isoformat()` (accessed through `stamind.clock`, never
  a by-value import) so `superseded_at` obeys `pin_clock` in tests and uses the same UTC clock
  in production.
- **Shared date-interval subtraction (`stamind/clock.py`).** Move `_subtract_spans` from
  `analytics/timeline.py` into `clock.subtract_spans(span, cutters)` so `db/mesocycles.py` and
  `analytics/timeline.py` share one implementation with no cross-layer import.
- **The day a version was replaced (`stamind/clock.py`).** `clock.local_day(iso)` already
  turns a stored UTC timestamp into the athlete's day. The timeline cuts replaced versions with
  it, and `cycle_records._replaced_on`, which repeats it, is replaced by it.
- **Staleness unaffected (`stamind/plan_inputs.py`).** `clean_goals` selects its fields
  explicitly and reads only `upcoming_objectives()`, so adding `objectives.archived_on` never
  changes `goals_hash` or trips staleness on existing plans.

---

## 4. What each surface shows

### 4.1 Calendar (`calendar.html`, `sm calendar`) and `workout list`

- **Calendar (`stamind/calendar_days.py`, `calendar_page.py`, `calendar_files.py`,
  `miniapp/calendar_logic.js`, `miniapp/calendar.js`).**
  - `calendar_days.gather` reads the full mesocycle list once from
    `dbh.get_mesocycle_timeline()` (typically 10–50 rows across years; under 1 ms).
  - Past mesocycles and their deload markers appear on the calendar grid and legend.
  - `cal.goals` stays strictly non-archived, so Calendar shows no marker for called-off goals
    (D2).
  - **Full history in bucket files without button bloat or colour shift.** Today,
    `calendar_days.gather` trims `cal.mesocycles` to `[month_start(start), max(month_end(end),
    last_goal)]` so the button URL and `calendar/index` hold the same list and colour indices
    never jump (`DESIGN_miniapp_storage.md §4`). On 12 December (`month_start = 1 November`),
    that trim drops Alpe du Zwift's M31 (October) and `piupiu`'s M13–M14 (August–October)
    from both Calendar and "Goals & plan". At the same time, the calendar button URL is
    already near its 4,736-byte limit (4,652 B measured in `DESIGN_calendar_as_written.md §6`),
    so packing every historical mesocycle into the button URL would push day sheets out of
    `fit`.
  - Solution: `Calendar.mesocycles` holds the full `get_mesocycle_timeline()`, and
    `calendar_page.window_mesocycles(cal)` slices it to `[month_start(start),
    max(month_end(end), last_goal)]` together with the count `offset` of earlier mesocycles
    before `month_start(start)`.
    - Button snapshots (`calendar_page.header`, `plan_page.snapshot`) use `window_mesocycles`
      and emit `"mo": offset` when non-zero (~3 compressed bytes).
    - Bucket files (`calendar_files.index_file` via `header(..., all_mesocycles=True)`,
      `plan_page.plan_file`) emit `cal.mesocycles` with no `"mo"` key.
      `calendar_logic.withIndex` clears `mo` to `0` so the button's offset never sticks after
      `calendar/index` arrives.
    - `calendar_logic.js` and `plan_logic.js` compute each mesocycle's strip or rail colour
      slot as `((snapshot.mo || 0) + index) % 6`. Because `cal.mesocycles` is strictly disjoint
      and sorted, `sliced[j]` is `cal.mesocycles[mo + j]`, so every window mesocycle keeps the
      exact same colour before and after the bucket file loads.
    - `calendar_page.in_schedule(cal, day)` keeps checking `cal.mesocycles`, which already
      covers every past and future month.
- **`workout list` (`stamind/cli/common.py`).** `deload_heads(workouts)` switches from
  `get_governing_mesocycles` to `get_mesocycle_timeline` so past date windows keep their deload
  headers.

### 4.2 "Goals & plan" (`plan.html`)

- Shows every mesocycle in `cal.mesocycles` (full timeline in `plan` file; window slice plus
  `"mo"` during the initial button draw).
- Shows each called-off goal that has **at least one kept mesocycle** in
  `get_mesocycle_timeline()` (`Calendar.called_off_goals`). A future goal called off before any
  mesocycle started has zero kept mesocycles and never appears.
- Each displayed called-off goal sits on `ended_date`, the `end_date` of its last kept
  mesocycle in the timeline (e.g. `2026-12-08` for "Alpe du Zwift"). Using the last kept
  mesocycle's `end_date` guarantees the goal sits on its own faded rail and never collides with
  the next goal's rail, even if a newer goal's plan started before `archived_on`.
- Companion text (`stamind/cli/render/plan_lines.py:simple_called_off_goal_line`):
  `"{emoji} {title} — {simple_date_word(ended_date)} (called off)"`, for example:
  `🚴 Alpe du Zwift — Tue Dec 08 (called off)`.
- Payload entry in `plan_page.py`: `{"t": line, "d": ended_date, "c": 1}` plus optional `"x"`
  (description).
- Rendering (`miniapp/plan_logic.js`, `miniapp/plan.js`):
  - `planRows` reads `goal.c` as `calledOff: true` and `done: true` (so the row renders faded,
    sorted right after its last mesocycle and above the "Today" line).
  - `plan.js` renders `🚫` as the node icon (beside `✅` for reached and `🎯` for upcoming).
  - `rowSheet` titles the detail sheet `"🚫 Goal called off"` and shows the goal line and
    description.

### 4.3 Progress (`sm progress`, `/api/timeline.png`, `progress.html`)

- **Fitness chart and weekly tables (`stamind/timeline_rows.py`, `analytics/timeline.py`).**
  `build_timeline_payload` passes `dbh.get_mesocycle_timeline()` into `assemble_timeline`
  instead of only the single governing macrocycle. Every past mesocycle band (completed goals,
  called-off goals, superseded plan versions) appears without overlaps on `sm progress`,
  `/api/timeline.png`, and `progress.html` (Fitness and weekly Intensity labels). Bootstrap
  inferred bands are trimmed against the entire timeline via `clock.subtract_spans`.
- **Intensity by mesocycle (`stamind/cli/progress_zones.py`, `cli/render/progress_page.py`).**
  Both read `dbh.get_mesocycle_timeline()` directly (`plan_versions.reported_mesocycles`, a
  one-line wrapper, is removed), fixing both the unclipped 9–22 December overlap on primary and
  the missing August–November mesocycles on `piupiu`. `delta_baseline` continues to break when
  `macrocycle_id` changes.
- **No goal flags for called-off goals.** `timeline_rows` keeps `objectives` non-archived only,
  so called-off goals get no vertical flag on Progress charts (D2).
- **"This plan" span button (`stamind/cli/render/progress_page.py`,
  `miniapp/progress_logic.js`).** Today `governingPlan(file)` infers the "This plan" span from
  `file.mesocycles.filter(b => b.source === "plan")`. Once `file.mesocycles` holds every
  historical plan, that filter would expand "This plan" to the athlete's whole history.
  - `progress_page.progress_file` adds `"plan": {"from": ..., "to": ...}` (or `None` when no
    governing macrocycle exists), computed from the governing goal's kept mesocycles in
    `get_mesocycle_timeline()` (matching every `macrocycle_id` returned by
    `get_macrocycle_versions(governing["objective_id"])`).
  - For primary, "This plan" spans `2026-12-09..2027-04-09` (the ski goal only). For `piupiu`,
    "This plan" spans `2026-08-30..2026-12-13` (the full build toward Sylvesterlauf, across both
    versions of that goal's plan).
  - `governingPlan(file)` in `miniapp/progress_logic.js` returns `file.plan`. The
    `source === "plan"` filter goes, and the test fixtures gain `plan` (no
    backward-compatibility code, `AGENTS.md`).

### 4.4 Adherence coverage, traceability, a new session's tag, and `sm goal list --all`

- **`get_mesocycle_ranges(start_date, end_date)` and `get_periodization_ids_for_date(date)`
  (`stamind/db/mesocycles.py`).** Both read from an internal timeline helper that pairs each
  emitted mesocycle with its `objective_id`.
  - Days *after* a goal call-off no longer read as covered by the called-off plan.
  - Past days under superseded plan versions count as covered again (so unplanned activities on
    those days grade consistently with the visible mesocycles, and event traceability finds the
    plan version that actually governed that day).
- **The plan version a new session is tagged with (`db/workout_change.py:_macrocycle_tag`).**
  When the caller names no plan version and the session carries none, the tag comes from
  `get_periodization_ids_for_date`. `goal_archive` stands sessions down by that tag, and
  `plan show -w` lists them by it. Routing the reader through the timeline moves the tag:
  - From today on, only the active versions of goals not called off cover a day, since every
    cut date of §2.1 is before today. A session written for a day after a call-off is no
    longer tagged with the called-off plan. When no other plan covers that day, it gets no
    tag, as a session written past every plan does today.
  - On a past day under a replaced version, a new session gets that version's tag, where it
    got the active version's tag, or none, before.
- **`sm goal list --all` (`stamind/cli/goals.py`).** `print_goal_row` appends
  `· called off <fmt_date(archived_on)>` when `status == 'archived'` and `archived_on` is set.

### 4.5 What does not change

- **Forward planning stays active-only.** `upcoming_objectives`, `get_active_objective`,
  `get_preceding_objectives`, `get_governing_macrocycle`, `get_covering_mesocycle`,
  `get_active_mesocycle`, and `get_governing_mesocycles` remain strictly filtered to active
  goals and active macrocycles. `workout generate`, `workout adapt`, `plan generate`,
  `plan show`, `plan versions`, `plan diff`, `plan rollback`, `status`, and `runway` are
  unaffected.
- **Chat goals view (`simple_goal_lines`) and default `sm goal list`** continue to hide
  called-off goals.
- **Strategy prompt (`history_context._mesocycle_reviews`)** already reads finished and
  cut-short mesocycles from `retrospectives`, so `plan_lineage` stays untouched.

---

## 5. Migration and live database fix

### 5.1 Migration script (`scripts/migrate_calendar_columns.py`)

- Add `("objectives", "archived_on")` to `COLUMNS`.
- Add an idempotent `backfill_archived_on(db_path) -> List[Tuple[int, str]]` helper called
  from `main()`:
  - For each row in `objectives` with `status = 'archived' AND archived_on IS NULL`, query
    `SELECT MAX(end_date) FROM retrospectives WHERE objective_id = ? AND ended_by = 'called_off'`.
  - If a date is returned, set `archived_on = clock.shift(max_end_date, 1)` (the exact inverse
    of `cycle_records.record_call_off`, which stores `end_date = shift(today, -1)`).
  - If no `called_off` retrospective exists, leave `archived_on` as `NULL`.
- Effect on the two live databases:
  - **Primary:** stamps Goal 4 ("Alpe du Zwift") with `archived_on = '2026-12-09'` from
    retrospectives #401/#402 (`end_date = '2026-12-08'`).
  - **`piupiu`:** zero archived goals; backfill writes zero rows. Its August–November mesocycles
    recover automatically from `macrocycles.superseded_at` (`2026-11-04T10:21:44Z`).

### 5.2 Live deployment on `vm` (only after implementation is approved and landed)

1. **Back up both live databases first (D4):**
   - Cloud backups: `ssh vm 'cd ~/Stamind && ./sm data backup && ./piupiu-sm.sh data backup'`.
   - Local WAL-safe SQLite `.backup()` snapshots beside both databases
     (`stamind.db.bak-<timestamp>` and `piupiu/stamind.db.bak-<timestamp>`), verified non-empty
     and passing `PRAGMA integrity_check`.
2. **Stop both bots.** The migration script runs with the bots stopped (its docstring says
   why). After the pull, every command a bot starts runs the new code. The first one to open a
   database stamps version 35 before the column exists, and its read of `archived_on` fails.
   - On `vm`, `tmux attach -t code`, then Ctrl-C in the window of `./sm-bot` and in the window
     of `./piupiu-sm-bot.sh`. Ctrl-C ends the supervisor and its worker.
   - `ssh vm "pgrep -af '[s]tamind_bot.py'"` then lists nothing.
3. **Pull and migrate both instances:**
   - `ssh vm 'git -C ~/Stamind pull --ff-only'`.
   - Run `venv/bin/python scripts/migrate_calendar_columns.py` for primary and
     `STAMIND_CONFIG=piupiu/config_piupiu.yaml venv/bin/python scripts/migrate_calendar_columns.py`
     for `piupiu`.
   - Verify `objectives.archived_on = '2026-12-09'` on primary Goal 4 and `PRAGMA
     integrity_check` on both databases.
4. **Republish all pages' files on both instances** (rebuilds historical month files,
   `calendar/index`, `plan`, and `progress` in GCS):
   - `ssh vm 'cd ~/Stamind && ./sm data publish && ./piupiu-sm.sh data publish'`.
5. **Start both bots again** in the same two tmux windows (`./sm-bot`, `./piupiu-sm-bot.sh`).
   Their buttons then carry the new code. `ssh vm "pgrep -af '[s]tamind_bot.py'"` lists two
   workers.

---

## 6. Not handled

- **Legacy archived goals with no `called_off` retrospective.** `archived_on` stays `NULL` and
  their past mesocycles are not shown; Stamind never guesses a call-off date from noisy data.
- **A session already completed on the day a goal is called off.** `goal_archive` still voids
  live sessions from `today` onward (as on 9 December when a completed morning yoga session
  became an unplanned activity). Separate behaviour, out of scope here.
- **Branching the cutoff on whether today's session was completed.** Ruled out by the author
  (D3); fixed `day - 1` keeps one rule across `goal rm`, `plan generate`, `cycle_records`, and
  `constraint rm`.
- **`goal rm --purge` and `plan rm`.** Both stay hard deletes; their past mesocycles are
  deleted intentionally.
- **Unpublished bot showing mesocycles older than the 10-week window.** Without bucket storage,
  button snapshots carry only the window slice from `month_start(start)` onward to stay inside
  Telegram's URL budget.
- **Zone deltas across a plan version replacement.** `plan_versions.delta_baseline` continues
  to break on `macrocycle_id` change, so the first mesocycle of a replacement plan prints no
  delta against the clipped mesocycle of the superseded version.
- **Short leftover mesocycles.** A replaced version that governed only a few days leaves a
  mesocycle of a few days. On the primary instance, 11–12 August and 13–16 August are
  mesocycles of their own on every view, `sm progress intensity --mesocycles` included. They
  are true, and no view merges them.

---

## 7. Choices made without asking

The author rules on each. A review may object in the last column; it may not remove or change a
choice.

| # | Choice | Why | Chosen over | Review |
|---|---|---|---|---|
| 1 | Record `objectives.archived_on` and clip on read, never mutating `mesocycles.end_date` or `objectives.target_date` (§3). | Keeps `goal rm` and `goal edit --status active` 100% reversible: reinstating brings back the exact original dates, deloads, and future mesocycles. | Overwriting `mesocycles.end_date` and deleting future mesocycles when calling a goal off (irreversible). | |
| 2 | Put the full mesocycle timeline in `calendar/index` and `plan` bucket files, keep the window slice in button URLs, and pass `"mo"` colour offset in button URLs (§4.1). | On 12 December `month_start(window[0])` is 1 November, which would hide Alpe du Zwift's M31 and `piupiu`'s M13–M14 on Calendar and "Goals & plan". `"mo"` costs ~3 compressed bytes in the button URL and keeps colours identical when bucket files arrive. | Leaving `calendar/index` and `plan` clipped at `month_start(window[0])` (drops October/September mesocycles today), or putting all mesocycles into the tight 4.7 KB calendar button URL. | No objection. The review dropped one bullet under it: `in_schedule` keeps `cal.mesocycles`, since a month file's own `gather` already covers its month (§4.1). |
| 3 | Place a called-off goal on "Goals & plan" at the `end_date` of its last kept mesocycle (§4.2). | Guarantees the goal sits on its own faded rail and never lands on the next goal's rail if a newer plan started before `archived_on`; equals `archived_on - 1` on normal call-offs like 8 December. | `min(target_date, archived_on - 1)` (could land inside a newer plan's first mesocycle if that plan started a day earlier). | |
| 4 | Omit a called-off goal from "Goals & plan" when it has zero kept mesocycles (§4.2). | A future goal called off before training for it began has no past training to remember and would only clutter the timeline. | Showing every archived goal with `archived_on` set, even unstarted ones. | |
| 5 | Progress page `"This plan"` span (`file.plan`) covers all kept timeline mesocycles of the governing **goal** across all its plan versions (§4.3). | When `plan generate` replaces a plan mid-way (like `piupiu` on 4 November), "This plan" shows the whole build toward that goal (30 Aug–13 Dec) instead of truncating at the replacement date. | Scoping `file.plan` to the single active `macrocycle_id` only (4 Nov–13 Dec on `piupiu`). | |
| 6 | Route `get_mesocycle_ranges` and `get_periodization_ids_for_date` through the same timeline (§4.4). | Stops days after a call-off from reading as covered by the called-off plan, and restores coverage for past days under superseded plans so adherence matches every visible view. | Leaving both queries untouched (keeps stale post-call-off coverage and misses superseded plan coverage). | No objection, but rule it knowing it also moves the plan-version tag of a new session written with none (§4.4). |
| 7 | Switch `save_macrocycle` and `set_active_macrocycle` timestamps to `clock.now()` (§3). | Makes `superseded_at` obey `pin_clock` in tests and match the rest of the app's clock contract. | Keeping raw `datetime.now(timezone.utc)` and patching `datetime` in tests. | |
| 8 | Append `· called off <date>` to archived rows in `sm goal list --all` (§4.4). | Makes `archived_on` visible on the terminal without adding a new command or flag. | Hiding `archived_on` from `goal list --all`. | |
| 9 | Use `🚫`, `"{emoji} {title} — {date} (called off)"`, and sheet title `"🚫 Goal called off"` on "Goals & plan" (§4.2). | Clearly contrasts with `✅` ("Goal reached") and `🎯` ("Goal") on the same timeline. | Reusing a grey `🎯` or omitting the `(called off)` suffix. | |

---

## 8. Touch points

Schema version bumps from `34` to `35` (one nullable column `objectives.archived_on`).

| File | Change |
|---|---|
| `stamind/db/schema.py` | Add `archived_on TEXT` to `objectives`; bump `SCHEMA_VERSION` to `35`. |
| `stamind/types.py` | Add `archived_on: Optional[str]` to `Objective`. |
| `stamind/clock.py` | Add `subtract_spans(span, cutters)` for inclusive `YYYY-MM-DD` interval subtraction. `local_day` exists and is reused (§3). |
| `stamind/db/objectives.py` | Auto-stamp/clear `archived_on` on status transitions in `update_objective`. |
| `stamind/db/periodization.py` | Stamp `created_at` and `superseded_at` via `clock.now().astimezone(timezone.utc)`. Fix the docstrings of `get_previous_macrocycle_version` and `get_preceding_macrocycle`: a replaced version may have been trained, up to the day before it was replaced. |
| `stamind/db/mesocycles.py` | Add `_mesocycle_timeline_entries` (one query) and `get_mesocycle_timeline`; route `get_mesocycle_ranges` and `get_periodization_ids_for_date` through it, which also moves the fallback tag of `workout_change._macrocycle_tag` (§4.4); keep forward-planning readers active-only. |
| `stamind/calendar_days.py` | Populate `Calendar.mesocycles` from `get_mesocycle_timeline()` and `called_off_goals` (archived with `archived_on` and >= 1 kept mesocycle). |
| `stamind/cli/render/calendar_page.py` | Add `window_mesocycles(cal)`; emit `"mo"` in `header` when `offset > 0` and accept `all_mesocycles=True` for bucket files. |
| `stamind/cli/render/calendar_files.py` | Build `index_file` with `calendar_page.header(cal, at, all_mesocycles=True)` (no `"mo"` key). |
| `stamind/cli/render/plan_lines.py` | Add `simple_called_off_goal_line(goal, ended_date)`. |
| `stamind/cli/render/plan_page.py` | Emit `called_off_goals` (`c: 1`, `d: ended_date`) in `snapshot` and `plan_file`; slice via `window_mesocycles` (with `"mo"`) in `snapshot` and emit `cal.mesocycles` (no `"mo"`) in `plan_file`. |
| `stamind/timeline_rows.py`, `analytics/timeline.py` | Feed `get_mesocycle_timeline()` into `assemble_timeline`; reuse `clock.subtract_spans`. |
| `stamind/plan_versions.py`, `cli/progress_zones.py` | Drop `reported_mesocycles(dbh)`; read `dbh.get_mesocycle_timeline()` directly in `progress_zones.py` and `progress_page.py`. |
| `stamind/cycle_records.py` | Replace `_replaced_on` with `clock.local_day`. |
| `stamind/cli/render/progress_page.py` | Fetch `get_mesocycle_timeline()` once in `progress_file`, passing it to `_governing_plan` (`"plan"`) and `_zones`. |
| `stamind/cli/common.py` | Switch `deload_heads` to `get_mesocycle_timeline`. |
| `stamind/cli/goals.py` | Append `· called off <date>` in `print_goal_row` when `archived_on` is set. |
| `miniapp/calendar_logic.js`, `calendar.js` | Apply `snapshot.mo || 0` to strip and legend colour slots; clear `mo` in `withIndex`. |
| `miniapp/plan_logic.js`, `plan.js` | Apply `snapshot.mo || 0` to rail colour slots; handle `goal.c` (`calledOff: true`, `done: true`, `🚫` node, `"🚫 Goal called off"` sheet title). |
| `miniapp/progress_logic.js` | Read `file.plan` in `governingPlan(file)`; the band filter goes. |
| `scripts/migrate_calendar_columns.py` | Add `("objectives", "archived_on")` and idempotent `backfill_archived_on(db_path)`. |
| `designs/DESIGN_miniapp_storage.md` §4 & §16, `DESIGN_backward_evaluation.md` §14, `DESIGN_calendar_miniapp.md` §3.7 | Amend paragraphs on mesocycle list scope, called-off goal history, and "Goals & plan" entries. Two items of §16 go: "A month before the list of mesocycles", and "Two plans that overlap before the window", since the timeline no longer depends on the range built. |
| `designs/DESIGN_plan_rollback.md` §6.1, `DESIGN_intensity_distribution.md` §4.1 | Amend the lines saying a replaced version describes training that never happened: it was trained up to the day before it was replaced. |
| `docs/DOMAIN_MODEL.md` | Add `objectives.archived_on` and `get_mesocycle_timeline`; amend the "never trained" line of the readers' table. |
| `docs/ARCHITECTURE.md` | Update `objectives` columns, `SCHEMA_VERSION`, `clock.subtract_spans`, `db/mesocycles.py`, `calendar_days.py`, and §15 entry if needed. |

---

## 9. Tests and dry-run verification

- **Schema & migration tests:**
  - Update `tests/test_db_lifecycle.py` for `SCHEMA_VERSION = 35` and the new fingerprint.
  - Extend `tests/test_migrate_calendar_columns.py` to test adding `objectives.archived_on`,
    backfilling from a `called_off` retrospective (`2026-12-08` -> `2026-12-09`), leaving an
    unbacked archived goal `NULL`, and idempotency.
- **Python unit and integration tests (`tests/test_past_mesocycles.py`, `test_page_files.py`):**
  - Calling off a goal stamps `archived_on`, clips the in-flight mesocycle to yesterday, drops
    unstarted mesocycles, drops a deload past the cutoff, keeps finished mesocycles, and
    preserves a deload already started before the cutoff.
  - Reinstating a goal clears `archived_on` and restores the original mesocycles and dates.
  - Superseding a plan keeps finished and clipped mesocycles without duplicating days covered
    by the active version, including same-day `plan generate`, multi-version history, and
    `plan rollback`.
  - Multi-version called-off goal (superseded once, then called off).
  - A called-off plan newer than an overlapping active plan keeps the days before its call-off
    (§2.3).
  - Archived goal with `archived_on IS NULL` is skipped cleanly.
  - `calendar_days.gather`, `calendar_page`, `calendar_files.index_file`, and `plan_page`:
    button snapshots carry the window slice plus `"mo"`, bucket files carry the full timeline
    with no `"mo"`, colour slots match across both draws; called-off goals appear on
    "Goals & plan" on their last kept mesocycle's `end_date` with `c=1` only when they have
    kept mesocycles, and never appear in `cal.goals` or on Calendar.
  - `timeline_rows`, `progress_zones`, and `progress_page`: all kept mesocycles appear
    without overlap, `file.plan` stays scoped to the governing goal, and called-off goals get
    no goal flag.
  - `get_mesocycle_ranges` and `get_periodization_ids_for_date`: stop covering days on or
    after `archived_on`, and cover past superseded days.
  - `workout_change._macrocycle_tag`: a session written with no tag on a day after a call-off
    gets the covering plan's tag or none, never the called-off plan's; on a past day under a
    replaced version, that version's.
  - Forward-planning readers (`get_covering_mesocycle`, `get_governing_mesocycles`,
    `upcoming_objectives`) remain strictly active-only.
- **Mini App JS tests (`node --test miniapp/tests/*.test.mjs`):**
  - `miniapp/tests/calendar.test.mjs`: `mo` offset in legend/colour slot and `withIndex`
    clearing `mo`.
  - `miniapp/tests/plan.test.mjs`: `mo` offset on rail colour, called-off goal sorting, faded
    row, `calledOff: true`, and `rowSheet` title `"🚫 Goal called off"`.
  - `miniapp/tests/progress.test.mjs`: `governingPlan` reading `file.plan` (present and
    `null`).
- **Dry-run on copies of both mirrored live databases:**
  - Copy `/home/code/Stamind_backup/stamind.db` and
    `/home/code/Stamind_backup/piupiu/stamind.db` into `/tmp` (never touching `Stamind_backup`
    or `vm`), run `migrate_calendar_columns.py` on the copies, and verify the exact output of
    `get_mesocycle_timeline()`, `plan_file()`, `index_file()`, and `progress_file()` matches
    the tables in §2.4.

---

## Decisions Log

| # | Topic | Decision | Why | Source | Date |
|---|---|---|---|---|---|
| D1 | Which actions keep past mesocycles | Both calling a goal off (`goal rm` / `goal edit --status archived`) and replacing a plan mid-way (`plan generate`) | Both currently erase real past training phases (primary Dec 9 call-off and `piupiu` Nov 4 replacement) | Author | 2026-12-12 |
| D2 | Where called-off goals themselves appear | "Goals & plan" (`plan.html`) only, marked as called off; Calendar and Progress show past mesocycles only | Keeps Calendar and Progress clean while showing why a past stretch ended on the plan timeline | Author | 2026-12-12 |
| D3 | Cutoff day rule | Fixed `day - 1` (`archived_on - 1`, `local_day(superseded_at) - 1`), not branching on whether today's session was completed | Matches `cycle_records` and `constraint rm`; avoids multi-session/rest-day ambiguity and `workout generate` would likely keep the day's session anyway | Author | 2026-12-12 |
| D4 | Live database fix | Fix both primary and `piupiu` after approval, backing up both databases first (cloud + local SQLite `.backup()`) | Ensures safe rollback before running the one-off migration and republishing pages | Author | 2026-12-12 |
