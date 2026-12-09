# Design: Plan feedback as a captured log (`plan feedback`)

Redesign of the `plan feedback` command: selector-free capture into an append-only log, optional
human-addressable filing, no LLM call anywhere in the capture path. Replaces the
`--macro`/`--meso ID` overwrite-slot interface.

## 1. Motivation

Four defects, one command:

1. **Routing in database coordinates.** `--meso 7` requires a `plan show` detour to learn that
   "Climb-Specific Transmutation" is row 7, and "either `--macro` or `--meso` is mandatory" makes
   the athlete file the note before they can say it. The mesocycle has a name; its address should
   not be an autoincrement integer.
2. **A grammar the CLI already outgrew.** `--macro`/`--meso` predates DESIGN_cli_selectors.md and
   was never migrated, so the one command that should read most like talking to a coach is the one
   that reads most like database administration.
3. **An overwrite slot.** Feedback is one `UPDATE … SET feedback = ?` per macro/meso row: a second
   thought silently replaces the first, and merging two thoughts means `--edit` plus hand-editing.
   Telling the coach something should be additive.
4. **The `--force` wart.** Saved feedback does not count as a plan-input change, so the command
   ends by instructing `plan generate --force`. Feedback *is* a change to the plan's inputs;
   needing `--force` to apply it is the regeneration gate misfiring.

And the fact that unlocks the redesign: at regeneration time,
`stamind/coach/service/planning.py` concatenates **all** feedback — macro plus every mesocycle,
labeled by phase — into a single prompt section that `plan generate`'s model call reads whole.
Routing at capture time therefore decides a label and a storage row, never what the model
considers. The current interface demands careful filing for a reader that reads the whole cabinet
anyway.

## 2. Mental model

A feedback note is a message **addressed to the next plan version**, written while the current one
is in force. Notes accumulate against the active macrocycle; `plan generate` reads them all;
applying the new version consumes them, in the sense that they stay attached to the now-superseded
macrocycle as history. `plan rollback` restoring a superseded version brings its notes back to
pending — intended: rolling back abandons the version that addressed them, so their concerns
reopen.

**No LLM at capture.** The understanding step belongs to the regeneration call, which happens
anyway and is the only consumer of the result. This is the same-call folding that
`workout adapt --message` already established (the note is "passed to the SAME LLM" doing the
adaptation — stamind/coach/service/adapt.py). Capture itself is an INSERT: milliseconds,
offline, nothing to misroute. Consequence: the echo confirms the note was *recorded*, not
*understood*; a misreading surfaces at the gate that already exists for it — `plan generate`'s
preview-and-confirm.

Where this sits among the real-world-context channels (the boundary lines do not move):

| Channel | Carries |
| --- | --- |
| `constraint add` | What the coach must work around, from one date to another |
| `signal add` | Observations (alcohol, poor sleep, stress) that explain mornings |
| `workout adapt -m` | In-the-moment capture, classified into constraint or one-off nudge |
| `plan feedback` | **Opinions about the plan itself**, consumed at the next regeneration |

Amended 2026-10-01 (DESIGN_cycle_retrospective.md §4): the answer to "how did it go?" is one
more channel from the athlete. Stamind asks it once, when a mesocycle reaches its end. The
answer says how a finished stretch of training went. It is stored with the record of that
mesocycle, and every later `plan generate` reads it there. A note of `plan feedback` is about
the plan in force, and only the next `plan generate` reads it.

## 3. Goals / Non-goals

Goals:

- Capture with no selector, no flags, no IDs: `sm plan feedback "…"` and you have your prompt back.
- Optional explicit filing addressed the way the athlete thinks: mesocycle name, date, or bare `-m`
  for the current mesocycle. IDs keep working.
- Append semantics with visible history and per-note removal.
- Pending feedback counts as a regeneration trigger; `--replan` collapses the two-step entirely.
- Consumption quality unchanged or better: the regen prompt still sees everything, now dated and
  ordered.

Non-goals:

