# Design: Logging Daily Signals from the Calendar Mini App

**Status:** Draft · **Date:** 2026-12-11 · **Branch:** `calendar-signals`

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
`coach_message` for anything about the athlete's state right now or in the last few days
(`stamind/cli/bot/route.py`), messages about poor sleep, illness, or stress regularly route to
`workout adapt -m` — invoking the week planner instead of simply logging the signal. Removing a
signal from Telegram is not possible at all without typing a slash CLI command (`/signal rm`).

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
closed, and add/edit/remove controls stay hidden (a plain browser has no `sendData`).

### 3.2 Signals in the day sheet

When a day has signals, the day sheet draws a **Signals** section (above **Constraints**, if
any). Each signal row shows the formatted line (`🍷 alcohol: 2 — dinner`, omitting the value
when absent and omitting text that merely repeats the generated calendar title).

Inside Telegram:

- **Edit:** tapping a signal row opens the signal form (§3.3) with that category selected and
  its existing value and note pre-filled.
- **Remove:** beside each signal sits a **✕** button (at least 44×44 px tap target). It uses
  the same two-tap arm pattern as the gym logger's card delete (`miniapp/app.js`):
  - The first tap arms the button (`.armed` red tint, `aria-label="Tap again to remove
    <words>"`) for 3 seconds without sending anything. Tapping anywhere else or opening another
    day disarms it.
  - The second tap while armed calls `tg.sendData(signalRemoveMessage(iso, sig.m))`. Telegram
    sends the payload to the bot and closes the calendar.

Under the sheet's sections (alongside `"💬 Full day in chat"` and `"🏋️ Open the gym log"` when
present), a full-width button **📌 Add a signal** opens the signal form for that day.

### 3.3 The signal form

Tapping **📌 Add a signal** (or an existing signal row) switches `#day-sheet` in place to the
signal form, keeping a single modal overlay:

- **Header:** a **‹** back button (returns to the day sheet), title **`Add signal · 10 Dec`**
  (or **`Edit signal · 10 Dec`** when opened from an existing signal), and **✕** (closes the
  sheet).
- **Category:** wrapped pill buttons, one per known category from the snapshot's catalog (§4.1),
  each showing `<emoji> <words>` (e.g. `🍷 Alcohol`, `😴 Disturbed sleep`, `🤒 Illness`,
  `🥵 Heat`, `🤯 Stress`, `🛫 Travel`, `🍴 Underfuelling`, plus any config or previously logged
  categories). One selected at a time (`aria-pressed="true"`).
  - If the chosen category is already logged on `iso`, its current value and note pre-fill the
    inputs (unless the athlete already typed into them? — specifically, pre-fill when the form
    switches to a category that exists on `iso`, and clear/leave as-is when switching to one
    that does not). When `end === iso` and the category already exists on `iso`, the submit
    button reads **Update signal**; otherwise **Log signal** (or **Log signal (N days)** when
    `end > iso`).
