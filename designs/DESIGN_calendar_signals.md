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

Track the open sheet's state (`null`, `{ mode: "day", iso }`, or `{ mode: "form", iso }`). When
`loadMonth()` finishes downloading `iso`'s month file, re-render the day sheet only when
`mode === "day"` and no remove button is armed. Never replace `#day-sheet` while
`mode === "form"`.

### 3.2 Signals in the day sheet

When a day has signals, the day sheet draws a **Signals** section (above **Constraints**, if
any). Each signal row shows the formatted line (`🍷 alcohol: 2 — dinner`, omitting the value
when absent — checking `sig.v != null` so `0` still renders — and omitting text that merely
repeats the generated calendar title).

Inside Telegram, each signal row is a container holding two sibling `<button>` elements (never
nested buttons):

- **Edit button:** holds the signal's line; tapping it opens the signal form (§3.3) with that
  category selected and its existing value and note pre-filled.
- **Remove button (✕):** beside the line, at least 44×44 px tap target. It uses the same
  two-tap arm pattern as the gym logger's card delete (`miniapp/app.js`):
  - The first tap arms the button (`.armed` red tint, `aria-label="Tap again to remove
    <words>"`) for 3 seconds without sending anything. A `pointerdown` anywhere outside an
    armed button (matching `miniapp/app.js`, because iOS fires no `click` on plain text) or
    closing/switching sheets disarms it.
  - The second tap while armed calls `tg.sendData(signalRemoveMessage(iso, sig.m))`. Telegram
    sends the payload to the bot and closes the calendar.

Under the sheet's sections (alongside `"💬 Full day in chat"` and `"🏋️ Open the gym log"` when
present), a full-width button **📌 Add a signal** opens the signal form for that day.

### 3.3 The signal form

Tapping **📌 Add a signal** (or an existing signal row) switches `#day-sheet` in place to the
signal form, keeping a single modal overlay:

- **Header:** a **‹** back button (`#sheet-back` in `miniapp/calendar.html`, returns to the day
  sheet), title **`Add signal · 10 Dec`** (or **`Edit signal · 10 Dec`** when opened from an
  existing signal), and **✕** (closes the sheet).
- **Category:** wrapped pill buttons, one per known category from the snapshot's catalog (§4.1),
  each showing `<emoji> <words>` (e.g. `🍷 Alcohol`, `😴 Disturbed sleep`, `🤒 Illness`,
  `🥵 Heat`, `🤯 Stress`, `🛫 Travel`, `🍴 Underfuelling`, plus any config or previously logged
  categories). One selected at a time (`aria-pressed="true"`).
  - Track a `prefilled` flag on the form, cleared on any `input` event on Value or Note.
    Selecting a category already logged on `iso` fills Value (using `sig.v != null`) and Note
    from that signal and sets `prefilled = true`. Selecting a category not logged on `iso`
    clears Value and Note only when `prefilled` is `true`, leaving athlete-typed text intact.
  - When `end === iso` and the chosen category already exists on `iso`, the submit button reads
    **Update signal**; otherwise **Log signal** (or **Log signal (N days)** when `end > iso`).
- **Value (optional):** `<input type="text" inputmode="decimal">`. Its placeholder comes from
  the selected category's hint when it has one (`drinks (e.g. 2)`, `hours slept (e.g. 5.5)`,
  `peak °C (e.g. 34)`), else `Optional number`. `validateSignalForm` trims the text and
  normalizes `,` to `.` before parsing so both invalid input and European decimal commas behave
  uniformly across mobile browsers and Node tests.
