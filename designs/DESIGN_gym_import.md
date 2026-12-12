# Design: Import a Gym Workout from Text in the Gym Logger

**Status:** Draft · **Date:** 2026-12-12 · **Branch:** `gym-import`

An **Import from text** button in the Gym Logger Telegram Mini App (`miniapp/index.html`) that
lets the athlete paste a workout right inside the logger and replace that day's gym session
through the existing `strength write` flow. Builds on `DESIGN_gym_logger.md`,
`DESIGN_typed_strength_session.md`, and `DESIGN_gym_llm_export.md`.

---

## 1. The problem

It is Tuesday 12 December, 18:00. The athlete is in a new gym where the belt squat machine is
missing. They open **🏋️ Log today's gym**, tap **Export for LLM**, copy the prompt into an
external LLM, and get back a replacement workout as text.

Today, getting that workout back into Stamind means closing the Gym Logger and pasting the text
into the Telegram chat, relying on `DESIGN_typed_strength_session.md §6`:

- Chat pasting only bypasses the free-text router when the message contains at least three set
  counts (`looks_like_typed_session`, such as `3x5` or `3 sets of 8`). A short two-exercise
  session, a workout written with units glued on (`3x45s`), or a different phrasing can fall
  through to the router instead of `strength write`.
- Chat pasting defaults to **today** unless the text names another day. If it is Monday and the
  athlete opened Thursday's Gym Logger (`🏋️ Log Thursday's gym`), exported Thursday's session,
  and pasted an external LLM's reply that omits the date or casually says `"for today"`,
  `strength write` targets Monday instead of Thursday.
- If the athlete had already tapped **Start** or ticked a set before deciding to import a
  replacement workout, the Gym Logger's saved-state rule (`keepsSaved` in `miniapp/logic.js`)
  keeps the old cards over the new session version until the athlete manually taps **Start
  over**. Finishing the old cards after the new session became live leaves calendar adherence
  graded against the wrong exercises and hides the calendar's **🏋️ Open the gym log** button
  for that day (`DESIGN_gym_logger.md §8`).

---

## 2. Requirements

These decisions are settled with the author:

1. **Gym Logger only:** add the button to the Gym Logger Mini App (`miniapp/index.html`), right
   under **Export for LLM**. Do not change the Calendar Mini App.
2. **Reuse `strength write` with chat confirmation:** send the pasted text back to the bot via
   `Telegram.WebApp.sendData` and run `strength write` with its existing read-back confirmation
   in chat (**Yes**, **No**, and **Yes, and let the coach pick the missing loads** when an
   exercise has no load on record). No `-y` auto-apply and no forked confirmation wording.
3. **Pin the target day to the opened session:** pass the Gym Logger session's own date (`-d
   YYYY-MM-DD`) to `strength write` so the import always targets the session on screen, overriding
   any date the model might guess from prose.
4. **Automatic reload on confirmed import:** if the athlete already started the timer or ticked
   a set before importing, confirming **Yes** in chat replaces the started session automatically
   when they reopen **🏋️** — without requiring a manual **Start over** tap. Declining (**No**)
   or a failed import leaves their started session untouched.

---

## 3. How it works in a real week

### 3.1 Happy path

It is Tuesday 12 December, 18:00. The athlete opens **🏋️ Log today's gym**. Under **Export for
LLM** in `.foot` sits a full-width button, **Import from text** (`#import-text`).

1. The athlete taps **Import from text**. A bottom sheet (`#import-sheet`) opens with:
   - title **Import from text**,
   - note `"Paste a workout to replace Tue Dec 12's session. Stamind will read it in chat and ask
     before replacing."` (using `logic.formatDay(initialSession.d)`),
   - an editable `<textarea class="output prose" id="import-input">` with placeholder
     `"Paste a workout with sets and reps…"`, and
   - a primary button **Import** (`#import-send`), disabled while the box is empty or over
     Telegram's 4,096-byte `sendData` limit.