- **Value (optional):** `<input type="number" inputmode="decimal" step="any">`. Its placeholder
  comes from the selected category's hint when it has one (`drinks (e.g. 2)`, `hours slept
  (e.g. 5.5)`, `peak °C (e.g. 34)`), else `Optional number`.
- **Note (optional):** `<input type="text" placeholder="Optional note">`.
- **Through (optional):** `<input type="date">` pre-filled with `iso`, `min="${iso}"`, and
  `max="${addDays(iso, 30)}"` (capping a single submission at `MAX_SIGNAL_SPAN_DAYS = 31` days
  so an accidental date cannot fire hundreds of Google Calendar API calls). When `end > iso`, a
  line underneath shows the span count (`3 days (10 Dec – 12 Dec)`). If `end < iso` or the span
  exceeds 31 days or the value is not a valid finite number, an inline error appears and submit
  stays disabled.
- **Submit button:** full-width accent button, disabled until a category is selected and inputs
  are valid. Tapping it calls `tg.sendData(signalAddMessage(start, end, metric, value, note))`,
  which hands the payload to the bot and closes the calendar.

---

## 4. Snapshot and bucket files

### 4.1 Known signal categories (`sig` in the header)

`stamind/signals.py` gains two small additions beside `DEFAULT_SIGNAL_METRICS` and
`SIGNAL_EMOJI`:

- `SIGNAL_VALUE_HINT: Dict[str, str]` mapping `"alcohol"` → `"drinks (e.g. 2)"`,
  `"disturbed_sleep"` → `"hours slept (e.g. 5.5)"`, and `"heat"` → `"peak °C (e.g. 34)"`.
- `ordered_known_metrics(vocabulary, usage) -> List[str]`: returns the keys of `vocabulary`
  (`signal_metrics()`, which merges `DEFAULT_SIGNAL_METRICS` and `coach.signal_metrics` in
  definition order) followed by any extra categories present in `usage`
  (`db.list_signal_metrics()`), sorted alphabetically. This matches the ordering
  `format_vocabulary` already uses.

`stamind/calendar_days.py::Calendar` gains `signal_metrics: List[str]`, populated in `gather()`
from `signals.ordered_known_metrics(signals.signal_metrics(), dbh.list_signal_metrics())`.

`stamind/cli/render/calendar_page.py::header(cal, at)` adds `"sig"`:

```json
"sig": [
  ["alcohol", "🍷", "drinks (e.g. 2)"],
  ["disturbed_sleep", "😴", "hours slept (e.g. 5.5)"],
  ["illness", "🤒"],
  ["heat", "🥵", "peak °C (e.g. 34)"],
  ["stress", "🤯"],
  ["travel", "🛫"],
  ["underfuelling", "🍴"]
]
```

Each entry is `[metric, emoji]` or `[metric, emoji, hint]`. For the 7 built-in categories this
adds ~100 bytes after zlib compression inside the 5 KB URL budget (`BUDGET_BYTES`). Because
`index_file()` spreads `header(cal, at)`, the `calendar/index` bucket file automatically carries
the freshest catalog too, and `withIndex()` merges it on the phone. If an older snapshot without
`"sig"` is opened on the new page, `calendar_logic.js` falls back to `DEFAULT_SIGNALS` (the 7
built-in categories).

### 4.2 Structured signals per day (`day.sig`)

In `calendar_page.py::_marks(day, today)`:

- Keep `"s": signal_icons(day.signals)` unchanged for the grid tile icons.
- When `day.signals` is non-empty, add `"sig"`: a list of compact dicts, one per signal on that
  day:
  ```json
  {"m": "alcohol", "v": 2, "t": "Two drinks the evening before"}
  ```
  - `"v"` is omitted when `value` is `None`.
  - `"t"` is omitted when `text` is empty or equals `signals.signal_summary(metric, value)` (the
    generated calendar title).

In `calendar_page.py::sheet(cal, day)`:

- Replace `_note_lines(day)` under `"Signals and constraints"` with `_constraint_lines(day)`
  under `CONSTRAINTS = "Constraints"` (emitted only when `day.constraints` is non-empty).
- `calendar_logic.js::sheetFor(snapshot, iso)` returns `{ parts, signals, missing }`, reading
  `signals` from `day.sig` (just as it already builds `"Goal"` from `snapshot.goals` and
  `"Deload"` from `snapshot.meso`).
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

`calendar_page.signal_action(data: str) -> Optional[Tuple[Optional[List[str]], Optional[str]]]`
parses and strictly validates the message:

- If `data` is not a JSON dict with exact key set `{SIGNAL_REQUEST}`, return `None` (so
  `on_web_app_data` falls through to `_ingest_gym_log`, as today).
- Otherwise, `data` is a `calendar_signal` message and must never reach `_ingest_gym_log`:
  - **`op == "add"`:**
    - `start`: required ISO date (`parse_date`), normalized via `day_str`.
    - `end`: optional ISO date, defaults to `start`; must satisfy `start <= end` and span
      `<= MAX_SIGNAL_SPAN_DAYS` (31 days).
    - `metric`: required, normalized via `signals.normalize_metric`; must be non-empty and must
      not start with `"-"`.
    - `value`: optional; if present and not `None`, must be `int` or `float` (not `bool`) and
      `math.isfinite(value)`.
    - `note`: optional `str`, stripped.
    - Builds argv:
      ```python
      span = start if end == start else f"{start}..{end}"
      argv = ["signal", "add", metric, "-d", span]
      if value is not None:
          argv.append(f"--value={value}")
      if note:
          argv.append(f"--label={note}")
      ```
      Using `=` form (`--value=...`, `--label=...`) guarantees a negative number or a note
      beginning with `-` is never mistaken for an argparse option.
  - **`op == "rm"`:**
    - `date`: required ISO date, normalized via `day_str`.
    - `metric`: required, normalized via `signals.normalize_metric`, non-empty and not starting
      with `"-"`.
    - Builds argv: `["signal", "rm", metric, "-d", date, "-y"]`. (`-y` skips the multi-row
      confirmation prompt in case two duplicate rows exist for the same day and metric.)
  - Any validation failure returns `(None, "Could not read that signal — try again from the
    calendar.")`.

### 5.3 Bot dispatch and refresh

In `stamind/chat/messages.py::on_web_app_data`:

1. Check `calendar_page.requested_day(data)` (unchanged).
2. Check `calendar_page.signal_action(data)`:
   - If `(None, error)`: reply with `error` via `_send_keyed` and return.
   - If `(argv, None)`: log `f"calendar signal: {shlex.join(argv)}"` and call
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
directly. To speak in companion voice when invoked from the bot (`STAMIND_RENDER=simple`) while
keeping terminal output byte-for-byte identical:

- `cli/signals.py` delegates final output to `runtime.render`:
  - `runtime.render.signal_added(written, metric, value, label, start, end, missing)`
  - `runtime.render.signal_removed(rows, metric, start, end)`
  - `runtime.render.signal_remove_none()`
- `ExpertRenderer` (`stamind/cli/render/expert.py`) keeps the exact existing terminal output
  (using `_signal_line` from `stamind.cli.signals`).
- `CompanionRenderer` (`stamind/cli/render/companion.py`) renders plain prose using
  `signals.signal_emoji`, `signals.metric_words`, and `simple_span_words` (no IDs, no ISO dates,
  no underscores):
  - Add: e.g. `Logged 🍷 alcohol (2) for Thu 10 Dec — dinner 👍` (or `Logged 🤒 illness for
    Wed 9 Dec to Fri 11 Dec 👍`). If `written` is empty, delegates to `self.signal_not_logged`.
    If `missing` is non-empty (partial write failure), adds a short line noting how many days
    failed to save.
  - Remove: when `metric` and `start` are known, `Removed 🍷 alcohol from Thu 10 Dec 👍`; else
    `Removed N signal(s) 👍`.
  - Remove with no match: `Nothing to remove — that signal is already gone.`

---

## 6. Where things live

- `stamind/signals.py` — `SIGNAL_VALUE_HINT`, `ordered_known_metrics`.
- `stamind/calendar_days.py` — `Calendar.signal_metrics` populated in `gather()`.
- `stamind/cli/render/calendar_page.py` — `SIGNAL_REQUEST`, `MAX_SIGNAL_SPAN_DAYS`, `"sig"` in
  `header()`, `"sig"` in `_marks()`, `"Constraints"` in `sheet()`, `signal_action()`. (Watch
  the 500-line file limit in `AGENTS.md`: split the web-app decoders out if the file crosses
  500 lines.)
- `stamind/cli/signals.py` — delegate add/rm output to `runtime.render`.
- `stamind/cli/render/expert.py` and `stamind/cli/render/companion.py` — `signal_added`,
  `signal_removed`, `signal_remove_none`.
- `stamind/chat/messages.py` — handle `calendar_page.signal_action(data)` in `on_web_app_data`.
- `miniapp/calendar_logic.js` — `SIGNAL_REQUEST`, `MAX_SIGNAL_SPAN_DAYS`, `DEFAULT_SIGNALS`,
  `signalCatalog`, `signalLine`, `daySignals`, `addDays`, `spanDays`, `validateSignalForm`,
  `signalAddMessage`, `signalRemoveMessage`, updated `sheetFor`.
- `miniapp/calendar.js` — open sheet on any day inside Telegram, render structured Signals with
  tap-to-edit and two-tap armed remove, render Add/Edit signal form and send via `tg.sendData`.
- `miniapp/calendar.css` — signal row, armed remove button, back button, category chips, form
  controls.
- `docs/ARCHITECTURE.md` (§2, §17) and `designs/DESIGN_calendar_miniapp.md` (§6, §11) — update
  to reflect signal authoring from the calendar.

---

## 7. Tests

- `tests/test_calendar.py`:
  - `header()` carries `"sig"` in `ordered_known_metrics` order (built-in + config + logged),
    with emojis and hints.
  - `_marks()` and `month_files()` carry structured `"sig"` entries (omitting `v` when None and
    `t` when matching `signal_summary`); `sheet()` emits `"Constraints"` alone.
  - `signal_action()` accepts valid single-day add, multi-day add, negative value, note with
    leading `-`, and rm; rejects malformed `calendar_signal` payloads (missing/invalid date,
    `end < start`, span > 31 days, non-finite/bool value, empty or `-`-prefixed metric); returns
    `None` for `calendar_day` and gym logs.
  - Sync guard: `SIGNAL_REQUEST` in `miniapp/calendar_logic.js` matches
    `calendar_page.SIGNAL_REQUEST`.
- `tests/test_chat_handlers.py`:
  - `on_web_app_data` dispatches `calendar_signal` add and rm to `["signal", "add", ...]` and
    `["signal", "rm", ...]` without writing a gym log.
  - Malformed `calendar_signal` replies with the error and writes no gym log.
- `tests/test_cli_signals.py`:
  - Existing expert-mode tests stay green untouched.
  - Companion-mode (`STAMIND_RENDER=simple`) tests for `signal add` (single day, multi-day,
    value, note, calendar write failure) and `signal rm` (matched and unmatched).
- `miniapp/tests/calendar.test.mjs`:
  - `signalCatalog` (from header and fallback), `signalLine`, `daySignals`, `sheetFor`
    (structured `day.sig` and legacy `"Signals and constraints"`), `validateSignalForm`,
    `signalAddMessage`, `signalRemoveMessage`.
- `miniapp/tests/sendData.test.mjs` (Playwright, 390×844 viewport):
  - Empty day opens inside Telegram with **📌 Add a signal**.
  - Adding a single-day signal and a multi-day signal sends the exact `calendar_signal` `add`
    payload via `tg.sendData`.
  - Tapping an existing signal pre-fills value and note and labels submit **Update signal**.
  - Two-tap armed **✕** on a signal: first tap arms without sending, tapping elsewhere disarms,
    second tap while armed sends the `calendar_signal` `rm` payload.

---

## 8. Not handled, not decided

- **Months older than the 10-week window in the bucket.** `page_files.sync.after_command()`
  only rebuilds months touched by `calendar_page.window(today)` (4 weeks back to 6 weeks ahead,
  expanded to whole months). Adding or removing a signal on an even older month still updates
  Google Calendar and SQLite immediately; `sm data publish` refreshes older bucket month files.
- **Custom free-text signal categories in the Mini App.** Settled as out of scope: custom
  categories are still authored via `sm signal add` or added to `coach.signal_metrics` in
  `config.yaml`, after which they automatically appear as chips in the Mini App.
- **Outside Telegram (plain browser).** There is no `sendData` channel, so add/edit/remove
  controls stay hidden and empty days stay unopenable.
- **Duplicate signals of the same metric on the same day.** `signal add` upserts by `(date,
  metric)`; `signal rm <metric> -d <date> -y` removes all rows matching that day and metric.
- **The free-text router (`sm bot route`).** Left unchanged; `add_signal` stays in
  `ROUTER_INTENTS` for athletes who still type signals in chat.
