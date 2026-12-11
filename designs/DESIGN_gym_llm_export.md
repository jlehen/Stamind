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
**Export to Markdown** in `.foot` sits a second full-width button, **Export for LLM**
(`#export-llm`). Like `#order` and `#add-exercise`, `#export-llm` starts `hidden` in HTML so it
cannot be tapped before `exercises.json` (the exercise catalog) arrives; `render()` sets
`ui.exportLlm.hidden = Boolean(opened)`. That keeps it hidden on a **past log** opened from the
calendar (`opened` is non-null, `#s=…&l=…`, `DESIGN_gym_logger.md §8`), whether locked or
unlocked after **✏️ Edit**.

Tapping **Export for LLM** opens the existing `#output-sheet` bottom sheet with:
- title **Export for LLM**,
- note `"Tap Copy all, or select part of the text below."`,
- `#output-text` (`<textarea readonly>`) in `.prose` styling (proportional font, natural
  wrapping, height `42vh`, `max-height: 48vh` so the button underneath stays in reach without
  scrolling), filled with the scheduled session prompt, and
- `#output-copy` labelled **Copy all**.

Telegram's bottom button (`MainButton`) hides while `#output-sheet` is open, as `syncMainButton`
already does. The page never auto-selects `#output-text` on open or focus, so the athlete can
either tap **Copy all** at once or long-press inside the box to select a subset without fighting
an automatic full-text selection.

`showSheet()` manages shared `#output-sheet` state across all three modes (raw JSON log,
clipboard-refused Markdown, and LLM export): it clears `showingLlmFallback`, cancels any active
`outputCopyTimer`, toggles `.prose` on `#output-text` per mode, and records the button's mode
label (`"Copy"` for log/Markdown, `"Copy all"` for LLM export). `#output-close` clears
`showingLlmFallback` and `outputCopyTimer` too.

Even if the athlete has already ticked a warm-up set or edited a card, **Export for LLM** always
exports the **scheduled** session (matching the calendar), never only ticked sets.

### 3.2 In the Calendar

It is Monday evening. The athlete wants to plan ahead for Thursday's gym session, which is not
the single nearest gym day. They open **🗓 Calendar** (`miniapp/calendar.html`) and tap
Thursday. Once Thursday's month file has arrived, a full-width button **📋 Export gym for LLM**
appears at the bottom of `#day-sheet` (or **📋 Export: \<title\>** per session if a day ever
holds more than one scheduled gym session).

Because copying text needs no `sendData` channel to the bot, this button shows both inside
Telegram and in a plain browser. Past calendar days (`day.date < today`) never carry an export
in the month file, and `gymExportsFor(snapshot, iso)` also returns `[]` whenever
`snapshot.today && iso < snapshot.today` so a stale month file after midnight never shows the
button on a past day.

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

Every copy button in `#output-sheet` (all three modes) and in Calendar's export view uses one
copy sequence:
1. Cancel any running 2-second flash timer for that button.
2. If `navigator.clipboard.writeText` is available, call it with the textarea's value (without
   calling `.select()`, so the phone does not pop up selection handles). On success, set the
   button label to **Copied ✓** and start a 2-second timer restoring the mode label (`"Copy"` or
   `"Copy all"`).
3. If `navigator.clipboard.writeText` is missing or rejects (some Telegram mobile WebViews block
   the async clipboard API), call `box.focus()`, `box.select()`, and
   `box.setSelectionRange(0, box.value.length)` (needed on iOS WebViews for `<textarea
   readonly>`), then try `document.execCommand("copy")`. On `true`, flash **Copied ✓** for 2
   seconds as above.
4. If both fail, leave the whole textarea selected and set the button label to **Select and
   copy** so the athlete can tap the phone's own Copy menu.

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
  `duration_minutes` is present and truthy. `<Weekday>` is the three-letter English weekday
  (`Mon`–`Sun`, matching Python `%a` / `clock.fmt_date` and JS `DAYS` in `miniapp/logic.js`).
- `### Brief` (omitted when empty): `prescription.brief_of(workout.get("description"))`,
  stripping a leading `[Title]` bracket line (`prescription.title_line(...)`) when present so
  the title is not printed twice.