2. Telegram's bottom button (`MainButton`, **Finish**) hides while `#import-sheet` is open, as
   `syncMainButton` already does for the other sheets.
3. The athlete pastes the workout text. Live validation checks the UTF-8 byte length of the JSON
   payload against `MAX_LOG_BYTES` (4,096) and enables **Import**. If the payload exceeds 4,096
   bytes, **Import** stays disabled and `#import-error` explains:
   `"Too long for Telegram (4,312 of 4,096 bytes). Trim extra notes, or paste it straight in
   chat."`
4. The athlete taps **Import**. The page marks its saved state on the phone with
   `replaceOnNewRev: true` (§3.3) and calls `tg.sendData(...)` with the JSON payload (§4.1).
   Telegram closes the Mini App and delivers the data to the bot.
5. The bot validates the payload, sends Telegram's `typing` chat action (because the fast-model
   read takes a few seconds), and spawns `strength write -d 2026-12-12 -- <text>`.
6. `strength write` reads the exercises on the fast model, fills missing loads from the athlete's
   history, and sends the normal read-back confirmation in chat (`typed_session` queue kind).
7. The athlete taps **Yes**. `strength write` saves the imported exercises directly as Tuesday's
   new session version (tagged `workout_changes.kind = "tweak"` like any athlete-written change,
   with no week-planner call) and replies `"Done. Tuesday's gym session is the one you wrote."`
   under a fresh reply keyboard whose **🏋️** button now opens the new session.
8. The athlete taps **🏋️ Log today's gym**. The Gym Logger opens with the imported exercises.

### 3.2 Visibility rules

`#import-text` starts `hidden` in `miniapp/index.html` and is revealed in `wireTelegram()` only
when `inTelegram && !opened`:

- **Live gym session inside Telegram (`inTelegram && !opened`):** visible immediately. Unlike
  **Export for LLM**, it does not depend on encrypted bucket files (`storageFromHash`), because
  importing only needs `tg.sendData`.
- **Plain browser (`!inTelegram`):** stays hidden (a plain browser has no `sendData` channel,
  matching `DESIGN_calendar_signals.md §3.1`).
- **Past log opened from the calendar (`opened !== null`, `#s=…&l=…`):** stays hidden both while
  locked and after tapping **✏️ Edit** (matching `#export-llm` in `DESIGN_gym_llm_export.md
  §3.1`).

### 3.3 Already-started sessions (`replaceOnNewRev`)

Normally, `keepsSaved(saved, session)` in `miniapp/logic.js` keeps a saved day once
`saved.startedAt !== null` or any set is ticked, even when the **🏋️** button carries a newer
session version (`DESIGN_gym_logger.md §1`). That protects an in-progress workout from being
wiped by a background `workout adapt`, and keeps a finished log editable in the changing room.

When the athlete explicitly imports a replacement workout after starting the timer or ticking a
set, we want the opposite on **Yes** (load the new session automatically, avoiding any
old-vs-new revision mismatch) while still protecting their started session on **No**:

1. When `#import-sheet` opens and `state.startedAt !== null || logic.doneSetCount(state) > 0`,
   `#import-hint` shows a one-line warning above the note:
   `"Confirming in chat will replace your started session when you reopen the gym logger."`
   When nothing has started yet, `#import-hint` stays hidden.
2. When the athlete taps **Import** (`sendImport`), the page writes
   `logic.markPendingImport(state)` — a copy of `state` with `replaceOnNewRev: true` — straight
   to phone storage (`store.set(storeKey, ...)`) right before calling `tg.sendData(...)`,
   following the same synchronous write-before-`sendData` order `onFinish` already uses.
   In-memory `state` is never mutated with `replaceOnNewRev`, so the flag can never enter the
   Undo `history`.
