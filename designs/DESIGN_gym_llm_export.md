# Design: Export Scheduled Gym Session for LLM Brainstorming

**Status:** Draft · **Date:** 2026-12-11 · **Branch:** `gym-llm-export`

An export view in both the Gym Logger and Calendar Telegram Mini Apps that formats a scheduled
strength session — together with its brief, training context, injuries, and preferences — as a
ready-to-paste prompt for an external LLM when visiting a gym where some equipment is missing.
Builds on `DESIGN_gym_logger.md`, `DESIGN_calendar_miniapp.md`, and `DESIGN_miniapp_storage.md`.

---

## 1. The problem

It is Tuesday. The athlete is travelling and walks into a new gym where there is no belt squat
machine and the seated cable row is out of order. They want to paste the scheduled session into
an external LLM (ChatGPT, Claude, Gemini) to brainstorm substitutions that preserve the
training stimulus and respect their injuries and preferences.

Today, neither Mini App gives a clean way to do this:

- The Gym Logger (`miniapp/index.html`) has **Export to Markdown** (`miniapp/markdown.js`),
  which is built for the athlete's personal training notes (`DESIGN_gym_logger.md §1`). It
  copies straight to the clipboard with no selectable text box, drops the rep range (printing
  only the single initialised rep count), omits the session brief, per-exercise cues, optional
  marks, mesocycle aim, goals, constraints, injuries, and preferences, and switches to ticked
  sets only once a set is ticked.
- The Calendar (`miniapp/calendar.html`) shows a day's planned sessions as non-exportable
  paragraphs inside `#day-sheet` alongside every other sport on that day, with no copy button,
  no selectable text box, and no injury or preference context.

---

## 2. Requirements

These decisions are settled with the author:

1. **Both surfaces:** show the export in both the Gym Logger Mini App (`miniapp/index.html`,
   covering the session opened from the chat's gym button) and the Calendar Mini App day sheet
   (`miniapp/calendar.html`, covering any upcoming scheduled gym day).
2. **Two copy actions in one view:** a **Copy all** button that copies the whole prompt at
   once, and a read-only selectable **text box** (`<textarea readonly>`) where the athlete can
   highlight and copy only a part of the text (for example, two exercises and their notes).
3. **Keep Export to Markdown untouched:** in the Gym Logger, add a separate button
   (**Export for LLM**) next to **Export to Markdown**, leaving **Export to Markdown** unchanged
   for personal training notes.
4. **Prompt contents:** include all four of:
   - a short framing prompt at the top so pasting the whole text works as a ready-to-send
     prompt;
   - the scheduled session: date, title, duration, session brief, prescribed exercises with
     full rep ranges, loads (or bodyweight), units (`s`/`m`), `/side`, warm-up labels,
     `(optional)` marks, per-exercise cues, and full session notes;
   - training context: upcoming goal, covering mesocycle with its `strength_aim`, deload dates
     when active, mesocycle focus (`summary` falling back to `focus`), and active constraints on
     that day;
   - chronic injuries and preferences from `user_profile` in `config.yaml`.
   Recent working loads from the lift history (`strength` file) are deliberately omitted.

---

## 3. How it works in a real week

### 3.1 In the Gym Logger

It is Tuesday 18:00. The athlete opens **🏋️ Log today's gym** (`miniapp/index.html`). Under
**Export to Markdown** in `.foot` sits a second full-width button, **Export for LLM**.

Tapping **Export for LLM** opens the existing `#output-sheet` bottom sheet with:
- title **Export for LLM**,
- note `"Tap Copy all, or select part of the text below."`,
- `#output-text` (`<textarea readonly>`) in prose styling (proportional font, natural wrapping,
  capped at `42vh`–`48vh` so the button underneath stays in reach without scrolling), filled with
  the scheduled session prompt, and
- `#output-copy` labelled **Copy all**.

Telegram's bottom button (`MainButton`) hides while `#output-sheet` is open, as `syncMainButton`
already does. The page never auto-selects `#output-text` on open or focus, so the athlete can
either tap **Copy all** at once or long-press inside the box to select a subset without fighting
an automatic full-text selection.

Even if the athlete has already ticked a warm-up set or edited a card, **Export for LLM** always
exports the **scheduled** session (matching the calendar), never only ticked sets.

When the Gym Logger opens a **past log** from the calendar (`opened` is non-null, `#s=…&l=…`,
`DESIGN_gym_logger.md §8`), **Export for LLM** is hidden (`ui.exportLlm.hidden = true` in
`showOpened()`), because that page shows a completed log rather than a scheduled session.

### 3.2 In the Calendar

It is Monday evening. The athlete wants to plan ahead for Thursday's gym session, which is not
the single nearest gym day. They open **🗓 Calendar** (`miniapp/calendar.html`) and tap
Thursday. Once Thursday's month file has arrived, a full-width button **📋 Export gym for LLM**
appears at the bottom of `#day-sheet` (or **📋 Export: \<title\>** per session if a day ever
holds more than one scheduled gym session).

Because copying text needs no `sendData` channel to the bot, this button shows both inside
Telegram and in a plain browser. Past calendar days (`day.date < today`) never carry an export
and never show the button.

Tapping **📋 Export gym for LLM** switches `#day-sheet` in place (following `openSignalForm` in
`miniapp/calendar.js`):
- `openDay = null` so a background `loadMonth()` refresh cannot wipe the box while the athlete
  is selecting text;
- `#sheet-back` (`‹`) becomes visible and returns to `openSheet(iso)`;
- `#sheet-title` reads `Export for LLM · 4 Jan`;
- `#sheet-body` renders the note `"Tap Copy all, or select part of the text below."`, a tall
  read-only `<textarea class="export-text" readonly>` with the prompt, and a `.full-day`
  **Copy all** button.

### 3.3 Copying reliably on a phone

Both pages use the same copy sequence on **Copy all**:
1. If `navigator.clipboard.writeText` is available, call it with the textarea's value and flash
   the button label to **Copied ✓** for 2 seconds.
2. If `navigator.clipboard.writeText` is missing or rejects (some Telegram mobile WebViews block
   the async clipboard API), focus and select the textarea and try `document.execCommand("copy")`.
   On `true`, flash **Copied ✓** for 2 seconds.
3. If both fail, leave the whole textarea selected and set the button label to **Select and
   copy** so the athlete can tap the phone's own Copy menu.

In `miniapp/app.js`, `copyOutput` keeps its existing behaviour for the raw JSON log (whose
button still reads **Copy**), with the same `execCommand("copy")` fallback added.

---

## 4. Prompt format

The prompt is plain Markdown emitted without hard line wraps inside prose paragraphs so it wraps
cleanly on a 390 px screen and pastes cleanly into any LLM. Empty sections and empty bullets are
omitted.

### 4.1 Framing paragraph

```text
I am in a new gym and some equipment for this scheduled strength session may not be available.
Suggest substitutions that keep the same training stimulus, respect my injuries and preferences,
and fit the session's role in my plan.
```
(Emitted as one unwrapped paragraph.)

### 4.2 `## Session`

- Header line: `<YYYY-MM-DD> (<Weekday>) — <title>` plus ` (<duration_minutes> min)` when
  `duration_minutes` is present and truthy.
- `### Brief` (omitted when empty): `prescription.brief_of(workout["description"])`, stripping a
  leading `[Title]` bracket line (`prescription.title_line(...)`) when present so the title is
  not printed twice.
- `### Exercises`: one bullet per contiguous exercise run (`prescription.runs(rows)`):
  - Exercise name: `capitalized(vocabulary.words(key))` (no body-region emoji), e.g.
    `Squat: belt squat`, `Pull up`, or for a chain `Kettlebell: swing → Squat: goblet squat`.
  - Each row in the run: `<sets>×<reps><unit><side>` where `<reps>` is `<lo>–<hi>` when
    `reps_low != reps_high` else `<lo>`, `<unit>` is `s` or `m` when set, and `<side>` is
    `/side` when `vocabulary.side_mark(key)` is non-empty. Followed by ` @ <kg> kg` when
    `load_kg is not None` else ` (bodyweight)`. Followed by ` (warm-up)` when `load_kg is not
    None` and another row of the same exercise in the session has a strictly heavier `load_kg`
    (the exact same warm-up rule as `miniapp/logic.js::isWarmup`).
  - Trailing ` (optional)` when `key in prescription.optional_exercises(rows)`.
  - Trailing ` — <cue>` when `prescription.run_cue(run)` is non-empty.
  - Examples:
    - `- Squat: belt squat — 1×5 @ 120 kg (warm-up), 3×4–6 @ 140 kg — 2–3 RIR; bar speed slows`
    - `- Pull up — 3×6–8 (bodyweight)`
    - `- Squat: body weight wall squat — 2×30–45s (bodyweight) — hard burn; ~90°`
    - `- Row: face pull — 2×12–15 @ 20 kg (optional)`
- `### Session notes` (omitted when both are empty):
  - `prescription.notes_of(workout)` — the untrimmed text below the exercise lines in
    `workout["description"]`.
  - If `workout.get("athlete_notes")` is non-empty, each note follows on its own line as
    `Athlete note: <text>`.

### 4.3 `## Training context`

Omitted as a whole when none of the bullets below apply. Every date is written as an exact ISO
date (`YYYY-MM-DD`), never as relative wording (`"in 5 days"`), so future month files keep a
stable fingerprint in `page_files` (`DESIGN_miniapp_storage.md §6`).

- **Goal:** nearest non-archived goal on or after the session's date (`next_goal(goals,
  day_date)`): `- Goal: <title> (<target_date>)`, plus `, training horizon` when
  `goal.get("date_type") == "horizon"`.
- **Mesocycle:** covering mesocycle (`start_date <= day_date <= end_date`):
  - `- Mesocycle: <name> (<start_date> to <end_date>) — strength aim: <aim>` where `aim` is
    `mesocycle.get("strength_aim") or "build"`.
  - If `deload_start` is set and `str(deload_start) <= day_date`:
    `- Deload week: <deload_start> to <end_date>`.
  - Focus: `summary.strip() or focus.strip()`, when non-empty:
    `- Mesocycle focus: <text>`.
- **Active constraints on this day:** when `constraints` is non-empty, one bullet per
  constraint: `- Constraint: <title>` (plus ` — <description>` when non-empty).

### 4.4 `## Injuries & preferences`

