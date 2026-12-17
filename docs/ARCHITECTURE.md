# Stamind Architecture & System Manifest

This is the map a coding agent reads before its first grep; `AGENTS.md` (under *Code*)
says what it holds and what it does not. Each concept has one home here, and the other
sections point at it. The *why* lives in the `DESIGN_*.md` files, and
[§15](#15-design-rationale--history) holds the decisions with no design doc of their own.

## Contents

1. [System Overview](#1-system-overview)
2. [Module Map](#2-module-map) · [Change recipes](#change-recipes-where-to-edit-for-a-given-task)
3. [coach Package Architecture](#3-coach-package-architecture)
   · [CoachEngine](#coachengine) · [CoachService](#coachservice)
4. [Database — Key Patterns](#4-database--key-patterns)
5. [Database Schema](#5-database-schema) — [workouts](#workouts) · [Workout state: three axes](#workout-state--three-orthogonal-axes-not-one-enum) · [other tables](#completed_activities)
6. [Singletons](#6-singletons)
7. [CLI Commands Reference](#7-cli-commands-reference) · no §8: the web dashboard's section was
   cut, and the numbers after it stay because code, tests and designs cite them
9. [Configuration (`config.yaml`)](#9-configuration-configyaml)
10. [Key Data Flows](#10-key-data-flows) — [Plan gen](#plan-generation-plan-generate) · [Workout gen](#workout-generation-workout-generate) · [Adaptation](#daily-adaptation-workout-adapt) · [Data pull](#data-pull-data-pull-and-auto-ensure) · [Analysis](#data-analysis-data-bootstrap--data-reflect)
11. [Terminology: Plans vs. Workouts](#11-terminology-plans-vs-workouts)
12. [Sports Science & Coaching Mathematics](#12-sports-science--coaching-mathematics)
13. [Daily Signals (Calendar Ingest)](#13-daily-signals-calendar-ingest)
14. [Testing](#14-testing)
15. [Design Rationale & History](#15-design-rationale--history)
16. [Gym Logger (Telegram Mini App)](#16-gym-logger-telegram-mini-app)
17. [Calendar (Telegram Mini App and `sm calendar`)](#17-calendar-telegram-mini-app-and-sm-calendar)

---

## 1. System Overview

Stamind is a local AI sports-science coaching application. The user
configures goals and constraints; Stamind generates periodized training plans
(macrocycle → mesocycles) and workout schedules (microcycles), then adapts the sessions to
Garmin metrics and the athlete's words. The sessions can be pushed to Google Calendar.

```
  +--------------------------------------------------+
  |               User Interface Layer               |
  |  stamind_cli.py (dispatcher) + stamind/cli/  |
  |  stamind_bot.py + stamind/chat/ (Telegram → CLI) |
  |  miniapp/ (the Telegram pages)                   |
  +---------------------------+----------------------+
                              |
  +---------------------------v----------------------+
  |               Coaching Logic Layer               |
  |  stamind/coach/service/ ─ CoachService          |
  |    │ reads the DB, drives the LLM calls           |
  |  stamind/coach/engine/  ─ CoachEngine           |
  |    │ pure logic: prompt building, LLM calls       │
  |  stamind/coach/formatting.py (prompt helpers)  |
  |  stamind/strength/ (strength planner, gym log)   |
  |  stamind/openrouter.py  (OpenRouter LLM client) |
  |  stamind/plan_inputs.py (what shapes a plan)    |
  |  stamind/plan_versions.py (versions, diffs)      |
  +---------------------------+----------------------+
                              |
  +---------------------------v----------------------+
  |              Training Maths Layer                |
  |  stamind/analytics/                             |
  |    load pmc compare weekly_evidence adherence     |
  |    intensity zone_tables mesocycle_report         |
  |    written_week                                   |
  |    progression timeline runway chart baselines    |
  |    rows in, numbers out: opens no database        |
  +---------------------------+----------------------+
                              |
  +---------------------------v----------------------+
  |              Data & Integration Layer            |
  |  stamind/db/              (SQLite CRUD)        |
  |  stamind/garmin/          (Garmin direct pull) |
  |  stamind/gcal/            (Calendar sync)      |
  |  stamind/page_files/      (the pages' bucket)  |
  +--------------------------------------------------+
```

---

## 2. Module Map

The singletons live in `stamind/runtime.py`: read `runtime.<name>` at use time, never import
the value or instantiate the class ([§6](#6-singletons)).

### Entry Points

- **`stamind_cli.py`** — the argparse dispatcher (`main()`) and its helpers, no business
  logic. Launched by `./sm`; nothing under `stamind/` imports it. `run_once` is the one path
  `main` and the REPL share: it brackets the command with a journal run (DESIGN_logging.md
  §3) and ends with `page_files.sync.after_command`, the pages' upload
  ([§17](#17-calendar-telegram-mini-app-and-sm-calendar)).
- **`stamind/cli/`** — one module or package per command family, handlers named `run_*()`:
  `status`, `calendar`, `goals`, `constraints` (with `constraints_plan`: the replan proposal
  and where a constraint lands after an add or an edit), `benchmarks`, `signals`,
  `learnings`, `settings`, `strength` (with `strength_log`, `strength_write`, and
  `strength_ingest` for the hidden `bot strength_ingest`),
  `queue` (what shows and sends a queued item) with `queue_commands` (the `queue` and
  `bot queue` commands, apart because the commands a tap runs import the queue), `progress`
  (with `progress_load`, `progress_weeks`, `progress_zones` and `progress_strength`), and the
  packages `plans/`, `workouts/`, `data/`, `journal/` and `bot/` (the hidden commands the
  Telegram bot spawns), each `__init__.py` mapping its files (`bot/`:
  DESIGN_bot_simple_frontend.md §12). Shared by several
  families: `common` (the renderers), `selectors` (the range grammar) with `windows` (the
  resolvers that turn it into dates), `argparse_ext`, the `render/` package (the two voices
  and their line builders, [§6](#6-singletons); the pages' files and `sm calendar`'s grid,
  [§17](#17-calendar-telegram-mini-app-and-sm-calendar)), `candidates` (the questions that
  turn a note's constraints and signals into rows, and the `session_note`, `constraint` and
  `signal` queue kinds), `staleness` (the changed-input wording) and `runway` (the
  end-of-schedule nudge every daily surface draws, DESIGN_runway_nudge.md §3).
- **`stamind_bot.py`** — the Telegram chat front-end, launched by `./sm-bot`. It builds
  `stamind.chat.app.ChatBot` and calls `run()`; everything else is the `stamind/chat/`
  package, whose `__init__.py` maps its files: `app` (`ChatBot`, the shared state,
  `_serve`), `runner` (one CLI subprocess per place of a chat), `replies` (what goes back
  into the chat), `messages` and `callbacks` (a message, a tap), `routing` (the intent
  table and what each intent runs or replies with), `keyboards` (every button drawn and
  every tap decoded), `scheduler` (the push, the nightly reflect and backup, the queue's
  wake), and beside it `stamind/sentinels.py` (the `\x1e` line protocol between the CLI and the bot,
  both ends in one file). No module in the package imports `python-telegram-bot`:
  `telegram_api` names the library inside each function (`tests/test_layering.py` holds the
  rule), which is what lets `sm bot route` read the intent table on a command line and
  `tests/chat_harness.py` drive a real `ChatBot` against stand-ins.

  What the bot does, and where each rule is written:
  - **A message is a CLI command line**, run through `stamind_cli.py` as a subprocess
    (`STAMIND_FRONTEND=json`, `STAMIND_RENDER=simple`). A leading `/` is the line as
    typed, a keyboard label runs fixed argv, a non-slash message with three or more set
    counts (`routing.looks_like_typed_session`) goes straight to `strength write` without
    the router (DESIGN_typed_strength_session.md §6), and other text is classified by `sm bot
    route` (`routing.ROUTER_INTENTS`; the fast model picks an intent, and the button of a
    live question the message answers, never argv; `ROUTER_PAGE_REPLIES` answers a week,
    goals or plan read with a pointer to its page button instead of spawning a command,
    and `PUBLISHED_PAGE_REPLIES` a progress, goals or plan read where the pages are published,
    [§15](#the-multi-day-schedule-goals-and-plan-live-on-their-pages-alone)). Prose
    comes back as text; a prompt, a chart, a button row, a flush and a queued item come
    back as sentinel frames (`sentinels.py`). Every Telegram call but
    the poll goes through `telegram_api.retrying_request`
    (DESIGN_telegram_send_retry.md §2).
  - **Two places per chat**: its own, one command at a time, and a long run beside it, one
    that asks the week planner (`runner.py`; DESIGN_long_runs_beside_chat.md §2, §7).
    Polling never pauses, so `/cancel` and `/restart` reach the bot while a command
    computes. The timeouts are `telegram.prompt_timeout_seconds` and
    `telegram.command_timeout_seconds` ([§9](#9-configuration-configyaml)).
  - **Self-restart.** `./sm-bot` supervises a worker and relaunches it on exit 75
    (`RESTART_EXIT_CODE`, a contract between `sm-bot` and `chat/runner.py`) or 129, a
    worker killed by SIGHUP (DESIGN_bot_restart.md §4, §5).
  - **The companion** (DESIGN_bot_simple_frontend.md): the reply keyboard is
    `keyboards.simple_keyboard_rows` over `SIMPLE_KEYBOARD`, rebuilt per send by
    `ChatBot._keyboard`. Where the pages are published it holds two rows: 🏋️ (when due) beside
    🗓 Calendar (carrying the coming gym session as `gym=`) on the top row, and 📅 Today, 💬 Talk,
    🎯 (bucket-only Plan) and 📈 (bucket-only Progress) on the bottom row; `/start`, `/help`,
    routed `"help"` and `routing.PUBLISHED_PAGE_REPLIES` name those labels
    (DESIGN_page_navigation.md §3.6). Unpublished, 🎯 Goals & plan and 📈 Progress (`progress
    --chart`) stay on the keyboard with 💬 Talk to me. Writes reach the chat through three shapes
    and no fourth, view, picker and capture, which `cli/bot/__init__.py` names (§12 there). In the
    chat a capture saves its read-back as a *confirmation* in the athlete queue and ends, and a
    "Yes" that stored a constraint or a signal, or found nothing, is followed by its own question,
    "Shall I adjust your week?" or "Shall I pass it to your coach?", whose "Yes" starts `workout
    adapt` beside the chat (DESIGN_chat_questions.md §2, §4). The voice is `runtime.render`
    ([§6](#6-singletons), DESIGN_render_persona.md).
  - **The morning push** is `sm bot morning` (`cli/bot/morning.py`), tried by `scheduler.py`
    inside its window every `garmin.poll_minutes` until the `settings` row
    `push_morning_last` says it went out, the queue waiting meanwhile; with `adapt-first`
    on it waits for today's sleep score until two hours after `morning-time`
    (`morning_message.py`, DESIGN_morning_waits_for_night.md §5;
    DESIGN_bot_simple_frontend.md §4.2, §4.3). "📅 Today" and `show_today` run the hidden
    `bot today`: the morning message while it has not gone out, else today's sessions, and
    those alone while the bot's own try runs (`messages.py`). The proposal it saves is
    DESIGN_waiting_proposal.md §5.
  - **The Garmin check** is `sm bot garmin-check` (`cli/bot/views.py`), run by `scheduler.py`
    beside the chat every `garmin.poll_minutes` between `morning-time` and `evening-time`
    ([§15](#15-design-rationale--history)).
  - **Short messages**, where the pages are published: a proposal is one message, its short
    text above "Shall I make these changes?"; a day the chat draws (the morning message,
    "📅 Today", today after a proposal's answer) shows each session's short line. Under
    either, "🔎 Tell me more" opens `miniapp/details.html`: a page button
    (`telegram_api.PAGE_CELL`), never the live row, kept under its message, never journalled
    (`cli/render/proposal_lines.py`, `page_files/sync.py` `page_button`/`day_button`,
    DESIGN_short_messages.md §3–§6).
  - **The athlete queue** travels as `SM-QUEUE` (`cli/queue.py`); a tap runs `sm bot
    queue <id> <action>` (`cli/queue_commands.py`), which applies the action and sends
    the next item, and the buttons carry `q:<id>:<action>`, so every button works after a
    restart (DESIGN_athlete_queue.md §6.2, §13). A tap whose answer queued a question is
    followed by it, and an answer may put its own item off until the next morning
    (`queue_kind.PutOff`, DESIGN_chat_questions.md §6).
  - **A typed reply is an answer**: `sm bot route` is shown `athlete_queue.live_items()` and
    returns `{"intent", "answer": {"item", "action"}}`. The bot reads the pick as a tap
    (`keyboards.typed_tap`, `callbacks._run_queue_answer`) and runs `bot queue <id> <action>
    --text=<message>`; an answer that asks for words with the intent `coach_message` or
    `tweak_session` also goes to the coach. In the chat a tap on such an answer opens no
    prompt: `bot queue` prints what it asks and ends. `ChatBot.sent_questions` remembers
    each question's message since the start, so a typed answer can edit it
    (DESIGN_athlete_queue.md §14).
  - **A change made out of the athlete's sight** is told by the hidden `bot changes`
    before any push or reply; the rule is `stamind/heads_up.py`
    (DESIGN_change_heads_up.md).
  - **The nightly reflect**: the first wake after 03:00, Wednesday to Sunday, starts
    `data reflect --auto` as a process outside the chat (DESIGN_learning_doubt_nudge.md
    §3.1).
  - **The nightly backup**: the first wake after 03:00, every day, starts `data backup` the
    same way when `google.backup_bucket` is set (README, "Backups").

### Package `stamind/`

One line per module; the rule each keeps is the part worth knowing before opening it.

| File | Singleton | Purpose |
|---|---|---|
| `types.py` | — | TypedDicts: `Objective`, `Constraint`, `DailySignal`, `Workout` (the hydrated session, not a table row, §5), `CompletedActivity`, `AthleteMetric`, `AthleteBaseline`, `Macrocycle`, `Mesocycle`, `PlanFeedback` |
| `config.py` | `config` | Reads `config.yaml`; typed properties |
| `runtime.py` | the lot | The lazily built singletons every handler reads ([§6](#6-singletons)) |
| `prompt.py` | `runtime.prompt` | The prompt broker: `confirm`/`choose`/`ask_text` over `TtyPrompt` or `JsonPrompt`, journalling every `confirm`/`choose` answer (DESIGN_logging.md §5.6); `athlete_watching()`, true only for a run the bot started (DESIGN_change_heads_up.md §6) |
| `sentinels.py` | — | The CLI↔bot line protocol, both ends in one file (above). Standard library only |
| `output.py` | — | Which tier a message belongs to, and so who sees it: `print`, `aside` (terminal only), `step` (an `aside` that journals), `warn`/`fail` (always print, journal), `notice` (the athlete's own data, never journalled), `Progress` and `Spinner`; `route_library_logs` (called by `stamind_cli.py`) turns a library's log records into asides and journal notes, since stderr reaches the chat (DESIGN_output_verbosity.md, DESIGN_logging.md §5) |
| `text.py` | — | How a line looks: colours, `cmd`, `wrap_text`, `render_table`, the width budgets; and `asides_enabled` (terminal yes, chat no, `STAMIND_VERBOSE` forces), the one test of whether side information prints |
| `markdown_cli.py` | — | Single-pass ANSI Markdown renderer (`render_markdown`) over `text.py` for CLI plan prose, degrading to plain text off-TTY (DESIGN_plan_markdown.md §6) |
| `clock.py` | — | The athlete's time: `now`, `to_local`, `local_day` (a stored UTC instant's day; never slice `[:10]`), `today_date`/`today_str` (no other module calls `date.today()`), the one date renderer `fmt_date`/`fmt_span`/`fmt_timestamp`, `age`, and the ISO arithmetic (`parse_date`, `shift`, `days_between`, `date_range`, `week_start`, `subtract_spans`) (DESIGN_user_timezone.md, DESIGN_keep_past_plans.md §3) |
| `journal.py` | — | The run journal, `logs/runs/YYYY-MM-DD.jsonl`: the writer, the run stack, the reader, retention, `llm_durations`. Imports only `config`; file names and `ts` are UTC because asking `clock` would open the database (DESIGN_logging.md §4) |
| `settings.py` | — | The preference registry: one `Setting` per runtime knob with its validator, and the one resolver over the stored row, `config.yaml` and the default; the single writer of a preference row; the markers in [§5](#settings) are not (DESIGN_settings.md) |
| `morning_message.py` | — | When the morning message goes out: the `push_morning_last` marker (`sent_on`, `sent_at`, `mark_sent`), the two-hour mark `night_deadline`, and the scheduler's `window`, which opens at `earliest-morning` when the message waits (DESIGN_morning_waits_for_night.md) |
| `llm_models.py` | — | Which model to query: the `llm.models` menu and the stored choice (`list_models`, `active_model`, `resolve_token`, DESIGN_model_selection.md) |
| `openrouter.py` | `openrouter_client` | The OpenRouter client: `json_object` replies, the last of two objects wins; prints the wait notice and the flush before every call; `complete(reasoning_effort=)` sends a `reasoning.effort`, "low" from `bot route` and every `bot capture` (DESIGN_bot_simple_frontend.md §5.3, §12.2) |
| `sports.py` | — | The canonical sport vocabulary (`SPORT_MAPPING`, `canonical_sport`, `STRENGTH_SPORTS`); dependency-free so `db` and adherence share it |
| `plan_inputs.py` | — | What shapes a plan and how it is fingerprinted and diffed (`plan_profile`, `plan_config_hash`, the goal and constraint cleaners). Flat, no database (reads `config` and `science_dir`); the judgment is `coach/service/staleness.py` (DESIGN_plan_staleness.md) |
| `plan_versions.py` | — | A plan's versions and what changed between two: `plan_lineage` (by macrocycle id, never a date query, DESIGN_plan_rollback.md §6.1), `delta_baseline`, `resolve_versions`, `diff_plans`, `input_snapshots`. Format-free; `plan diff` renders it |
| `workout_state.py` | — | Two of a session's three axes ([§5](#workout-state--three-orthogonal-axes-not-one-enum)): `modification_markers` and `calendar_status`; derived from a row, no database |
| `learning_confidence.py` | — | What a learning's confidence means: the levels, `derive_confidence`, `step_down`, dormancy. Pure rules (DESIGN_evidence_based_confidence.md §3) |
| `learning_doubts.py` | — | The `learning` queue kind and `settle_doubts`, which every reflect and bootstrap calls (DESIGN_learning_doubt_nudge.md) |
| `athlete_queue.py` | — | The queue of questions and messages for the athlete: `KINDS`, the line, what is out, the questions a typed message can answer, and the check the scheduler makes on a wake (DESIGN_athlete_queue.md). Rows in `db/queue.py`; shown and sent by `cli/queue.py`; the commands in `cli/queue_commands.py` |
| `queue_kind.py` | — | What a feature brings to the queue: `Kind`, `queue(kind, subject, payload)`, `queue_replacing` (a confirmation that closes an older one about the same row), `NotApplied` and `PutOff` (what an answer raises to leave its item waiting, or to put it off until the morning). Apart from `athlete_queue.py`, so the list of kinds can import every feature that queues |
| `heads_up.py` | — | Telling the athlete about a change made out of their sight: the wording, the send rule (`due`, `changes_due`, `sends_after_delay`), `changes_notify_upto` (DESIGN_change_heads_up.md). Pure but for `waiting()`/`changes_due()`, so `db/workout_change.py` imports it safely |
| `freshness.py` | — | How fresh is fresh enough, for Garmin and the Calendar: `last_pull_age`, `fresh_notice`. Flat because `garmin/sync.py` already reaches `gcal.client` (the signal sync), so `gcal/` may not import `garmin/`; the decision stayed with each caller |
| `cycle_records.py` | — | The date check: which retrospective records exist, when one is due, how one reads (DESIGN_cycle_retrospective.md §3), and the order `progress mesocycles` and the Progress page list them (`records_newest_first`). Rows in `db/retrospectives.py` |
| `rpe_reminder.py` | — | The `rpe_reminder` queue kind: enter an RPE in Garmin ([§15](#15-design-rationale--history)) |
| `retrospective_question.py` | — | The `retrospective` queue kind (DESIGN_cycle_retrospective.md §4) |
| `constraint_ending.py` | — | The `constraint_ending` queue kind, "is that end date still right?", and its `date_check`, which the morning message and `workout adapt` run (DESIGN_constraint_ending.md §3) |
| `calendar_days.py` | — | The one list of days the calendar page and `sm calendar` draw: `gather` → a `Calendar` of `Day`s, each also held against what `workout generate` wrote; facts only, reads and never pulls ([§17](#17-calendar-telegram-mini-app-and-sm-calendar), DESIGN_calendar_miniapp.md §4, DESIGN_calendar_as_written.md §6) |
| `timeline_rows.py` | — | The one row fetch behind `sm progress` and the Progress page; outside `analytics/` because it imports `garmin` and `stamind.db` |
| `benchmarks.py` | — | The fitness-test anchor kinds per sport (`SPORT_ANCHORS`, `anchors_for_sport`) ([§5](#benchmark_results)) |
| `signals.py` | — | The daily-signal vocabulary and its emojis (`SIGNAL_EMOJI`), and `write_signal_days` ([§13](#13-daily-signals-calendar-ingest)) |
| `science/` | — | Symlink index to every shipped science document (`coach/science/*.md` and `strength/progression.md`) for human reading; nothing in code reads it |
| `db/` | `db` | SQLite, `Database` composed from per-domain mixins. The only write path onto `workouts` is `workout_change.py`; a session as it stands is `workouts.py`, its lineage and change log `workout_history.py`; `schema.py` the DDL, `base.py` the connection |
| `coach/` | `coach_service` | `service/` (`CoachService`: reads the database, orchestrates, prints), `engine/` (`CoachEngine`: the prompts and the model call), `science/` (the five shipped science guidelines the coach prompts quote), `formatting.py`, `honoring.py` (`honored_at`: who may stamp it, `needs_a_pass`, DESIGN_constraint_honoring.md), `proposals.py` and `revisions.py` (the frozen proposals and the pure helpers behind one), `picture.py` (what a `workout adapt` run saw, for the morning push, DESIGN_quiet_morning.md §3), `steps.py` (a run, a ride or a swim as steps, DESIGN_endurance_steps.md) ([§3](#3-coach-package-architecture)) |
| `analytics/` | module functions | Training maths over rows the caller fetched: opens no database, calls no model (`tests/test_layering.py`). `load.py` (the load model), `pmc.py` (CTL/ATL/TSB), `adherence.py` and `compare.py` (the verdict on a planned session), `written_week.py` (an ended week against its sessions as `workout generate` wrote them, DESIGN_week_as_written.md), `intensity.py`, `zone_tables.py` and `mesocycle_report.py` (time in zone, DESIGN_intensity_distribution.md), `progression.py`, `timeline.py` and `chart.py` (the progress timeline, DESIGN_progress_timeline.md), `runway.py` (DESIGN_runway_nudge.md §2), `weekly_evidence.py`, `baselines.py`. `__init__.py` re-exports nothing |
| `garmin/` | module functions | `client.py` (login, fetch), `sync.py` (`pull`, `ensure_data`, the `sync_state` watermark, the Calendar ride-along, §13), `derived.py` (where a handle meets the maths: `recompute_derived`, `backfill_tss`, `warmup_cutoff`). `__init__.py` still re-exports everything: debt, not precedent (AGENTS.md) |
| `gcal/` | `CalendarSyncer` | Google Calendar, both ways: `event.py` (what an event says, no Google import), `history.py`, `client.py` (the only file that calls the API), `reconcile.py` (the pass after every change, DESIGN_workout_revisions.md §8); `__init__.py` maps them and re-exports nothing ([§15](#15-design-rationale--history)) |
| `strength/` | — | Strength tracking (DESIGN_strength_tracking.md): the exercise table (`vocabulary.py`, DESIGN_exercise_table.md), Garmin's sets (`sets.py`), the lifts by date, movement and muscle with their marks (`progress.py`, DESIGN_strength_progress.md), the strength planner (`planner.py` + `planner_sessions.py` + `planner_prompt.py` + `planner_checks.py`, DESIGN_strength_tracking.md §9), the gym logger's payloads (`logger.py`, [§16](#16-gym-logger-telegram-mini-app)), planned against done (`comparison.py`, DESIGN_strength_planned_vs_done.md); `__init__.py` maps the rest. Rows in `db/strength.py` |
| `page_files/` | — | The pages' encrypted files in a bucket (DESIGN_miniapp_storage.md): `recipe.py`, `bucket.py`, `sync.py` (`after_command`, `pages_published`, the test behind "where the pages are published", `page_button`, `data publish`/`unpublish`, the calendar months `first_month`..`last_month`, capped at `MAX_MONTHS_AHEAD` = 12); `__init__.py` maps them |
| `chat/` | `ChatBot` | The Telegram front-end (above) |

### Change recipes (where to edit for a given task)

Start here when you know *what* you want to change but not *which files*. The data
flow for each lives in [§10](#10-key-data-flows).

| To change… | Edit these |
|---|---|
| Daily adaptation logic | `coach/service/adapt.py:workout_adapt`, `coach/engine/adapt.py:_workout_adapt_logic`, `coach/revisions.py` (the pairing), `coach/service/guards.py` (the enforced rules), `coach/service/revision_apply.py` (the write), `coach/formatting.py` ([§10](#daily-adaptation-workout-adapt)) |
| Plan / strategy generation | `coach/service/planning.py:plan_generate`, `coach/engine/planning.py:_plan_generate_strategy`, `db/periodization.py` (saves the plan, checks each mesocycle), `cli/plans/generate.py`; a new mesocycle field also `types.py`, `plan_versions.py`, `cli/plans/show.py`, `cli/render/plan_page.py` + `miniapp/plan_logic.js` ([§10](#plan-generation-plan-generate)) |
| Plan version comparison / display | `stamind/plan_versions.py`, `cli/plans/versions.py` |
| Plan feedback (the athlete's notes on the plan) | `db/periodization.py` (`*_plan_feedback`), `cli/plans/feedback.py`, `cli/selectors.py:resolve_meso_atom`, `coach/service/planning.py` (the `plan generate` gate), `coach/engine/planning.py` (the prompt section). DESIGN_plan_feedback.md |
| What the athlete said about a session | `coach/engine/notes.py:note_session_task`, `cli/workouts/adapt.py:_note_candidates`, `cli/candidates.py:keep_note` (the `session_note` kind), `db/workout_history.py:add_session_note`, `db/workouts.py:_session_note_rows`, `coach/formatting.py:athlete_note_lines`, `coach/engine/sessions.py:athlete_words_task`, `coach/engine/generate.py` (`spoken_workouts`), `strength/history.py:_notes_by_day`, `cli/workouts/listing.py`, `cli/render/session_lines.py:simple_day_lines`. DESIGN_session_notes.md |
| Workout generation span | `coach/service/generate.py:workout_generate`, `cli/workouts/generate.py:_resolve_span`, `cli/workouts/strength_only.py:strength_span`, `cli/workouts/parser.py`, `config.workout_generation_span_days` |
| Commitment window | `settings.commitment_days`/`commitment_end`, `coach/service/standing.py`, `coach/formatting.py:format_standing_workouts`, `gcal/reconcile.py:leaves_trace`, `workout_changes.commitment_end` |
| A plan-shaping input changed since the plan was built | `plan_inputs.py` (what shapes a plan and its hash), `coach/service/staleness.py` (the judgment, `plan_fingerprints()`, the `plan keep` stamp), `cli/staleness.py` (every wording the athlete reads), and the surfaces: `cli/plans/show.py`, `cli/plans/generate.py`, `cli/workouts/generate.py`, `cli/status.py`. DESIGN_plan_staleness.md §9 |
| The schedule is running out | `analytics/runway.py` (the detector and its four kinds), `cli/runway.py` (the terminal's wordings, the push button), `cli/render/plan_lines.py:simple_runway_lines` (the chat's), and the surfaces: `cli/workouts/adapt.py`, `cli/workouts/listing.py`, `cli/status.py`, `cli/bot/morning.py::run_bot_morning`; `config.runway_warning_days`. DESIGN_runway_nudge.md |
| Generation covering every date of its span | `coach/engine/generate.py` (the TASK sentence), `coach/service/guards.py:_fill_coverage_gaps`. DESIGN_runway_nudge.md §2.1 |
| Whether the schedule reflects a constraint | `coach/honoring.py` (`honored_at`, `needs_a_pass`), `coach/proposals.py:covered_constraint_ids`, the two stamps in `coach/service/generate.py` and `coach/service/revision_apply.py`, `cli/constraints_plan.py:point_at_honor`, `cli/status.py`, `cli/common.py:constraint_line`/`report_unhonored`, `db/constraints.py` (`mark_honored`, `clear_honored`, `clear_honored_after`). DESIGN_constraint_honoring.md (§5: no command, no SQL copy of the predicate) |
| Coach learnings / confidence | `db/learnings.py`, `coach/service/athlete_context.py` (`_apply_learning_updates`, `_review_learning_proposals`), `learning_doubts.py`, `learning_confidence.py` (the levels, `derive_confidence`, dormancy); the model is DESIGN_evidence_based_confidence.md |
| Backward analysis (bootstrap/reflect) | `coach/service/analysis.py:_run_workout_analysis`, `coach/engine/analysis.py:_data_analyze_logic` ([§10](#data-analysis-data-bootstrap--data-reflect)) |
| Garmin pull / metrics / load model | `garmin/sync.py` (`pull`, `ensure_data`), `garmin/derived.py`, `analytics/load.py`, `analytics/pmc.py` ([§12](#12-sports-science--coaching-mathematics)) |
| Progress timeline / PMC projection | `analytics/progression.py`, `analytics/timeline.py`, `stamind/timeline_rows.py`, `analytics/chart.py`, `cli/progress.py` + `cli/progress_load.py`. DESIGN_progress_timeline.md; the five views of `sm progress`, DESIGN_progress_page.md §6 |
| Intensity distribution / time in zone | `analytics/intensity.py` (which sports qualify and in which currency; `judgeable`, `COVERAGE_MIN_BY_SPORT`, keys canonical; `zone_weeks`, the weeks the Progress page reads), `analytics/zone_tables.py`, `analytics/mesocycle_report.py`, `coach/service/mesocycle_context.py` (`_intensity_mesocycle_context` for adapt, `_mesocycle_progress_context` for `workout generate`, `_planning_zone_currencies`), `coach/service/history_context.py`, `cli/status.py`, `cli/progress_zones.py`, `db/mesocycles.py:get_mesocycle_timeline`, `cli/render/progress_page.py` (the rates per mesocycle), `progression.weekly_aggregates`, `cli/data/show.py` (`--zones`). DESIGN_intensity_distribution.md |
| Planned time in zone (a session's intensity target) | `db/schema.py` (`planned_zone_currency`, `planned_zone1..7_sec`), `db/workout_change.py:WorkoutChange.append`, `coach/steps.py:zone_seconds` (the only source: worked out from the steps), `intensity.parse_planned_zones`/`format_planned_zones`, `gcal/event.py`, `coach/formatting.py`, `cli/workouts/session_line.py::prescription_lines`. DESIGN_intensity_distribution.md §9.8, DESIGN_endurance_steps.md §5 |
| A run, a ride or a swim as steps | `coach/steps.py` (`fault`, `finish`, `describe`, `reprint`), `coach/engine/sessions.py` (`endurance_task`, `STEPS_FIELD`, `ask_week_planner`), the `steps` column (`db/workout_change.py:append`), `coach/revisions.py` (the row shape), `coach/formatting.py:_for_the_week_planner`, `cli/benchmarks.py:reprint_sessions`. DESIGN_endurance_steps.md |
| Calendar push / daily-signal ingest and authoring | `stamind/gcal/`, `stamind/signals.py`, `cli/signals.py`; from the calendar's day sheet, `miniapp/calendar.js` + `calendar_logic.js` and `cli/render/calendar_page.py:signal_action` (DESIGN_calendar_signals.md §6) ([§13](#13-daily-signals-calendar-ingest), [§17](#17-calendar-telegram-mini-app-and-sm-calendar)) |
| Workout state (modified/calendar/removed) | `stamind/workout_state.py`, `db/workouts.py` (reads), `db/workout_history.py` (`mark_workout_pushed`, `clear_calendar_state`) ([§5](#workout-state--three-orthogonal-axes-not-one-enum)) |
| What "planned" means for a week that has ended, and its grade per sport | `analytics/written_week.py` (`written_week`, `graded_workouts`, `week_grade`, `graded_weeks`, `week_grade_lines`, `changed_line`, `week_line`; `departed` and `calendar_change` for the calendar), `db/workout_history.py:get_slot_history`, the readers (`calendar_days.py`, `cli/render/calendar_page.py` + `calendar_grid.py` (the week column), `cli/render/progress_page.py` (Weeks), `timeline_rows.py`, `coach/service/mesocycle_context.py`, `coach/service/history_context.py:_mesocycle_review`, `coach/service/retrospective.py:_retrospective_numbers`), `cli/progress_weeks.py` (`sm progress weeks`). DESIGN_week_as_written.md, DESIGN_progress_page.md §6 |
| What became of a planned session (the adherence verdict) | `analytics/adherence.py` (`classify_adherence`, called per row by `analyze_adherence` and by `calendar_days.py` against the written version; `analyze_adherence`'s rows carry `status` and `reasons`; `STATUS_LABELS`, `unplanned_kind`, `off_plan_gaps`), `analytics/compare.py` (`adherence_window`, `adherence_verdicts`, `compare_days`, `format_actual`), `gcal/reconcile.py:mark_adherence_range`, `gcal/event.py` (the title tag), `cli/workouts/session_line.py::adherence_marker`, `cli/workouts/listing.py::_list_verdicts`, `calendar_days.py` ([§5](#workout-state--three-orthogonal-axes-not-one-enum), [§17](#17-calendar-telegram-mini-app-and-sm-calendar)) |
| Which timezone dates are read in | `stamind/clock.py`, the push window in `chat/scheduler.py`. DESIGN_user_timezone.md |
| A preference the athlete can change at runtime | a `Setting` in `SETTINGS` of `stamind/settings.py` (not a command; `sm settings` lists it unasked), `cli/bot/setting.py` (`SETTING_DESCRIPTIONS`, `ROUTABLE_SETTINGS`) if the chat may change it, its `config_path` key in `config_template_full.yaml`, and the reader. DESIGN_settings.md |
| Cycle retrospectives | `stamind/cycle_records.py`, `db/retrospectives.py`, `coach/service/retrospective.py`, `coach/engine/retrospective.py`, `stamind/retrospective_question.py`, `coach/service/history_context.py` (what `plan generate` reads), `cli/plans/show.py` (`-vv`), `cli/plans/retro.py`, `cli/common.py` (`print_mesocycle_head`, `print_retrospective`). DESIGN_cycle_retrospective.md |
| A question or message no command waits on | a `Kind` (`stamind/queue_kind.py`) in `KINDS` of `stamind/athlete_queue.py`, and `queue_kind.queue(kind, subject, payload)` from the feature; nothing in the bot. DESIGN_athlete_queue.md §8; `rpe_reminder.py` is a small worked example |
| A long run beside the chat | `chat/routing.py:long_run`, `chat/runner.py` (`_keep_behind`, `_start_kept`, `KEPT_LINES`), `chat/callbacks.py:tap_long_run`, `queue_kind.Kind.long_run`/`confirmation`, `athlete_queue.long_run_name`/`lived_out`, `cli/queue_commands.py:GOES_ON`, `cli/bot/hand_off.py` (`pass_to_coach`, `adjust_week`), `cli/workouts/proposal.py` (`schedule`, `replace_sessions`), `cli/strength_write.py` (`typed_session`), `cli/workouts/generate.py:propose_weeks`, `coach/proposals.py` (`generate_to_json`/`generate_from_json`), `cli/bot/morning.py:_morning_adaptation`. DESIGN_long_runs_beside_chat.md |
| A proposal that waits for the athlete's answer | `cli/workouts/proposal.py` (the `proposal` kind, `save`, `open_proposal`, `shown_to_week_planner`, `out_of_date`), `coach/proposals.py` (`week_planner_changed`, `revision_to_json`/`revision_from_json`), `coach/engine/notes.py:open_proposal_task`, `cli/queue.py:send_alone`, `cli/workouts/adapt.py:_settle`, `cli/bot/morning.py:_morning_adaptation`. DESIGN_waiting_proposal.md |
| When the morning message goes out | `stamind/morning_message.py`, `cli/bot/morning.py` (`run_bot_morning`, `run_bot_today`, `_may_wait`, `_night_in`), `garmin/client.py:get_sleep_score`, `chat/scheduler.py` (`scheduler_wake`, `morning_try_due`), `chat/routing.py:TODAY_ARGV` + `chat/messages.py` (a tap during the bot's try), `athlete_queue.py:day_turned_at`. DESIGN_morning_waits_for_night.md |
| Whether the morning push asks the week planner | `coach/picture.py` (`take`, `news`, `nights`, `remember`), `cli/bot/morning.py:_kind_of_morning`, `workout_adapt(skip_week_planner)`, `strength/planner_sessions.py:has_work`, `db/workout_history.py:newest_change_with_sessions(exclude_kind)`, `RevisionProposal.seen`, the `adapt_last_seen` row of `settings`. DESIGN_quiet_morning.md |
| A strength activity's sets | `strength/sets.py`, `strength/vocabulary.py` + `exercises.tsv` (then rebuild `miniapp/exercises.json` with `miniapp/build_exercises.py`), `db/strength.py`, `cli/strength.py`, `cli/strength_log.py`, the `strength-sets-since` setting. DESIGN_strength_tracking.md, DESIGN_exercise_table.md |
| The lifts by date, movement or muscle, and their ▲/▼ marks | `strength/progress.py` (`record`, `mark`, `grouped`), `strength/vocabulary.py` (`groups`, `group_order`), `strength/history.py::prescriptions` (which session a day stood for, shared with the strength history), `cli/progress_strength.py`. DESIGN_strength_progress.md |
| The Progress page | `cli/render/progress_page.py` (the file and `progress_url`), `cli/render/strength_page.py` (the lifts file the Strength tab reads), `page_files/sync.py` (`PROGRESS`, `STRENGTH`), `miniapp/progress.html` + `progress.js` + `progress_logic.js` (styles in `calendar.css`), `miniapp/nav.js` (bottom tab bar and cross-page links, DESIGN_page_navigation.md), `miniapp/strength_lines.js` + `.css` (a lift's line, shared with the gym page), `miniapp/device_storage.js` (the phone's storage, shared with the gym page), `chat/keyboards.py` (`PROGRESS_LABEL` unpublished, `PUBLISHED_PROGRESS_LABEL` published), `chat/routing.py:PUBLISHED_PAGE_REPLIES`; the terminal's views are `cli/progress*.py`. DESIGN_progress_page.md |
| A gym session logged on the phone | `miniapp/` (`strength_lines.js` and `device_storage.js` shared with the Progress page: a card's 🕘 sheet and Replace's Done before read the lifts file, DESIGN_strength_progress.md §4.2, §4.3; "Export for LLM" reads `day.llm` from the month file (`cli/render/calendar_files.py`, which also writes `gym_session`), DESIGN_gym_llm_export.md; "Import from text" sends `gym_import` to `strength write -d`, DESIGN_gym_import.md), `strength/logger.py` (`session_url` takes the bucket values; `import_action` validates `gym_import`), `strength/prescription.py` (`notes_of`, `scheduled_gym`, `llm_export`, `day_llm_export`), `cli/strength_ingest.py`, `strength/sets.py::take_over_logs`, `db/strength.py` (`gym_logs`, `upsert_logged_activity`, `save_gym_log`, `gym_log_for_day`, `garmin_activity_with_log`, `move_gym_log`, `log_note`), `strength/history.py::_attach_log_notes` (the log's notes as the strength planner reads them). DESIGN_gym_logger.md ([§16](#16-gym-logger-telegram-mini-app)) |
| A past strength session against its planned lines | `strength/comparison.py`, `db/strength.py::attach_lifted`, `analytics/adherence.py` (`_discrepancy_reasons`, `_pairing_order`, `is_ambiguous_match`), `cli/common.py` (`strength_table`, `simple_comparison_lines`), `strength/sets.py::done_text`. DESIGN_strength_planned_vs_done.md |
| What a strength session prescribes | `strength/planner.py` (`run`, `fill_loads`), `strength/planner_sessions.py` (`collect`: which sessions are written and which checked; `limit`: a kept one only among the two nearest or on a day whose constraints changed; `nearest_dates`, what `workout tweak` counts over the whole window; `evidence`, `has_work`), `strength/planner_prompt.py` (`keys_in`, the short list of `workout adapt` and `workout tweak`, DESIGN_exercise_table.md §7), `strength/planner_checks.py` (`clean_exercise`, `mark_taper_light`, `full_list_wanted`, `jumps` against `history.last_lifted` and `history.note_ceilings`: asked again, then held), `strength/progression.md` (build, hold, hold_legs or taper: `mesocycles.strength_aim`, DESIGN_strength_season.md), `strength/history.py`, `strength/prescription.py` (`ATHLETE_WRITTEN_MARKER`), `cli/strength_write.py` (`typed_session` kind, DESIGN_typed_strength_session.md), `prescribed_sets` + `strength_checks` in `db/schema.py`, `db/workout_change.py::WorkoutChange`, the pass's place in `coach/service/generate.py` and `coach/service/adapt.py`; a new field of a line also reaches the gym page through `strength/logger.py` and `miniapp/logic.js`. DESIGN_strength_tracking.md §9 |
| A chain: several movements done as one set, one key joined with `>` | `strength/vocabulary.py` (`parts`, `words`, `side_mark`, `shared_load`, `shared_names`), `strength/logger.py::parse_log`, `strength/planner_checks.py::_known_key` + the prompt's chain paragraph, `strength/progression.md` ("A chain"), `miniapp/logic.js` (`partsOf`, `chipsOf`, `replacePart`, `removePart`, `chainAfter`), `miniapp/app.js::cardTitle`. Everything else keys on the string. DESIGN_strength_combos.md |
| A CLI command | `run_*` in `stamind/cli/<family>.py` or `cli/<family>/`, bound by `set_defaults(func=…)` in `add_<family>_parser`; in `stamind_cli.py` only `COMMAND_ORDER` (help order), or a new family's `add_*_parser` ([§7](#7-cli-commands-reference)) |
| A message telling the athlete to run something | `text.cmd()` inside the line's colour call; `output.aside` for an optional next step, `notice` when the run cannot go on without it. DESIGN_output_verbosity.md §3.2 |
| Whether a line reaches the chat | `output.aside` (terminal only) vs `print`; a list of lines gates on `text.asides_enabled()`. DESIGN_output_verbosity.md §3 |
| Recording that something happened | `output.step`/`warn`/`fail` print and journal in one go; `stamind/journal.py` directly only for structured fields (`journal.record`) or what must never reach the athlete (`journal.debug`); event names from `journal.EVENTS`; `runtime.prompt` journals every `confirm`/`choose` answer itself. DESIGN_logging.md §2, §4.2, §5 |
| Reading back what a command did | `sm journal` (`cli/journal/`), `logs/runs/*.jsonl`; a run's prompts are `logs/llm_exchanges/*<run id>*`. DESIGN_logging.md §6, §7 |
| How long the coach's prose is | `coach/engine/prompt.py` (`## WRITING FOR THE ATHLETE`) + the per-field caps in each `## RESPONSE FORMAT`; a field re-injected into later prompts is not capped (DESIGN_output_verbosity.md §5.1); the short proposal in the chat (`cli/render/proposal_lines.py`, DESIGN_short_messages.md §3) |
| DB schema / a new column | `db/schema.py` (the CREATE; bump `SCHEMA_VERSION`), its `ALTER` in `COLUMNS` of `scripts/migrate_calendar_columns.py` for live databases (run once per instance), the `db/*.py` mixin, `types.py`, `REVISION_COLUMNS` and maybe `PRESCRIPTION_FIELDS` (`db/workout_change.py`) for a `workouts` column, the table in [§5](#5-database-schema) |

---

## 3. coach Package Architecture

The `stamind/coach/` package's `__init__.py` is a docstring. Each name is imported
from the submodule that defines it — `from stamind.coach.service import coach_service`,
`from stamind.coach.formatting import format_baseline` — so a light submodule costs only
itself. The submodules:

- `formatting.py` — prompt-formatting helpers, no model; its one read is the science
  directories (`_load_science_guidelines`);
  `format_planned_workouts_detailed` tags trained and already-eased sessions for the adapt
  prompt ([§15](#a-session-already-behind-us-carries-its-verdict)).
- `engine/` — `CoachEngine` (the prompts and the model calls), assembled from
  mixins; its `__init__.py` names each file. It owns the `openrouter_client` binding,
  **the patch target for tests:** `stamind.coach.engine.openrouter_client`.
- `service/` — `CoachService` + the `coach_service` singleton (data I/O, caching,
  orchestration), fourteen mixins, one file per job; the package `__init__.py` names each.
  Callers reach all of them through `coach_service`, so a method moving between files is
  invisible outside the package. `_db` and `_prompt` fall back to `runtime.db` and
  `runtime.prompt` unless injected (tests pass `db_instance=`); there is no Calendar handle
  (DESIGN_workout_revisions.md §8).
- `honoring.py`, `proposals.py`, `revisions.py`, `picture.py` and `steps.py` sit beside them:
  whether the schedule reflects a constraint yet, the frozen records the coach hands the CLI
  before the athlete has accepted anything, the pure helpers that fill one in, the picture a
  `workout adapt` run took of its inputs (DESIGN_quiet_morning.md §3), and a run, a ride or a
  swim as steps (DESIGN_endurance_steps.md).

### `_load_science_guidelines(app_science_dir, science_dir) → str`
Module-level in `formatting.py`: one `====` banner per corpus (DESIGN_prompt_structure.md
§3), `""` when both directories are empty. Called by
`CoachService._load_science_guidelines()`, which reads `formatting.SCIENCE_DIR`
(`stamind/coach/science/`) and `config.science_dir`.

**The two corpora are layered one way.** `stamind/coach/science/` (built in) says how to
measure and what the words mean; `science/` (the athlete's) says what to do. A built-in file
never cites a user file by name and never fixes a duration, a loading ratio, a taper
magnitude, a session count or a mesocycle order. Each opens with an `AUTHORITY:` line
(`VOCABULARY` / `DIAGNOSTIC` / `MEASUREMENT` / `PROTECTIVE`); user files claim `PRESCRIPTIVE`
/ `REFERENCE ONLY`; each corpus's banner states the precedence to the model
([§15](#built-in-science-yields-to-the-athletes)). A built-in hard rule may only reduce load:
`recovery_metrics.md` whole, the floor flagged in `training_load.md` §5.

### `CoachEngine`
**Pure business logic — no DB or I/O.** All methods are prefixed `_` (called by
`CoachService` or directly by tests). Every prompt uses one section hierarchy
(DESIGN_prompt_structure.md §2), and every call carries a label the journal records.

- **`_build_system_prompt(...)`** — the shared system prompt: guidelines, strategy, goals,
  constraints (`_render_constraints`) and the athlete profile (`_format_athlete_profile`,
  whose threshold anchors render from `stamind.benchmarks.ANCHOR_KINDS`).
- **`_plan_generate_strategy(...)`** → `{strategy, summary, mesocycles}`, label `plan_generate`.
  Builds its own system prompt, with the previous strategy in place of the active one.
  Branches on the goal's `date_type` ([§15](#goal-dates-event-vs-training-horizon)) and
  on a kept in-flight mesocycle (DESIGN_mesocycle_progress.md §7); takes the past plans'
  records (DESIGN_cycle_retrospective.md §7), the anchor history
  (DESIGN_benchmark_workouts.md Rev. 5) and the learnings (DESIGN_backward_evaluation.md
  §10.1).
- **`_plan_reshape_verdict(...)`** → `{reshaping, why}`, label `plan_verdict`: would
  `plan generate` reshape the plan after this change (DESIGN_plan_staleness.md §10).
- **`_retrospective_writer(...)`** → `{record, athlete_line}`, label
  `retrospective_writer` (`engine/retrospective.py`, DESIGN_cycle_retrospective.md §5).
- **`_workout_generate_logic(...)`** → `{reasoning, workouts[]}`, label
  `workout_generate`. `num_days` and `start_str` set the span; `mesocycle_progress` adds
  the section that continues a mesocycle under way (DESIGN_mesocycle_progress.md §4) and
  `mesocycle_has_intensity` the one that judges its composition
  (DESIGN_intensity_distribution.md §9.2a); the TASK states the coverage invariant
  (DESIGN_runway_nudge.md §2.1).
- **`_workout_adapt_logic(...)`** → `{change_needed, reason, adapted_workouts[]}`, label
  `workout_adapt` (`workout_tweak` under `tweak=True`). The house rules are
  `STANDING RULES` (DESIGN_adapt_task_prompt.md §2);
  near the mesocycle's end it adds `THIS MESOCYCLE IS ENDING`, and the week after the
  range is shown read-only (DESIGN_mesocycle_boundary.md §3, §7); the same call extracts
  the note's constraint and signal candidates (DESIGN_constraints.md §8).
- **`_data_analyze_logic(...)`** → `{macrocycle_summary, physiological_insights[],
  learning_updates[]}`, plus `inferred_macrocycle`/`inferred_mesocycles[]` under horizon
  `long`; label `data_bootstrap` or `data_reflect`.

**Coach learnings.** A learning is a discrete observation about the athlete with a sport scope and
an app-computed confidence. Only `_data_analyze_logic` authors them, as evidence-cited deltas;
`_workout_generate_logic` and `_workout_adapt_logic` read them and author none. The app merges them
(`CoachService._apply_learning_updates` → `db.apply_learning_deltas`); confidence is
`learning_confidence.py`'s and the model never sets it; downgrades are proposed and asked through
the `learning` queue kind, worded by `_learning_question_logic` (label `learning_question`)
(DESIGN_evidence_based_confidence.md §3, §5, §6, §7; DESIGN_learning_doubt_nudge.md). The
`learnings` command family views and curates them: `rm` archives, `--purge` deletes.

### `CoachService`
**Orchestrator — reads the database, drives each model call, writes back.** Exposes the
public API the UIs call,
one line each here; the flows are [§10](#10-key-data-flows).

- **`plan_generate(force, objective_id, auto_apply, fresh, start_date, show_context)`** →
  a `PlanProposal`, saved only under `auto_apply`, else by `plan_apply` once accepted.
  `fresh` withholds the plan in place from the prompt and implies `force`
  (DESIGN_backward_evaluation.md §6.1).
- **`plan_apply(objective_id, strategy, mesocycles, fingerprints=None)`** — persists a
  generated strategy. Pass the `PlanFingerprints` taken at generation time: omitting them
  re-reads the inputs as they are now, which hides an edit made in between.
- **`workout_generate(start_date, end_date, prefer_macro_id, fresh)`** → a
  `GenerateProposal`, nothing written. Starts tomorrow when today's session is already
  done; shows the week either side read-only (DESIGN_mesocycle_boundary.md §7) and the
  recent sessions the athlete spoke about (DESIGN_session_notes.md §4); forces a rest
  session on every `rest = 1` date of the span.
- **`workout_generate_apply(proposal)`** — the accepted half: one `generate` change, the
  voids first; Calendar follows from the reconcile (DESIGN_workout_revisions.md §10).
- **`workout_generate_strength(start_date, end_date)`** — `--strength-only`: the strength
  planner alone, as a `RevisionProposal` of kind `generate` (DESIGN_strength_tracking.md
  §9).
- **`workout_adapt(target_date_str, message=None)`** → a `RevisionProposal` with
  `reason`, `workouts`, `pairs`/`removals`, and from a note the unconfirmed constraint
  and signal candidates (DESIGN_constraints.md §8, DESIGN_signal_extraction.md). The
  rules its sessions pass are [§10](#daily-adaptation-workout-adapt) step 5 and
  DESIGN_workout_revisions.md §9.1; it raises when no mesocycle covers the date
  (DESIGN_mesocycle_boundary.md §6). `skip_week_planner=True`, passed by the morning push
  alone, takes "no change" in place of the week planner's call (DESIGN_quiet_morning.md §2)
  and stamps no constraint (§9 choice 8 there).
- **`constraint_plan_impact` / `constraint_is_plan_shaping`** — the magnitude heuristic
  behind the replan proposal of `constraint add`/`edit`; its two thresholds are
  [§9](#9-configuration-configyaml) keys; human-confirmed, never an automatic
  `plan generate` (DESIGN_constraints.md §7).
- **`workout_adapt(..., tweak=True, tweak_dates)`** — `workout tweak`: the request's
  TASK; the reach is the mesocycle's end or `TWEAK_REACH_DAYS` from today, whichever is
  later (DESIGN_workout_tweak.md §3).
- **`workout_revision_apply(proposal)`** — the accepted half of adapt and tweak: one
  change of the proposal's kind, voids first, stamps `honored_at` (`honoring.stamp`);
  whether a revision counts as an easing is derived at read time
  ([§5](#workout-state--three-orthogonal-axes-not-one-enum)).
- **`workout_revision_record_no_change(proposal)`** — an adapt that held still writes its
  `workout_changes` row anyway and stamps `honored_at`. Like `workout_revision_apply` and
  `proposal.save`, it writes the run's picture when the run was evaluated on today
  (`picture.remember`, DESIGN_quiet_morning.md §3, §6).
- **`data_bootstrap(...)` / `data_reflect(...)`** — the shared `_run_workout_analysis`
  under horizon `long` or `short` (DESIGN_backward_evaluation.md §5, §8, §9, §13). A
  reply that parses but carries nothing raises before anything is written.
- **`_build_prior_training_context(prior_macros, today_str)`** — the planned-vs-actual
  review `plan generate` reads; its docstring says what it holds
  (DESIGN_backward_evaluation.md §6.1); `_mesocycle_reviews` lists the mesocycles behind
  it, a written record standing in for the detail (DESIGN_cycle_retrospective.md §7).
- **`plan_rm(objective_id)`** — deletes every plan version of the goal.
- **`plan_rollback(objective_id, target_macrocycle_id)`** — restores a superseded version
  and its workouts through the one point-in-time undo (DESIGN_plan_rollback.md).
- **`workout_rollback(change_id=None)`** — undoes a change and every later one; the plan
  version stays (DESIGN_plan_rollback.md §9).
- Also called by the CLI, each docstring says what it does: `goal_archive`/`goal_reinstate`,
  `capture_message_constraint`/`capture_message_signal`/`known_signal_metrics`
  (`goals_constraints.py`); `pending_match_questions`/`record_match_decision` (`matching.py`);
  `staleness_diff`, `stamp`; `learning_question`.
- **`effective_thresholds()`** — the athlete's current anchors: `max_hr` from config
  overlaid with the latest logbook row per kind; `_effective_profile()` merges them onto
  the profile every prompt gets (DESIGN_benchmark_workouts.md §3.3).
- **`config_changed(macro)`** — the single staleness judgment, reached from the CLI
  through `cli/staleness.py`; its docstring lists the five axes
  (DESIGN_plan_staleness.md §11; `e1rm` never trips it, DESIGN_benchmark_workouts.md §3.3).
- **`cached_verdict(macro, change_reason)`** — the verdict call behind the staleness question
  (`plan_reshape_verdict`), asked once per edit and kept on the plan's `reshape_verdict`;
  fails open (DESIGN_plan_staleness.md §10, DESIGN_plan_change_continuity.md §7).
- **`retrospectives_step()`** / **`write_retrospective(record, wait_notice)`** — the date
  check then the write step, one due record per run; the record of a plan is written from
  its mesocycle records (DESIGN_cycle_retrospective.md §3, §5, §6).

**Singleton:** `coach_service = CoachService()` at the bottom of `coach/service/__init__.py`.
Read it off `runtime`, which is the handle a test patches:
```python
from stamind import runtime
runtime.coach_service
```
`from stamind.coach.service import coach_service` reaches the same object directly, for a
caller that wants its own handle. `from stamind.coach import coach_service` does not work:
the package re-exports nothing ([§15](#where-the-files-are-cut-and-why)).

---

## 4. Database — Key Patterns

**Package:** `stamind/db/` · **Singleton:** `runtime.db`

`Database` is composed from per-domain mixins, assembled in `__init__.py` and reached
only through `runtime.db`; the package exports nothing else. `base.py` (`BaseDB`) owns the
connection and the transaction that joins several, `schema.py` (`SchemaMixin`) the DDL and
the version stamp, and one mixin per domain the rest. The `workouts` table takes three:
`workout_change.py` is the only way to write a session and the one way to undo one,
`workouts.py` reads a session as it stands today, and `workout_history.py` answers what
happened to it. App preferences (`SettingsMixin`) live in `base.py`: key/value rows, not
training data.

- Every method opens a fresh `sqlite3` connection, commits and closes it, unless it runs
  inside `db.transaction()` (one connection, one commit, all rolled back on an exception),
  which it joins.
- `foreign_keys = ON` on every connection, so each `ON DELETE CASCADE` in `schema.py` fires:
  goal → plan versions → mesocycles and feedback, goal → retrospectives, activity → sets and
  gym log, learning → evidence.
- `db.workout_change(kind, summary, macrocycle_id)` is the **only** write path onto
  `workouts`. Everything inside one `with` statement shares a transaction and a
  `workout_changes` row; `change.append(...)` merges what it is given onto the slot's live
  revision and inserts a new one, `change.void(...)` says the slot now holds no session,
  and `change.restore(revision)` appends a stamped copy of an older one. A revision whose
  `PRESCRIPTION_FIELDS` match the live one's is not written, and an append writes only
  `REVISION_COLUMNS` (both `db/workout_change.py`): a new `workouts` column goes in both
  decisions. On close the handle runs the Calendar reconcile over the lineages it touched
  (DESIGN_workout_revisions.md §6/§8).
- **Sports:** `stamind/sports.py` is the vocabulary (`SPORT_MAPPING`, `canonical_sport`,
  `CANONICAL_SPORTS`, which feeds the `--sport` choices and `SPORT_TYPE_ENUM` in
  `coach/engine/sessions.py`, so adding a sport there reaches both). Matching
  canonicalizes both sides and compares exactly (DESIGN_intensity_distribution.md §6.1);
  `completed_activities.activity_type` keeps Garmin's raw string and every read
  canonicalizes. `hiit` is a timed conditioning circuit the athlete follows on their own,
  Garmin's HIIT profile: never a strength session, so the strength planner and the gym
  button skip it, and the week planner's brief rule tells it apart from an interval ride
  (DESIGN_strength_tracking.md §12).
- `db.week_lock()` is one look at the week at a time, across processes: a `flock` on
  `<database>.week-lock`, re-entrant in a process, held by `workout_change`, by every run of
  the week planner or the strength planner from reading the week to saving its answer (a
  terminal lets go before it asks, then writes nothing if
  `cli/workouts/heads_up.py:week_changed`), by `reprint`, and by a tap on a proposal; the
  scheduler counts it as busy (`week_busy`) (DESIGN_long_runs_beside_chat.md §3).
- `rollback_to_change(change_id, from_date)` is the **one** undo primitive, point in time:
  it reverts that change and every change after it, per slot rather than per lineage (its
  docstring says why), with `from_date` as the floor. `workout rollback` and `plan rollback`
  both reduce to it, and it writes its own `note` through
  `heads_up.undone_note` (DESIGN_workout_revisions.md §10, DESIGN_plan_rollback.md §9,
  DESIGN_change_heads_up.md §6).

### Methods by domain

Signatures are read off the mixin in `stamind/db/`. Only what a name does not say:

- **Constraints** (`constraints.py`): `get_constraints(start, end)` returns the rows
  overlapping a window, open-ended when `end` is None.
- **Daily Signals** (`signals.py`): reconciled by Calendar event id, so the writer and
  deleter are `*_by_event` variants beside the id-based ones.
- **Workouts** (`workouts.py`): the table is a log, so there is no `save_`, `update_` or
  `delete_`; the write side is `workout_change`. The readers return the hydrated session
  (the live revision plus what its lineage derives); `get_workout_by_id` takes a lineage
  id; voids are excluded unless `include_removed=True`; `get_cancelled_workouts` is the
  wider read `workout tweak` needs (DESIGN_workout_tweak.md §3.1). The history readers
  (`workout_history.py`): `get_workout_changes`, the heads-up readers
  `waiting_changes`/`changes_with_lines` with `mark_changes_told` (DESIGN_change_heads_up.md
  §6), `newest_change_with_sessions`, `get_slot_history` (every version of a window with its
  change: what the written week is walked from, DESIGN_week_as_written.md §3, and what `plan
  show` takes a plan version's sessions from, DESIGN_plan_rollback.md §7), and the push
  recorder `mark_workout_pushed`, the only writer of the two signatures, which writes
  `workout_calendar_state`. `add_session_note` keeps the athlete's words with a session
  (DESIGN_session_notes.md).
- **Completed Activities** (`activities.py`): `save_completed_activity` upserts on
  `activity_id` naming its columns, so it never touches the strength columns;
  `get_baseline(date)` and `get_baselines(start, end)` return the closest prior baseline(s);
  `clear_baselines` empties the table for the recompute sweep.
- **Strength sets** (`strength.py`): `strength_set_rows` is the one query the strength
  history is built from, and it keeps only a name a person gave (`NAMED_BY_PERSON`); every
  write that changes what the history shows calls `bump_strength_history`
  (DESIGN_strength_tracking.md §5, §9).
- **Coach Learnings** (`learnings.py`): `get_learnings()` annotates `dormant`,
  `archived` and `proposed_confidence`; the evidence mutators (`apply_learning_deltas`,
  `apply_staleness_steps`, `demote_learning`, `keep_learning`) implement the model
  (DESIGN_evidence_based_confidence.md §3, §6).
- **Analysis Cache** (`analysis.py`): one row per `horizon`, keyed by an evidence
  fingerprint (DESIGN_backward_evaluation.md §5.1).
- **Macrocycles/Mesocycles** (`periodization.py`, `mesocycles.py`): versioned. `save_macrocycle`
  supersedes the goal's active version (kept) and inserts the new one, running the
  mesocycles through `repair_mesocycle_contiguity` (DOMAIN_MODEL.md §4);
  `set_active_macrocycle(id)` promotes a version; `get_macrocycle_for_objective` returns
  the active one, `get_macrocycle_versions` any; `get_preceding_macrocycle` is the
  previous goal's (DESIGN_plan_rollback.md §6.1). `get_mesocycle_timeline` builds the one
  non-overlapping timeline across active plans, called-off goals and superseded versions
  for historical views, `get_mesocycle_ranges` and `get_periodization_ids_for_date`, while
  forward-planning readers (`get_governing_mesocycles`, `get_covering_mesocycle`,
  `get_active_mesocycle`) stay strictly active-only (DESIGN_keep_past_plans.md §2, §4.4).
  The plan's feedback log is here too (`add_/list_/get_/rm_plan_feedback`,
  DESIGN_plan_feedback.md §6).
- **Retrospectives** (`retrospectives.py`): `add_retrospective` is `INSERT OR IGNORE` on
  the goal, level and start date, so the date check creates nothing twice
  (DESIGN_cycle_retrospective.md §11).

---

## 5. Database Schema

SQLite database at `stamind.db` (path from `config.db_path`), in **WAL** mode with the
busy timeout `BUSY_TIMEOUT_SECONDS` (`db/base.py` says why).

`_init_db` creates every table at `SCHEMA_VERSION` (`db/schema.py`) and stamps it in a
`schema_version` table; a later start only reads the stamp. It is
**CREATE TABLE IF NOT EXISTS only**, no in-place migrations (one-off scripts by policy,
AGENTS.md); clearing the stamp rebuilds a missing table. Bump `SCHEMA_VERSION` on any DDL
change: reusing a stamped number is silent, and `test_db_lifecycle.py` fails on an unbumped
column change; it cannot see an index, trigger or view.

### objectives
| Column        | Type       | Notes                                                |
|---------------|------------|------------------------------------------------------|
| `id`          | INTEGER PK |                                                      |
| `title`       | TEXT       |                                                      |
| `target_date` | TEXT       | YYYY-MM-DD                                           |
| `sport_type`  | TEXT       | Single or comma-separated (e.g. `running,cycling`) |
| `status`      | TEXT       | `active` or `archived` **only** — see below           |
| `description` | TEXT       |                                                      |
| `date_type`   | TEXT       | `event` (default) or `horizon` — see below            |
| `archived_on` | TEXT       | Athlete-local YYYY-MM-DD when called off; NULL while active or completed. Auto-maintained by `update_objective` (DESIGN_keep_past_plans.md §3) |

`date_type` says what `target_date` means, an **event** to peak for or a **horizon** to
train toward; the planning prompt branches on it (`engine/planning.py`) and
`plan_inputs.clean_goals` includes it only when `horizon`, so older plans keep their
`goals_hash` ([§15](#goal-dates-event-vs-training-horizon)).

`status` records only whether the goal was **called off**; completion is derived on every
read by `db/objectives.py:goal_state()` → `upcoming | completed | archived`, the one function
every surface renders (DESIGN_backward_evaluation.md §12).

The accessors name which question they ask (`upcoming_objectives`,
`get_active_objective`, `get_preceding_objectives`; DOMAIN_MODEL.md §2).

### constraints
Everything the athlete asks the coach to work around,
at any horizon (DESIGN_constraints.md).
| Column        | Type       | Notes                                                     |
|---------------|------------|-----------------------------------------------------------|
| `id`          | INTEGER PK |                                                           |
| `start_date`  | TEXT       | YYYY-MM-DD                                                 |
| `end_date`    | TEXT       | YYYY-MM-DD (== start for a single day)                     |
| `rest`        | INTEGER    | 0/1 — the **single** deterministic edge: 1 = a no-training window whose dates skip the LLM and are forced to rest. Everything else is advisory prose the coach honors by judgement |
| `title`       | TEXT       | The constraint, stated short; the `list` display string   |
| `description` | TEXT       | Optional richer context, read by the LLM                  |
| `replan`      | INTEGER    | 1 = escalated to plan-shaping (built into the plan, DESIGN_constraints.md §7) |
| `source`      | TEXT       | `manual` (`constraint add`) \| `message` (a note's capture); `lifeevent` only on migrated rows |
| `created`     | TEXT       | UTC ISO                                                    |
| `honored_at`  | TEXT       | UTC ISO of the last coach pass that had this constraint in scope with authority over every day of it still ahead; NULL until one has. `coach/honoring.py` owns who may stamp it and whether the schedule is missing it (DESIGN_constraint_honoring.md §2, §4) |

Index: `idx_constraints_start` on `start_date`.

### workouts

**Append-only.** A row is one *revision* of one session and is never updated or deleted;
every change appends. The newest revision in a `(date, sport_canonical)` slot is the live
one, and everything else is history. Two triggers in `db/schema.py` (`workouts_no_update`,
`workouts_no_delete`) enforce that; several state facts are **derived, not stored** (see
[Workout state](#workout-state--three-orthogonal-axes-not-one-enum) below). See
DESIGN_workout_revisions.md.

| Column                  | Type       | Notes                                            |
|-------------------------|------------|--------------------------------------------------|
| `id`                    | INTEGER PK | The revision id. Monotonic (AUTOINCREMENT), which is what makes "highest id in the slot" mean "newest". |
| `change_id`             | INTEGER    | NOT NULL — the `workout_changes` row that appended this revision. |
| `lineage_id`            | INTEGER    | Stable session identity, surviving both edits and date moves. Equals `id` on a session's first revision. Nullable only *inside* the inserting transaction: a first revision is born NULL and seeded before commit, the one UPDATE the trigger permits. |
| `date`                  | TEXT       | YYYY-MM-DD (scheduled day)                       |
| `sport_canonical`       | TEXT       | The slot key (`stamind.sports.canonical_sport`). |
| `sport_type`            | TEXT       | The spelling as written.                         |
| `title`                 | TEXT       |                                                  |
| `short_name`            | TEXT       | At most five characters naming the kind of session ("Easy", "Hills", "Z2"), shown under the calendar cell's icon. Written with the title by the week planner and taken as given like `title`; not a prescription field (a revision differing only in it is dropped, and Google Calendar never shows it); NULL on a rest day (DESIGN_calendar_miniapp.md §3.6). |
| `summary`               | TEXT       | The short line the chat shows in place of the description, about 20 words: written by the week planner on every session but a gym day and a rest day, by the strength planner on a gym day (which copies it with the sets it keeps), and by `strength write` on a typed gym session (`"Your own session: …"`, DESIGN_typed_strength_session.md §4). Taken as given and not a prescription field, like `short_name`. NULL on a session written before it existed (DESIGN_short_messages.md §4, §7). |
| `description`           | TEXT       |                                                  |
| `duration_minutes`      | INTEGER    |                                                  |
| `rpe`                   | INTEGER    | Expected RPE 1–10                                |
| `tss`                   | INTEGER    | Expected Training Stress Score                   |
| `void`                  | INTEGER    | 0/1 — 1 ⟺ this slot holds no session as of this revision. When it is the newest revision in the slot there is no session that day; when it is not, it is history like any other row. |
| `reason`                | TEXT       | This revision's note: why it changed, or, on a void, why it was cancelled. |
| `restored_from`         | INTEGER    | Only on a `rollback`/`reinstate`/`reprint` copy: the revision it duplicates. The adaptation tally follows it to skip spans that were undone. |
| `macrocycle_id`         | INTEGER    | The plan version whose `workout generate` last wrote the session, carried forward by every other write. Goal stand-down reads it only on a day no plan covers (DESIGN_backward_evaluation.md §14.3). |
| `created_at`            | TEXT       | UTC ISO — when the SESSION entered the plan, carried across its revisions. Distinct from the change's own timestamp. |
| `benchmark_type`        | TEXT       | Benchmark identity: non-NULL ⟺ this session is a fitness test (`ftp_20min`, `run_5k_tt`, `e1rm`, …). Creation-time intent, carried forward by the append merge so a partial re-save preserves it; `change.append(clear_benchmark=True)` is the one way to blank it, used when an adaptation replaces a test with something that is no longer that test (`DESIGN_benchmark_workouts.md` §4.2). Rendered as `[BENCHMARK]` in `workout list`. |
| `planned_zone_currency` | TEXT       | `hr` \| `power` (`DESIGN_intensity_distribution.md` §9.8) |
| `planned_zone1..7_sec`  | INTEGER    | Planned time in zone, worked out from `steps`; taken as given like `steps`, so a session without steps has none. |
| `steps`                 | TEXT       | A run, a ride or a swim's steps as JSON, as the week planner wrote them, `"remainder"` included; printed into `description`, so not a prescription field and taken as given. NULL on every other sport, on a session written before it, and on steps that failed twice and cannot be printed (DESIGN_endurance_steps.md §3–§5). |

Indexes: `idx_workouts_slot (date, sport_canonical, id)` serves the live view;
`idx_workouts_lineage (lineage_id, id)` serves every lineage derivation.

View `live_workouts`: the newest revision per slot, voids included; a reader filters
`void = 0` itself.

### workout_changes

One row per `db.workout_change` block (one per command; `strength write` opens a second when
it picks missing loads), written even when it appended nothing (DESIGN_workout_revisions.md
§3).

| Column          | Type       | Notes                                             |
|-----------------|------------|---------------------------------------------------|
| `id`            | INTEGER PK | The batch key. `workout rollback` undoes a change and everything after it. |
| `created_at`    | TEXT       | UTC ISO, when the command ran.                    |
| `kind`          | TEXT       | `generate` · `adapt` · `tweak` · `rollback` · `stand-down` · `reinstate` · `reprint` (a new threshold printed into the sessions ahead, DESIGN_endurance_steps.md §6). Fixed at write time; one change has exactly one kind. An adapt or a tweak written into a range that held no session is stored as `generate` (DESIGN_week_as_written.md D5). |
| `summary`       | TEXT       | The batch rationale. |
| `macrocycle_id` | INTEGER    | Written by a `stand-down` alone: the called-off goal's plan version, which reinstate finds its voids by (DESIGN_backward_evaluation.md §14.3). Older rows of other kinds may carry one; nothing reads it. |
| `note`          | TEXT       | The coach's one line to the athlete about this change. A `generate` writes it only when something they would notice changed (DESIGN_plan_change_continuity.md §6.3); an `adapt` or a `tweak` that changed something stores its reason here too (`strength write` its own line); a `rollback` writes its own line about what it undid. NULL on everything else (DESIGN_change_heads_up.md §6). |
| `told_at`       | TEXT       | UTC ISO, when the athlete was told about this change: stamped as it is written when they watched the run, else by `bot changes`. A change is **waiting** when it has a `note`, no `told_at`, and still stands (DESIGN_change_heads_up.md §6). |
| `commitment_end`| TEXT       | Written by a `generate` alone, NULL on every other kind: the last day of the commitment window then in force, so a removal is judged by the window it was written under (DESIGN_plan_change_continuity.md §5.2). |

### workout_calendar_state

Sync bookkeeping, keyed by **lineage** rather than revision: there is one Calendar event
per session and it must follow that session across both edits and date moves
(DESIGN_workout_revisions.md §8).

| Column                       | Type       | Notes                                    |
|------------------------------|------------|------------------------------------------|
| `lineage_id`                 | INTEGER PK |                                          |
| `google_event_id`            | TEXT       | Non-NULL ⟺ a Calendar event exists (may be stale) |
| `pushed_signature`           | TEXT       | What the last push sent. Only writer: `mark_workout_pushed`. |
| `adherence_pushed_signature` | TEXT       | The verdict mark the last push sent. Written with `pushed_signature` by `mark_workout_pushed`; NULL after a push that carried no mark. |

#### Workout state = three orthogonal axes (not one enum)

Three independent facts, none stored as a status string, all three reaching the athlete
as markers in the Flags column of `workout list` (`print_marker_legend` glosses the
markers on screen).

**1. Modified?** = the change kind of the live revision, recorded when the change ran:

| Live revision's change kind | Reads as |
|---|---|
| `generate` | unmodified |
| `adapt` | adapted |
| `tweak` | tweaked (changed on request) |

A `rollback`/`reinstate`/`reprint` copy reads as the prescription it restored; a void reads
`[REMOVED]`. `modification_markers` in `stamind/workout_state.py` is the single renderer,
and it draws the standing easings too (`[ADAPTED ×2]`). The adaptation tally
(`adaptation_count` / `adapted_at`) is walked over the lineage (DESIGN_workout_revisions.md
§4, §7).

**2. Calendar state** = derived by `stamind.workout_state.calendar_status(workout)`:

| Result | Condition |
|--------|-----------|
| `unpushed` | `google_event_id IS NULL` |
| `synced` | `pushed_signature == ` current calendar-field hash |
| `stale` | `pushed_signature != ` current hash |

`mark_workout_pushed` is the only writer of `pushed_signature`; `CALENDAR_FIELDS` carries
`revision_id`, so any appended revision moves the hash (DESIGN_calendar_lineage.md §6).
Stale persists until a push lands; `warn_stale_before` (`cli/workouts/calendar_sync.py`)
names the past ones. The past-looking pass, `mark_adherence_from_results`
(`gcal/reconcile.py`, behind `mark_adherence_range`), stamps the verdict on past events after
`data pull` and `workout compare` (`--no-mark` skips either) and `workout push`.

**3. Removed?** = the live revision is a **void**. Nothing is deleted; `get_workouts`
excludes voids unless `include_removed=True`, so they vanish from every listing and are
not counted as misses. A week that has ended is the exception: every reader that compares
a week (`sm progress`, the week lines of the prompts, a mesocycle record's numbers) plans
it from its written week through `written_week.graded_workouts`, so a session the coach
dropped still counts as planned (DESIGN_week_as_written.md §4).

### completed_activities
| Column              | Type    | Notes                                              |
|---------------------|---------|----------------------------------------------------|
| `activity_id`       | TEXT PK | Garmin activity ID, or `log:<date>` for the placeholder a gym log hangs off until Garmin's own activity for that day turns up ([§16](#16-gym-logger-telegram-mini-app)) |
| `date`              | TEXT    | YYYY-MM-DD                                         |
| `start_time`        | TEXT    |                                                    |
| `activity_name`     | TEXT    |                                                    |
| `activity_type`     | TEXT    | Garmin type string, raw (e.g. `running`, `gravel_cycling`); canonicalized on read |
| `duration_sec`      | REAL    |                                                    |
| `distance_km`       | REAL    |                                                    |
| `elevation_gain_m`  | REAL    |                                                    |
| `avg_hr`            | INTEGER |                                                    |
| `max_hr`            | INTEGER |                                                    |
| `rpe`               | INTEGER | User-entered in Garmin (directWorkoutRpe); NULL if not entered (never synthesised) |
| `tss`               | REAL    | Measured TSS only: power TSS if a power meter recorded, else hrTSS; NULL if neither. Training *load* is derived on the fly, not stored — see Load model below |
| `bike_avg_watts`    | INTEGER | From Garmin; NULL for non-bike activities          |
| `zone1_sec`–`zone5_sec`     | INTEGER | Time in each HR zone (seconds); NULL if missing |
| `power_zone1_sec`–`power_zone7_sec` | INTEGER | Time in each Coggan power zone (seconds); NULL unless a power meter recorded |
| `sets_read_at`      | TEXT    | Strength sessions: when the sets were stored (UTC, queue form), from Garmin the morning after, from a gym log at once; NULL until then (DESIGN_strength_tracking.md §6) |
| `discarded`         | INTEGER | 1 after `strength discard`: the activity's sets are left out of the strength history; it still counts as training |

### exercise_sets
Every set of a strength session, as Garmin recorded it or as a gym log sent it (`garmin_name`
NULL), rest entries included (DESIGN_strength_tracking.md §5, DESIGN_gym_logger.md §5). Frozen
once stored; only `strength reset` or a re-sent log writes them again. Rows cascade with their
`completed_activities` row.

| Column         | Type    | Notes                                                                 |
|----------------|---------|-----------------------------------------------------------------------|
| `activity_id`  | TEXT    | The Garmin activity; `UNIQUE (activity_id, seq)` beside an `id` INTEGER PK, `ON DELETE CASCADE` |
| `seq`          | INTEGER | Position in Garmin's list, rest entries included, from 1              |
| `set_type`     | TEXT    | `active` or `rest`                                                    |
| `exercise`     | TEXT    | The key of the exercise's class in the exercise table (DESIGN_exercise_table.md §4), so weighted pull-ups and plain ones are one history. A Garmin name the table lacks is its own key; a chain is its movements' keys joined with `>` (DESIGN_strength_combos.md §3). NULL while unnamed |
| `garmin_name`  | TEXT    | What Garmin said: `CATEGORY/NAME`, a bare `CATEGORY`, or `UNKNOWN`    |
| `reps`         | INTEGER |                                                                       |
| `load_kg`      | REAL    | Garmin's grams / 1000; NULL when no weight was entered. On a bodyweight exercise, the added load |
| `duration_sec` | REAL    |                                                                       |
| `named_by`     | TEXT    | `watch` (the watch's guess), `garmin` (a person's pick in Garmin), `athlete` (an answer in Stamind, a gym log, or a guess `strength reset` confirmed), NULL while unnamed |

### prescribed_sets
What the strength planner — or `strength write` — wrote for one revision of one strength
session (DESIGN_strength_tracking.md §9, DESIGN_typed_strength_session.md §4). A session the
athlete typed opens its brief with `Written by the athlete:`
(`prescription.ATHLETE_WRITTEN_MARKER`), so `planner_sessions.collect` skips it while kept until the
week planner writes a new brief (DESIGN_typed_strength_session.md §5). The session's
description is rendered from these rows. Planned
sessions are append-only, so the rows belong to a revision and go with it: they are written
in the same transaction, copied by a rollback, carried to a moved session's new day by
the strength planner, and carried forward by a revision that continues the session.

| Column       | Type    | Notes                                                        |
|--------------|---------|--------------------------------------------------------------|
| `workout_id` | INTEGER | The revision; `UNIQUE (workout_id, position)` beside an `id` INTEGER PK, `ON DELETE CASCADE` |
| `position`   | INTEGER | Order in the session, from 1                                 |
| `exercise`   | TEXT    | A key of the exercise table, or a chain of keys joined with `>`; reps are then rounds (DESIGN_strength_combos.md §3) |
| `sets`       | INTEGER |                                                              |
| `reps_low` / `reps_high` | INTEGER | The rep range, equal for a fixed count. The reps are the athlete's dial, the load the strength planner's (DESIGN_strength_tracking.md §10) |
| `load_kg`    | REAL    | NULL for a bodyweight exercise with nothing added            |
| `light`      | INTEGER | 1 on every row of a light week's or a taper's session, which the history marks "(light)" (DESIGN_strength_season.md §5) |
| `unit`       | TEXT    | NULL for ordinary reps; `'s'` for timed holds (seconds); `'m'` for distance carries (metres) |
| `cue`        | TEXT    | Short per-exercise effort target (RIR/feel) and execution cue; NULL when none |
| `optional`   | INTEGER | `NOT NULL DEFAULT 0`; 1 when optional ("cut first if rushed"). An exercise is optional when every one of its rows in the session is (`prescription.optional_exercises`): left out of the 80% `DONE` denominator and `NOT DONE` |

### strength_checks
Which evidence each strength session's kilograms were last weighed against
(DESIGN_strength_tracking.md §9). Keyed by lineage, so it follows the session across
revisions and across a move. Written when a proposal is applied or recorded as no change,
never when it is proposed.

| Column            | Type    | Notes                                                    |
|-------------------|---------|----------------------------------------------------------|
| `lineage_id`      | INTEGER | PK — `workouts.lineage_id`, the session                   |
| `checked_against` | TEXT    | The value `strength_history_changed_at` had when the history shown to the strength planner was built — not the clock, so sets read while a preview waited are not counted as weighed |
| `constraints_seen`| TEXT    | The active-constraints prose on the session's day when it was last weighed (`""` when none); a mismatch triggers a re-check even when the week planner leaves the brief alone |

### session_notes
What the athlete said about a session, word for word (DESIGN_session_notes.md). Keyed by
lineage, so it follows the session across revisions and a move. Written by `workout adapt -m`
once the coach's call returns; hydration reads it back as the session's `athlete_notes`, and
every prompt that lists the session prints it under it. Never edited or trimmed: the prompts are
bounded by their own look back.

| Column       | Type       | Notes                                              |
|--------------|------------|----------------------------------------------------|
| `id`         | INTEGER PK | Order of arrival                                   |
| `lineage_id` | INTEGER    | `workouts.lineage_id`, the session; index `idx_session_notes_lineage` |
| `sent_at`    | TEXT       | UTC ISO, when the note was kept                    |
| `text`       | TEXT       | The note exactly as the athlete typed it           |

### gym_logs
The raw log the gym logger page sent, kept beside the sets it was turned into
(DESIGN_gym_logger.md §5). Its cards say which planned line each set stood for, which the
sets alone lose, so `attach_lifted` reads the sets of a logged activity from here
(DESIGN_strength_planned_vs_done.md §8).
One row per activity: ingesting a day twice replaces its log, and the row moves onto
Garmin's activity when the pull takes the log over. Rows cascade with their
`completed_activities` row.

| Column        | Type    | Notes                                                        |
|---------------|---------|---------------------------------------------------------------|
| `activity_id` | TEXT PK | The activity the log belongs to, `ON DELETE CASCADE`          |
| `revision_id` | INTEGER | The `workouts.id` the page was given; NULL when it had none   |
| `received_at` | TEXT    | When `bot strength_ingest` read the file (UTC ISO)            |
| `payload`     | TEXT    | The page's message verbatim, as it was sent. Each entry's `w` lists its warm-up sets, absent on a log sent before the page wrote it; `logged_sets` reads it and the entry's note onto each set (DESIGN_strength_progress.md §6) |

### page_files
The record: what Stamind remembers of each file it uploaded for the calendar and "Goals &
plan" pages (DESIGN_miniapp_storage.md §6). The step after every command uploads nothing
unless this table holds the index file's address with a fingerprint (a first upload that
failed leaves a row with only its error), so a database `data publish` never
published, a worktree's or the test suite's, uploads nothing. `data unpublish` empties it.

| Column        | Type    | Notes                                                        |
|---------------|---------|---------------------------------------------------------------|
| `address`     | TEXT PK | The file's full address, bucket, folder and name. The name is computed from the bot token, so another token or bucket finds no row of its own |
| `label`       | TEXT    | What the file holds: `calendar/2026-09`, `calendar/index`, `plan`, `proposal`, `progress` or `strength` (the lifts, DESIGN_strength_progress.md §8) |
| `fingerprint` | TEXT    | SHA-256 of the content last uploaded, before encryption and without the stamp; NULL until one upload succeeded |
| `uploaded_at` | TEXT    | When that upload succeeded (UTC ISO)                          |
| `error`       | TEXT    | The last attempt's HTTP status or error type when it failed, else NULL; `sm status` shows it |

### activity_match_decisions
The athlete's answer to a planned-vs-completed pairing the matcher had to guess at
([§15](#a-pairing-the-matcher-had-to-guess-at-is-a-question-not-a-fact)). Written by
`CoachService.record_match_decision`. Keyed by activity and sport, since a workout id goes
stale on the next revision. Every adherence surface passes `db.get_rejected_matches()` into
`analyze_adherence`.

| Column            | Type       | Notes                                              |
|-------------------|------------|----------------------------------------------------|
| `activity_id`     | TEXT       | PK together with `sport_canonical`                 |
| `sport_canonical` | TEXT       | The planned session's slot sport                   |
| `accepted`        | INTEGER    | 0/1 — 0 = the pairing is discarded and the session reads not done |
| `decided_at`      | TEXT       | UTC ISO                                            |

### athlete_metrics_cache
| Column            | Type    | Notes                  |
|-------------------|---------|------------------------|
| `date`            | TEXT PK | YYYY-MM-DD             |
| `rhr`             | INTEGER | Resting heart rate     |
| `hrv`             | INTEGER | Overnight HRV average  |
| `sleep_score`     | INTEGER | 0–100                  |
| `stress`          | INTEGER |                        |
| `ctl`             | REAL    | Fitness — CTL, 42-day EWMA of daily load (PMC). Written on every row, warm-up days too; readers hide days before `garmin.warmup_cutoff()` |
| `atl`             | REAL    | Fatigue — ATL, 7-day EWMA of daily load |
| `tsb`             | REAL    | Form — TSB = CTL(yesterday) − ATL(yesterday) |

CTL/ATL/TSB are the stored load model: `garmin.recompute_derived()` walks every calendar day
and writes each metrics row; the ATL:CTL ratio is derived at read time, never stored
([§12](#12-sports-science--coaching-mathematics), DESIGN_load_ratio.md).

### athlete_baselines
Rolling mean and standard deviation over the `garmin.baseline_days` days before each day,
rewritten from scratch by `garmin.recompute_derived()` (a full sweep run after every pull). A
metric with fewer than 7 readings in the window is NULL, and a day with none of the three has
no row.

| Column                      | Type    |
|-----------------------------|---------|
| `date`                      | TEXT PK |
| `rhr_baseline_mean`         | REAL    |
| `rhr_baseline_std`          | REAL    |
| `hrv_baseline_mean`         | REAL    |
| `hrv_baseline_std`          | REAL    |
| `sleep_baseline_mean`       | REAL    |
| `sleep_baseline_std`        | REAL    |

### sync_state
How far each source has been read, one row per `key`; a row fills only the columns it uses
(§10 Data Pull and Data Analysis, §13, DESIGN_garmin_direct_pull.md,
DESIGN_calendar_signal_ingest.md).

| Column          | Type    | Notes                                            |
|-----------------|---------|--------------------------------------------------|
| `key`           | TEXT PK | `garmin`, `calendar_signals`, `reflect` (the reflect watermark) or `bootstrap` (`data bootstrap` has run) |
| `through_date`  | TEXT    | Last local YYYY-MM-DD read. `garmin` and `data reflect` only move it forward; `data bootstrap` sets `reflect` outright. NULL on `calendar_signals` |
| `last_pull_utc` | TEXT    | ISO instant of the last successful run, compared with now for freshness (`freshness.last_pull_age`) |
| `sync_token`    | TEXT    | Calendar `nextSyncToken`, `calendar_signals` only |

### settings
App preferences that outlive one invocation but are not training data: a key/value
store. Every athlete-facing key is one entry in the
`stamind/settings.py` registry, written by `settings set` and removed by `settings reset`
(DESIGN_settings.md §2; the
registry is the list, [§9](#9-configuration-configyaml) the config keys where a
setting has one). Six internal markers are not preferences: `push_morning_last`, the
moment the morning message last went out, whose first ten characters are its day
(`morning_message.py`); `adapt_last_seen`, the picture the last `workout adapt` run
took of its inputs, as JSON, which the push compares with a fresh one
(DESIGN_quiet_morning.md §3); `changes_notify_upto`, the id of the newest change
`workout notify` asked the bot to send (DESIGN_change_heads_up.md §4);
`strength_history_changed_at`, bumped by every write that changes what the strength
history shows, the evidence a kept strength session's kilograms may move on
(DESIGN_strength_tracking.md §5, §9); `strength_profile_seen` and
`strength_profile_edited_at`, the fingerprint of the profile keys the strength planner reads
and when an edit to them was first seen, which also bumps the history stamp (§9).

| Column       | Type    | Notes                                              |
|--------------|---------|----------------------------------------------------|
| `key`        | TEXT PK | Preference name (`llm_model`, `timezone`, …)        |
| `value`      | TEXT    | Stored value (a model identifier, a zone name, …) |
| `updated_at` | TEXT    | UTC ISO instant of the last write                  |

### athlete_queue
Questions and messages held for the athlete until she is there to answer
(DESIGN_athlete_queue.md §3). A `(kind, subject)` is queued once, ever, so a dropped
question is never asked again. The line's order is `ready_at, id` (§13.2). Every instant is a UTC
ISO string to the microsecond, in one form, so the columns compare as strings. Closed rows
are kept; `queue list --closed` lists them.

| Column      | Type    | Notes                                                              |
|-------------|---------|--------------------------------------------------------------------|
| `id`        | INTEGER | Primary key: what `queue answer <id>` and a button name            |
| `kind`      | TEXT    | The feature that asks (`message`), a key of `athlete_queue.KINDS`   |
| `subject`   | TEXT    | What it asks about, in that feature's own terms                    |
| `payload`   | TEXT    | JSON written at queue time: what to show and the fixed answers     |
| `queued_at` | TEXT    | The start of the command that queued it; never rewritten           |
| `ready_at`  | TEXT    | From when the item may be sent: `queued_at`, then what "in 1 hour", "tomorrow" or "after the others" set. Never NULL |
| `sent_at`   | TEXT    | When it was last put in front of the athlete, in the chat or in a terminal; NULL before that and after a later choice |
| `closed_at` | TEXT    | NULL while the item waits                                          |
| `outcome`   | TEXT    | `answered`, `dropped` or `stale`                                   |

### daily_signals
External daily signals from tagged Google Calendar events, reconciled by `google_event_id`
([§13](#13-daily-signals-calendar-ingest)). `signal add` and the signal candidates a note
yields (`workout adapt -m`, `bot capture note`) go through `signals.write_signal_days`, the
Calendar event first, then its row; the Calendar syncer upserts each tagged event it reads
(`gcal/client.py`). `stamind/signals.py` holds the suggested vocabulary and the
exclusion table beside it (its docstring says why they live together).

| Column            | Type        | Notes                                          |
|-------------------|-------------|------------------------------------------------|
| `id`              | INTEGER PK  | Autoincrement                                  |
| `date`            | TEXT        | YYYY-MM-DD the signal applies to; indexed (`idx_daily_signals_date`) |
| `metric`          | TEXT        | Opaque category, e.g. `alcohol`                |
| `value`           | REAL        | Optional numeric magnitude (NULL if untagged)  |
| `text`            | TEXT        | Human blurb (summary/description) for the coach|
| `google_event_id` | TEXT UNIQUE | Calendar event id — reconciliation key         |
| `updated`         | TEXT        | Event `updated` RFC3339; NULL on a row `write_signal_days` wrote until the syncer reads the event back. The morning picture compares it (DESIGN_quiet_morning.md §3) |

### benchmark_results
The dated fitness-test logbook, the single home of the athlete's trainable thresholds
(DESIGN_benchmark_workouts.md §3.2); the latest row per `anchor_kind` is what
`CoachService.effective_thresholds()` feeds the prompts and the staleness snapshot, and
`benchmarks.with_previous()` supplies each row's delta for `benchmark list`. The vocabulary (kind →
label, unit, direction) and `SPORT_ANCHORS`/`anchors_for_sport()` live in `stamind/benchmarks.py` (a
kind the sport is not tested on is refused; a sport with no entry accepts any; no kind is
privileged, DESIGN_benchmark_workouts.md §3.2, §3.5). CRUD in `db/benchmarks.py`, commands in
`cli/benchmarks.py`.

| Column        | Type       | Notes                                                     |
|---------------|------------|-----------------------------------------------------------|
| `id`          | INTEGER PK | Autoincrement                                             |
| `date`        | TEXT       | YYYY-MM-DD the test was performed                         |
| `sport_type`  | TEXT       | Canonicalized sport                                       |
| `anchor_kind` | TEXT       | `ftp` \| `lthr` \| `threshold_pace` \| `css` \| `e1rm` \| `mas`; indexed with `date` (`idx_benchmark_results_kind`) |
| `value`       | REAL       | The measured number (pace kinds stored in base unit)     |
| `unit`        | TEXT       | `W` \| `bpm` \| `min/km` \| `sec/100m` \| `kg` \| `km/h`  |
| `source`      | TEXT       | `test` \| `manual` \| `modeled`                           |
| `workout_id`  | INTEGER    | Nullable lineage id of the planned test it satisfied; set by `--session` |
| `note`        | TEXT       | Free text (protocol, conditions)                          |
| `created`     | TEXT       | UTC ISO                                                    |

### coach_learnings
Discrete, addressable athlete-observation records. Confidence is **app-computed**
from the `learning_evidence` basis (below), not asserted by the LLM
(DESIGN_evidence_based_confidence.md §3).

| Column                | Type       | Notes                                                  |
|-----------------------|------------|--------------------------------------------------------|
| `id`                  | INTEGER PK | Referenced by `revise`/`reinforce`/`contradict`/`retire` deltas |
| `text`                | TEXT       | LLM-generated observation                              |
| `sports`              | TEXT       | Comma-separated sport scope, or `general` (default)    |
| `confidence`          | TEXT       | App-computed: `tentative` / `moderate` / `established` |
| `proposed_confidence` | TEXT       | Pending, human-confirmable **downgrade** (`retire` = propose retirement); NULL when none |
| `created_at`          | TEXT       | ISO timestamp                                          |
| `updated_at`          | TEXT       | ISO timestamp; last content/metadata change            |
| `last_reinforced_at`  | TEXT       | ISO timestamp; drives decay → `dormant` (DESIGN_evidence_based_confidence.md §3); set when the learning is added, gains a new supporting week, takes a staleness step or an accepted downgrade, or is restored |
| `status`              | TEXT       | `active` / `archived`; retiring a learning archives it (DESIGN_learning_doubt_nudge.md §6) |

### learning_evidence
The per-learning **evidence basis**: the distinct training **weeks** backing each
learning, tagged supporting/contradicting; `confidence` is a pure function of it.
The `UNIQUE(learning_id, week_commencing, polarity)` constraint is the dedup
guarantee (re-citing a counted week is an `INSERT OR IGNORE` no-op;
DESIGN_evidence_based_confidence.md §5).

| Column            | Type       | Notes                                              |
|-------------------|------------|----------------------------------------------------|
| `id`              | INTEGER PK |                                                    |
| `learning_id`     | INTEGER    | FK → coach_learnings.id (ON DELETE CASCADE)        |
| `week_commencing` | TEXT       | YYYY-MM-DD (Monday) — the evidence anchor          |
| `polarity`        | INTEGER    | +1 supporting · −1 contradicting                   |
| `source`          | TEXT       | `reflect` \| `bootstrap`                           |
| `reason`          | TEXT       | On a contradicting week: what went against the learning, one line from reflect (DESIGN_learning_doubt_nudge.md §4) |
| `created_at`      | TEXT       | ISO timestamp                                      |

`UNIQUE(learning_id, week_commencing, polarity)`

### macrocycles
| Column            | Type                  | Notes                                            |
|-------------------|-----------------------|--------------------------------------------------|
| `id`              | INTEGER PK            |                                                  |
| `objective_id`    | INTEGER FK→objectives | Cascade delete                                   |
| `strategy`        | TEXT                  | LLM-generated strategy text                      |
| `goals_hash`      | TEXT                  | SHA-256 of objectives at generation time         |
| `constraints_hash`| TEXT                  | SHA-256 of the plan-shaping (replan=1) constraints at generation time (DESIGN_constraints.md §7) |
| `config_hash`     | TEXT                  | SHA-256 of the plan-shaping `user_profile` fields; thresholds, `name`, `preferences` and equipment excluded (DESIGN_plan_staleness.md §3, §11) |
| `config_snapshot` | TEXT                  | JSON of the effective threshold anchors the plan was generated with; staleness only past `coach.threshold_replan_pct` drift. Shown by `plan show`, compared by `plan diff` |
| `profile_snapshot`| TEXT                  | JSON of the plan-shaping profile fields the plan was generated with, so the staleness reason can name the one that moved; NULL on older plans (DESIGN_plan_staleness.md §5) |
| `goals_snapshot`  | TEXT                  | JSON of the goals the plan was generated from. Shown by `plan show` |
| `constraints_snapshot` | TEXT             | JSON of the plan-shaping constraints the plan was generated from |
| `all_constraints_snapshot` | TEXT         | JSON of every active constraint at generation, each with its `replan` flag; display only (`plan show`), never hashed, and a keep-stamp leaves it (DESIGN_constraints.md §7) |
| `science_snapshot` | TEXT                 | JSON `{filename: text}` of the athlete's science documents; the fifth staleness axis, rewritten by a keep-stamp (DESIGN_plan_staleness.md §11) |
| `created_at`      | TEXT                  | ISO timestamp                                    |
| `reshape_verdict` | TEXT                  | JSON `{reshaping, why}`: the `plan_verdict` call's cached read on the pending input change; NULL until asked (DESIGN_plan_change_continuity.md §7) |
| `reshape_verdict_key` | TEXT              | Hash of the staleness reason and its diff that verdict answered; another edit asks again |
| `status`          | TEXT                  | `active` or `superseded`; exactly one active version per objective, and readers filter on it (DESIGN_plan_rollback.md) |
| `superseded_at`   | TEXT                  | ISO timestamp a version stopped being active; NULL while active. `plan rollback` undoes from the first `generate` or `rollback` change written after it (DESIGN_plan_rollback.md §4) |
| `summary`         | TEXT                  | The strategy in at most two sentences, written beside it by `plan generate`; `plan show` prints it in place of the strategy unless `-v`. NULL when the model leaves it out (DESIGN_output_verbosity.md §5.1) |

### mesocycles
| Column          | Type                    | Notes                                   |
|-----------------|-------------------------|-----------------------------------------|
| `id`            | INTEGER PK              |                                         |
| `macrocycle_id` | INTEGER FK→macrocycles  | Cascade delete                          |
| `name`          | TEXT                    | E.g. "Base Building"                    |
| `start_date`    | TEXT                    | YYYY-MM-DD                              |
| `end_date`      | TEXT                    | YYYY-MM-DD                              |
| `focus`         | TEXT                    | E.g. "Zone 2 aerobic base, high volume" |
| `summary`       | TEXT                    | One sentence on what the mesocycle is for, written by `plan generate` for the "Goals & plan" page; NULL when the model leaves it out (DESIGN_calendar_miniapp.md §3.7) |
| `deload_start`  | TEXT                    | YYYY-MM-DD, the first day of the deload that closes the mesocycle; it runs to `end_date`. NULL when it has none. Only `plan generate` writes it; `repair_mesocycle_contiguity` moves or drops a first day that does not fit (DESIGN_deload_weeks.md) |
| `strength_aim`  | TEXT                    | `build`, `hold` (also called maintenance), `hold_legs` (the legs hold, the rest builds) or `taper`: what its strength sessions are for. NULL when the plan did not say, read as `build`. Only `plan generate` writes it; `repair_mesocycle_contiguity` stores any other value as NULL with a note (DESIGN_strength_season.md) |

### plan_feedback
The plan's feedback log — an append-only list of notes the athlete addressed to the
**next** plan version, written while this one is in force (DESIGN_plan_feedback.md §6).

| Column          | Type                    | Notes                                   |
|-----------------|-------------------------|-----------------------------------------|
| `id`            | INTEGER PK              | The handle `plan feedback --rm` takes   |
| `macrocycle_id` | INTEGER FK→macrocycles  | The plan version the note was written against. Cascade delete; indexed (`idx_plan_feedback_macro`) |
| `mesocycle_id`  | INTEGER FK→mesocycles   | The mesocycle it was filed to; NULL = plan-level. Cascade delete |
| `created_at`    | TEXT                    | ISO-8601 UTC, full precision; orders the log oldest first everywhere |
| `text`          | TEXT                    | The note, verbatim — never LLM-touched at capture |

**Pending** := rows whose `macrocycle_id` is the goal's *active* macrocycle. There is no
consumed flag: supersession is the consumption event, so a `plan generate` that is previewed
and declined leaves the notes pending, and a `plan rollback` makes an earlier version's
notes pending again. Pending notes are a plan input, so their presence alone makes
`plan generate` run without `--force` (DESIGN_plan_feedback.md §7).

### retrospectives
One record per finished mesocycle and per finished plan (DESIGN_cycle_retrospective.md
§11). A record carries its own goal, name and dates and points at no plan version, so a
later version of the plan cannot lose it. The date check creates and removes the rows
(`stamind/cycle_records.py`).

| Column          | Type                    | Notes                                   |
|-----------------|-------------------------|-----------------------------------------|
| `id`            | INTEGER PK              | The handle `plan retro redo` takes      |
| `objective_id`  | INTEGER FK→objectives   | Cascade delete, so `goal rm --purge` removes the records. `plan rm` keeps the goal and deletes the records itself |
| `level`         | TEXT                    | `'mesocycle'` or `'plan'`               |
| `name`          | TEXT                    | The mesocycle's name, or the goal's title for a plan. Shown, and not part of the key |
| `start_date`    | TEXT                    | First day covered                       |
| `end_date`      | TEXT                    | Last day trained                        |
| `ended_by`      | TEXT                    | `'finished'` (reached its end date), `'replaced'` (`plan generate` dropped it) or `'called_off'` (the goal was called off) |
| `intent`        | TEXT                    | The mesocycle's focus, or the plan's strategy, copied when the record is created |
| `numbers`       | TEXT                    | JSON, exact values; NULL until written  |
| `body`          | TEXT                    | The record lines; NULL until written    |
| `athlete_line`  | TEXT                    | The sentence for the athlete            |
| `athlete_words` | TEXT                    | The athlete's answer, as typed          |
| `created_at`    | TEXT                    | ISO-8601 UTC                            |
| `written_at`    | TEXT                    | ISO-8601 UTC; NULL until written        |

`UNIQUE(objective_id, level, start_date)`: a mesocycle is the same mesocycle across plan
versions when its goal and its start date are the same.

### analysis_cache
Cached backward-evaluation reconstruction, one row per `horizon`, keyed by an evidence
fingerprint (DESIGN_backward_evaluation.md §5.1). The
horizon selects the question: `long` (`data bootstrap`) asks for the periodization
structure, `short` (`data reflect`) only how the athlete responded (§10.3). Three readers:
`plan generate`'s review (`CoachService._cached_reconstructions()`, both slots),
`stamind/timeline_rows.py` (the `~` bands, `long` only, DESIGN_progress_timeline.md §6.1)
and `data show-analysis`. None checks the fingerprint, which the writing flow alone
consults; `_maybe_warn_stale_analysis()` says when the window falls
`analysis_staleness_days` (a top-level key in config.yaml) behind (§10.2).

| Column           | Type       | Notes                                              |
|------------------|------------|----------------------------------------------------|
| `id`             | INTEGER PK |                                                    |
| `horizon`        | TEXT       | `long` \| `short` — UNIQUE; the cache slot         |
| `fingerprint`    | TEXT       | Hash of the per-activity load fields (`date`, type, `duration_sec`, `tss`, `rpe`, `zone1..5_sec` — not merely the id set, so a corrected re-pull invalidates the cache) + metrics + overlapping constraints + the window's `daily_signals` + the `signal_days` section as sent, count lines included + window |
| `window_start`   | TEXT       | YYYY-MM-DD                                         |
| `window_end`     | TEXT       | YYYY-MM-DD                                         |
| `reconstruction` | TEXT       | JSON: inferred cycles + physiological insights     |
| `created_at`     | TEXT       | ISO timestamp                                      |

---

## 6. Singletons

`stamind/runtime.py` owns the process-wide singletons. Read them off the module at
use time — never instantiate the classes, and never bind the value at import:

```python
from stamind import runtime

runtime.db               # Database
runtime.coach_service    # CoachService
runtime.calendar_syncer  # CalendarSyncer
runtime.garmin           # module functions (pull, ensure_data, …)
runtime.prompt           # the prompt broker (see below)
runtime.render           # the renderer — the voice (see below)
```

`runtime` resolves each name on first access and caches it, so **importing a module
never builds a Database or opens the file**; `--help` does no I/O. Assigning
(`runtime.db = fake`) shadows the accessor for the process, which is the single
override point for tests. `config` is the exception: import `stamind.config.config`. It is
one object, never replaced, and a test pins a key with `patch.dict` on `config.data`.

Nothing reads the Calendar service-account credentials until something asks for
`runtime.calendar_syncer`, so a command or a test on an instance with no Calendar never
needs the file. `stamind_cli.py` is a plain
entry point that nothing under `stamind/` imports; handlers reach the singletons through
`runtime`.

`openrouter_client.model` and `clock.active_zone()` are the same shape: resolved from the
`settings` table on first use, cached for the process, dropped by `reset_model()` and
`clock.reset_cache()` so a `settings set` in the same process takes
(DESIGN_model_selection.md §3.1, DESIGN_user_timezone.md §2, §3). `on_role(model)` runs one
call on the fast model and puts the previous model back when it returns: the router's call
and `capture_call` use it, so a `workout adapt` later in the same process is on the thinking
model (DESIGN_bot_simple_frontend.md §5.4).

The **prompt broker** is `runtime.prompt`, injected into `CoachService` so the service
asks a question without importing a front-end. `make_prompt()` picks `TtyPrompt` or
`JsonPrompt` from `STAMIND_FRONTEND`; every interactive site goes through `confirm`,
`choose` or `ask_text`; a cancel raises `PromptCancelled`, which `run_once` catches; Garmin
MFA stays outside it (`garmin/client.py`, TTY-gated); every `confirm` and `choose` answer is
journalled here
(DESIGN_logging.md §5.6). `prompt.py`'s docstring holds the rest.

The **renderer** is `runtime.render`, the same shape one axis over: the broker chooses a
*transport*, the renderer a *voice*: two objects (DESIGN_render_persona.md §2). A command
body holds no
`if simple:` branch: it calls `runtime.render.<what happened>(…)`, `CompanionRenderer`'s
override set is the opted-in list, and the expert table renderers stay in their command
modules with `ExpertRenderer` delegating. `cli/render/__init__.py` maps the package and
states the import rule; `test_simple_render.py` exempts `cli/render/` by directory, and
`cli/bot/` files and `workouts/proposal.py` by name; `tests/helpers.run_cli` drops the cached
renderer per invocation. The six page files there (`calendar_*`, `plan_page`,
`progress_page`, `strength_page`) are [§17](#17-calendar-telegram-mini-app-and-sm-calendar)
(DESIGN_render_persona.md).

Tests bind the database through `tests.helpers.rebind_test_db` ([§14](#14-testing)). Two
names are still patched where they are used:
`stamind.coach.engine.openrouter_client` (the LLM seam), and the clock at its source,
`tests.helpers.pin_clock` freezing `stamind.clock.now`, the one instant `today_date()`
reads.

---

## 7. CLI Commands Reference

Invoked as `./sm [--llm-model MODEL] [--debug] <command> [subcommand] [args]` (`sm` runs
`stamind_cli.py` under `venv/`; `--debug` re-raises a failure). Each sub-parser binds its
`run_*()` handler with `set_defaults(func=…)` beside its flags ([§2](#entry-points)); `help`
and `shell` have none (`TREE_COMMANDS`): `help` walks the tree
(`cli/argparse_ext.py:_print_command_tree`).

**Short forms** (DESIGN_cli_noargs.md §d): any prefix that matches exactly one command at
its level is that command — `pl g` is `plan generate` — so the "Short form" column lists
examples, not a closed set; an ambiguous prefix is refused, naming the candidates. A few
non-prefix shorthands and tie-breaks are registered as real aliases in the parsers; `rm`
gets none, yet `r` still reaches it where no sibling starts with r (`g r`, `cons r`, `sig r`).

**Flags the rows omit**: `--helpall` on every level (its sub-tree, hidden commands included);
`--no-pull` (cache only) / `--force-pull` (pull inside `refresh_minutes`) on every command that
reads Garmin (`pull_flags`); `--show-llm-prompt-only` (print the prompt, skip the call) on `plan
generate`/`retro`, `workout generate`/`adapt`/`tweak`, `data bootstrap`/`reflect`; `-y` answers
the command's question; the root `--llm-model MODEL` pins the thinking model for one run
([§6](#6-singletons)). Any option works without its dashes (`wo a message "…" no-pull`,
`argparse_ext.translate_dashless_argv`) unless marked `dashless = False`, as on a command that
reads free text (`strength write`).

**Range filters** (DESIGN_cli_selectors.md): every command that filters by span takes
`-d/--date` and, where its parser opts in, `-m/--mesocycle`, `-M/--macrocycle`, `-g/--goal` and
`-t/--type`, over one grammar (`add_selector_args`); they intersect, and `resolve_window`
(`cli/windows.py`) turns them into one (start, end) under the default window each command
declares.
`TestSelectorVocabularyInvariants` walks the real parser and pins the letters.
`resolve_meso_atom` is the single-target counterpart, the one mesocycle `plan feedback
-m` names (DESIGN_plan_feedback.md §4–§5).

**A bare command group** prints that level's help and exits 1 (`named_subparsers` is read
off the tree, so a new group is covered; `tests/test_dispatch.py` walks it). A group that
binds its own `func` acts bare instead: `settings`, `queue` and `journal` list, `progress` is
`progress fitness` (DESIGN_cli_noargs.md §a3).

| Command      | Subcommand   | Short form | Description                                                            |
|--------------|--------------|----------|--------------------------------------------------------------------------|
| `help`       | —            | —        | Print every command and sub-command with its one-line help, recursing through the whole sub-parser tree (unlike `--help`, which only shows one level); `--all` adds the hidden maintenance commands |
| `shell`      | —            | —        | The REPL (`_repl` in `stamind_cli.py`): reads command lines until EOF and runs each through `run_once`, so every line is its own journal run under one parent run |
| `status`     | —            | `s`, `st` | Show the next goal, recent metrics, coach learnings; `-v` adds every goal and the constraints in force. Also names the end of the scheduled workouts when it is near or just behind, with the exact command that extends it (DESIGN_runway_nudge.md §4). Under the active mesocycle, its deload's dates and `deload_progress` (DESIGN_deload_weeks.md §11.1) |
| `calendar`   | —            | —        | `calendar [DATE]`: the month holding DATE (today by default) as a grid in expert marks, Monday first, graded against what `workout generate` wrote: – a written session dropped, * a day the coach changed, a gray `week_line` under each ended week (DESIGN_calendar_as_written.md §4); freshens Garmin over the month's past days; a deload day carries 🔋, and a cyan line sits under the week the deload starts in (DESIGN_deload_weeks.md §11.1); a day's detail stays `workout list -d DATE -vv` (`cli/render/calendar_grid.py`, DESIGN_calendar_miniapp.md §7, [§17](#17-calendar-telegram-mini-app-and-sm-calendar)) |
| `goal`       | `add`        | `g a`    | Add objective (`TITLE DATE SPORT…` positional, `--desc`, `--date-type`)  |
| `goal`       | `edit`       | `g e`    | Edit objective by ID (`--title`, `--target-date`, `--sport`, `--desc`, `--date-type`, `--status`). `--status archived` calls the goal off: it stands its upcoming sessions down and clears their Calendar events, keeping the plan, its versions and its feedback. `--status active` reinstates the goal and offers those sessions back, floored at today (DESIGN_backward_evaluation.md §14) |
| `goal`       | `rm`         | `g r`    | Call the goal off, the same action as `goal edit --status archived`, without asking (`goal edit --status active` brings it all back). `--purge` deletes the objective and everything the cascade takes with it, printing the inventory and asking first; `-y` skips the prompt (DESIGN_backward_evaluation.md §14.5) |
| `goal`       | `list`       | `g l`    | List the goals that matter — upcoming and completed. Called-off goals are hidden and counted in a footer; `-a/--all` shows them (§14.5) |
| `constraint` | `add`        | `cons a` | Author a constraint (positional `TITLE`, `--start`, `--end` via `parse_single_date`, `--desc`, `--rest`, `--replan`/`--no-replan`; asks to replan when the constraint is plan-shaping and neither flag answers, `cli/constraints_plan.py:maybe_replan`, DESIGN_constraints.md §7) |
| `constraint` | `edit`       | `cons e` | Adjust a constraint by ID (`--title`, `--start`, `--end`, `--desc`, `--rest`/`--no-rest`, `--replan`/`--no-replan`, the same replan question); `--start` alone on a single-day constraint moves `--end` with it, and any edit leaving `--end` before `--start` is refused |
| `constraint` | `rm`         | `cons r` | End a constraint under way on yesterday, keeping its past; delete one that has not started; one already ended is left as it is. `--purge` always deletes. The chat's "🗑 Remove one" runs it (DESIGN_constraint_ending.md §6) |
| `constraint` | `list`       | `cons l` | List constraints from the current mesocycle onward (`-a`/`--all`, `-v`, selectors `-d`/`-m`/`-M`/`-g`; default anchor: active mesocycle start, else show all) |
| `constraint` | `show`       | `cons s` | Show a constraint in detail (incl. plan-shaping status and whether a coach pass has honored it) |
| `benchmark`  | `record`     | `be rec` | Log a fitness-test result to the `benchmark_results` logbook: positional `SPORT` plus one anchor flag (`--ftp`, `--lthr`, `--threshold-pace`, `--css`, `--e1rm`, `--mas`), `-d/--date` (default today), `--note`, `--source` (`manual` default), `--session ID` (the planned test it satisfies, stored as `workout_id`). The confirm and the lines after it speak through `runtime.render`, since `bot capture test_result` reaches this command from chat (DESIGN_benchmark_from_chat.md §3). An implausible sport/anchor pair (`SPORT_ANCHORS`) is refused; every record asks before it writes, `-y` skips the ask ([§5](#benchmark_results)). Then reprints the sessions ahead with steps (`steps.reprint`, DESIGN_endurance_steps.md §6). `b` alone is ambiguous with `bot` |
| `benchmark`  | `list`       | `be l`   | The logbook newest first, each row with its delta against the previous row of the same kind |
| `benchmark`  | `rm`         | `be rm`  | Delete one logbook row by ID, then reprint as `record` does              |
| `signal`     | `add`        | `sig a`  | Author daily signal(s) (positional `METRIC [TEXT…]` or `-l/--label`, `--value N`, `-d RANGE` — no `-m`/`-M`, a signal spans days not mesocycles; one tagged all-day event per day) |
| `signal`     | `rm`         | `sig r`  | Remove signal(s) by positional ID(s) or metric (`--metric` within a range), and/or selectors `-d`/`-m`/`-M`/`-g` (deletes calendar event + local row); `-y` skips the ask for several rows |
| `signal`     | `list`       | `sig l`  | List signals (positional `METRIC` or `--metric`, selectors `-d`/`-m`/`-M`/`-g`; default window `metrics_lookback_days`) |
| `signal`     | `list-metrics` | `sig lm` | Show distinct metrics in use with counts and date span                   |
| `learnings`  | `list`       | `l l`    | Show coach learnings (`-t/--type/--sport`, `--confidence`, `--dormant`; `-a/--all` includes archived ones; `-v` timestamps) |
| `learnings`  | `show`       | —        | Show a learning's full text + per-week evidence basis by ID             |
| `learnings`  | `edit`       | —        | Edit a learning's text (`ID TEXT`, both positional)                     |
| `learnings`  | `rm`         | `l rm`   | Archive a learning by ID; `--purge` deletes it and its evidence (DESIGN_learning_doubt_nudge.md §6) |
| `learnings`  | `restore`    | —        | Bring an archived learning back, at tentative, with its evidence        |
| `learnings`  | `demote`     | —        | Accept a pending confidence downgrade by ID                            |
| `learnings`  | `keep`       | —        | Dismiss + affirm a pending downgrade by ID                             |
| `plan`       | `generate`   | `pl g`   | Generate/reuse macrocycle+mesocycles (`-f` to force, `-y/--auto` to apply without asking, `--fresh` for a clean slate that withholds the plan in place from the prompt, `--show-llm-context` to also print the planned-vs-actual review the prompt carries — off by default, DESIGN_output_verbosity.md §7; `--feedback TEXT` first files TEXT as a plan-level note, exactly as `plan feedback "TEXT"` does, and refuses a goal range or a goal with no plan yet — DESIGN_plan_feedback.md §4). `-g/--goal [RANGE]` takes the shared range grammar: one ID plans that goal alone, bounded to its own span (opening the day after the goal before it); a range plans every upcoming goal it covers, in date order, one strategy call each — `-g ..2` is everything through goal 2 (DESIGN_cli_selectors.md §9) |
| `plan`       | `show`       | `pl s`   | Show a periodization plan: the strategy's `summary` and the mesocycle timeline with each mesocycle's `summary`. `-v` prints the full `strategy` and `focus`, the feedback notes and the snapshotted inputs, and flags inputs that changed since the plan was built, with both routes out, `plan generate` or `plan keep` (DESIGN_plan_staleness.md §9). `-vv` adds the retrospective records under the text they look back on (DESIGN_cycle_retrospective.md §8). `-g/--goal ID` (any status), `-M/--macrocycle ID` (a superseded version: each plan version is a macrocycle), `-a/--all`, `-w/--workouts` |
| `plan`       | `retrospective` | —     | A goal's retrospective records in the layout of `plan show` and nothing else: the plan's record in place of the strategy, each mesocycle's in place of its focus, with the record ID that `plan retro redo` takes (`cli/plans/retro.py`, DESIGN_cycle_retrospective.md §8). `-g/--goal ID` (any status). Read-only, no model call |
| `plan`       | `retro`      | —        | `plan retro redo ID`: one retrospective record written again, the athlete's words kept; `--words TEXT` replaces them first, `--clear-words` drops them (`cli/plans/retro.py`, DESIGN_cycle_retrospective.md §9) |
| `plan`       | `keep`       | —        | Record the current profile/goals/thresholds against the active plan **without** a new `plan generate` (`-g/--goal ID`), clearing the changed-input flag `plan show` raises. The dismiss half of staleness: same write as declining at the `plan generate` prompt, reachable without spending a strategy call (DESIGN_plan_staleness.md §9) |
| `plan`       | `versions`   | `pl v`   | List a goal's kept plan versions — active + superseded — with IDs and dates (`-g/--goal ID`) |
| `plan`       | `diff`       | `pl df`  | Compare two plan versions (`[PLAN_ID_A] [PLAN_ID_B]`, `-g/--goal ID`): strategy prose, each version's attached feedback notes, mesocycles added/removed/renamed/re-dated, and snapshotted input deltas. No ID → previous vs active; one ID → that vs active. Prose rewritten wholesale collapses to a note unless `--full`. Comparison logic in `stamind/plan_versions.py` |
| `plan`       | `rollback`   | `pl rb`  | Restore a superseded plan version + its workouts (`-g/--goal ID`, `-M/--macrocycle ID`, `-y`); defaults to the chronologically previous version. The inverse of eager generation (DESIGN_plan_rollback.md) |
| `plan`       | `rm`         | `pl rm`  | Delete every plan version of a goal ID, with the goal's retrospective records; the inventory prints first and it asks (`-y` skips the ask) |
| `plan`       | `feedback`   | `pl f`   | Append a note about the plan to its append-only log — bare text is plan-level, `-m [ATOM]` files it to one mesocycle of any upcoming goal's plan by name-infix / date / mesocycle ID (bare `-m` = the current mesocycle), and that mesocycle picks the plan. Bare run lists what is pending, `--rm ID [-y]` deletes one, `--replan` runs `plan generate` straight away (the same as `plan generate --feedback` for a plan-level note), `-g/--goal ID` targets another goal's plan (and confines `-m` to it). No LLM at capture; the next `plan generate` reads the whole log and must address every note (DESIGN_plan_feedback.md) |
| `progress`   | `fitness`    | `pr`     | The Fitness view, and a bare `progress` with the same flags (DESIGN_cli_noargs.md §a3): the progress timeline, measured load to date, plan-projected forward (CTL/ATL/TSB), weekly planned-vs-actual bars with the hours planned and done (`-w/--weeks N|all`, `--chart [PATH]` for a PNG, `--explain` for the TSB-lag note; DESIGN_progress_timeline.md). A view's flags go after its word (DESIGN_progress_page.md §6) |
| `progress`   | `weeks`      | `pr w`   | One line per week that has ended in the `-w` window, graded per sport against its sessions as written (`written_week.week_line`); the week under way is never graded. `weeks DATE`: that week in full, a short sport's changed sessions under it with the day and the reason (DESIGN_week_as_written.md §5) |
| `progress`   | `mesocycles` | `pr m`   | The mesocycle under way, then every retrospective record newest first, a plan's above the mesocycles it closes, each through `print_retrospective` (DESIGN_progress_page.md §3.3) |
| `progress`   | `strength`   | `pr st`  | `progress strength [EXERCISE] [--by date\|movement\|muscle] [-p PATTERN] [-w N\|all]`: the lifts of the last 4 weeks (`-w` weeks back, this one counted; default 4), each with its sets, its card note and its ▲/▼ kg and vol marks against its previous time. By date (default), every day newest first, the light ones marked, each gym log's session note under it; by movement or by muscle, one line per group, the most recently trained first, and with an exercise (its exact words, or a part) or `-p`, those lifts' days under their groups. Discarded activities and unnamed sets left out; a gym log counts before `strength-sets-since` (DESIGN_strength_progress.md §7) |
| `progress`   | `intensity`  | `pr i`   | One weekly time-in-zone table per sport, measured behind today, prescribed ahead of it (`[SPORT ...]` names them, `-w`, `--mesocycles` for mesocycle grain, `--power`/`--hr` to force the currency; DESIGN_intensity_distribution.md §9.6/§9.8) |
| `workout`    | `list`       | `w l`    | Show planned workouts, a 7-day window from today by default, as a table with one row per session (`cli/workouts/session_line.py::session_table`, a column no row fills is left out). Positional `TARGET…` (workout IDs and/or date selectors) plus `-d`/`-m`/`-M`/`-g`, `-t/--type TYPE` and `-L/--link` (DESIGN_cli_selectors.md). A session dated today or earlier carries its adherence verdict in the Result column (`DONE`, `PARTIAL`, `MISSED`, `REST OK`, `REST BROKEN`, or `NOT YET` for one still ahead today), and the listing freshens Garmin over that past span ([§5](#workout-state--three-orthogonal-axes-not-one-enum)). `-v` adds each session's short form under its row (`prescription_lines`); `-vv` turns each row back into one line (`workout_line`, markers in brackets) with the full detail under it (`-l`/`-s` as on `show`). A listing that runs past the last scheduled session ends on a marker saying so (DESIGN_runway_nudge.md §4). A range puts each deload's line before its first listed session (`cli/common.py::deload_heads`, DESIGN_deload_weeks.md §11.2). |
| `workout`    | `show`       | `w sh`   | `workout list -vv` under a name that says what it does: the same handler with the detail flag pinned on, the same positional targets and the same selectors. `wo sh 12` details one session. The one difference is the default window: a bare `wo sh` details today's sessions, where a bare `wo li` lists seven days. `-H/--history [N]` prints the session's earlier forms under it, newest first, capped at N (`gcal/history.py::depth_section`). The detail prints each description for one day and the session's short line in its place over several days or with `-H`; `-l/--long` and `-s/--short` choose, and a session with no short line prints its description (`listing.py::_full_text`, DESIGN_short_messages.md §4). |
| `workout`    | `compare`    | `w c`    | Compare planned vs completed (`analyze_adherence()`): prints PLANNED/ACTUAL per day, flags misses (red), rest violations (red), unplanned high-load (yellow), a `Discrepancy:` line under a session done differently, then the count for the days shown, "Great adherence!" when there is none. The days only: the weeks are `progress weeks` (DESIGN_progress_page.md §6). Today's untrained sessions read `(not yet — still ahead today)` and are not misses (`pending_from`, [§10](#10-key-data-flows)). Same selectors as `workout list`; default 14-day lookback; a bare span (`-d 7d`) looks *back*; end capped at today. Writes each past session's verdict onto its Calendar event unless `--no-mark`. |
| `workout`    | `generate`   | `w g`    | Write the sessions for a span from the plan's mesocycles (the dates pick the plan, not a goal — DESIGN_cli_selectors.md §8). No selector → from the day after the schedule stops, for `config.workout_generation_span_days`; a span never opens before today; refused when the plan is covered to its last day. Span flags, mutually exclusive: `-g/--goal [ID]`, `-d`, `-m`, `-M` (which also settles which plan where two cover the days). Previews the sessions as `workout list` draws them and asks; on a `y` it writes one `generate` change and pushes to Calendar ([§10](#workout-generation-workout-generate)). `-f`/`-y` skip the prompts; `-v` names each Calendar event written. `--fresh` empties the commitment window (DESIGN_plan_change_continuity.md §4.4). `--strength-only` (not with `--fresh`) calls the strength planner alone (`cli/workouts/strength_only.py`, DESIGN_strength_tracking.md §9). `--propose`, what the chat's "📅 Plan my next weeks" sends, asks nothing and writes nothing: it saves the weeks as a queued proposal, or the question "Shall I plan these weeks?" when sessions stand in the span (`cli/workouts/proposal.py`, DESIGN_long_runs_beside_chat.md §4). From a terminal it first offers to replace the newest change the athlete was never told about (`cli/workouts/heads_up.py`, shared with `workout adapt`; DESIGN_change_heads_up.md §5, §8), and with `--strength-only` only when that change wrote strength alone. |
| `workout`    | `rollback`   | `w r`    | Undo a workout change **and every change after it**, putting the sessions back the way they were the moment before it ran (`--batch N` per `workout batches`, default #1 the newest; `-y`; `-v` names each Calendar event written). Any change qualifies, an adapt or a tweak included. The only undo. Leaves the active plan version alone — unlike `plan rollback` (DESIGN_workout_revisions.md §10). |
| `workout`    | `batches`    | `w b`    | List the commands that wrote workouts over `-d RANGE` (default: the last 7 days), newest first, each with the `#N` that `workout rollback --batch` takes, its kind, revision count, date span, plan version and stored description; `(held)` for a pass that appended nothing, `not sent yet` for a change the athlete has not been told about (DESIGN_change_heads_up.md §8). Every entry is undoable, the newest included (DESIGN_workout_revisions.md §10) |
| `workout`    | `notify`     | `w n`    | List the changes to the athlete's week not yet told, and on a `y` (`-y`) ask the bot to send them on its next wake (`changes_notify_upto`); `--all` lists every change over `-d RANGE` with its `sent`/`not sent yet`/`undone, never sent` tag and sends nothing, `--sent` keeps the sent ones (DESIGN_change_heads_up.md §4) |
| `workout`    | `adapt`      | `w a`    | Run daily adaptation check (`-d/--date` one day: `YYYY-MM-DD`, `today`, `-1d`; `-m` athlete note — kept, since adapt takes no mesocycle selector; `--lookback DAYS` overrides `metrics_lookback_days` for this run; `-y` auto-apply). Draws the same end-of-schedule hint `status` does, and **refuses** outright when every mesocycle of the plan is behind today (DESIGN_runway_nudge.md §4). From the terminal it asks the same replace question as `workout generate` — counting itself as reaching every day from the one it adapts, since only the week planner's answer says which days it writes — presents `-m` to the week planner as the athlete's coach's note, and prints under the reason when it reaches the athlete (DESIGN_change_heads_up.md §3, §5, §8). The `-m` note is also stored with the day's session, and the command asks which session when the day has several (DESIGN_session_notes.md §3) |
| `workout`    | `tweak`      | `w t`    | Ask the coach for a change the athlete decided (`MESSAGE` positional, e.g. `"Saturday: a 4 hour hike instead of the ride"`): shorter or harder, another sport, other exercises in a strength session, a session added, dropped or brought back, moved, two days swapped. `workout adapt`'s flow, preview and apply with a narrower job: only the days the request is about may change, each between today and the end of the current mesocycle, or a week ahead when that is later (DESIGN_workout_tweak.md §3.2). `-d DATE` names a day and may be given more than once; without it the week planner reads the days off the message. `-y` applies without asking. Recorded as kind `tweak`, undone by `workout rollback` (DESIGN_workout_tweak.md §3) |
| `workout`    | `push`       | `w p`    | Sync planned workouts to Google Calendar over `-d`/`-m`/`-M`/`-g` (default today onward), `-t` by sport; pushes only unsynced unless `-f`/`--force`; past days get their verdict mark back. |
| `workout`    | `prune-calendar` | —    | Delete Calendar workout events that no local row references — the orphans a fresh DB or a restored backup leaves behind. Ownership read from the `source=stamind` tag, not from stored ids; events of soft-removed workouts are kept. `-d RANGE` windows it, `-n`/`--dry-run` previews, `-y` skips the prompt |
| `data`       | `pull`       | `d p`    | Fetch Garmin activities/metrics and Google Calendar signals (`-d RANGE`, `--metrics-only`/`--activities-only`, `--sleep SECONDS` between Garmin calls), then write the verdict onto the past Calendar events it covered unless `--no-mark`. Defaults to the last 2 days ending today. |
| `data`       | `bootstrap`  | `d b`    | Cold-start reconstruction over the full backlog; seeds evidence-based learnings, sets the reflect watermark. Flags: `-d RANGE`, `--context`, `--force`, `--inspect-only`, `--auto` (skip a repeat bootstrap instead of asking). No date filter → window auto-detected (since previous goal, else 12 wk). |
| `data`       | `reflect`    | `d r`    | Incremental analysis since the reflect watermark; updates learnings + physiological insights (no cycle inference — DESIGN_backward_evaluation.md §10.3), same flags as `bootstrap` (`--auto` does nothing here). Window ends on the last completed week unless an end date is given, so a mid-week run with nothing complete costs nothing. Both commands end by applying the staleness steps and queuing each pending demotion as a question (DESIGN_learning_doubt_nudge.md §3.2). |
| `data`       | `show-metrics` | `d sm` | Show athlete metrics over a date range (default 7-day lookback). Selectors `-d`/`-m`/`-M`/`-g` plus `-a`/`--all`, `--csv`. |
| `data`       | `show-activities` | `d sa` | Show completed activities over a date range (default 7-day lookback). Selectors `-d`/`-m`/`-M`/`-g` plus `-a`/`--all`, `-t/--type` filter, `--zones` (time in zone per activity), `--csv`. |
| `data`       | `show-analysis` | `d san` | Show the reconstruction stored by the last `bootstrap` — inferred macro focus, the mesocycles `progress` draws as `~` bands, physiological insights. Strictly read-only (renders the slot; never calls the LLM, unlike `bootstrap --inspect-only`). `--short` reads `reflect`'s slot instead; flags when activities post-date the slot's window. |
| `data`       | `backfill-tss` | —      | Recompute the measured `tss` for all stored activities under the current zone model (no Garmin calls), then refresh derived workload; `-d RANGE` windows it, `-v` lists the low HR-coverage activities that need an RPE |
| `data`       | `publish`    | —        | Check the bucket's setup, then upload every file of the pages, every month from the first, and delete any other file in this bot's folder. Refuses a folder holding files this database never uploaded unless `--force` (DESIGN_miniapp_storage.md §9) |
| `data`       | `unpublish`  | —        | Delete this bot's files from the bucket, the index file first, and empty `page_files`; same guard as `publish` |
| `data`       | `backup`     | — | Upload a snapshot of the database (SQLite backup, gzipped), the config file, the service account key, `garminconnect.tar.gz` and `science.tar.gz` (excluding `.git`; missing dirs skipped) to `google.backup_bucket`, folder = `user_profile.name`, else the basename of `data_dir`; refuses the pages' bucket; exits non-zero on a failure (README, "Backups") |
| `settings`   | `list`       | `se l`   | Every preference with its value and where that value came from — the stored row, `config.yaml`, or the built-in default. With a NAME, that one setting in detail: the numbered model menu for `thinking-model`, the local clock for `timezone`. A bare `settings` lists — the read-only-family exception (DESIGN_cli_noargs.md §a3, applied by DESIGN_settings.md §4) |
| `settings`   | `set`        | `se s`, `se use` | Change one preference: `settings set thinking-model 3`, `settings set timezone Europe/Paris`, `settings set morning-time 07:00`. The name takes any unambiguous prefix. Validated by the setting's own parser — a value it cannot read is refused and nothing is written. Stored in `settings`; survives restarts |
| `settings`   | `reset`      | `se r`   | Forget one stored preference so `config.yaml`, or the built-in default, rules again |
| `queue`      | `list`       | `q l`    | Every waiting question and message in queue order, then the ones put off until later with when they come back. `--closed` lists the closed ones instead, in the order they closed, each with its outcome; `-d RANGE` picks the days they closed on (default: the last 7). A bare `queue` lists — the second read-only family (DESIGN_cli_noargs.md §a3, DESIGN_athlete_queue.md §5.1) |
| `queue`      | `answer`     | `q a`    | Go through the line with the blocking chooser, each item once: its answers, then drop, skip (Enter), and later — in 1 hour, tomorrow (the athlete's morning time), after the others. An item shown here counts as sent, so the bot leaves it until the next morning. `queue answer <id>` shows that item alone. In chat it sends the first item with its buttons instead |
| `queue`      | `tell`       | `q t`    | Queue a message for the athlete: `queue tell "Charge your watch tonight."` The bot sends it when its turn comes, within minutes between `morning-time` and `evening-time`; `queue answer` shows it in a terminal |
| `strength`   | `name`       | `str n`  | `strength name DATE`: show that day's strength activities one line per exercise or unnamed group (`sets.exercise_lines`), and name the line the athlete picks, from the recent exercises, the exercises like its name (`vocabulary.similar`) or a typed name the model matches to the table; a name can go to part of a line's sets. Keeping a name the watch guessed confirms it (DESIGN_strength_tracking.md §7) |
| `strength`   | `reset`      | `str r`  | `strength reset DATE`: read that day's sets again from Garmin, dropping the names given in Stamind, freeze them anew, and make the watch's guesses still standing the athlete's. How a name fixed in Connect after the freeze comes in. On a day with two strength activities it asks which one |
| `strength`   | `discard`    | `str d`  | `strength discard DATE [--undo]`: keep that day's activity out of the strength history; it still counts as training. The sets stay stored. On a day with two strength activities it asks which one |
| `strength`   | `log`        | `str l`  | `strength log [EXERCISE] [-p PATTERN]`: one line saying it is now `progress strength --by movement`, then that view with the same exercise and pattern and `-w all` (DESIGN_strength_progress.md §7) |
| `strength`   | `exercises`  | `str e`  | `strength exercises [TEXT] [-p PATTERN]`: the shipped exercise table. Bare, the nine movement patterns and the group with no pattern, and how many exercises each holds; with a pattern or a search term, the exercises themselves in their words, sorted by them, the athlete's own marked, each with its main muscles and its gear on a line under it (§4, DESIGN_exercise_table.md §7) |
| `strength`   | `write`      | `str w`  | `strength write [-d DATE] [-y] TEXT…`: replace a gym session from today on with one typed or pasted, read on the fast model, as a `tweak` change after a read-back (`-d` pins the target day, overriding any date in the text, DESIGN_gym_import.md §4.4); in the chat a `typed_session` question (`cli/strength_write.py`, DESIGN_typed_strength_session.md) |
| `journal`    | —            | `j`      | The operational record: one row per command run, newest first (id, when, source, command, wall time, model calls · tokens, how it ended), with a line under the table for every run that did not simply finish. Runs that only looked are left out unless `-a`; `-v` prints command lines and reasons in full. Filters: `-n N`, `-d RANGE`, `--source`, `--command`, `--failed`; `--cost` for the token rollup, `--follow` to tail the file (DESIGN_logging.md §7) |
| `journal`    | `show`       | `j 5a0e` | Everything one run wrote, by id prefix: where it ran, each event as an offset from its start, the LLM exchange files it produced, the traceback if it failed, and the runs it spawned. The bare `journal <id>` form is the same command; an ambiguous prefix lists what it matched |
| `journal`    | `prune`      | `j p`    | Force the retention sweep now — journal days past `logging.retain_days`, exchange files past `logging.retain_exchange_days`. Otherwise it runs at most once a UTC day, off the first command to finish (DESIGN_logging.md §10) |
| `bot`        | …            | —        | Hidden (`help --all`): the commands the Telegram bot spawns — `morning`, `today`, `changes`, `garmin-check`, `route`, `capture`, `constraints`, `goals`, `queue`, `strength_ingest`; `cli/bot/__init__.py` maps the files (DESIGN_bot_simple_frontend.md §12) |

---

## 9. Configuration (`config.yaml`)

The file is `config.yaml` at the repo root unless the `STAMIND_CONFIG` env var names
another one — that is how a second athlete runs from the same checkout: own config, own
`database:`, own `science/` guidelines, own `logs/`, own Telegram token and Garmin
account; only the code is shared. An explicitly named file must exist and parse (a typo
aborts rather than silently running against the primary athlete's database). Relative
`database:`, `science_dir:`, `logging.dir`, `service_account_file` and
`garmin.token_dir` values resolve against the config file's directory — or, when the
top-level `data_dir:` key is set, against that directory (itself config-file-relative),
which moves the whole instance's state under one prefix without repeating it on every
path key — the Garmin token store included, so each instance keeps its own
(DESIGN_garmin_direct_pull.md §11). Two athletes
share one set of guidelines only by pointing `science_dir:` at the same absolute path,
never by default.

Keys — dotted names are nested sections (`llm.api_key` is `llm:` → `api_key:`). Everything
but the credentials is optional and falls back to the default shown:

| Key                    | Type | Description                                                   |
|------------------------|------|---------------------------------------------------------------|
| `llm.api_key`          | str  | OpenRouter key; the `OPENROUTER_API_KEY` env var wins when set |
| `llm.request_timeout_seconds` | int | Seconds an OpenRouter request may run before it is aborted (default 120) |
| `llm.models`           | list | Models both model roles pick from, in display order; the first entry is the default until `settings set thinking-model` picks another. Absent/empty → `google/gemini-3.8-flash` alone (DESIGN_model_selection.md §1) |
| `google.calendar_id`   | str  | Target calendar ID                                            |
| `google.storage_bucket` | str | Optional. The Google Cloud Storage bucket the pages read their files from; unset, nothing is built or uploaded and the buttons are as before (DESIGN_miniapp_storage.md §3, §11) |
| `google.backup_bucket` | str | Optional. The private bucket `sm data backup` uploads to, and the bot every night; unset, the command refuses and the bot skips it (README, "Backups") |
| `garmin.email` / `garmin.password` | str | Garmin login; config.yaml only (kept out of the environment) |
| `garmin.token_dir`     | str  | Garmin token store (default `.garminconnect` beside the config, or under `data_dir:`) |
| `refresh_minutes`      | int | Throttle window shared by Garmin pulls **and** Calendar-signal syncs; reads inside it reuse the cache. Top-level, default 120; read as `config.data_refresh_minutes` |
| `garmin.mutable_days` / `garmin.backfill_prompt_days` / `garmin.initial_backfill_days` / `garmin.throttle_seconds` | — | Auto-ensure tuning (defaults 3 / 30 / 90 / 0.2; see [§10 Data Pull](#data-pull-data-pull-and-auto-ensure)) |
| `garmin.pmc_ctl_days` / `garmin.pmc_atl_days` | int | PMC time constants (42 / 7 — the supported configuration, [§12](#fitnessfatigueform-pmc-model)) |
| `garmin.baseline_days` | int | Days before each morning the RHR, HRV and sleep baselines average over (40, at least 7, [§15](#baseline-window)) |
| `garmin.hr_zone_coverage_min` / `garmin.zone_coverage_display_min` / `garmin.zone_coverage_display_min_by_sport` | — | Load-model coverage gate (0.5) and the display coverage bars (0.8, per canonical sport) — [§12](#load-model-per-activity), DESIGN_intensity_distribution.md |
| `garmin.min_activity_minutes` / `garmin.poll_minutes` | float | Shortest activity that gets an RPE warning or reminder, starts the Garmin check's questions, raises a `sm progress` under-count marker, or counts as a gym session done in the week grade (15), and how often the bot looks for a new activity, 0 for never, and retries a morning message that waits for the night (15) — [§15](#15-design-rationale--history) |
| `garmin.hours_load_floor` | float | Load per hour an activity or a planned session must exceed for its time to count in the week's hours (10, what an hour at RPE 1 gives) — DESIGN_progress_timeline.md §7.1 |
| `google.calendar_signal_tag` | str | The `source` tag of a signal event ([§13](#13-daily-signals-calendar-ingest)); default `stamind-context` |
| `google.service_account_file` | str | Path to service account JSON (default: `service_account.json`) |
| `data_dir`             | str  | Base of every relative path key (above); absent → the config file's directory |
| `database`             | str  | SQLite file this instance operates on; a relative value resolves against the config file's directory / `data_dir:` (default: `stamind.db`) |
| `science_dir`          | str  | Directory whose `*.md` files become the ATHLETE-PROVIDED science section in every coaching prompt (`coach/formatting.py:_load_science_guidelines`); a relative value resolves against the config file's directory (default: `science`). The app's own `stamind/coach/science/` is not configurable |
| `logging.dir`          | str  | Root of the operator log directories — `runs/` (the journal, read with `sm journal`), `llm_exchanges/` (the full prompts) and `gym_logs/` (each gym logger message, as `bot strength_ingest` was given it). Relative to the config file's directory, like `database:` (default: `logs`). DESIGN_logging.md §6 |
| `logging.level`        | str  | Lowest level that reaches the journal file: `debug`\|`info`\|`warn`\|`error` (default `info`). `debug` turns on the records for exceptions the app deliberately swallows on screen |
| `logging.retain_days` / `logging.retain_exchange_days` | int | Days each directory keeps (default 90 each). The sweep runs at most once a UTC day, off the first command to finish; `sm journal prune` forces one |
| `llm.fast_model`       | str  | Cheaper model the bot's free-text router (`sm bot route`) and its capture extractions (`sm bot capture`) use; a role beside the thinking model, also a setting (`settings set fast-model N`); either way it must name an `llm.models` entry. Absent → the active thinking model (DESIGN_bot_simple_frontend.md §5.4, §12.2) |
| `telegram.operator_name` | str | What the companion calls the human who runs the CLI; absent → "the person who set this up for you" (DESIGN_render_persona.md §5) |
| `telegram.push.*`      | —    | Morning push, each key also a setting (`push`, `morning-time`, …; `adapt-first` and `earliest-morning` terminal only): `enabled` (true), `morning_time` (`08:00`), `morning_deadline` (`15:00`), `evening_time` (`21:00`, after which the bot sends nothing on its own), `adapt_first` (false; on, the morning waits for the night and asks the week planner first when something is new, DESIGN_morning_waits_for_night.md §5, DESIGN_quiet_morning.md §2), `earliest_morning` (`off`; with `adapt_first`, the earlier hour it looks for the night from) |
| `telegram.bot_token` / `telegram.allowed_chat_ids` | — | The bot's token (or the `TELEGRAM_BOT_TOKEN` env var) and the numeric chat-id allowlist that gates every chat |
| `telegram.command_timeout_seconds` / `telegram.prompt_timeout_seconds` | — | The silent-run watchdog (180) and the idle-prompt cancel (300) |
| `telegram.send_retry_seconds` | float | How long a call Telegram failed to answer is tried again before the bot gives up and journals one warning (default 180; 0 = off). The poll is not affected. DESIGN_telegram_send_retry.md §3 |
| `telegram.change_delay_minutes` | int | How long a change to one of today's sessions waits before the athlete is told, measured from the newest waiting change so a second run restarts it (default: 20; 0 sends on the bot's next wake). Also a setting (`settings set change-delay N`). DESIGN_change_heads_up.md §4 |
| `telegram.confirmation_days` | int | On how many mornings after the day it was asked a question about what the athlete just wrote, such as "Shall I pass it to your coach?", is sent again after the morning message; on the next one it closes (default: 3). Also a setting (`settings set confirmation-days N`). DESIGN_chat_questions.md §2 |
| `coach.metrics_lookback_days` | int | Rolling window for adaptation (default: 15)                  |
| `coach.goals_lookback_days` | int | How far back the goal before a new plan is looked for, to place the plan's start (default 90) |
| `coach.signal_metrics` | map | Signal categories offered to the coach, `name: gloss`, over the shipped `DEFAULT_SIGNAL_METRICS` (`stamind/signals.py`, DESIGN_signal_extraction.md §5) |
| `analysis_staleness_days` | int | Top-level. `plan generate` warns when the cached history analysis ends more than this many days ago (default 14) |
| `coach.signal_days_lookahead` / `coach.signal_days_min_days` | int | The look-ahead that groups signal days into one episode (default: 3) and the fewest signal days worth showing (default: 1) (DESIGN_quantitative_signal_impact.md) |
| `learning_staleness_days` | map | Days a learning may go unreinforced, per confidence level, before it is dormant and steps down one level (21 / 60 / 180; DESIGN_evidence_based_confidence.md §3) |
| `coach.adapt_terminal_window_days` | int | How close to a mesocycle's end counts as its terminal window (default: 3). Gates what the coach **model** is told (`THIS MESOCYCLE IS ENDING`); the CLI's end-of-schedule hint runs on the knob below |
| `coach.runway_warning_days` | int | How many days ahead the daily surfaces announce that the scheduled workouts run out — and how many days past the end they keep saying so before going quiet (default: 7). DESIGN_runway_nudge.md §7 |
| `coach.workout_generation_span_days` | int | Default span length for `workout generate` (default: 28)     |
| `coach.workout_commitment_days` | int | Days from today the athlete is treated as already committed to: the sessions standing there reach the `workout generate` prompt to be answered for one by one, and a removal there keeps its Calendar event, marked (default: 7; 0 disables both). Also a setting (`settings set commitment-days N`). DESIGN_plan_change_continuity.md §4.1 |
| `strength.sets_since` | date | First day whose strength sets are read from Garmin: before it the athlete did not correct the watch, so the names were not checked. Unset, no sets are read. Also a setting (`settings set strength-sets-since 2026-09-03`). DESIGN_strength_tracking.md §3 |
| `strength.recent_days` | int | How many recent strength days the strength history shows, per exercise and as whole sessions, and the naming answers are ranked over (default: 8). DESIGN_strength_tracking.md §8 |
| `strength.habit_after` | int | How many times a departure from a strength session's prescription happens before the strength planner writes it in (default: 2). It only counts the days `recent_days` shows, so raise that with it. DESIGN_strength_tracking.md §9 |
| `coach.replan_displaced_load_pct` / `coach.replan_rest_span_days` | — | The two constraint-magnitude triggers behind the `constraint add`/`edit` replan proposal (defaults 50 % / 3 days; [§3](#coachservice)) |
| `coach.long_constraint_days` | int | A constraint this many days long or more, both ends counted, is asked about 3 days before it ends; a constraint the athlete wrote with no end date (`end_unknown` from the note) lasts this many days (default: 14). Not a setting. DESIGN_constraint_ending.md §2, §4 |
| `coach.minor_activity_load_threshold` | float | Load below which an activity is "minor" (default 25): rest-day violations, the morning's news check, `workout compare` and the coach's discrepancies; the calendar's floor is `calendar_days.MIN_UNPLANNED_LOAD` (10) |
| `coach.adherence_tolerance` | map | Planned-vs-done mismatch band: `easy_pct` (0.50) at or below `low_load` (20), `hard_pct` (0.15) at or above `high_load` (100), linear between (`analytics/adherence.py`) |
| `coach.high_intensity_rpe_threshold` / `coach.high_intensity_tss_threshold` | — | RPE (8) or TSS (120) from which a session is listed among a week's highlights in the history analysis |
| `coach.rpe_divergence_ratio` | float | sRPE-load ÷ measured-load from which the load is taken from RPE and the session flagged to the coach as "felt harder than measured" (default 1.5; very high disables, [§12](#load-model-per-activity)) |
| `learning_confidence_thresholds` | map | Distinct net supporting weeks per level, `{moderate: 3, established: 5}`; tentative ≥1 and proposed-retirement ≤0 are fixed. Re-levels on recompute |
| `coach.threshold_replan_pct` | float | Drift (%) a threshold may move from its plan-generation value before the plan is flagged stale (default 5) |
| `user_profile`          | dict | Athlete profile section (see below); no threshold required   |

`user_profile` keys: `name`, `birth_year`, `gender`, `max_hr`, `weekly_target_hours`,
`sport_preferences`, `chronic_injuries`, `preferences`, `equipment`,
`weekly_schedule`. `weekly_schedule` maps day names to
`{total_available_hours, max_sessions, certainty_percent, equipment}`; it is
optional — without it the week planner places sessions on any day, sized by
`weekly_target_hours`, and the prompt says so instead of listing days. Trainable
thresholds (`ftp`/`lthr`/…) are **not** here — they live in the `benchmark_results`
logbook (`DESIGN_benchmark_workouts.md` §3.4); config keeps only quasi-fixed `max_hr`. A
threshold-less profile is a valid cold start (the coach nudges, never refuses).

Not every key flags the active plan stale when edited. `name`, `preferences`, `equipment` and
each day's `equipment` reach the prompt but do not shape the periodization, so editing one
proposes no replan; `max_hr` flags it only past `coach.threshold_replan_pct`; the rest does
(`plan_inputs.py`, `DESIGN_plan_staleness.md` §3–§4).

---

## 10. Key Data Flows

### Plan Generation (`plan generate`)
1. After the retrospectives step, the pull and the first-run `data bootstrap` offer,
   `CoachService.plan_generate()` fetches the active objectives and constraints and computes
   `goals_hash`, `constraints_hash` (plan-shaping constraints only) and `config_hash`.
2. With no drift (`config_changed()`), no pending plan feedback and no `-f`, the plan is
   reused. On drift the CLI first shows the diff and the verdict call's read and asks
   (`staleness.confirm_regenerate`, DESIGN_plan_staleness.md §10); No stamps the plan
   (`stamp`), so it is reused. Pending notes open the gate on their own
   (DESIGN_plan_feedback.md §7).
3. Otherwise it builds the read-only planned-vs-actual review
   (`_build_prior_training_context()`, DESIGN_backward_evaluation.md §6, §10.1) and the
   records of past plans (`_plan_retrospectives_text()`, DESIGN_cycle_retrospective.md
   §7), and passes them with the active learnings into
   `CoachEngine._plan_generate_strategy()` → LLM → `{strategy, summary, mesocycles}`.
4. The window runs from the plan start to the goal, any length (DOMAIN_MODEL.md §3 "The plan
   window"); a kept in-flight mesocycle may start before it (DESIGN_mesocycle_progress.md §7).
5. The CLI previews and asks (`-y` skips); on a `y`, `plan_apply()` saves the macrocycle and
   its mesocycles with step 1's fingerprints as the goal's active version, the previous one
   kept as superseded (`plan versions`, DESIGN_plan_rollback.md).

### Workout Generation (`workout generate`)
1. The CLI resolves the span, both ends (`_resolve_span`): the selectors, else from the day
   after the schedule stops for `config.workout_generation_span_days`; a span never opens
   before today (DESIGN_cli_selectors.md §8). It asks about each governing plan whose inputs
   drifted, as `plan generate` does (`_confirm_out_of_date_plans`; proceeding stamps the
   plan), then confirms when live sessions stand in the span; `-f/--force` skips every
   prompt. `--propose` (saved to the athlete queue) and `--strength-only` branch off here
   (§7).
2. `CoachService.workout_generate(start_date, end_date, prefer_macro_id, fresh)` resolves
   the mesocycles governing the span (`db.get_governing_mesocycles`: the dates decide, not
   a goal), raises "run `plan generate`" when none does, and fetches the metrics history
   and the baseline.
3. It builds the prompt's context: the elapsed part of the mesocycle being continued
   (`_mesocycle_progress_context`, DESIGN_mesocycle_progress.md,
   DESIGN_intensity_distribution.md §9.2a) and the sessions already standing in the
   commitment window (`--fresh` empties it; DESIGN_plan_change_continuity.md §4, §6.1).
4. `CoachEngine._workout_generate_logic(num_days)` → LLM → `{reasoning, athlete_note?, workouts[]}`.
   `sessions.ask_week_planner` checks each run, ride and swim's steps, asks once more with `YOUR
   LAST ANSWER` and `WHAT TO FIX` when one fails, then prints the steps into the description and
   works out the zone minutes (DESIGN_endurance_steps.md §4, §5). `_resolve_standing` maps the
   answers onto the standing sessions (`keep`, `drop`, `replaces`; DESIGN_plan_change_continuity.md
   §4.5), then the deterministic passes run (a `rest` constraint's row, §5.5 there; coverage,
   DESIGN_runway_nudge.md §2.1).
5. The strength planner (`strength/planner.py::run`, DESIGN_strength_tracking.md §9)
   writes every strength session that has no prescribed sets yet from its brief and checks
   the ones the athlete was already shown, in one call shown the whole exercise table. A kept
   session is checked only when it is one of the two nearest or its day's constraints changed
   (`planner_sessions.limit`, after `evidence`); `--strength-only` and `--fresh` check them
   all. A week with nothing to write costs no call.
6. The result is a `GenerateProposal`, nothing written: the sessions, the voids with their
   reasons, and a `StandingLine` per session the athlete was told about, computed from
   what apply will write. The CLI prints them through the same `session_table` as
   `workout list -v`, then asks.
7. On a `y`, `workout_generate_apply(proposal)` opens one `generate` change stamped with
   the coach's line (`note`) and `commitment_end`: the voids first, then one revision per
   day filled, tagged with the `macrocycle_id`, unless identical to what is live. Calendar
   follows from the change handle's reconcile pass. It then stamps `honored_at` on the covered
   constraints (`honoring.stamp`) and records the strength checks.

### Daily Adaptation (`workout adapt`)
1. `run_workout_adapt` runs the retrospectives step and `constraint_ending.date_check`;
   `_adapt` pulls, refuses a plan wholly behind, and on a terminal asks the cut-short question
   ([§15](#a-pairing-the-matcher-had-to-guess-at-is-a-question-not-a-fact)). Then
   `CoachService.workout_adapt()` fetches the window's metrics, planned sessions
   (`include_removed=True`; only `stand-down` voids, `ATHLETE_VOID_KINDS`, show as
   cancellations), completed activities and daily signals (from the day before the metrics
   window; DESIGN_quantitative_signal_impact.md §6.1). A `-m/--message`
   note rides as a bounded prompt section, and the same call says which session it is
   about (`note_session`; "unclear" with several sessions asks on a terminal and queues in
   the chat, DESIGN_session_notes.md §3). Where it reads its inputs it takes the picture
   of them (`coach/picture.py:take`), identifiers and hashes the next morning compares
   with; a tweak takes none (DESIGN_quiet_morning.md §3).
2. The active mesocycle for the target date sets `range_end`, the adaptation range's end,
   and raises when none covers it; the seven days after it are read too and shown read-only
   (DESIGN_mesocycle_boundary.md §7). `_intensity_mesocycle_context()` adds the
   mesocycle's measured intensity distribution as its own `intensity_context` argument,
   which gates the `CORRECTING EXECUTION DRIFT` branch
   (DESIGN_intensity_distribution.md §9.3).
3. `analyze_adherence()` grades the active sessions only. The window ends on the
   evaluation date, so `pending_from=target_date` marks that day's untrained sessions
   pending, not missed; only the absence of an activity is deferred this way.
4. `CoachEngine._workout_adapt_logic()` → LLM → `{change_needed, reason,
   adapted_workouts[]}`, through the same `ask_week_planner` as generate.
5. Any proposal dated outside the range (the mesocycle firewall's write side,
   `guards.py:_keep_inside` with a notice, the same drop `workout generate` runs on its
   span; DESIGN_mesocycle_boundary.md §1, §7), targeting a completed session, or sharing a
   date and sport with another (`guards.py:_one_per_slot` keeps one, a fitness test first)
   is dropped; a session under a `rest = 1` constraint is eased to rest
   (`guards.py:_enforce_rest_windows_revision`, DESIGN_constraints.md §6).
   `_resolve_moves` reads each entry's `replaces` (DESIGN_workout_revisions.md §4), then
   the strength planner runs on the same `strength/planner.py::run`
   (DESIGN_strength_tracking.md §9), shown only the exercises its user message names
   (`short_list=True`), and asked once more with the whole table when it needs more
   (DESIGN_exercise_table.md §7). The result is a `RevisionProposal`
   ([§3](#coachservice)); the caller asks about each extracted constraint and signal
   candidate (`cli/candidates.py`: on the spot on a terminal, queued in the chat).
6. If applied, `workout_revision_apply()` opens one `adapt` change, a `generate` when the
   range held no session (DESIGN_week_as_written.md D5): a session overridden
   with nothing becomes a void, a moved one a void at the source plus a revision at the
   destination with the same lineage, and the batch rationale lands on the change row as
   `summary` and as the athlete's line `note` (DESIGN_change_heads_up.md §6). Calendar
   follows from the reconcile.
7. A run from the athlete's chat, like the morning push, asks nothing (`_settle`,
   `morning.py:_ask_week_planner`): a proposal in which the week planner changed a session is
   saved to the athlete queue (`cli/workouts/proposal.py:save`); kilograms alone are written
   at once. The run's questions go
   out first, one per tap, and `cli/queue.py:send_own_questions` sends the proposal after
   the last one (`athlete_queue.held_back`); "Change it" writes it through
   `workout_revision_apply` unless it is out of date. On a proposal that changes today, it
   first pulls today's activities from Garmin, unless the proposal was saved less than 15
   minutes before (`proposal.PULL_AFTER`). One proposal is open at a time: every
   run reads the one sent (`proposal.open_proposal`) and shows it to the week planner
   (`proposal.shown_to_week_planner`), and saving one closes the others
   (DESIGN_waiting_proposal.md §2, §3, §6, §7).
8. Apply, no-change and save each write the run's picture to the `settings` row
   `adapt_last_seen` when the run was evaluated on today (`picture.remember`). With
   `adapt-first` on, the morning push (`cli/bot/morning.py:_kind_of_morning`) asks the week
   planner only when a fresh picture differs from it (`picture.news`, the table in
   DESIGN_quiet_morning.md §3), or a night since the last one in hand is not normal
   (`picture.nights`, after the forced pull, §4). Otherwise the morning is quiet, with one
   journal `note`; a missing or broken picture or an error in the gate asks (§5, §6). When
   the strength planner's work is the only news and no proposal waits, it passes
   `skip_week_planner=True`: the strength planner runs alone (§2).

### A change on request (`workout tweak`)

1. `run_workout_tweak` runs `workout adapt`'s CLI flow (`_adapt(args, tweak=True)`): the
   same pull, preview and apply.
2. It calls `CoachService.workout_adapt(..., tweak=True)`: the TASK head
   becomes the request's, the fatigue, drift and terminal-window sections are left out,
   and the request and every cancelled session ahead sit under sections of their own
   (DESIGN_workout_tweak.md §3, §4).
3. The days are the `-d` days, else the reply's `tweak_dates`; a reply that names no day, or a day
   past both the mesocycle's end and `TWEAK_REACH_DAYS` from today, stops the run, and every entry
   on another date is dropped before the moves are resolved (§3.2). A tweak that replaces an open
   proposal may also write that proposal's days (DESIGN_waiting_proposal.md §6.2).
4. The proposal has `kind="tweak"` and covers no constraint; apply records a `tweak`
   change, with no `[Adapted]` tag, which restarts the count of easings like a `generate`.

### Data Pull (`data pull`) and auto-ensure

Data is pulled directly from Garmin Connect (`stamind/garmin/`,
DESIGN_garmin_direct_pull.md).

1. `cli/data/cache.py::run_data_pull` calls `garmin.pull(start, end)`, which logs in (token
   persistence, TTY-gated MFA), fetches activities (storing the measured TSS and the athlete's
   own RPE, neither synthesised) and deletes the local ones Garmin no longer returns
   (`db.prune_completed_activities`), reads the sets of every strength activity never read
   (`strength.sets.read_new_activities`, DESIGN_strength_tracking.md §6), then writes a row to
   `athlete_metrics_cache` for every day in range, all-null ones included, so the table's
   coverage records what has been pulled.
2. `garmin.recompute_derived()` runs a full sweep over every cached day: the PMC EWMAs and
   the rolling baselines (`garmin.baseline_days`). The ATL:CTL ratio is derived at read
   time (§12).
3. The `sync_state` watermark advances (`through_date` forward only, `last_pull_utc`), then
   the Calendar signal sync runs forced (`gcal.client.sync_calendar_signals`).
4. `data pull` alone, unless `--no-mark`: `gcal.reconcile.mark_adherence_range` stamps the
   verdict on the range's past Calendar events
   ([§5](#workout-state--three-orthogonal-axes-not-one-enum)).

**Auto-ensure.** Every command that reads Garmin data, writers included, calls
`garmin.ensure_data(start, end)` at entry (idempotent per process), most through
`cli/common.py::ensure_recent_data` (the last `metrics_lookback_days` days). It pulls the
derivation-padded window when the gap is small or recent, prints a copy-pastable `data pull` for a
large backfill and continues on cached data, and always pulls a warm-up gap lying before the
requested window. The Calendar signal sync runs first, on its own clock of the same
`data_refresh_minutes` ([§13](#13-daily-signals-calendar-ingest)); `--no-pull` and `--force-pull`
override both. Dates are the athlete's (`clock.today_date`,
DESIGN_user_timezone.md §1); stored instants stay UTC.

### Data Analysis (`data bootstrap` / `data reflect`)

Both share `CoachService._run_workout_analysis()`; they differ in how the window is
resolved and whether they set or advance the reflect watermark (`sync_state`, key
`reflect`). `data bootstrap` (once) resolves a wide window from the goals (else 12 weeks),
runs under horizon `long`, sets the watermark and the `bootstrap` key, against which a
repeat run is confirmed (`--force` proceeds, `--auto` skips). `analysis_cache`
([§5](#5-database-schema)) keeps both reconstructions: `plan generate` replays bootstrap's,
and reflect's when it begins past bootstrap's window (DESIGN_backward_evaluation.md §10.2);
`progress` draws its `~` bands from bootstrap's.
`data reflect` (incremental) starts the day after the watermark, runs under horizon
`short`, advances it forward only, and returns without a model call when there is no new
evidence.

The shared core:
1. Runs `garmin.ensure_data` over the window (unless `--no-pull`), then queries its completed
   activities, metrics, constraints and daily signals (discounting context only: a constraint
   or a signal may explain an anomaly away, never support a learning).
2. Builds the `signal_days` section (`_signal_section`, DESIGN_quantitative_signal_impact.md
   §6), then computes the evidence fingerprint, which hashes the section as sent, and checks
   `analysis_cache[horizon]`: a match without `--force` returns the cached reconstruction
   ([§5](#5-database-schema)). The check lives only in this writing flow.
3. Groups activities and metrics by Monday-commencing ISO week, each weekly summary
   carrying the overlapping constraints and the recovery z-scores
   (DESIGN_richer_analysis_evidence.md), all deterministic.
4. `CoachEngine._data_analyze_logic()` → LLM → the reconstruction and `learning_updates[]`.
5. Unless `--inspect-only`: applies the `learning_updates` to each learning's evidence
   basis and re-derives confidence (upgrade auto, downgrade proposed;
   [§3](#3-coach-package-architecture), DESIGN_evidence_based_confidence.md §6), and caches
   the reconstruction. After the core, both commands run `_review_learning_proposals()`, a
   reflect with nothing new included: the staleness steps, then `learning_doubts.settle_doubts`
   queues a question per pending downgrade (DESIGN_learning_doubt_nudge.md §3.2).

### Cycle retrospectives

A finished mesocycle or plan gets a short record of what it was for and what came out of it
(DESIGN_cycle_retrospective.md). The date check (`stamind/cycle_records.py`, §3) decides which
records exist. `CoachService.retrospectives_step` runs it, then the write step, at the start of
`plan generate` and `workout adapt` and in the morning routine; `goal_archive` runs it for its goal
through `cycle_records.record_call_off`, which then records the mesocycle under way as cut short and
the plan as called off. The write step (`coach/service/retrospective.py`, §4, §5) fills a blank
record once it is due, seven days after its end: it refreshes Garmin, computes the numbers (planned
from the written week, DESIGN_week_as_written.md §4) and calls the retrospective writer
(`coach/engine/retrospective.py`), one record per run. The question
(`stamind/retrospective_question.py`, §4) is queued when the record is created and asked once, and
an answer runs the writer at once. The record of a plan covers its mesocycle records (§6). `plan
generate`'s prompt is the only reader (§7); `plan show -vv`, `plan retrospective`, `progress
mesocycles` and the Progress page's Mesocycles tab show the records (§8, DESIGN_progress_page.md
§3.3), and `plan retro redo` is §9.

---

## 11. Terminology: Plans vs. Workouts

- **Plan** = the periodization: one *active* macrocycle per goal, superseded versions
  kept, plus its mesocycles (the `plan` commands, [§7](#7-cli-commands-reference);
  versions and undo, DESIGN_plan_rollback.md).
- **Workouts** = the sessions the week planner writes under a mesocycle (the `workout`
  commands, §7; the flows, [§10](#10-key-data-flows)).

Every session is written by the coach, but a gym session the athlete typed (`strength write`,
DESIGN_typed_strength_session.md). A change the athlete decided is `workout tweak`
([§10](#a-change-on-request-workout-tweak)) or `strength write`, both a `tweak` change; the request
travels in `modification_reason` ("On request: …"), which the next `workout adapt` reads and leaves
alone unless the metrics call for a change.

---

## 12. Sports Science & Coaching Mathematics

### Load model (per activity)
The stored `tss` column is the **objective measurement only**; the training
**load** is derived on the fly (`analytics.load.activity_load`) via a best-available
fallback — methods are never summed (that counts one effort twice) or max-ed:

1. **Power TSS** (Coggan 7-zone, `POWER_ZONE_TSS_PER_SEC`) when a power meter
   recorded — `TSS/s = IF² × 100 / 3600` per zone (Z6/Z7 extrapolated, Z7 IF
   capped at 1.60).
2. **hrTSS** (Friel 5-zone, `HR_ZONE_TSS_PER_SEC`) when HR-zone coverage
   ≥ `config.hr_zone_coverage_min` (`garmin.hr_zone_coverage_min`, default 0.5).
   Coverage = Σ(HR-zone secs)/duration; guards
   against Garmin's HR zone-1 floor zeroing out low-intensity work (yoga, easy
   walks, lift-served skiing).
3. **Session RPE** (Foster sRPE = `RPE × 10 × hours`) when the user entered an
   RPE and power is absent / HR is too sparse. **RPE is user-entered only and
   never computed from power or HR.**

When method 3 should apply but no RPE was entered, the weak hrTSS (or 0) is kept and
the activity, if it lasts `garmin.min_activity_minutes` or more, is counted in an aggregated
underestimate warning. There is no
activity-type special case — coverage + the divergence flag cover strength and
hybrid activities (e.g. kettlebell HIIT: hrTSS captures the cardio, divergence
flags the muscular cost).

### RPE divergence (external vs internal load)
`analytics.load.rpe_divergence` flags activities where the measurement came from power/HR but the
user's RPE implies ≥ `rpe_divergence_ratio` (config, default 1.5) × the measured load —
i.e. it felt harder than it measured (heat, sleep debt, muscular damage). For those rows
`activity_load()` takes **the load from RPE instead**, and `load_method()` returns the
distinct `rpe_divergence` provenance, so every downstream number (PMC, weekly load,
adherence) carries the bump. The stored `tss` measurement is left untouched; the ratio is
what explains the bump to the coach.

### ATL:CTL load ratio
`analytics.pmc.load_ratio(atl, ctl)` = ATL ÷ CTL at read time, never stored;
`color_load_ratio` colours the overload end only (`training_load.md` §4 judges a low ratio
against the mesocycle; DESIGN_load_ratio.md).

### Fitness/Fatigue/Form (PMC) model
Two layers, one recurrence.

**Backward core** (`analytics/pmc.py`, DESIGN_pmc_fitness_fatigue.md §3): `compute_pmc()`
walks the classic Coggan EWMAs over every calendar day, TSB = yesterday's CTL − ATL;
`garmin/derived.py` stores them on `athlete_metrics_cache` in every `recompute_derived()`
sweep and holds `warmup_cutoff`, the one warm-up cutoff every surface blanks against; the
time constants are config (`pmc_ctl_days`/`pmc_atl_days`) and `analytics.pmc.pmc_cells`
renders the triple.

**Projection layer** (`analytics/progression.py`, `analytics/timeline.py`,
DESIGN_progress_timeline.md §3, §4): past days read the stored series verbatim; the anchor is
the last stored row strictly before today, and from it the same recurrence is folded
forward over the actual-then-planned daily load, stopping at the last generated session.
`assemble_timeline` builds the payload and `timeline_rows.py` is the one row fetch behind
every surface.

### Daily Readiness Signals
`analytics/baselines.py` (its docstring states the thresholds) colours `status`, `data show`
and the calendar, and grades the morning push's nights (`picture.nights`). `workout adapt`
gives the week planner the raw metrics over `metrics_lookback_days` and the baseline mean/SD,
judged by `recovery_metrics.md`, and discounts a depressed morning that a logged signal
explains (DESIGN_quantitative_signal_impact.md §6.1).

### Science Guidelines Files
`stamind/coach/science/` is built in for coach prompts and `stamind/strength/progression.md`
for the strength planner (`stamind/science/` symlinks all of them for human reading; no
code reads it);
`science/` (`science_dir`, gitignored) is the athlete's, injected into every prompt and
snapshotted on the macrocycle so an edit flags the plan stale (DESIGN_plan_staleness.md §11);
`science.samples/` holds sets to copy from. How the two are layered is
[§3](#_load_science_guidelinesapp_science_dir-science_dir--str).

---

## 13. Daily Signals (Calendar Ingest)

External daily signals (alcohol, sleep quality, stress, a heatwave) reach Stamind through
the one Google Calendar: one all-day event per signal-day, tagged in
`extendedProperties.private` with `source=stamind-context` (`google.calendar_signal_tag`), a
`metric` and an optional numeric `value`. Any producer may write them; Stamind's own go
through `signals.write_signal_days`, from `signal add` and from a signal the athlete's note
names (`coach/service/goals_constraints.py`).

**Inbound flow:**

```
Calendar (tagged events) ──► gcal.client.sync_calendar_signals
   ──► calendar_syncer.sync_signals (syncToken; server-side filtered on the full
                                     pull only, client-side otherwise)
   ──► db.upsert/delete_daily_signal_by_event ──► daily_signals table
   ──► readers: analysis weekly summaries + `signal_days`, the adapt prompt,
       retrospectives, the morning's news check (`coach/picture.py`), `calendar_days.py`
```

Where the code is: `gcal/client.py::sync_signals` (its docstring is the `syncToken` rule),
reached through `sync_calendar_signals`, which `garmin/sync.py` calls from `data pull`
(forced) and first in `ensure_data`, Garmin credentials or not; it skips while its own
`sync_state` row `calendar_signals` is younger than `refresh_minutes`, once a process at most
(DESIGN_calendar_signal_ingest.md §6);
`db/signals.py` for the rows; `cli/signals.py` for `signal add/rm/list/list-metrics`, which
write the same tagged events and mirror them locally (DESIGN_signal_authoring.md);
`stamind/signals.py` for the vocabulary and that writer. `signal_days` reads them by value
(DESIGN_quantitative_signal_impact.md).

---

## 14. Testing

Tests use `unittest`. The command, and the memory cap to run it under, are in AGENTS.md.

### Which layer may load which

Two rules here, and §2's chat rule. `tests/test_layering.py` asserts all three: it imports
a module in a fresh subprocess and reads `sys.modules` afterwards. It is keyed on module-name
prefixes, never on a list of files, so a module added tomorrow is covered the day it is
written.

**Nothing under `stamind/analytics/` loads `stamind.db`.** It is training maths
over rows the caller fetched. A module there may still *take* a database handle —
`adherence_window` does — because being handed one is not the same as importing the
storage layer.

**The model client stays off the CLI's startup path**, and so does any package a command
only sometimes needs (`garmin/`, the Google libraries). `stamind/openrouter.py` imports
`requests`, so a module the dispatcher reaches imports the client inside the function
that calls it; a module only the coach service reaches (`coach/engine/`,
`strength/planner.py`) imports it at the top. One place catches people out: `cli/bot/`,
whose `__init__.py` lists its deferred imports.

Each test file's module docstring says what it covers. `tests/test_cli_*.py` test a
command's output and argument handling against a test database, one file per family or per
command (`test_cli_workouts_*`), and
`test_dispatch.py` walks the parser tree itself (every leaf binds a handler, every bare
group self-helps).

Tests get a fresh SQLite file per module (`tests.test_db_path`) and bind it through
`tests.helpers.rebind_test_db` / `bind_test_db`, which set `runtime.db`, a Calendar mock and
a fresh timezone in one call ([§6](#6-singletons)). `openrouter_client` is mocked via
`@patch`. `tests/__init__.py` installs the suite-wide seams before any module is
collected, and says why beside each: the production-database guard, the no-network guard,
the Calendar ride-along stub, the journal directory, the bucket and the `science/`
directory. `tests/test_isolation_guards.py` fails on any module that builds a database path
beside the tests, or makes a `mkdtemp` it never removes.

The same file resolves every `patch("stamind…")` target in the suite by importing the
module half and reading the attribute half, the way `mock.patch` does, so a symbol that
moved to another file is one red test naming the target and the test file, instead of a
patch that stubs nothing while the test keeps passing. It reads a target a loop builds as
well as a literal one.

Reading `runtime.db` to save it builds the real Database; `tests.helpers.restore_db_handles`
saves it without building.

Fixture dates ride on today (`_days_out(...)`/`GOAL_DATE`) rather than on fixed
dates wherever the code compares them against the clock: a plan window needs its
goal in the future, so a hardcoded date silently expires the test once it passes.

Integration / manual test scripts (not part of the test suite, and they do reach
the real Calendar):
- `scripts/run_integration.py`, `scripts/run_calendar.py`

---

## 15. Design Rationale & History

*Why* the current design looks the way it does. A decision with a design doc lives there,
and the section that implements it points at it. The entries below are the decisions
with no design doc of their own.

### Baseline window

The resting HR, HRV and sleep baselines are plain means over `garmin.baseline_days` (default
40): long enough that a fortnight of illness stays flagged instead of becoming the norm, short
enough to follow a real change such as a summer of higher resting HR. Not handled: an illness
longer than about half the window, which stops being flagged, sooner for an athlete whose
readings vary a lot; days with an `illness` signal still count.

### Questions soon after a session

Between `morning-time` and `evening-time` the bot lists today's Garmin activities every
`garmin.poll_minutes` and pulls only for a new one of at least `garmin.min_activity_minutes`; a
later one waits for the morning push. The same floor keeps a warm-up from raising "Was that the
session, cut short?" mid-session and decides which low-coverage activity gets the RPE reminder;
the RPE comes from Garmin only. Not handled: a warm-up longer than the floor. A check that
pulls nothing leaves no journal run, and only the first failure since a success is journalled.

### Goal dates: event vs. training horizon

The event framing is structural: `plan generate`'s task, response format and user message all
pin a peak to the goal date, so a goal description saying the date is only indicative loses.
`objectives.date_type` is a field both the prompts and code branch on: a `horizon` plan still
ends near the date, on an ordinary mesocycle with no taper, and `workout generate` drops its
no-test-near-the-goal carve-out. `plan_inputs.clean_goals` adds the key only for `horizon`, so
flipping a goal either way changes `goals_hash` and flags the plan stale ([§5](#objectives)).

### A session already behind us carries its verdict

`workout list` prints each session's verdict up to today, so one command says what was done;
an untrained session today reads `[NOT YET]` (`pending_from`, §10). Every surface reads one
pairing (`compare.adherence_window`) and one wording (`adherence.STATUS_LABELS`), so the
Calendar and a listing cannot word one session two ways. The listing grades every session of
its days, not only the rows a `--type` filter kept: pairing is per day and first-come, so a
filtered-out ride would leave the rest day beside it `[REST BROKEN]`. It pulls Garmin over its
past days only, so a forward-looking listing stays offline. A whole ended week is graded by
`analytics/written_week.py` (DESIGN_week_as_written.md), never a day.

### The adapt prompt reads the verdict, not just the pairing

`adherence.performed_sessions` hands `workout adapt` each matched session's verdict, minutes and
load; a partial's tag states what was performed, neutrally, since a partial is as often an
overshoot. A match on an earlier day is locked history. On the evaluation date a session locks
only once its planned time is spent (duration, not load: strength load read off heart rate is
unreliable), so a lift abandoned after its warm-up stays adaptable and the week planner
salvages the rest.

### A pairing the matcher had to guess at is a question, not a fact

`adherence.is_ambiguous_match` flags a pairing whose activity ran materially shorter than its
session, exact sport or alias alike, unless it carries a gym log: the data cannot tell a session
cut short from a warm-up. A terminal `workout adapt` asks before the week planner is called,
since a wrong pairing becomes its premise; every other run queues `cut_short` and goes on with
the matcher's own pairing (DESIGN_chat_questions.md §3). A refinement, never a gate. The answer
is kept in `activity_match_decisions` (§5); a rejected activity stays free for the day's other
sessions.

### Built-in science yields to the athlete's

The user corpus is gitignored and may be empty or say anything. A built-in file that fixed a
number would silently override the athlete's philosophy, and the file headers alone do not tell
the model which corpus yields, so each banner says it (§3, `_load_science_guidelines`).
DESIGN_prompt_structure.md §3 left precedence open; this settles it.

### Where the files are cut, and why

- **`coach/` splits into `engine/` and `service/`, not by domain**: one place to patch the model
  call, and prompt tests with no database. The names stay parallel: `engine/generate.py` ↔
  `service/generate.py` ↔ `cli/workouts/generate.py`, and the same for `adapt`.
- **The Calendar package is `gcal/`**: the standard library owns `calendar`. Only `client.py`
  imports `googleapiclient`; `reconcile.py` imports `client.py` inside `_framing` and
  `gcal/__init__.py` re-exports nothing, because every command reaches `reconcile` through
  `runtime._build_db`.

### The multi-day schedule, goals, and plan live on their pages alone

The chat has no text view of several days, the goals or the plan: a second view beside a page
drifted from it. `show_week`, `show_done`, `show_goals`, `show_plan` and `show_progress` stay in
`routing.ROUTER_INTENTS` so a typed request does not misroute; it gets one line pointing at the
page (`PUBLISHED_PAGE_REPLIES` where the pages are published, else `ROUTER_PAGE_REPLIES`;
unpublished, `show_progress` runs `progress --chart`). Kept in the chat: `workout list -d today`,
`workout show -d <date>` (`calendar_day`), `bot goals` (`remove_goal`) and `simple_week_lines`
(`workout generate --propose`). `goal list`, `plan show` and `workout compare` print the
terminal's report (DESIGN_calendar_list_view.md §5, DESIGN_page_navigation.md §3.6).

---

## 16. Gym Logger (Telegram Mini App)

The contract is
DESIGN_gym_logger.md (§2 says where things live, §7 what it leaves undecided); the catalog
the page searches is DESIGN_exercise_table.md §3.2 and §8, and a logged session against
its planned lines is DESIGN_strength_planned_vs_done.md.

**Where the code is.** The page is `miniapp/index.html` (§17 lists every file of `miniapp/`);
it asks for closing confirmation while a live session is unsent (`nav.js`'s
`setClosingConfirmation`, DESIGN_page_navigation.md §3.7). `exercises.json` is built from the
exercise table by `build_exercises.py` (`tests/test_miniapp.py` fails when the two disagree),
each row with its groups (`mv`, `mu`, `vocabulary.groups`) for the 🕘 sheet and Replace's filter.
The gym
button carries the bucket values after its session, and the page reads the lifts file without
waiting for it (DESIGN_strength_progress.md §8) and the day's month file (`calendar/YYYY-MM`) to
reveal "Export for LLM" when `day.llm.r` matches the session's revision
(DESIGN_gym_llm_export.md). Inside Telegram on a live session, "Import from text" opens a sheet
that sends `{"gym_import": {"d", "text"}}` back through `sendData` to run `strength write -d`
(DESIGN_gym_import.md). The region icon
before a name (DESIGN_exercise_table.md §3.9) is `vocabulary.region_mark`, shipped as the
catalog's `r`, so the page and the description lines show the same one.
`strength/logger.py` owns the payloads, pure and strict (`#z=` zlib-compressed; the page
also reads `#s=` for past logs and upcoming gym sessions opened from the calendar,
`logic.isComingSession` marks the Gym tab only for `#z=` or an upcoming day matching `gym=`,
and `import_action` validates `gym_import`). `cli/strength_ingest.py` is the
hidden `bot strength_ingest FILE` command (writes the placeholder activity `log:<date>`;
ingesting the same day twice replaces the earlier log). `strength/sets.py::read_new_activities`
runs the takeover
(`db/strength.py::move_gym_log`) before any set is read from Garmin. The rows are
`gym_logs` ([§5](#gym_logs)). On the bot's side: `keyboards.gym_button`,
`app.ChatBot._keyboard` (built on every send), `app.ChatBot._refresh_gym_button` (after a
run, one line under a fresh keyboard when the chat's gym button is out of date) and
`messages.on_web_app_data`; a typed
message starting with `{` is a pasted log on the same path. The bot parses nothing:
every write goes through the CLI. The comparison is `strength/comparison.py`, drawn by
`cli/common.py::strength_table` and `simple_comparison_lines` ([§6](#6-singletons) says
why they are not in `cli/render/`).

## 17. Calendar (Telegram Mini App and `sm calendar`)

Sessions, goals, constraints and mesocycles are read-only on the pages; inside Telegram, the day
sheet lets the athlete add, update and remove daily signals directly (DESIGN_calendar_signals.md).
The calendar contract is DESIGN_calendar_miniapp.md (§9 says where things live, §11 what it leaves
out); the encrypted files every page reads from a bucket (`calendar/YYYY-MM`, `calendar/index`,
`plan`, `proposal`, `progress`, `strength`, named alike in `page_files/sync.py` and `storage.js`)
are DESIGN_miniapp_storage.md (§12 says where things live). A cell's colour compares with what
`workout generate` wrote, its corner with what the coach asked, and an eighth column holds each
ended week's numbers (DESIGN_calendar_as_written.md §2, §6 says where things live). The Progress
page's Strength tab and the gym page share the lifts file, `cli/render/strength_page.py`
(DESIGN_strength_progress.md §8).

**Where the code is.** `stamind/calendar_days.py` gathers the facts, one `Day` per date, and each
view words them itself: `cli/render/calendar_page.py` (the page's snapshot, the day's marks and
sheet the files share, structured `day.sig` entries, compact `day.m` recovery readings, and
`signal_action` validation), `cli/render/calendar_files.py` (the month files, each with `day.llm`
from `strength/prescription.py::day_llm_export`, `day.gym` (a past log) or `day.gym_session` (an
unlogged upcoming gym day) for the gym logger, `day.ahead`, `day.changes`, the sheet of every begun
week touching its month, and the index file; DESIGN_calendar_week_sheet.md §6,
DESIGN_calendar_list_view.md §4.2, DESIGN_gym_llm_export.md §5.1, DESIGN_gym_logger.md §8),
`cli/render/plan_page.py` ("Goals & plan", whose mesocycles come from
`calendar_page.py::meso_entry`, deload date included, and whose bucket file carries each goal's
macrocycle strategy as `s`, the athlete's `science/` documents for the Guidelines tab, and `last`
for the calendar's forward reach, DESIGN_science_page.md §4.2, DESIGN_plan_markdown.md §4.1),
`cli/render/calendar_grid.py` (the terminal grid behind `cli/calendar.py`), and
`cli/render/progress_page.py` (the Progress page's file, DESIGN_progress_page.md §4; plan-level
records carry `plan: 1`, DESIGN_page_navigation.md §6).

The pages are static files in `miniapp/`; `.github/workflows/pages.yml` publishes them on a
push to `main` and rewrites each `?v=dev` to the commit, so every import and link carries
`?v=dev`. The pure modules are under `node --test miniapp/tests/`, which unittest never runs.
- Gym logger (§16): `index.html`, `app.js` (DOM), `logic.js`, `style.css`, `markdown.js` (Export).
- Calendar: `calendar.html`, `calendar.js`, `calendar_logic.js`; `calendar_list.js` +
  `calendar_list_logic.js` the List tab (DESIGN_calendar_list_view.md §6). Reached by a tab or
  link, it starts from `calendar/index` without `#c=`.
- Goals & plan: `plan.html`, `plan.js`, `plan_logic.js`; `science_logic.js` the Guidelines tab.
- Details: `details.html`, `details.js`, `details_logic.js` (a proposal or a day in full,
  DESIGN_short_messages.md §6; cards carry `d`, links mark the window `ro=1`).
- Progress: `progress.html`, `progress.js`, `progress_logic.js`.
- Shared: `calendar_logic.js` (helpers every page's logic imports), `calendar.css` (all but the
  gym logger), `nav.js` + `nav.css` (tab bar, ←, links, place-saving, Telegram `BackButton`;
  DESIGN_page_navigation.md), `storage.js` (bucket read), `dom.js` (element builder),
  `md_dom.js` (Markdown to DOM with `science_logic.js`'s parser: Plan, Progress),
  `strength_lines.js` + `.css` and `device_storage.js` (gym logger and Progress).

`page_files/sync.py` adds the bucket parameters to the buttons and
uploads the files that changed after every command (`after_command`, from `run_once`). On the
bot's side, `ChatBot._page_buttons` builds the addresses on every send (where published, Calendar
with `gym=` counted inside `calendar_page.PUBLISHED_BUDGET_BYTES`, plus bucket-only 🎯 Plan and
📈 Progress; where unpublished, Calendar and Plan snapshots), `RepliesMixin._send_keyed` is the
one send that attaches the keyboard, and
`on_web_app_data` turns a `calendar_day` message into `workout show -d <date>`, a
`calendar_signal` message into `signal add` or `signal rm` (DESIGN_calendar_signals.md §5), and
a `gym_import` message into `strength write -d <date> -- <text>` (DESIGN_gym_import.md §4.3);
any other page message is a gym log ([§16](#16-gym-logger-telegram-mini-app)).