3. `keepsSaved(saved, session)` returns `false` when `saved.replaceOnNewRev && saved.r !==
   session.r`:
   - **Confirmed (**Yes** in chat):** the bot writes a new session version (`session.r !==
     saved.r`). Reopening **🏋️** sees `keepsSaved === false`, drops the old state and Undo
     history, and loads the imported session fresh.
   - **Declined (**No** in chat) or failed/refused import:** the session version does not change
     (`session.r === saved.r`). Reopening **🏋️** sees `keepsSaved === true`, keeps the timer
     and ticked sets untouched, and `restore()` strips the flag via
     `logic.clearPendingImport(parsed)`. `start()` then calls `persist()`, writing the clean
     state back to storage so any later background adaptation still respects the started session.
   - **Thrown `sendData` error or closed sheet after a dropped send:** `catch` in `sendImport()`
     and `closeImport()` call `persist()`, overwriting storage with the clean in-memory `state`
     (no `replaceOnNewRev`).

`STATE_VERSION` stays `4` and `PAYLOAD_VERSION` stays `2`: saved states without `replaceOnNewRev`
read it as falsy, so deploying the page never discards any in-progress session on the phone.

---

## 4. The way back: `sendData` → bot → `strength write`

### 4.1 Payload contract

Top-level key: `IMPORT_REQUEST = "gym_import"`, defined in both `stamind/strength/logger.py` and
`miniapp/logic.js` and pinned together by a sync test in `tests/test_miniapp.py` (the same
pattern `tests/test_calendar.py` uses for `DAY_REQUEST` and `SIGNAL_REQUEST`).

```json
{
  "gym_import": {
    "d": "2026-12-12",
    "text": "Belt squat 1x8 @ 80, 3x5 @ 140\nBench press 4x7 @ 65"
  }
}
```

- `d`: `initialSession.d`, the ISO date (`YYYY-MM-DD`) of the scheduled gym session the logger
  opened on.
- `text`: trimmed workout text from `#import-input`.

### 4.2 Validation and argv construction

`stamind/strength/logger.py::import_action(data: str) -> Optional[List[str]]` parses and
validates the message (mirroring `calendar_page.signal_action`):

- If `data` is not valid JSON or not a dict with exact key set `{"gym_import"}`, return `None`
  (so ordinary gym logs fall through to `_ingest_gym_log` unchanged).
- Otherwise, `data` is a `gym_import` message and must never reach `_ingest_gym_log`. Any
  validation failure raises `ValueError`:
  - `body` must be a `dict`.
  - `d` must be a strict `YYYY-MM-DD` string (`isinstance(raw_day, str)`, `len(raw_day) == 10`,
    and `date_type.fromisoformat(raw_day).isoformat() == raw_day`, rejecting basic ISO forms such
    as `20261212` and ISO week dates such as `2026-W50-6`).
  - `text` must be a `str`, contain no NUL byte (`"\x00"` would raise `ValueError` inside
    `asyncio.create_subprocess_exec`), and be non-empty after `.strip()`.
- Returns `["strength", "write", "-d", day, "--", raw_text.strip()]`. Placing `--` before the
  text guarantees a bulleted paste starting with `-` is never parsed as an argparse option.

### 4.3 Bot dispatch

In `stamind/chat/messages.py::on_web_app_data`, right after `calendar_page.signal_action(data)`
and before `self._ingest_gym_log(chat.id, data)`:

1. Call `logger.import_action(data)`.
2. On `ValueError`: log `"invalid gym_import payload"`, reply `"Could not read that workout — try
   again from the gym logger."` via `_send_keyed`, and return without writing a gym log.
3. If an `argv` list is returned: log `f"gym import: {import_argv[3]}"`, call
   `await context.bot.send_chat_action(chat_id=chat.id, action="typing")`, and call
   `await self._start_command(chat.id, import_argv)`.

The existing allowlist check and `self.sessions.get(chat.id)` busy check at the top of
`on_web_app_data` already guard this path. `stamind/strength/logger.py` imports no Telegram,
database, or OpenRouter code (and `stamind/chat/app.py` already imports it), so
`tests/test_layering.py` stays green.