- `### Exercises`: one bullet per contiguous exercise run (`prescription.runs(rows)`):
  - Exercise name: `capitalized(vocabulary.words(key))` (no body-region emoji), e.g.
    `Squat: belt squat`, `Pull up`, or for a chain (`HIP_RAISE/KETTLEBELL_SWING>SQUAT/GOBLET_SQUAT`)
    `Kettlebell swing → goblet squat`.
  - Each row in the run: `<sets>×<reps><unit><side>` where `<reps>` is `<lo>–<hi>` when
    `reps_low != reps_high` else `<lo>`, `<unit>` is `s` or `m` when set, and `<side>` is
    `/side` when `vocabulary.side_mark(key)` is non-empty. Followed by ` @ <kg> kg` when
    `load_kg is not None` else ` (bodyweight)`. Followed by ` (warm-up)` when `load_kg is not
    None` and another row of the same exercise in the session has a strictly heavier `load_kg`
    (the same warm-up rule as `miniapp/logic.js::isWarmup`).
  - Trailing ` (optional)` when `key in prescription.optional_exercises(rows)`.
  - Trailing ` — <cue>` when `prescription.run_cue(run)` is non-empty.
  - Examples:
    - `- Squat: belt squat — 1×5 @ 120 kg (warm-up), 3×4–6 @ 140 kg — 2–3 RIR; bar speed slows`
    - `- Pull up — 3×6–8 (bodyweight)`
    - `- Squat: body weight wall squat — 2×30–45s (bodyweight) — hard burn; ~90°`
    - `- Row: face pull — 2×12–15 @ 20 kg (optional)`
- `### Session notes` (omitted when both are empty):
  - `prescription.notes_of(workout)` — the untrimmed text below the exercise lines in
    `workout.get("description")`.
  - If `workout.get("athlete_notes")` is non-empty, each note follows on its own line as
    `Athlete note: <text>`.

### 4.3 `## Training context`

Omitted as a whole when none of the bullets below apply. Every date is written as an exact ISO
date (`YYYY-MM-DD`), never as relative wording (`"in 5 days"`), so future month files keep a
stable fingerprint in `page_files` (`DESIGN_miniapp_storage.md §6`).

- **Goal:** nearest non-archived goal on or after `day_date`, resolved directly inside
  `prescription.py` (no import of `calendar_days`):
  `min((g for g in goals if g.get("status") != "archived" and str(g["target_date"]) >= day_date),
  key=lambda g: str(g["target_date"]), default=None)`.
  Formatted as `- Goal: <title> (<target_date>)`, plus `, training horizon` when
  `goal.get("date_type") == "horizon"`.
- **Mesocycle:** covering mesocycle (`str(start_date) <= day_date <= str(end_date)`):
  - `- Mesocycle: <name> (<start_date> to <end_date>) — strength aim: <aim>` where `aim` is
    `mesocycle.get("strength_aim") or "build"`.
  - If `deload_start` is set and `str(deload_start) <= day_date`:
    `- Deload week: <deload_start> to <end_date>`.
  - Focus: `(mesocycle.get("summary") or "").strip() or (mesocycle.get("focus") or "").strip()`,
    when non-empty: `- Mesocycle focus: <text>`.
- **Active constraints on this day:** `constraints` is already filtered to `day_date` (as
  `day.constraints` provides). When non-empty, one bullet per constraint:
  `- Constraint: <title>` (plus ` — <description>` when non-empty).

### 4.4 `## Injuries & preferences`

