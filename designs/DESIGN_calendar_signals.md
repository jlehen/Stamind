# Design: Logging Daily Signals from the Calendar Mini App

**Status:** Implemented · **Date:** 2026-12-11 · **Branch:** `calendar-signals`

A button on the Calendar Telegram Mini App's day sheet to add, update, and remove daily signals
on any chosen day, without going through the Telegram free-text router. Builds on
`DESIGN_calendar_miniapp.md`, `DESIGN_signal_authoring.md`, and `DESIGN_miniapp_storage.md`.

---

## 1. The problem

It is Friday 11 December. Last night (Thursday 10 December) the athlete had two drinks, or woke
up with a cold that started on Wednesday. They want Stamind to record a daily signal so recovery
readings are explained in `workout adapt` and `data reflect`.

Today, recording a signal from Telegram means typing free text into the chat and hoping
`sm bot route` picks `add_signal` instead of `coach_message`. Because the router prefers
`coach_message` for anything about the athlete's state right now, today, or in the next few
days (`stamind/cli/bot/route.py`), messages about poor sleep, illness, or stress regularly
route to `workout adapt -m` — invoking the week planner instead of simply logging the signal.
Removing a signal from Telegram is not possible at all without typing a slash CLI command
(`/signal rm`).

The Calendar Mini App (`🗓 Calendar`, `miniapp/calendar.html`) already displays every day's
signal icons on the grid, lists signals in the day sheet, and sends structured messages back to
the bot via `Telegram.WebApp.sendData` (the same channel `"💬 Full day in chat"` and the gym
logger use).

---

## 2. Requirements

These decisions are settled with the author:

1. **Add, update, and remove** daily signals from the Calendar Mini App's day sheet, on any day
   (including empty days with no planned session or activity).
2. **Optional end date** on the add/update form for logging a multi-day span (for example
   Wednesday to Friday).
3. **Known category chips only** — the built-in categories (`DEFAULT_SIGNAL_METRICS`) plus any
   categories configured in `coach.signal_metrics` or previously logged in `daily_signals`. No
   free-text custom category input in the form.
4. **Optional numeric value** and **optional note** on the form.
5. **Log quietly** — no second confirmation prompt in chat and no follow-up `"Shall I adjust
   your week around this signal?"` question. Confirm with one short line in companion voice.

---

## 3. What the page does

It is Friday 11 December. The athlete opens **🗓 Calendar** and taps **Thursday 10**.

### 3.1 Opening any day

Today `openSheet(iso)` in `miniapp/calendar.js` returns early when `sheetFor(snapshot, iso)`
returns `null` (an empty day with no planned session, activity, goal, deload, signal, or
constraint).

Inside Telegram (`const inTelegram = Boolean(tg && tg.platform && tg.platform !== "unknown")`,
matching `miniapp/app.js` and `miniapp/plan.js`), tapping any non-blank day cell opens the day
sheet so **📌 Add a signal** is always reachable. Outside Telegram, an empty day still stays
closed, and add/edit/remove controls stay hidden (a plain browser has no `sendData`). Switch
the two existing `if (tg)` checks in `miniapp/calendar.js` (`"💬 Full day in chat"` and
`"📅 Today's sessions"`) to `inTelegram` as well so every `sendData` button follows one guard.

Keep one nullable `openDay` variable (`iso` while a day sheet is showing, `null` when the sheet
is closed or showing the signal form). When `loadMonth()` finishes downloading `openDay`'s
month file, re-render `openSheet(openDay)` — leaving an open signal form untouched because
`openDay` is `null` while the form is open.

### 3.2 Signals in the day sheet

When a day has signals, the day sheet draws a **Signals** section (above **Constraints**, if
any). Each signal shows the formatted line (`🍷 alcohol: 2 — dinner`, omitting the value when
absent — checking `sig.v != null` so `0` still renders — and omitting text that merely repeats
the generated calendar title).

Inside Telegram, each signal renders as a full-width `<button>` row with a trailing `›` chevron
(matching `.plan-row` and `.week-row`). Tapping it opens that signal's Edit form (§3.3). Outside
Telegram, signals render as plain lines.