### 4.4 `strength write -d DATE`

In `stamind/cli/strength.py`:

- Add `-d` / `--date` (`type=parse_single_date`, `default=None`, `metavar="DATE"`) to `strength
  write`, with `.dashless = False` (matching `-y`/`--yes` right beside it so bare words `"d"` or
  `"date"` in unquoted session text are never rewritten into `--date` by
  `translate_dashless_argv`).
- Pass `date=args.date` into `strength_write.write_session(...)`.
- Add `"strength write"` to `TestSelectorVocabularyInvariants.SINGLE_DAY` in
  `tests/test_cli_selectors.py`.

In `stamind/cli/strength_write.py`:

- Add `date: Optional[str] = None` to `write_session`.
- Extract the day-eligibility check (`day < today`, `_strength_workout(day) is None`,
  `_session_done(day)`) into a helper `_eligible_workout(day, today, text)` returning the live
  workout or `None` (calling `_nothing_written` on refusal, passing `day=day` only when
  `day >= today` so a past-day hand-off question is not immediately closed as stale by
  `hand_off._session_over`).
- When `date is not None`:
  1. Call `_eligible_workout(date, today, text)` **before** `_read_message`. If the gym button
     was stale (`date < today`), the day no longer has a gym session, or today's session is
     already logged (`_session_done(date)`), refuse immediately without making an LLM call.
  2. Call `_read_message(text, today, llm_model)`. On failure or when no complete exercise line
     was read, call `_nothing_written(..., text, day=date)` and return.
  3. Set `day = date`, ignoring `data.get("date")` so an external LLM's prose (such as `"Here is
     your session for today:"` on Thursday's logger) can never retarget the wrong day or trigger
     `"I could not read the day …"`.
- When `date is None` (chat paste and terminal runs without `-d`), behavior is unchanged.

---

## 5. Where things live

- `miniapp/index.html` — `#import-text` button (`hidden`) under `#export-llm` in `.foot`, and
  `#import-sheet` bottom sheet after `#output-sheet`.
- `miniapp/style.css` — add `.wide:disabled` to the disabled-button opacity rule; add
  `#import-error { margin: 0 0 8px; }`.
- `miniapp/logic.js` — `IMPORT_REQUEST`, `importPayload`, `markPendingImport`,
  `clearPendingImport`, and the `replaceOnNewRev` check in `keepsSaved`.
- `miniapp/app.js` — `ui` bindings, reveal `#import-text` in `wireTelegram()` when `!opened`,
  add `!ui.importSheet.hidden` to `syncMainButton()`, strip `replaceOnNewRev` in `restore()`,
  and `openImport` / `closeImport` / `refreshImport` / `sendImport`.
- `stamind/strength/logger.py` — `IMPORT_REQUEST` and `import_action`.
- `stamind/chat/messages.py` — import `logger` and handle `logger.import_action(data)` in
  `on_web_app_data`.
- `stamind/cli/strength.py` — `-d/--date` (`.dashless = False`) on `strength write`, forwarded
  to `write_session`.
- `stamind/cli/strength_write.py` — `date: Optional[str] = None` parameter on `write_session`,
  pre-LLM eligibility check when `date` is set, and pinning `day = date`.
- `docs/ARCHITECTURE.md` (§2, §7 `strength write`, §16, §17), `designs/DESIGN_gym_logger.md`
  (§1, §6), and `designs/DESIGN_typed_strength_session.md` (§6, §8) — record the Gym Logger
  import path, `gym_import`, and `strength write -d`.

---

## 6. Tests

- `tests/test_cli_selectors.py`:
  - Add `"strength write"` to `SINGLE_DAY`.
- `tests/test_miniapp.py`:
  - Sync guard asserting `IMPORT_REQUEST` in `miniapp/logic.js` equals `logger.IMPORT_REQUEST`.