- **Note (optional):** `<input type="text" placeholder="Optional note">`.
- **Through (optional):** `<input type="date">` pre-filled with `iso`, `min="${iso}"`, and
  `max="${addDays(iso, 30)}"` (capping a single submission at `MAX_SIGNAL_SPAN_DAYS = 31` days
  so an accidental date cannot fire hundreds of Google Calendar API calls). An empty **Through**
  input (from the mobile date picker's Clear button) is treated as `end = iso` (single day).
  When `end > iso`, a line underneath shows the span count (`3 days (10 Dec – 12 Dec)`). If
  `end < iso`, the span exceeds 31 days, or Value is non-empty and not a valid finite number,
  an inline error appears and submit stays disabled.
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
- `ordered_known_metrics(vocabulary, usage) -> List[str]`: returns the non-empty normalized
  keys of `vocabulary` (`signal_metrics()`, which merges `DEFAULT_SIGNAL_METRICS` and
  `coach.signal_metrics` in definition order) followed by any extra non-empty normalized
  categories present in `usage` (`db.list_signal_metrics()`), sorted alphabetically. This
  matches `format_vocabulary`'s ordering and `known_metrics`'s empty-key filter.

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
  `found.signals` into a `["Signals", found.signals.map((s) => signalLine(snapshot, s))]` part
  (placed before `"Constraints"` if present) and check `!parts.length`, so `"🔎 Tell me more"`
  keeps showing that day's signals and still shows `"Nothing is planned on this day."` on empty
  days.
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
    - `metric`: required `str`, normalized via `signals.normalize_metric`; must be non-empty
      and must not start with `"-"`.
    - `value`: optional; if present and not `None`, must be `int` or `float` (not `bool`) and
      `math.isfinite(value)`.
    - `note`: optional (`None` or `str`), stripped.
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
      beginning with `-` is never mistaken for an argparse option or rewritten by
      `translate_dashless_argv`.
  - **`op == "rm"`:**
    - `date`: required ISO date, normalized via `day_str`.
    - `metric`: required `str`, normalized via `signals.normalize_metric`, non-empty and not
      starting with `"-"`.
    - Builds argv: `["signal", "rm", f"--metric={metric}", "-d", date, "-y"]`. Passing
      `--metric=...` (the flag `sig_rm` already defines) avoids both numeric-ID parsing in
      `args.targets` and dashless keyword rewriting; `-y` skips the multi-row confirmation
      prompt in case two duplicate rows exist for the same day and metric.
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
directly, and `stamind/gcal/client.py::delete_event` prints `Deleted Google Calendar event
<id>.` directly to stdout (and calls `warn(...)` on HTTP 404/410), which would leak internal
event IDs into Telegram chat. To speak in companion voice when invoked from the bot
(`STAMIND_RENDER=simple`) while keeping terminal output intact:

- In `stamind/gcal/client.py::delete_event`:
  - Print `"Deleted Google Calendar event …"` with `output.aside` instead of `print` (still
    printed on a terminal and gated by `quiet_events()`, silent in companion chat).
  - Catch `HttpError` with status `404` or `410` and return `True` silently (the event is
    already gone on Google Calendar, matching `sync_workout`).
- In `stamind/cli/signals.py::run_signal_add`:
  - Emit the unknown-category nudge (`'{metric}' is a new signal category.`) with `aside(...)`
    instead of `notice(...)` so it stays terminal-only.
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

- `stamind/signals.py` — `SIGNAL_VALUE_HINT`, `ordered_known_metrics`.
- `stamind/calendar_days.py` — `Calendar.signal_metrics` populated in `gather()`.
- `stamind/cli/render/calendar_page.py` — `SIGNAL_REQUEST`, `MAX_SIGNAL_SPAN_DAYS`, `"sig"` in
  `header()`, `"sig"` in `_marks()`, `"Constraints"` in `sheet()`, `signal_action()`. Currently
  445 lines; if adding `signal_action()` crosses 500 lines (`AGENTS.md`), split the web-app
  message decoders (`requested_day`, `signal_action`) into a sibling module.
- `stamind/gcal/client.py` — `delete_event` uses `output.aside` and treats HTTP 404/410 as
  already deleted.
- `stamind/cli/signals.py` — `aside` for new-category nudge, `start = end = None`, delegate
  add/rm output to `runtime.render`.
- `stamind/cli/render/expert.py` and `stamind/cli/render/companion.py` — `signal_added`,
  `signal_removed`, `signal_remove_none`.
- `stamind/chat/messages.py` — handle `calendar_page.signal_action(data)` in `on_web_app_data`.
- `miniapp/calendar.html` — `#sheet-back` button in `.sheet-head`.
- `miniapp/calendar_logic.js` — `SIGNAL_REQUEST`, `MAX_SIGNAL_SPAN_DAYS`, `DEFAULT_SIGNALS`,
  `signalCatalog`, `signalLine`, `daySignals`, `addDays`, `spanDays`, `validateSignalForm`,
  `signalAddMessage`, `signalRemoveMessage`, updated `sheetFor`.
- `miniapp/details_logic.js` — fold `found.signals` into `dayView` parts and check
  `!parts.length`.
- `miniapp/calendar.js` — `inTelegram` guard on all `sendData` buttons, open-sheet state
  preserved across `loadMonth()`, open sheet on any day inside Telegram, structured Signals
  with sibling edit/two-tap-armed remove buttons (`pointerdown` disarm), Add/Edit signal form
  with `prefilled` flag and `tg.sendData`.
- `miniapp/calendar.css` — signal row, armed remove button, back button, category chips, form
  controls.
- `docs/ARCHITECTURE.md` (§2, §17) and `designs/DESIGN_calendar_miniapp.md` (§6, §11) — update
  to reflect signal authoring from the calendar.

---

## 7. Tests

- `tests/test_calendar.py`:
  - Update existing `"Signals and constraints"` assertions to check structured `day.sig` and
    `"Constraints"`.
  - `header()` carries `"sig"` in `ordered_known_metrics` order (built-in + config + logged),
    with emojis and hints.
  - `_marks()` and `month_files()` carry structured `"sig"` entries (integer-valued float
    emitted as int, `0` preserved, `v` omitted when None, `t` omitted when matching
    `signal_summary`); `sheet()` emits `"Constraints"` alone.
  - `signal_action()` accepts valid single-day add, multi-day add, negative value, `0` value,
    note with leading `-`, and rm (`--metric=...`); rejects malformed `calendar_signal` payloads
    (missing/invalid date, `end < start`, span > 31 days, non-finite/bool value, non-string or
    empty or `-`-prefixed metric, non-string note); returns `None` for `calendar_day` and gym
    logs.
  - Sync guard: `SIGNAL_REQUEST` in `miniapp/calendar_logic.js` matches
    `calendar_page.SIGNAL_REQUEST`.
- `tests/test_gcal_client.py`:
  - `delete_event` prints via `aside` (silent when `STAMIND_RENDER=simple`, still prints on a
    terminal) and treats HTTP 404/410 as `True` without calling `warn`.
- `tests/test_chat_handlers.py`:
  - `on_web_app_data` dispatches `calendar_signal` add and rm (`--metric=...`) without writing
    a gym log.
  - Malformed `calendar_signal` replies with the error and writes no gym log.
- `tests/test_cli_signals.py`:
  - Existing expert-mode tests stay green untouched (including ID-based `signal rm`).
  - Companion-mode (`STAMIND_RENDER=simple`) tests for `signal add` (single day, multi-day,
    value, `0` value, note, unknown category silent, calendar write failure) and `signal rm`
    (matched and unmatched).
- `miniapp/tests/calendar.test.mjs`:
  - `signalCatalog` (from header and fallback), `signalLine` (including `0`), `daySignals`,
    `sheetFor` (returns `null` on empty day, structured `day.sig`, legacy `"Signals and
    constraints"`), `validateSignalForm` (decimal commas, empty Through date, `end < iso`,
    span > 31), `signalAddMessage`, `signalRemoveMessage`.
- `miniapp/tests/details.test.mjs`:
  - `dayView` shows a day's signals from `day.sig` alongside planned/done/constraints, and
    returns `NOTHING_PLANNED` on an empty day.
- `miniapp/tests/sendData.test.mjs` (Playwright, 390×844 viewport):
  - Empty day opens inside Telegram with **📌 Add a signal**.
  - Adding a single-day signal (including decimal comma) and a multi-day signal sends the exact
    `calendar_signal` `add` payload via `tg.sendData`.
  - Tapping an existing signal pre-fills value and note (`prefilled` flag clears when switching
    to an unlogged category, preserves athlete-typed text) and labels submit **Update signal**.
  - Two-tap armed **✕** on a signal: first tap arms without sending, `pointerdown` elsewhere
    disarms, second tap while armed sends the `calendar_signal` `rm` payload.

---

## 8. Not handled, not decided

- **Months older than the 10-week window in the bucket.** `page_files.sync.after_command()`
  only rebuilds months touched by `calendar_page.window(today)` (4 weeks back to 6 weeks ahead,
  expanded to whole months). Adding or removing a signal on an even older month still updates
  Google Calendar and SQLite immediately; `sm data publish` refreshes older bucket month files.
- **Custom free-text signal categories in the Mini App.** Settled as out of scope: custom
  categories are still authored via `sm signal add` or added to `coach.signal_metrics` in
  `config.yaml`, after which they automatically appear as chips in the Mini App.
- **Custom category names colliding with `signal add` dashless flag words** (`d`, `l`, `date`,
  `label`, `value`, `help`). Not handled.
- **Outside Telegram (plain browser).** There is no `sendData` channel, so add/edit/remove
  controls stay hidden and empty days stay unopenable.
- **Chat busy when `sendData` arrives.** If another foreground command is running in
  `self.sessions`, `on_web_app_data` replies with `BUSY_NOTICE` and drops the payload; the
  athlete retries. Long runs (`workout adapt`, `bot morning`) run in `self.long_runs` and do
  not block signals.
- **Telegram fails to close the Mini App on `sendData`.** No watchdog or copy-paste fallback
  (unlike the gym logger, re-entering a signal takes seconds, and pasted `{...}` chat text
  routes to `_ingest_gym_log`).
- **Duplicate signals of the same metric on the same day.** `signal add` upserts by `(date,
  metric)`; `signal rm --metric=<metric> -d <date> -y` removes all rows matching that day and
  metric.
- **External Google Calendar drift.** An event deleted directly in Google Calendar before an
  edit (`add_signal_event` HTTP 404/410) or a mixed-case `metric` written by an external
  syncer is not handled.
- **Future day past `snapshot.end` and outside `fit` with only a signal before bucket load.**
  `daySheet` shows `"This day's details did not fit"` above the signal until the month file
  arrives; too rare to special-case.
- **The free-text router (`sm bot route`).** Left unchanged; `add_signal` stays in
  `ROUTER_INTENTS` for athletes who still type signals in chat.