Omitted as a whole when both fields are empty. Reads `chronic_injuries` and `preferences` from
`profile` (`config.user_profile`). Each accepts either a string or a list of strings (joined
with `", "`, matching `coach/formatting.py::chronic_injuries_text` and `preferences_text`
without importing `stamind.coach`, so `tests/test_layering.py` stays intact):

- `- Chronic injuries: <text>` (when non-empty)
- `- Preferences: <text>` (when non-empty)

---

## 5. Data delivery & fallback

### 5.1 Month files (`calendar/YYYY-MM`)

The Telegram reply keyboard is already near Telegram's 9.9 KB limit (`DESIGN_miniapp_storage.md
§8`), so the full LLM export must not be added to `#z=` or `#c=`. Instead it travels inside the
encrypted month files (`calendar/YYYY-MM`) that `page_files/sync.py` already builds after every
command and that both Mini Apps already know how to fetch and decrypt.

In `stamind/cli/render/calendar_page.py::month_files(cal, profile=None)`:
- Add optional `profile: Optional[Dict[str, Any]] = None` (matching `plan_page.plan_file`'s
  `docs=None` pattern so unit tests calling `month_files(cal)` never read the operator's live
  `config.yaml`).
- For each day in `cal.days` with `day.date >= cal.today`, call
  `prescription.day_llm_exports([r["planned"] for r in day.results], day.date,
  goals=cal.goals, mesocycles=cal.mesocycles, constraints=day.constraints, profile=profile)`.