- `tests/test_strength_write.py`:
  - `logger.import_action`: valid payload returns `["strength", "write", "-d", day, "--", text]`
    with trimmed text; ordinary gym logs, `calendar_day`, `calendar_signal`, and non-JSON strings
    return `None`; non-dict body, invalid/non-canonical dates (`"20261212"`, `"2026-W50-6"`,
    `"2026-02-30"`, missing), empty/whitespace/non-string text, and NUL bytes raise `ValueError`.
  - `strength write -d DATE`: overrides a different or invalid `"date"` returned by the model;
    refuses past dates, days with no gym session, and already-completed sessions **without**
    calling `capture_call`; keeps bare `"d"` and `"date"` words in unquoted text untouched
    (`.dashless = False`); passes `day=date` to `queue_hand_off` when no lines are read.
- `tests/test_chat_handlers.py`:
  - `on_web_app_data` dispatches `gym_import` to `["strength", "write", "-d", ..., "--", ...]`,
    sends the `typing` chat action, and writes no gym log.
  - Malformed `gym_import` replies with the error under a fresh keyboard and writes no gym log.
- `miniapp/tests/logic.test.mjs`:
  - `importPayload`: empty/whitespace text (`ok: false`), valid text trimmed (`ok: true`), exact
    4,096-byte boundary (`ok: true`), 4,097-byte and multi-byte UTF-8 overflow (`ok: false`).
  - `keepsSaved` with `markPendingImport` / `clearPendingImport`: returns `false` on a newer
    revision when marked, returns `true` on the same revision when marked, and returns `true` on
    a newer revision once cleared.
- `miniapp/tests/sendData.test.mjs` (Playwright, 390×844 viewport):
  - `#import-text` is visible inside Telegram on a live session without bucket files, hidden in a
    plain browser (`!inTelegram`), and hidden on a past log opened from the calendar (both locked
    and unlocked after **✏️ Edit**).
  - Tapping `#import-text` opens `#import-sheet`, hides Telegram's `MainButton`, keeps **Import**
    disabled while empty, shows `#import-error` and keeps **Import** disabled past 4,096 bytes,
    enables **Import** on valid text, sends `{"gym_import": {"d": ..., "text": ...}}` via
    `tg.sendData`, and restores `MainButton` on close.
  - Started session round-trip: after ticking a set, opening `#import-sheet` shows `#import-hint`
    (hidden before starting); tapping **Import** then reopening on the **same** revision keeps
    the ticked set and clears `replaceOnNewRev` (verified by then opening a newer revision and
    confirming the ticked set is still kept); tapping **Import** again then reopening on a
    **newer** revision automatically loads the new session with zero sets ticked.

---

## 7. Not handled

- **Calendar Mini App day sheet.** Scoped to the Gym Logger; upcoming days not on the **🏋️**
  button can still be pasted into chat with the day named.
- **Declining an import and running `workout adapt` before reopening the logger.** If the athlete
  starts logging, taps **Import**, taps **No** in chat, does not reopen the Gym Logger, and an
  adaptation writes a new revision in between, `replaceOnNewRev` is still set so the adapted
  revision replaces the started state. Unlikely in a real week.
- **No `sendData` retry watchdog.** Unlike a finished gym log, the pasted text stays in the text
  box and on the clipboard (matching `DESIGN_calendar_signals.md §8`).
- **No payload compression.** Plain JSON holds ~4,000 bytes (~650 words), well past any normal
  workout; oversized pastes get an inline error pointing to trimming notes or pasting in chat.
- **No separate wording in `strength write`.** Both chat paste and Gym Logger import run one
  command and one read-back flow (including the `"No"` reply and the `"Shall I pass it to your
  coach?"` fallback on unreadable text).
- **Deploy order.** Pushing `miniapp/` publishes GitHub Pages immediately; pull and restart both
  bots on `vm` right away so an older bot never routes `gym_import` to `strength_ingest`.