Omitted as a whole when both fields are empty. Reads `chronic_injuries` and `preferences` from
`profile` (`config.user_profile`) via a small local helper in `prescription.py` rather than
importing `stamind.coach.formatting` (which imports from `prescription.py` and would create a
circular import). The helper accepts either a string (stripped) or a list (converting non-`None`
items with `str(...)`, stripping each, skipping blanks, and joining with `", "`):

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
- `day_llm_exports` selects every workout with `not workout.get("removed")`,
  `canonical_sport(str(workout.get("sport_type") or "")) == "strength_training"`, and non-empty
  `prescribed_sets` (matching `chat/keyboards.py::gym_button`'s predicate), returning one entry
  per workout:
  ```json
  {"r": 1160, "t": "Full Body A: Quad + Horizontal Upper (Build Week 1)", "text": "..."}
  ```
  where `"r"` is `workout.get("revision_id")` (matching `logger.session_payload`'s `"r"`, never
  the lineage `workout["id"]`) and `"t"` is `workout.get("title") or ""`.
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
   button whose revision `r` differs from the month file's), set `showingLlmFallback = true` and
   call `toLlmPrompt(initialSession, catalog)` in `miniapp/markdown.js`. That produces the
   framing paragraph + `## Session` (`<YYYY-MM-DD> (<Weekday>) — <title>`, without
   `(<duration_minutes> min)`, since the button payload carries no duration) + `### Exercises`
   (using `logic.wordsOf(catalog, key)` for exercise names — accepting `[Squat] Belt squat` on
   the offline fallback — plus a local 3-line warm-up check matching `isWarmup`, full `lo–hi`
   rep ranges, loads/bodyweight, units, `/side`, `(optional)`, and cues) + `### Session notes`
   (`initialSession.notes`).
4. If `loadMonthExport()` later resolves with a matching `r` entry while
   `showingLlmFallback && !ui.outputSheet.hidden && document.activeElement !== ui.outputText`,
   update `#output-text` in place with the full text, clear `showingLlmFallback`, cancel any
   active `outputCopyTimer`, and reset `#output-copy` to `"Copy all"` (so a stale `"Copied ✓"`
   from copying the fallback never misleads the athlete).

---

## 6. Where things live

- `stamind/strength/prescription.py` — `notes_of(workout)`, `llm_export(...)`, and
  `day_llm_exports(...)` (stays around 230 lines; no import of `stamind.coach` or
  `calendar_days`).
- `stamind/strength/logger.py` — `_notes(workout)` delegates to
  `prescription.notes_of(workout)[:NOTES_LIMIT]`.
- `stamind/cli/render/calendar_page.py` — currently 492 lines; add `profile=None` on
  `month_files()` and attach `entry["llm"]` for `day.date >= cal.today` in at most 7 lines
  (staying at or under 499 lines; if it ever crosses 500, split inbound message parsing
  `requested_day`/`signal_action` out).
- `stamind/page_files/sync.py` — pass `config.user_profile` into `calendar_page.month_files`.
- `miniapp/markdown.js` — `LLM_PROMPT_HEADER` and `toLlmPrompt(session, catalog)` (pure,
  DOM-free, with its own 3-line warm-up check so `miniapp/logic.js` stays untouched; brings the
  file from 72 to ~140 lines).
- `miniapp/index.html` — `#export-llm` button (`hidden` initially) under `#export-md` in
  `.foot`.
- `miniapp/app.js` — `ui.exportLlm.hidden = Boolean(opened)` in `render()`, `loadMonthExport()`,
  `exportForLlm()`, shared `#output-sheet` state cleanup (`showingLlmFallback`,
  `outputCopyTimer`, `.prose`, mode label), and unified `copyOutput()` with
  `execCommand("copy")` fallback (including `setSelectionRange` for iOS).
- `miniapp/style.css` — `.output.prose` styling (proportional font, `font-size: 14px`,
  `line-height: 1.45`, `white-space: pre-wrap`, `height: 42vh`, `max-height: 48vh`,
  `resize: none`).
- `miniapp/calendar_logic.js` — `gymExportsFor(snapshot, iso)` (filtering `iso < snapshot.today`)
  and `exportButtonLabel(entry, count)`.
- `miniapp/calendar.js` — render export button(s) on `#day-sheet` and `openExportSheet(iso,
  entry)` in place with `‹` Back, `.export-text` textarea, and **Copy all** using the same copy
  sequence.
- `miniapp/calendar.css` — add `textarea` to `button { font: inherit; color: inherit; }`, and
  add complete box + prose rules on `.export-text` (`width: 100%`, `height: 42vh`,
  `max-height: 48vh`, `margin`, `padding`, `border`, `border-radius`, `background: var(--card)`,
  `color: var(--text)`, `font-size: 14px`, `line-height: 1.45`, `white-space: pre-wrap`,
  `resize: none`).
- `docs/ARCHITECTURE.md` (§2, §16, §17), `designs/DESIGN_gym_logger.md` (§1),
  `designs/DESIGN_calendar_miniapp.md`, and `designs/DESIGN_miniapp_storage.md` (§4) — record
  `day.llm` and the two export entry points.

---

## 7. Tests

- `tests/test_strength.py`:
  - `notes_of` returns untrimmed session notes below the exercise lines and `""` when none
    (including `None`, empty, no seam, or fewer body lines than exercise lines).
  - `llm_export` formats framing prompt, date/3-letter weekday/title/duration, brief with
    `[Title]` stripped, warm-up + working sets, rep ranges vs fixed reps, bodyweight, `s`/`m`
    units, `/side`, chains (`Kettlebell swing → goblet squat`), `(optional)`, cues, untrimmed
    notes, athlete notes, goal (event and horizon), mesocycle + `strength_aim` + deload +
    summary/focus fallback, active constraints, chronic injuries & preferences (string, list,
    whitespace/None items skipped), and omits empty sections.
  - `day_llm_exports` selects only live `strength_training` workouts with `prescribed_sets`,
    writes `revision_id` (not lineage `id`) into `"r"`, and resolves the covering mesocycle and
    nearest non-archived goal on or after `day_date`.
- `tests/test_calendar.py`:
  - `month_files(cal, profile=...)` attaches `day["llm"]` only for `day.date >= cal.today`
    when a strength session has `prescribed_sets`; past days, non-strength days, and strength
    sessions without `prescribed_sets` omit `llm`.
- `tests/test_page_files.py`:
  - `sync.build()` (with `config.data["user_profile"]` pinned via `patch.dict`) passes
    `user_profile` into `month_files()` so published future month files carry injuries and
    preferences and keep stable fingerprints across unchanged runs.
- `tests/test_layering.py`:
  - Existing layering tests pass unchanged.
- `miniapp/tests/markdown.test.mjs`:
  - `toLlmPrompt` formats framing prompt, date/3-letter weekday/title, full `lo–hi` rep ranges,
    warm-ups, bodyweight, `s`/`m` units, `/side`, chains, `(optional)`, cues, and notes;
    untouched by ticked sets or card edits (takes `initialSession`).
- `miniapp/tests/calendar.test.mjs`:
  - `gymExportsFor` returns `[]` when absent or when `iso < snapshot.today`, and returns the
    array on `iso >= snapshot.today`; `exportButtonLabel` uses `"📋 Export gym for LLM"` for 1
    session and `"📋 Export: <title>"` for multiple.
- `miniapp/tests/sendData.test.mjs` (Playwright, 390×844 viewport):
  - Gym Logger: tapping **Export for LLM** opens `#output-sheet` with a read-only `.prose`
    textarea and **Copy all**, hides Telegram's `MainButton`, uses the bucket month file when
    loaded and falls back to `toLlmPrompt` offline, clears `.prose` and timer when opening
    `"Your log"`, and hides **Export for LLM** on an opened past log (both locked and unlocked).
  - Calendar: tapping **📋 Export gym for LLM** on an upcoming gym day switches `#day-sheet` in
    place with `‹` Back, read-only `.export-text` textarea, and **Copy all**; tapping `‹`
    returns to the day sheet; past days show no export button.

---

## 8. Not handled, not decided

- **Past or missed gym days on the calendar.** Days before `today` do not carry `day.llm`, and
  the bot drops yesterday's gym button on its first message the next morning (`keyboards.py`).
  If an unrefreshed button from yesterday is still opened after a command refreshes the month
  file, **Export for LLM** falls back to `toLlmPrompt` (exercises and notes, without context or
  injuries). To get full context, ask the coach to move the session to today.
- **Gym Logger reopened on a newer revision while logging an older one (`keepsSaved`).**
  **Export for LLM** exports the button's `initialSession` (matching **Start over**), not the
  superseded in-progress revision on the cards.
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
