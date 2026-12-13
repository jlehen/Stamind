# Design: Import a Gym Workout from Text in the Gym Logger

**Status:** Implemented · **Date:** 2026-12-12 · **Branch:** `gym-import`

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
- If the athlete had already tapped **Start** or ticked a set, the Gym Logger's saved-state rule
  (`keepsSaved` in `miniapp/logic.js`) keeps the old cards over the new session when they reopen
  it, and says nothing. The athlete does not know that **Start over** would load the new one.
  Finishing the old cards leaves calendar adherence graded against the wrong exercises and hides
  the calendar's **🏋️ Open the gym log** button for that day (`DESIGN_gym_logger.md §8`). The
  same happens after any change to a started session: a chat paste, or a `workout adapt`.
- The prompt **Export for LLM** copies asks the external LLM to "suggest substitutions" and says
  nothing about how to answer. The LLM often answers with the swaps alone ("goblet squats instead
  of the belt squat, a chest-supported row instead of the seated row"). `strength write` replaces
  the whole session with what it reads, so a two-swap answer would turn a six-exercise session
  into two exercises.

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
4. **A started session is never replaced on its own:** when the page keeps a started session
   over a newer one, it shows one line saying the session changed and pointing at **Start over**.
   Undo brings the old cards back after **Start over**. The rule holds for every change to a
   started session, not only an import (§3.3).
5. **The export asks for the whole session:** the **Export for LLM** prompt asks the external
   LLM to answer with the whole session, kept exercises included, in lines `strength write`
   reads, with the session's date on top (§4.5).

---

## 3. How it works in a real week

### 3.1 Happy path

It is Tuesday 12 December, 18:00. The athlete opens **🏋️ Log today's gym**. Under **Export for
LLM** in `.foot` sits a full-width button, **Import from text** (`#import-text`).

1. The athlete taps **Import from text**. A bottom sheet (`#import-sheet`) opens with:
   - title **Import from text**,
   - note `"Paste the whole session for Tue Dec 12 (kept exercises included). Include sets and
     reps; kg, cues, and notes are optional. Stamind asks in chat before replacing."` (using
     `logic.formatDay(initialSession.d)`),
   - an editable `<textarea class="output prose" id="import-input">` with a four-line example
     placeholder showing a ramp, a cue, a bodyweight line, a timed optional line, and a session
     note, and
   - a primary button **Import** (`#import-send`), disabled while the box is empty or over
     Telegram's 4,096-byte `sendData` limit.
2. Telegram's bottom button (`MainButton`, **Finish**) hides while `#import-sheet` is open, as
   `syncMainButton` already does for the other sheets.
3. The athlete pastes the workout text. Live validation checks the UTF-8 byte length of the JSON
   payload against `MAX_LOG_BYTES` (4,096) and enables **Import**. If the payload exceeds 4,096
   bytes, **Import** stays disabled and `#import-error` explains:
   `"Too long for Telegram (4,312 of 4,096 bytes). Trim extra notes, or paste it straight in
   chat."`
4. The athlete taps **Import**. The page calls `tg.sendData(...)` with the JSON payload (§4.1).
   Telegram closes the Mini App and delivers the data to the bot.
5. The bot validates the payload, sends Telegram's `typing` chat action (because the fast-model
   read takes a few seconds), and spawns `strength write -d 2026-12-12 -- <text>`.
6. `strength write` reads the exercises on the fast model, fills missing loads from the athlete's
   history, and sends the normal read-back confirmation in chat (`typed_session` queue kind).
7. The athlete taps **Yes**. `strength write` saves the imported exercises directly as Tuesday's
   new session version (tagged `workout_changes.kind = "tweak"` like any athlete-written change,
   with no week-planner call) and replies `"Done. Tuesday's gym session is the one you wrote."`
   The bot then sends one line under a fresh reply keyboard whose **🏋️** button opens the new
   session (`_refresh_gym_button`, `DESIGN_gym_logger.md §6`).
8. The athlete taps **🏋️ Log today's gym**. The Gym Logger opens with the imported exercises.

### 3.2 Visibility rules

`#import-text` starts `hidden` in `miniapp/index.html` and is revealed in `wireTelegram()` only
when `nav.canSend && !opened`:

- **Live gym session inside a sending Telegram window (`nav.canSend && !opened`):** visible
  immediately (both from the **🏋️** button and from an upcoming day on the calendar). Unlike
  **Export for LLM**, it does not depend on encrypted bucket files (`storageFromHash`), because
  importing only needs `tg.sendData`.
- **Plain browser or read-only window (`!nav.canSend`, including `ro=1`):** stays hidden (no
  `sendData` channel, matching `DESIGN_calendar_signals.md §3.1` and `DESIGN_page_navigation.md
  §3.4`).
- **Past log opened from the calendar (`opened !== null`, `#s=…&l=…`):** stays hidden both while
  locked and after tapping **✏️ Edit** (matching `#export-llm` in `DESIGN_gym_llm_export.md
  §3.1`).

### 3.3 A session that changed after the athlete started it