- Each entry in the returned list corresponds to one live `strength_training` workout with
  non-empty `prescribed_sets` (matching `chat/keyboards.py::gym_button`'s predicate):
  ```json
  {"r": 1160, "t": "Full Body A: Quad + Horizontal Upper (Build Week 1)", "text": "..."}
  ```
- When the list is non-empty, store `entry["llm"] = exports` on that day in the month file.
- `stamind/page_files/sync.py::build()` passes `config.user_profile` to
  `calendar_page.month_files(months_cal, config.user_profile)`.

Because each month file is zlib-compressed (level 9) before AES-GCM encryption, repeating the
framing sentence and profile lines across ~8 gym days in one month adds negligible size.
`VERSION` stays `1` on calendar files and `2` on gym logger payloads, so deploying `miniapp/`
before `vm` pulls (or `vm` before Pages finishes) breaks nothing in either direction.

### 5.2 Gym Logger fetch & offline fallback

The gym button's address already carries `&k=…&b=…&f=…` (`stamind/chat/app.py::_gym_button`,
`DESIGN_strength_progress.md §8`). On startup in `miniapp/app.js::start()`, alongside
`loadLifts()`, a non-blocking `loadMonthExport(session)` downloads `calendar/<session.d[:7]>`
via `storage.fetchFile` (skipped when `opened` is set or when the hash has no bucket params).

When the athlete taps **Export for LLM**:
1. Look up `monthExport`: in the loaded month file's `days[initialSession.d].llm`, find the
   entry whose `r === initialSession.r`.
2. If found, show its full `text` (brief, exercises, untrimmed notes, training context, injuries,
   and preferences).
3. Otherwise (no bucket configured, offline, demo URL, month file still in flight, or stale gym
   button whose revision `r` differs from the month file's), call `toLlmPrompt(initialSession,
   catalog)` in `miniapp/markdown.js`. That produces the framing paragraph + `## Session` +
   `### Exercises` (preserving full `lo–hi` rep ranges, warm-ups, loads/bodyweight, units,
   `/side`, `(optional)`, and cues) + `### Session notes` (`initialSession.notes`).
4. If the sheet is open showing the local fallback when `loadMonthExport` resolves with a
   matching `r` entry, and the athlete has not focused `#output-text`, update `#output-text` in
   place with the full text.

---

## 6. Where things live

- `stamind/strength/prescription.py` — `notes_of(workout)`, `llm_export(...)`, and
  `day_llm_exports(...)` (stays around 230 lines; no import of `stamind.coach`).
- `stamind/strength/logger.py` — `_notes(workout)` delegates to
  `prescription.notes_of(workout)[:NOTES_LIMIT]`.
- `stamind/cli/render/calendar_page.py` — optional `profile=None` on `month_files()`, attach
  `entry["llm"]` for `day.date >= cal.today` (~6 lines added; stays under 500 lines).
- `stamind/page_files/sync.py` — pass `config.user_profile` into `calendar_page.month_files`.
- `miniapp/markdown.js` — `LLM_PROMPT_HEADER` and `toLlmPrompt(session, catalog)` (pure,
  DOM-free, brings file from 72 to ~140 lines).
- `miniapp/index.html` — `#export-llm` button under `#export-md` in `.foot`.
- `miniapp/app.js` — hide `#export-llm` on opened past logs, `loadMonthExport()`,
  `exportForLlm()`, prose mode on `#output-sheet`, and `execCommand("copy")` fallback in
  `copyOutput()`.
- `miniapp/style.css` — `.output.prose` styling (proportional font, `42vh` height).
- `miniapp/calendar_logic.js` — `gymExportsFor(snapshot, iso)` and `exportButtonLabel(entry,
  count)`.
- `miniapp/calendar.js` — render export button(s) on `#day-sheet` and `openExportSheet(iso,
  entry)` in place with `‹` Back, `.export-text` textarea, and **Copy all**.