- **No LLM routing at capture** (§11: latency it can't pay for, buying a label the regen ignores).
- **No unified inbox** (`sm coach "…"` classifying nudge/constraint/feedback in one place). That
  is the plausible end-state and this log is its natural substrate, but it reorganizes the channel
  taxonomy and deserves its own design (DESIGN_capture_inbox.md, unwritten).
- **No range-grammar extension across the CLI.** The new `-m` atoms (§5) are defined in the shared
  selector module so every command can adopt them later, but rewiring `resolve_window` and its
  consumers is a follow-up, not this change.
- **No web write path.** The dashboard stays read-only; it re-renders what changed (§8).

## 4. Command surface

```
plan feedback                          List pending notes for the active goal's plan
plan feedback "text"                   Append a plan-level note
plan feedback "text" -m               Append a note filed to the current mesocycle
plan feedback "text" -m ATOM          … filed to the mesocycle ATOM resolves to (§5)
plan feedback --rm ID [-y]             Delete one pending note (y/N confirm unless -y)
plan feedback … -g ID                  Target another goal's plan (default: the plan -m names,
                                       else the soonest active goal)
plan feedback "text" --replan          Append, then enter the regeneration flow immediately
plan generate --feedback "text"        The same as --replan, typed from the generate side
```

Removed, deliberately:

- `--macro` — bare text *is* plan-level; there is nothing left for the flag to say.
- `--meso ID` — folded into `-m` (§5), which still accepts the ID.
- `--edit` — curating a log in `$EDITOR` is fiddly, and the editor does not exist over the
  Telegram bot. Rewording is `--rm` + re-add. Revisit only if genuinely missed.

Echoes, exactly:

```
Noted [id 12, plan-level]: "the Friday sessions should progress duration, not surges"
2 notes pending — they feed the next plan generate (--replan runs it now).
```

with `[id 13, filed: Climb-Specific Transmutation]` for a filed note. The bare listing prints
`[id] date · plan-level|<mesocycle name> · text`, **oldest first** — one ordering everywhere
(listing, `plan show`, prompt), so the log always reads as a conversation in the order it happened.
Empty listing prints one line saying how to add a note.

Fit with DESIGN_cli_noargs.md: the bare run is read-only listing (bucket 1); `--rm` with no ID
gets the §a missing-argument treatment. Over the bot every form is one-line and editor-free;
`--rm` follows the destructive-command rule (declined without `-y`, since the bot cannot confirm).

`--replan` runs the same flow as `plan generate` for that goal after saving — preview, then a
human `y`, per the constraints precedent that nothing regenerates a plan without one
(stamind/cli/constraints_plan.py §7 note). It does not imply `--force`; it does not need to (§7).

`plan generate --feedback "text"` is the same thing for an athlete who starts from `plan
generate`. It files a plan-level note exactly as `plan feedback "text"` does, then runs the
generate flow. So if the athlete declines the new plan, the note stays pending, as it does after
`--replan`. It has no `-m`: that letter means "mesocycle" everywhere in the command tree
(DESIGN_cli_selectors.md §5), and the athlete can name the mesocycle in the note itself. Two
cases are refused before any data is pulled. A goal range (`-g ..3`) is refused, because a note
goes to one plan. A goal with no plan yet is refused, because there is no plan to give feedback
on; the refusal points to the goal's description, which the first plan already reads.

Which plan a note joins: without `-g`, `-m` searches the active plans of every upcoming goal, and
the mesocycle it lands on decides the plan — a mesocycle ID, a date or a name already says which
plan it means, so asking for `-g` as well is friction. Where two plans cover one day, the soonest
goal's wins, as it does for a note with no `-m`. With `-g`, `-m` resolves inside that goal's plan
only, and a mesocycle ID belonging to a different goal's plan errors naming the goal it belongs
to. When the note lands on a plan other than the soonest goal's, the echo says so and names
`plan generate -g ID`, since a bare `plan generate` would plan the soonest goal instead.

## 5. The `-m` atom, humanized

`-m [ATOM]` names **one** mesocycle; range spellings (`3..5`) are rejected by name — a note files to
one mesocycle. The atom set extends the shared grammar's "a mesocycle ID":

| ATOM | Resolves to |
| --- | --- |
| bare integer | Mesocycle ID (a bare number is never a date — DESIGN_cli_selectors.md §1); must belong to a plan searched (§4) |
| date atom: `2026-09-05`, `today`, `-7d`, `+2w` | The mesocycle whose start–end range contains that day |
| anything else | Case-insensitive infix of a mesocycle *name*; must match exactly one |
| *(absent)* | The mesocycle containing today — same meaning bare `-m` already has in the shared grammar |

Date atoms reuse the `-d` atom parser. An unsigned span (`7d`) is rejected by name: it describes a
window, not a day. A name infix matching zero or several mesocycles errors and lists the searched
mesocycles (name + dates, grouped by goal when several plans were searched) to retry against — an
error listing, not an interactive picker, so the bot behaves identically.

All resolution happens against **active** macrocycles only. Filing to a superseded version is
meaningless for steering the next one, so a mesocycle ID outside the active plans errors (this
tightens today's unchecked `get_mesocycle`).

The resolver lives in `stamind/cli/selectors.py` beside the range machinery, as a single-atom
function the range grammar can lift the day every command wants `workout list -m climb`. Add a
forward-note to DESIGN_cli_selectors.md §1 that `-m` atoms gain dates and name-infixes here first.

## 6. Data model & migration

```sql
CREATE TABLE plan_feedback (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    macrocycle_id INTEGER NOT NULL REFERENCES macrocycles(id),
    mesocycle_id  INTEGER REFERENCES mesocycles(id),   -- NULL = plan-level
    created_at    TEXT NOT NULL,                        -- ISO-8601 UTC, full precision
    text          TEXT NOT NULL
);
```

When `mesocycle_id` is set, `macrocycle_id` is that mesocycle's parent — stored anyway, because
every read is per-plan and the join buys nothing.

**Pending** := rows whose `macrocycle_id` is the goal's active macrocycle. There is no consumed
flag: **supersession is the consumption event.** A regeneration that is previewed but declined
leaves the macro active and the notes pending — correct, nothing consumed them. Rollback makes a
superseded macro active again and its notes return to pending (§2).

Migration — one-off, per AGENTS.md (single user, no backward-compat scaffolding):

1. Bump `SCHEMA_VERSION`; create the table.
2. Backfill each non-empty `macrocycles.feedback` / `mesocycles.feedback` as one row.
   `created_at` := the owning macro's `created_at` (mesocycles carry none; the parent's is the
   best available and only orders a one-off backfill).
3. `ALTER TABLE macrocycles DROP COLUMN feedback` and likewise on `mesocycles` (precedent: the
   constraints table dropped `binding`/`sport`/`type` the same way).
4. `stamind/types.py`: drop the two `feedback` fields; add a `PlanFeedback` TypedDict.

## 7. Consumption

**Gate.** `plan_generate` currently skips when an active macro exists, `--force` is absent, and
the goals/constraints/config hashes all match. OR one more disjunct into that test: *pending
feedback exists*. Notes are plan inputs; their presence makes regeneration proceed without
`--force`. `_FEEDBACK_REGEN_NOTE` and its `--force` advice die with this — the append echo (§4)
replaces them.

For the same reason, `plan generate` does not ask "an input changed, regenerate?" while notes are
pending. Example: the athlete edited their profile on Monday and left a note on Tuesday. On
Wednesday `plan generate` would ask about the profile edit, and a "no" would print "keeping the
current plan" just before the note rewrote it anyway. The new plan is built from the current
inputs, so the profile edit reaches it without the question.

**Prompt.** In `stamind/coach/engine/planning.py`, the `### ATHLETE FEEDBACK ON THE PREVIOUS
PLAN` section becomes:

```
### ATHLETE FEEDBACK ON THE CURRENT PLAN
Verbatim notes from the athlete about the plan in place, oldest first. A note marked
(phase: <name>) was filed against that mesocycle; unmarked notes address the plan as a whole.
- [2026-08-12] (phase: Climb-Specific Transmutation) "the Friday sessions should progress
  duration at 95-100% instead of surges"
- [2026-08-13] "drop the second FTP test"
You MUST address every note: revise the macrocycle strategy and/or the duration, boundaries,
and focuses of individual mesocycles accordingly (e.g. scheduling more rest, changing mesocycle
emphasis, extending/shortening specific cycles), while continuing to respect overall sports
science principles and guidelines.
```

Oldest first so later notes read as amendments of earlier ones ("actually, keep the second test").
Filed notes carry the phase **name** — names survive version churn; IDs do not. The service layer
(`stamind/coach/service/planning.py`) assembles the list from pending rows joined with mesocycle
names, replacing today's slot-reading code.

**Not consumers.** `workout generate` and `workout adapt` keep reading only the mesocycle focus
text and constraints. A note reshapes workouts *by reshaping the plan first*; a note that must
skip the plan is what `workout adapt -m` is for (§12 revisits).

## 8. Display

- **`plan show`**: the two per-slot renders (macro text + per-meso indented text) become one
  `ATHLETE FEEDBACK` section after the strategy: `[id] date · plan-level|<mesocycle name> · text`,
  oldest first, qualified "(pending — feeds the next plan generate)" when the shown macrocycle is
  active and "(consumed by the successor version)" when superseded.
- **`plan diff`**: the feedback panel stops prose-diffing a slot and lists each side's attached
  notes; for adjacent versions old→new that reads as "what drove the change".
  `stamind/plan_versions.py`, shared with `/api/plan/diff`.
- **`status`**: when pending notes exist, one line near the plan section:
  `Plan feedback: 2 pending — plan generate will address them.`
- **Web dashboard** (read-only, unchanged contract): the `strategy-feedback` and
  `cycle-details-feedback` panels render the pending list (date, filing, text) from the same DB
  helper; the explanatory note in `static/plan.js` updates.

## 9. Code touch points

Per house convention, code carries a one-line why plus a §-pointer to this document; the rationale
is not restated in comments.

| File | Change |
| --- | --- |
| `stamind/cli/plans/` | Parser rebuilt (§4); `run_plan_feedback` rewritten around append/list/rm/replan; `plan show` + versions rendering (§8); `_FEEDBACK_REGEN_NOTE` removed |
| `stamind/cli/selectors.py` | Single-target mesocycle atom resolver (§5) |
| `stamind/db/periodization.py` | `update_macrocycle_feedback`/`update_mesocycle_feedback` replaced by `add_plan_feedback` / `list_plan_feedback(macrocycle_id)` (joined with meso names) / `rm_plan_feedback` |
| `stamind/db/schema.py` | Migration §6 |
| `stamind/types.py` | Drop `feedback` fields; add `PlanFeedback` |
| `stamind/coach/service/planning.py` | Regen gate disjunct; pending-notes prompt assembly (§7) |
| `stamind/coach/engine/planning.py` | Section text (§7) |
| `stamind/plan_versions.py` | Feedback panel → note lists (§8) |
| `stamind/cli/status.py` | Pending-count line (§8) |
| `stamind_web.py` + `static/plan.js`/`index.html`/`style.css` | Render pending list (§8) |
| `README.md` | Steering-channels table row + the `plan feedback` mentions |
| `ARCHITECTURE.md` | Schema tables (macrocycles/mesocycles rows → `plan_feedback` table), command table rows for `plan feedback`/`plan diff`, prose mentions of the feedback flow |
| `tests/test_feedback.py` | Rewritten (§10) |

## 10. Tests

`tests/test_feedback.py`, rewritten around the log:

- Atom resolution: ID inside/outside the active plan; date atoms including signed offsets; span
  (`7d`) rejected; name infix unique / ambiguous / missing; bare `-m`.
- Append / list ordering / `--rm` with and without `-y`.
- Lifecycle: pending → consumed on generate-supersede; declined preview leaves pending; rollback
  resurrects.
- Migration: backfill of both slot kinds, timestamps, columns dropped.
- Prompt assembly: ordering, phase labels, section absent when no notes pending.
- Gate: pending notes ⇒ regeneration proceeds without `--force`; none ⇒ the unchanged-inputs skip
  still holds.
- Bare no-args run lists and writes nothing; `--replan` reaches the confirm gate and writes no
  plan on `n`.

## 11. Alternatives considered

- **LLM routing at capture.** Adds 2–10 s (one model menu, no fast tier — DESIGN_model_selection)
  to a command that must feel instant, to buy a label the regeneration ignores (§1). Rejected on
  latency. The log leaves the door open: a later change could file pending notes as a rider on a
  call that already happens (the nightly adapt), the same-call pattern again — cosmetic only, so
  it can wait indefinitely.
- **Keyword/date heuristics at capture.** Free, but a heuristic that guesses wrong files the note
  silently under the wrong mesocycle; labels are not worth brittleness. Explicit atoms only.
- **Keeping `--edit`.** Editor curation of a multi-entry log is fiddly and bot-hostile;
  `--rm` + re-add covers rewording.
- **A `next` keyword atom.** Collides with plausible mesocycle names; `+2w` says it
  deterministically.
- **Unified inbox (`sm coach`).** The right end-state; out of scope here (§3). This table is its
  substrate.

## 12. Open questions

- Should `workout generate` inject pending notes filed to the mesocycles it is generating for? Lean
  no: it blurs the "notes reshape workouts via the plan" line (§7) and adds a second consumer with
  its own lifecycle questions. Revisit if the feedback → `plan generate` → `workout generate`
  two-step proves heavy in practice.