It is Tuesday, 18:20. The athlete has ticked four sets of bench press. They reach the belt squat
and find the machine missing. They tap **Import from text**, paste the LLM's answer, tap
**Import**, and tap **Yes** in the chat. Then they tap **🏋️ Log today's gym** again.

The page keeps the four ticked sets, as it does today: a started state wins over a newer session
(`keepsSaved`, `DESIGN_gym_logger.md §1`). Under the header it now shows one line
(`#changed-note`):

`"Your session changed since you started. Start over loads the new one; Undo brings these cards
back."`

The athlete taps **Start over**, confirms, and gets the imported cards. They tick again on the new
cards the bench sets they already did. If they change their mind, Undo brings back the old cards,
and the line with them.

The line shows when all three hold:

- the page is on a live session, not a past log opened from the calendar (`!opened`);
- the cards are not finished (`state.finishedAt` is null), so the changing-room edit of a sent
  log (`DESIGN_gym_logger.md §1`) gets no line;
- the cards' revision differs from the button's (`state.r !== initialSession.r`).

**Start over** makes the two revisions equal, so the line goes. Undo brings the old revision back,
so the line comes back too.

The page cannot tell who changed the session, so the same line follows a chat paste or a
`workout adapt` that changed a started session. The athlete needs to know either way.

The line reads two values the page already holds and adds no field to the saved state.
`STATE_VERSION` stays `4` and `PAYLOAD_VERSION` stays `2`.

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
  - `d` goes through the module's own `_day` check, which the gym log's date already uses. It
    raises `LogError`, a `ValueError`, and returns the day as `YYYY-MM-DD`.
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
- When `date` is set, `day = date` and the model's `"date"` is not read: this replaces the
  `raw_date` block. An external LLM's prose (such as `"Here is your session for today:"` on
  Thursday's logger) can then never move the import to another day, nor bring `"I could not
  read the day …"`.
- Every check after it runs unchanged: no complete exercise line read, a day before today, no
  gym session that day, a session already done. Each refuses with its existing line and its
  existing `day=` handling.
- When `date is None` (chat paste and terminal runs without `-d`), behavior is unchanged.

### 4.5 The export asks for the whole session

`LLM_PROMPT_HEADER` in `stamind/strength/prescription.py` gains two sentences at its end, still
one unwrapped paragraph:

```text
I am in a new gym and some equipment for this scheduled strength session may not be available.
Suggest substitutions that keep the same training stimulus and fit the session's role in my
plan. Answer with the whole session as I should do it, the exercises I keep included: its date
on the first line, then one exercise per line, such as "Goblet squat 3x10 @ 24 kg". Put any
explanation after the session, and keep the whole reply under 4 KB.
```

The answer then holds three or more set counts and names its day, so a chat paste of it also
reaches `strength write` and the right day. The Calendar's **Export for LLM** shares the prompt
and gets the same sentences. The month files carry the new text from their next publish.
`tests/test_strength.py` checks the export starts with `LLM_PROMPT_HEADER`, so it stays green.

---

## 5. Where things live

- `miniapp/index.html` — `#import-text` button (`hidden`) under `#export-llm` in `.foot`,
  `#import-sheet` bottom sheet after `#output-sheet`, and `#changed-note`
  (`<p class="head-notes" hidden>`) beside `#head-notes`.
- `miniapp/style.css` — add `.wide:disabled` to the disabled-button opacity rule; add
  `#import-error { margin: 0 0 8px; }`.
- `miniapp/logic.js` — `IMPORT_REQUEST`, `importPayload`, and `sessionChanged(state, session)`
  (`!state.finishedAt && state.r !== session.r`).
- `miniapp/app.js` — `ui` bindings, reveal `#import-text` in `wireTelegram()` when `!opened`,
  add `!ui.importSheet.hidden` to `syncMainButton()`, show `#changed-note` in `render()` when
  `!opened && logic.sessionChanged(state, initialSession)`, and `openImport` / `closeImport` /
  `refreshImport` / `sendImport`.
- `stamind/strength/logger.py` — `IMPORT_REQUEST` and `import_action`.
- `stamind/chat/messages.py` — import `logger` and handle `logger.import_action(data)` in
  `on_web_app_data`.
- `stamind/cli/strength.py` — `-d/--date` (`.dashless = False`) on `strength write`, forwarded
  to `write_session`.
- `stamind/cli/strength_write.py` — `date: Optional[str] = None` parameter on `write_session`,
  taking the place of the model's date when set.
- `stamind/strength/prescription.py` — `LLM_PROMPT_HEADER` asks for the whole session (§4.5).
- `docs/ARCHITECTURE.md` (§2, §7 `strength write`, §16, §17), `designs/DESIGN_gym_logger.md`
  (§1 the changed-session line, §6), `designs/DESIGN_typed_strength_session.md` (§6, §8), and
  `designs/DESIGN_gym_llm_export.md` (§4.1) — record the Gym Logger import path, `gym_import`,
  `strength write -d`, the changed-session line, and the new export sentences.

---

## 6. Tests

- `tests/test_cli_selectors.py`:
  - Add `"strength write"` to `SINGLE_DAY`.