- `miniapp/calendar.css` — `.export-text` styling matching `.output.prose`.
- `docs/ARCHITECTURE.md` (§2, §16, §17), `designs/DESIGN_gym_logger.md` (§1),
  `designs/DESIGN_calendar_miniapp.md`, and `designs/DESIGN_miniapp_storage.md` (§4) — record
  `day.llm` and the two export entry points.

---

## 7. Tests

- `tests/test_strength.py`:
  - `notes_of` returns untrimmed session notes below the exercise lines and `""` when none.
  - `llm_export` formats framing prompt, date/weekday/title/duration, brief with `[Title]`
    stripped, warm-up + working sets, rep ranges vs fixed reps, bodyweight, `s`/`m` units,
    `/side`, chains, `(optional)`, cues, untrimmed notes, athlete notes, goal (event and
    horizon), mesocycle + `strength_aim` + deload + summary/focus fallback, active constraints,
    chronic injuries & preferences (both string and list), and omits empty sections.
  - `day_llm_exports` selects only `strength_training` workouts with `prescribed_sets` and
    resolves the covering mesocycle and nearest goal on or after `day_date`.
- `tests/test_calendar.py`:
  - `month_files(cal, profile=...)` attaches `day["llm"]` only for `day.date >= cal.today`
    when a strength session has `prescribed_sets`; past days, non-strength days, and strength
    sessions without `prescribed_sets` omit `llm`.
- `tests/test_page_files.py`:
  - `sync.build()` passes `config.user_profile` into `month_files()` so published future month
    files carry injuries and preferences and keep stable fingerprints across unchanged runs.
- `tests/test_layering.py`:
  - Existing layering tests pass unchanged (`stamind_web` still imports no `stamind.coach`).
- `miniapp/tests/markdown.test.mjs`:
  - `toLlmPrompt` formats framing prompt, date/weekday/title, full `lo–hi` rep ranges,
    warm-ups, bodyweight, `s`/`m` units, `/side`, chains, `(optional)`, cues, and notes;
    untouched by ticked sets or card edits (takes `initialSession`).
- `miniapp/tests/calendar.test.mjs`:
  - `gymExportsFor` returns `[]` when absent and the array when present; `exportButtonLabel`
    uses `"📋 Export gym for LLM"` for 1 session and `"📋 Export: <title>"` for multiple.
- `miniapp/tests/sendData.test.mjs` (Playwright, 390×844 viewport):
  - Gym Logger: tapping **Export for LLM** opens `#output-sheet` with a read-only textarea and
    **Copy all**, hides Telegram's `MainButton`, uses the bucket month file when loaded and
    falls back to `toLlmPrompt` offline, and hides **Export for LLM** on an opened past log.
  - Calendar: tapping **📋 Export gym for LLM** on an upcoming gym day switches `#day-sheet` in
    place with `‹` Back, read-only textarea, and **Copy all**; tapping `‹` returns to the day
    sheet; past days show no export button.

---

## 8. Not handled, not decided

- **Past or missed gym days on the calendar.** Days before `today` do not carry `day.llm`. If
  an athlete wants to perform yesterday's missed lift today, they can copy from the gym button
  if still active or ask the coach to move the session to today.
- **Calendar without published bucket files.** The calendar URL snapshot (`#c=`) holds no
  workout descriptions, so **📋 Export gym for LLM** appears only once the month file has
  arrived (the same rule as `"🏋️ Open the gym log"`, `DESIGN_gym_logger.md §8`).
- **Scheduled gym sessions beyond the calendar's 6-week window.** `calendar_page.window(today)`
  runs 6 weeks ahead; sessions further out have no month file and are typically not yet
  generated anyway.
- **Recent lift history in the prompt.** Settled as out of scope; the athlete can inspect
  recent lifts via the card's `🕘` sheet if they want a starting load for a swapped exercise.
- **Details page (`miniapp/details.html`).** Not changed; the Gym Logger and Calendar cover
  both today's session and every scheduled gym day ahead.