Under the sheet's sections (alongside `"💬 Full day in chat"` and `"🏋️ Open the gym log"` when
present), a full-width button **📌 Add a signal** opens the Add signal form for that day. If
every known category is already logged on that day, **📌 Add a signal** is hidden.

### 3.3 The signal form

Tapping **📌 Add a signal** or an existing signal row switches `#day-sheet` in place to the
signal form, keeping a single modal overlay (`openDay = null`). Both modes share the same
header (**‹** back button `#sheet-back` in `miniapp/calendar.html` returning to the day sheet,
title, and **✕** close) and the same three optional inputs:

- **Add mode** (opened from **📌 Add a signal**):
  - Title: **`Add signal · 10 Dec`**.
  - **Category:** wrapped pill buttons for every known category from the snapshot's catalog
    (§4.1) **not already logged on `iso`**, each showing `<emoji> <words>` (e.g. `🍷 Alcohol`,
    `😴 Disturbed sleep`, `🤒 Illness`, `🥵 Heat`, `🤯 Stress`, `🛫 Travel`, `🍴 Underfuelling`,
    plus any config or previously logged categories). One selected at a time
    (`aria-pressed="true"`).
  - Submit button reads **Log signal** (or **Log signal (N days)** when `end > iso`), disabled
    until a category is selected and inputs are valid.
- **Edit mode** (opened by tapping an existing signal row on the day sheet):
  - Locked to that signal's category, with no category chip grid.
  - Title: **`🍷 Alcohol · 10 Dec`** (the signal's emoji, capitalized words, and day).
  - Value (`sig.v != null`) and Note pre-filled from that signal; Through pre-filled with `iso`
    (editable so a single-day signal can be extended to a span).
  - Submit button reads **Update signal** when `end === iso`, or **Log signal (N days)** when
    `end > iso`.
  - Below Submit (separated by a 16 px gap), a muted danger button **Remove signal**. A local
    two-tap guard inside its click handler arms it for 3 seconds — changing its label to **Tap
    again to remove** on the first tap — and calls `tg.sendData(signalRemoveMessage(iso,
    sig.m))` on the second tap. Closing the sheet or tapping **‹** destroys the form, so no
    global `pointerdown` listener or cross-sheet disarm state is needed.

Shared inputs in both modes:

- **Value (optional):** `<input type="text" inputmode="decimal">`. Its placeholder comes from
  `calendar_logic.js`'s hint map for the 3 built-in numeric categories (`drinks (e.g. 2)`,
  `hours slept (e.g. 5.5)`, `peak °C (e.g. 34)`), else `Optional number`. `validateSignalForm`
  trims the text and normalizes `,` to `.` before parsing so both invalid input and European
  decimal commas behave uniformly across mobile browsers and Node tests.