- `tests/test_miniapp.py`:
  - Sync guard asserting `IMPORT_REQUEST` in `miniapp/logic.js` equals `logger.IMPORT_REQUEST`.
- `tests/test_strength_write.py`:
  - `logger.import_action`: valid payload returns `["strength", "write", "-d", day, "--", text]`
    with trimmed text; ordinary gym logs, `calendar_day`, `calendar_signal`, and non-JSON strings
    return `None`; non-dict body, invalid dates (`"2026-02-30"`, `"tomorrow"`, missing),
    empty/whitespace/non-string text, and NUL bytes raise `ValueError`.
  - `strength write -d DATE`: overrides a different or invalid `"date"` returned by the model;
    refuses past dates, days with no gym session, and already-completed sessions; keeps bare
    `"d"` and `"date"` words in unquoted text untouched (`.dashless = False`).
- `tests/test_chat_handlers.py`:
  - `on_web_app_data` dispatches `gym_import` to `["strength", "write", "-d", ..., "--", ...]`,
    sends the `typing` chat action, and writes no gym log.
  - Malformed `gym_import` replies with the error under a fresh keyboard and writes no gym log.
- `miniapp/tests/logic.test.mjs`:
  - `importPayload`: empty/whitespace text (`ok: false`), valid text trimmed (`ok: true`), exact
    4,096-byte boundary (`ok: true`), 4,097-byte and multi-byte UTF-8 overflow (`ok: false`).
  - `sessionChanged`: `false` on the same revision, `true` on another revision, `false` once
    the cards are finished.
- `miniapp/tests/sendData.test.mjs` (Playwright, 390×844 viewport):
  - `#import-text` is visible inside Telegram on a live session without bucket files, hidden in a
    plain browser (`!inTelegram`), and hidden on a past log opened from the calendar (both locked
    and unlocked after **✏️ Edit**).
  - Tapping `#import-text` opens `#import-sheet`, hides Telegram's `MainButton`, keeps **Import**
    disabled while empty, shows `#import-error` and keeps **Import** disabled past 4,096 bytes,
    enables **Import** on valid text, sends `{"gym_import": {"d": ..., "text": ...}}` via
    `tg.sendData`, and restores `MainButton` on close.
  - Changed session: after ticking a set, reopening on the same revision shows no
    `#changed-note`; reopening on a newer revision keeps the ticked set and shows it;
    **Start over** loads the new cards with zero sets ticked and hides it; Undo brings back the
    ticked set and the line.

---

## 7. Not handled

- **Calendar Mini App day sheet.** No import button sits directly on the day sheet, though any
  upcoming unlogged gym day can now open in the Gym Logger ("🏋️ Open the gym logger",
  `DESIGN_gym_logger.md §8`) and import from there, or be pasted into chat with the day named.
- **Ticked sets carried onto the new cards.** After **Start over**, the athlete ticks again on
  the new cards the sets they did on the old ones. Undo brings the old cards back whole.
- **An out-of-date button.** Yesterday's logger, reopened after midnight, spends one fast-model
  call before `strength write` refuses the past day.
- **An explanation pasted with the session.** `strength write` keeps what is not an exercise
  line as the session's notes, so the LLM's explanation can land there. The read-back shows it
  before the **Yes**.
- **No `sendData` retry watchdog.** Unlike a finished gym log, the pasted text stays in the text
  box and on the clipboard (matching `DESIGN_calendar_signals.md §8`).
- **No payload compression.** Plain JSON holds ~4,000 bytes (~650 words), well past any normal
  workout; oversized pastes get an inline error pointing to trimming notes or pasting in chat.
- **No separate wording in `strength write`.** Both chat paste and Gym Logger import run one
  command and one read-back flow (including the `"No"` reply and the `"Shall I pass it to your
  coach?"` fallback on unreadable text).
- **Deploy order.** Pushing `miniapp/` publishes GitHub Pages immediately; pull and restart both
  bots on `vm` right away so an older bot never routes `gym_import` to `strength_ingest`.

---

## 8. Choices made for the athlete

None of these is ruled yet.

1. The import goes to the opened session's day even when the pasted text names another day
   (§4.4). The alternative is to follow the text's day, as a chat paste does.
2. The button shows inside Telegram on a live session without the bucket files, and hides on a
   past log opened from the calendar, locked or after **✏️ Edit** (§3.2).
3. The button stays after **Finish**. An import then gets `strength write`'s "already done"
   refusal. The alternative is to hide the button once the session is finished.
4. The sheet's words (§3.1): the note `"Paste the whole session for Tue Dec 12 (kept exercises
   included). Include sets and reps; kg, cues, and notes are optional. Stamind asks in chat
   before replacing."`, the four-line example placeholder, and the too-long line `"Too long for
   Telegram (4,312 of 4,096 bytes). Trim extra notes, or paste it straight in chat."`
5. The bot's line for a broken import message: `"Could not read that workout — try again from
   the gym logger."` (§4.3).
6. The changed-session line's words, and that it hides once the cards are finished (§3.3).
7. The export's two new sentences (§4.5), and that the Calendar's **Export for LLM** gets them
   too, since both share one prompt.