- **Note (optional):** `<input type="text" placeholder="Optional note">`.
- **Through (optional):** `<input type="date">` pre-filled with `iso`, `min="${iso}"`, and
  `max="${addDays(iso, 30)}"` (capping a single submission at `MAX_SIGNAL_SPAN_DAYS = 31` days
  so an accidental date cannot fire hundreds of Google Calendar API calls). An empty **Through**
  input (from the mobile date picker's Clear button) is treated as `end = iso` (single day).
  When `end > iso`, a line underneath shows the span count (`3 days (10 Dec – 12 Dec)`). If
  `end < iso`, the span exceeds 31 days, or Value is non-empty and not a valid finite number,
  an inline error appears and submit stays disabled.
- **Submit:** calls `tg.sendData(signalAddMessage(start, end, metric, value, note))`, which
  hands the payload to the bot and closes the calendar.

---

## 4. Snapshot and bucket files

### 4.1 Known signal categories (`sig` in the header)

In `stamind/signals.py`, update `known_metrics(vocabulary, usage) -> List[str]` to preserve
`vocabulary`'s definition order (`DEFAULT_SIGNAL_METRICS` plus `coach.signal_metrics`) followed
by any extra non-empty normalized categories in `usage` (`db.list_signal_metrics()`) sorted
alphabetically, and have `format_vocabulary` call `known_metrics` instead of duplicating that
ordering.

`stamind/calendar_days.py::Calendar` gains `signal_metrics: List[str]`, populated in `gather()`
from `signals.known_metrics(signals.signal_metrics(), dbh.list_signal_metrics())`.

`stamind/cli/render/calendar_page.py::header(cal, at)` adds `"sig": cal.signal_metrics` — a
flat list of metric keys:

```json
"sig": ["alcohol", "disturbed_sleep", "illness", "heat", "stress", "travel", "underfuelling"]
```

This adds ~35 bytes after zlib compression inside the 5 KB URL budget (`BUDGET_BYTES`). Because
`index_file()` spreads `header(cal, at)`, the `calendar/index` bucket file automatically carries
the freshest list too, and `withIndex()` merges it on the phone.

`miniapp/calendar_logic.js` holds the 7 built-in emojis (`SIGNAL_EMOJI`, fallback `"📌"`,
pinned to `stamind/signals.py::SIGNAL_EMOJI` by a sync test in `tests/test_calendar.py`), the
3 built-in value hints (`SIGNAL_HINTS`), and the fallback metric list when an older snapshot
without `"sig"` is opened.

### 4.2 Structured signals per day (`day.sig`)

In `calendar_page.py::_marks(day, today)`:

- Keep `"s": signal_icons(day.signals)` unchanged for the grid tile icons.
- When `day.signals` is non-empty, add `"sig"`: a list of compact dicts, one per signal on that
  day:
  ```json
  {"m": "alcohol", "v": 2, "t": "Two drinks the evening before"}
  ```
  - `"v"` is omitted when `value` is `None`; integer-valued floats (`v == int(v)`) are emitted
    as `int(v)` so `2.0` packs as `2`.
  - `"t"` is omitted when `text` is empty or equals `signals.signal_summary(metric, value)` (the
    generated calendar title).

In `calendar_page.py::sheet(cal, day)`:

- Replace `_note_lines(day)` under `"Signals and constraints"` with `_constraint_lines(day)`
  under `CONSTRAINTS = "Constraints"` (emitted only when `day.constraints` is non-empty).
- `calendar_logic.js::sheetFor(snapshot, iso)` still returns `null` when a day has no `parts`,
  no `signals`, and no `missing` (preserving browser-mode empty days and existing tests).
  Otherwise it returns `{ parts, signals, missing }`, reading `signals` from `day.sig` (just as
  it already builds `"Goal"` from `snapshot.goals` and `"Deload"` from `snapshot.meso`).
- **Details page (`"🔎 Tell me more"`):** `miniapp/details_logic.js::dayView` reads the same
  month file through `sheetFor(...)` and renders `view.parts`. Update `dayView` to fold
  `found.signals` into a `["Signals", found.signals.map(signalLine)]` part (placed before
  `"Constraints"` if present) and check `!parts.length`, so `"🔎 Tell me more"` keeps showing
  that day's signals and still shows `"Nothing is planned on this day."` on empty days. Because
  `signalLine(sig)` uses `calendar_logic.js`'s emoji map directly, it needs no `header()` from
  the month file.
- **Rollout compatibility:** when an older snapshot or month file has no `day.sig` and its
  `day.sheet` still contains `"Signals and constraints"`, `sheetFor` passes that part through
  unchanged so nothing disappears during deploy.

Because signals are no longer duplicated as prose in `day.sheet`, storing structured `day.sig`
in `_marks` costs almost zero net bytes in the URL snapshot and ensures every day in the
10-week window has editable/removable signal data even before bucket files finish loading.

---

## 5. The way back: `sendData` → bot → CLI

### 5.1 Payload contract

The top-level key is `SIGNAL_REQUEST = "calendar_signal"` (defined in both
`stamind/cli/render/calendar_page.py` and `miniapp/calendar_logic.js`, pinned together by a
test in `tests/test_calendar.py` like `DAY_REQUEST`).

Add / update:
```json
{
  "calendar_signal": {
    "op": "add",
    "start": "2026-12-10",
    "end": "2026-12-12",
    "metric": "illness",
    "value": 38.5,
    "note": "sore throat"
  }
}
```
(`end`, `value`, and `note` are optional; `end` defaults to `start`.)

Remove:
```json
{
  "calendar_signal": {
    "op": "rm",
    "date": "2026-12-10",
    "metric": "alcohol"
  }
}
```

### 5.2 Validation and argv construction

`calendar_page.signal_action(data: str) -> Optional[List[str]]` parses and strictly validates
the message (matching `requested_day(data)` right above it):

- If `data` is not a JSON dict with exact key set `{SIGNAL_REQUEST}`, return `None` (so
  `on_web_app_data` falls through to `_ingest_gym_log`, as today).
- Otherwise, `data` is a `calendar_signal` message and must never reach `_ingest_gym_log`. Any
  validation failure raises `ValueError`:
  - **`op == "add"`:**
    - `start`: required ISO date `str` (`isinstance(..., str)` + `parse_date`), normalized via
      `day_str`.
    - `end`: optional ISO date `str` (or `None`, defaulting to `start`); must satisfy
      `start <= end` and span `<= MAX_SIGNAL_SPAN_DAYS` (31 days).
    - `metric`: required `str`, normalized via `signals.normalize_metric`; must be non-empty
      and must not start with `"-"`.
    - `value`: optional; if present and not `None`, must be `int` or `float` (not `bool`) and
      `math.isfinite(value)`.
    - `note`: optional (`None` or `str`), stripped.
    - Returns argv:
      ```python
      span = start if end == start else f"{start}..{end}"
      argv = ["signal", "add", metric, "-d", span]
      if value is not None:
          argv.append(f"--value={value}")
      if note:
          argv.append(f"--label={note}")
      ```
      Using `=` form (`--value=...`, `--label=...`) guarantees a negative number or a note
      beginning with `-` is never mistaken for an argparse option or rewritten by
      `translate_dashless_argv`.
  - **`op == "rm"`:**
    - `date`: required ISO date `str` (`isinstance(..., str)` + `parse_date`), normalized via
      `day_str`.
    - `metric`: required `str`, normalized via `signals.normalize_metric`, non-empty and not
      starting with `"-"`.
    - Returns argv: `["signal", "rm", f"--metric={metric}", "-d", date, "-y"]`. Passing
      `--metric=...` (the flag `sig_rm` already defines) avoids both numeric-ID parsing in
      `args.targets` and dashless keyword rewriting; `-y` skips the multi-row confirmation
      prompt in case two duplicate rows exist for the same day and metric.

### 5.3 Bot dispatch and refresh

In `stamind/chat/messages.py::on_web_app_data`:

1. Check `calendar_page.requested_day(data)` (unchanged).
2. Call `calendar_page.signal_action(data)`:
   - On `ValueError`: reply `"Could not read that signal — try again from the calendar."` via
     `_send_keyed` and return.
   - If an `argv` list is returned: log `f"calendar signal: {shlex.join(argv)}"` and call
     `await self._start_command(chat.id, argv)`.
3. Otherwise fall through to `self._ingest_gym_log(chat.id, data)` (unchanged).

When the CLI subprocess finishes:

- `signal add` writes the Google Calendar all-day event(s) and mirrors the row(s) into
  `daily_signals` via `signals.write_signal_days` (idempotent upsert by `(date, metric)`).
- `signal rm` deletes the Google Calendar event(s) and local `daily_signals` row(s).
- `stamind_cli.py::run_once` runs `page_files.sync.after_command()`, uploading the updated
  month file(s) and `calendar/index` to the bucket.
- `ChatBot._flush_output` sends the confirmation prose via `_send_keyed`, rebuilding the reply
  keyboard with a fresh `"🗓 Calendar"` snapshot carrying the updated signal.

### 5.4 Companion rendering for `signal add` and `signal rm`

`stamind/cli/signals.py` currently prints expert lines (`ID: 12 | ...`, `Removed 1 signal.`)
directly, and `stamind/gcal/client.py::delete_event` prints `Deleted Google Calendar event
<id>.` directly to stdout (and calls `warn(...)` on HTTP 404/410), which would leak internal
event IDs into Telegram chat. To speak in companion voice when invoked from the bot
(`STAMIND_RENDER=simple`, `STAMIND_FRONTEND=json`) while keeping terminal output intact:

- In `stamind/gcal/client.py::delete_event`:
  - Print `"Deleted Google Calendar event …"` with `output.aside` instead of `print` (still
    printed on a terminal and gated by `quiet_events()`, silent in chat where
    `STAMIND_FRONTEND=json`).
  - Catch `HttpError` with status `404` or `410` and return `True` silently (the event is
    already gone on Google Calendar, matching `sync_workout`).
- In `stamind/cli/signals.py::run_signal_add`:
  - Emit the unknown-category nudge (`'{metric}' is a new signal category.`) with `aside(...)`
    instead of `notice(...)` so it stays silent in chat (`STAMIND_FRONTEND=json`).
  - Move `if missing: notice(...)` and the `if not written:` guard into the renderer, so
    `run_signal_add` always calls `runtime.render.signal_added(written, metric, value, label,
    start, end, missing)` after `write_signal_days`.
- In `stamind/cli/signals.py::run_signal_rm`:
  - Initialize `start = end = None` before `if ids:` (so ID-based removal never raises
    `UnboundLocalError`).
  - Replace `notice("No matching signals.")` with `runtime.render.signal_remove_none()`, and
    replace the final `print` with `runtime.render.signal_removed(rows, metric, start, end)`.
- `ExpertRenderer` (`stamind/cli/render/expert.py`) keeps the exact existing terminal output
  (using `_signal_line` from `stamind.cli.signals`).
- `CompanionRenderer` (`stamind/cli/render/companion.py`) renders plain prose using
  `signals.signal_emoji`, `signals.metric_words`, and `simple_span_words` (no IDs, no ISO dates,
  no underscores):
  - Add: e.g. `Logged 🍷 alcohol (2) for Thu Dec 10 — dinner 👍` or `Logged 🤒 illness for
    Wed Dec 09 to today 👍`. If `written` is empty, delegates to `self.signal_not_logged`. If
    `missing` is non-empty (partial write failure), adds a short line noting how many days
    failed to save.
  - Remove: when `metric`, `start`, and `end` are all set, `Removed 🍷 alcohol from Thu Dec 10
    👍` (using `simple_span_words(start, end, _today_str())`); otherwise `Removed N signal(s)
    👍`.
  - Remove with no match: `Nothing to remove — that signal is already gone.`

---

## 6. Where things live

- `stamind/signals.py` — `known_metrics` keeps vocabulary order + sorted extras;
  `format_vocabulary` reuses it.
- `stamind/calendar_days.py` — `Calendar.signal_metrics` populated in `gather()`.
- `stamind/cli/render/calendar_page.py` — `SIGNAL_REQUEST`, `MAX_SIGNAL_SPAN_DAYS`, `"sig"` in
  `header()`, `"sig"` in `_marks()`, `"Constraints"` in `sheet()`, `signal_action()` (stays
  under 500 lines, no sibling module split).
- `stamind/gcal/client.py` — `delete_event` uses `output.aside` and treats HTTP 404/410 as
  already deleted.
- `stamind/cli/signals.py` — `aside` for new-category nudge, `start = end = None`, delegate
  add/rm output to `runtime.render`.
- `stamind/cli/render/expert.py` and `stamind/cli/render/companion.py` — `signal_added`,
  `signal_removed`, `signal_remove_none`.
- `stamind/chat/messages.py` — handle `calendar_page.signal_action(data)` and `ValueError` in
  `on_web_app_data`.
- `miniapp/calendar.html` — `#sheet-back` button in `.sheet-head`.
- `miniapp/calendar_logic.js` — `SIGNAL_REQUEST`, `MAX_SIGNAL_SPAN_DAYS`, `SIGNAL_EMOJI`,
  `SIGNAL_HINTS`, `signalCatalog`, `signalLine`, `addDays`, `spanDays`, `validateSignalForm`,
  `signalAddMessage`, `signalRemoveMessage`, updated `sheetFor`.
- `miniapp/details_logic.js` — fold `found.signals` into `dayView` parts and check
  `!parts.length`.
- `miniapp/calendar.js` — `inTelegram` guard on all `sendData` buttons, `openDay` refresh in
  `loadMonth()`, open sheet on any day inside Telegram, tappable signal rows (`›`), Add mode
  (unlogged category chips) and Edit mode (locked category + local two-tap **Remove signal**).
- `miniapp/calendar.css` — tappable signal row, back button, category chips, form controls,
  and muted danger remove button.
- `docs/ARCHITECTURE.md` (§2, §17) and `designs/DESIGN_calendar_miniapp.md` (§6, §11) — update
  to reflect signal authoring from the calendar.

---

## 7. Tests

- `tests/test_calendar.py`:
  - Update existing `"Signals and constraints"` assertions to check structured `day.sig` and
    `"Constraints"`.
  - `header()` carries `"sig"` as a flat list in `known_metrics` order (built-in + config +
    logged).
  - `_marks()` and `month_files()` carry structured `"sig"` entries (integer-valued float
    emitted as int, `0` preserved, `v` omitted when None, `t` omitted when matching
    `signal_summary`); `sheet()` emits `"Constraints"` alone.
  - `signal_action()` accepts valid single-day add, multi-day add, negative value, `0` value,
    note with leading `-`, and rm (`--metric=...`); raises `ValueError` on malformed
    `calendar_signal` payloads (missing/invalid date, `end < start`, span > 31 days,
    non-finite/bool value, non-string or empty or `-`-prefixed metric, non-string note);
    returns `None` for `calendar_day` and gym logs.
  - Sync guards: `SIGNAL_REQUEST` and `SIGNAL_EMOJI` in `miniapp/calendar_logic.js` match
    `calendar_page.SIGNAL_REQUEST` and `signals.SIGNAL_EMOJI`.
- `tests/test_gcal_client.py`:
  - Pin `started_from(self, "terminal")` in
    `test_quiet_events_silences_per_event_lines_but_not_failures` so it does not depend on the
    caller's environment.
  - `delete_event` prints via `aside` (silent under `started_from(self, "chat")`, still prints
    under `started_from(self, "terminal")`) and treats HTTP 404/410 as `True` without calling
    `warn`.
- `tests/test_chat_handlers.py`:
  - `on_web_app_data` dispatches `calendar_signal` add and rm (`--metric=...`) without writing
    a gym log.
  - Malformed `calendar_signal` replies with the error and writes no gym log.
- `tests/test_cli_signals.py`:
  - Existing expert-mode tests stay green untouched (including ID-based `signal rm`).
  - Companion-mode (`STAMIND_RENDER=simple`, `started_from(self, "chat")`) tests for `signal
    add` (single day, multi-day, value, `0` value, note, unknown category silent, calendar
    write failure) and `signal rm` (matched and unmatched).
- `miniapp/tests/calendar.test.mjs`:
  - `signalCatalog` (from header and fallback), `signalLine` (including `0`), `sheetFor`
    (returns `null` on empty day, structured `day.sig`, legacy `"Signals and constraints"`),
    `validateSignalForm` (decimal commas, empty Through date, `end < iso`, span > 31),
    `signalAddMessage`, `signalRemoveMessage`.
- `miniapp/tests/details.test.mjs`:
  - `dayView` shows a day's signals from `day.sig` alongside planned/done/constraints, and
    returns `NOTHING_PLANNED` on an empty day.
- `miniapp/tests/sendData.test.mjs` (Playwright, 390×844 viewport):
  - Empty day opens inside Telegram with **📌 Add a signal**.
  - Adding a single-day signal (including decimal comma) and a multi-day signal sends the exact
    `calendar_signal` `add` payload via `tg.sendData`; already-logged categories are omitted
    from Add mode.
  - Tapping an existing signal opens Edit mode locked to that category with value and note
    pre-filled and **Update signal**; two-tap **Remove signal** arms on first tap and sends
    the `calendar_signal` `rm` payload on second tap.

---

## 8. Not handled, not decided

- **Months older than the 10-week window in the bucket.** `page_files.sync.after_command()`
  only rebuilds months touched by `calendar_page.window(today)` (4 weeks back to 6 weeks ahead,
  expanded to whole months). Adding or removing a signal on an even older month still updates
  Google Calendar and SQLite immediately; `sm data publish` refreshes older bucket month files.
- **Custom free-text signal categories in the Mini App.** Settled as out of scope: custom
  categories are still authored via `sm signal add` or added to `coach.signal_metrics` in
  `config.yaml`, after which they automatically appear as chips in the Mini App.
- **Telegram fails to close the Mini App on `sendData`.** No watchdog or copy-paste fallback
  (unlike the gym logger, re-entering a signal takes seconds, and pasted `{...}` chat text
  routes to `_ingest_gym_log`).
- **The free-text router (`sm bot route`).** Left unchanged; `add_signal` stays in
  `ROUTER_INTENTS` for athletes who still type signals in chat.
