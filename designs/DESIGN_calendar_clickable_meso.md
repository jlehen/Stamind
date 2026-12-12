# Design: Clickable Mesocycles on the Calendar

**Status:** Draft · **Date:** 2026-12-12 · **Branch:** `calendar-clickable-meso`

Make each mesocycle row in the Calendar Mini App's legend clickable so tapping it opens the
existing **🎯 Goals & plan** Mini App (`miniapp/plan.html`) directly on that mesocycle's detail
sheet, with a `‹ Calendar` button to go back. Builds on `DESIGN_calendar_miniapp.md` (§3.7) and
`DESIGN_miniapp_storage.md` (§4, §7.2).

---

## 1. The problem

It is Wednesday 12 December. The athlete opens **🗓 Calendar** (`miniapp/calendar.html`) on the
Grid tab to look at this month's schedule. Under the grid, `Underline colour: the day's mesocycle`
shows:

- `[colour swatch] Ski Base · 9 Dec – 10 Jan`
- `[dashed swatch] Deload · 4 Jan – 10 Jan`

She wants to read what `Ski Base` is for — its strength aim, summary, and full focus text. Today,
the legend row is plain text. She has to close the Calendar, return to Telegram, tap
**🎯 Goals & plan**, scroll to `Ski Base`, and tap it there.

---

## 2. Requirements

These decisions are settled with the author:

1. **Clickable mesocycle legend rows:** on the Calendar's Grid tab, each mesocycle row under
   `Underline colour: the day's mesocycle` is clickable when the page has bucket storage
   parameters (`k`, `b`, `f`).
2. **Leverage the Goals & plan Mini App:** tapping a mesocycle opens `miniapp/plan.html` directly
   on that mesocycle's detail sheet, rather than duplicating a mesocycle sheet inside
   `miniapp/calendar.js`.
3. **Return path:** `plan.html` shows a `‹ Calendar` button in its header when opened from the
   Calendar, returning via `window.history.back()`, matching how a past gym log opened from the
   Calendar returns (`miniapp/app.js::backToCalendar`, `DESIGN_gym_logger.md §8`).
4. **No Python or bucket-file changes:** reuse the existing encrypted `plan` bucket file
   (`storage.PLAN`) and the Calendar's existing `k`, `b`, `f` address parameters. The Calendar
   button URL budget (5 KB) and `calendar/index` stay untouched.

---

## 3. How it works

### 3.1 On the Calendar (`miniapp/calendar.html`)

It is December. The athlete opens **🗓 Calendar** from a bot whose pages are published, so the
address carries `#c=...&k=...&b=...&f=...`.

Under the grid, `renderLegend(month)` draws each mesocycle that touches December as a full-width
`<button type="button" class="legend-meso">` inside its `<li>`:

- left: the mesocycle's coloured `.swatch` (`meso-<index % 6>`);
- middle: `<name> · <start> – <end>` in a `flex: 1; min-width: 0` span so long names wrap cleanly
  without shifting the swatch or chevron;
- right: a muted `›` chevron (`aria-hidden="true"`), matching the List tab's `.list-chev` and the
  day sheet's `.sig-row-chevron`.

The `<li>` holding `.legend-meso` clears `.legend li`'s `4px 0` vertical padding so there are no
untappable gaps above or below the button and the swatch stays flush with the deload `<li>` below.

A deload legend row (`Deload · 4 Jan – 10 Jan`) stays a plain non-clickable `<li>`, matching
**🎯 Goals & plan**, where deload rows cannot be tapped (`DESIGN_deload_weeks.md §11.1`).

When the Calendar has **no** bucket storage parameters (an unpublished, button-only copy whose
address holds `#c=...` alone), `storageParams(window.location.hash)` is `null`. `renderLegend`
then draws plain non-clickable `<li>` rows with no chevron, matching how `renderWeek` leaves the
eighth column a plain `<div>` when no week sheet exists.

### 3.2 Opening Goals & plan (`miniapp/plan.html`)

The athlete taps `Ski Base · 9 Dec – 10 Jan  ›`. The Calendar sets:

```
window.location.href = "./plan.html#m=2026-12-09..2027-01-10&k=<key>&b=<bucket>&f=<folder>"
```

**🎯 Goals & plan** loads:

1. `plan.js` reads the target mesocycle (`m=2026-12-09..2027-01-10`) and the storage parameters
   (`k`, `b`, `f`) from `window.location.hash`. Because `m=` is present, it reveals
   `<button class="back-btn" id="back" type="button">‹ Calendar</button>` in `.head-top`, wired to
   `window.history.back()`. When `.back-btn` is visible, `h1` left-aligns beside it so the title
   does not shift off-centre and fits comfortably even on a 320px screen.
2. There is no `#c=` button snapshot in the address. Instead of failing immediately, `plan.js`
   accepts starting from `files` alone (just like `progress.html` and `details.html`). While
   `storage.fetchFile(files, storage.PLAN)` is in flight, it displays `"Loading…"` in `#problem`
   and keeps `#plan-view` hidden.
3. When the `plan` file arrives:
   - `#problem` hides and `#plan-view` shows;
   - `#stamp` displays `calendar.stamp(file.at)`;
   - `renderPlan(file)` renders the full timeline (all kept mesocycles, deloads, goals, Today line)
     and enables the **Guidelines** tab when `file.docs` is non-empty, exactly as today;
   - `findMesoRow(rows, target)` finds `Ski Base` (`date === "2026-12-09"` and
     `end === "2027-01-10"`), scrolls its row button into view (`block: "center"`), and opens its
     bottom sheet (`openSheet(match)`), showing the title `Ski Base`, dates `9 Dec – 10 Jan`,
     summary, and full focus text.
4. The athlete reads the sheet and taps `✕` (or the backdrop). The sheet closes, leaving her on
   the full **Goals & plan** timeline right at `Ski Base`, where she can also inspect neighbouring
   mesocycles, goals, or the Guidelines tab.
5. She taps `‹ Calendar` in the header. `window.history.back()` returns her to the Calendar.

### 3.3 Failure and mismatch cases

- **The `plan` file fails to download or decrypt** (and there is no `#c=` snapshot): `plan.js`
  calls `fail("The plan could not be loaded. Go back and tap again in a moment.")`. Because
  `fail()` leaves `<header class="head">` visible, `‹ Calendar` stays on screen so she can go back.
- **The tapped mesocycle is no longer in the `plan` file** (for example, she opened an older
  Calendar button from before a `plan generate` replaced that mesocycle): `findMesoRow` returns
  `null`. `plan.html` renders the full current **Goals & plan** timeline cleanly with no sheet
  opened and no error.
- **Opened from the bot's "🎯 Goals & plan" button** (carries `#c=...` and no `m=`): `#back` stays
  `hidden`, the snapshot renders immediately, and `storage.PLAN` upgrades it when it arrives —
  identical to today.
- **Opened bare with neither `#c=` nor storage parameters**: `plan.js` fails with the existing
  message `"Open this page from the bot's 🎯 Goals & plan button."`.

---

## 4. Address and logic contract

### 4.1 `miniapp/storage.js`

Add one pure helper alongside `storageFromHash`:

```js
export function storageParams(hash)
```

It reads `k`, `b`, and `f` via the existing `param(hash, name)` helper. When all three are present
it returns `k=<enc>&b=<enc>&f=<enc>` (using `encodeURIComponent`); otherwise it returns `null`.
This keeps key/bucket/folder parsing in one file and never writes to browser storage.

### 4.2 `miniapp/calendar_logic.js`

Add one pure helper:

```js
export function planMesoAddress(params, meso)
```

When `params` is non-empty and `meso` has `s` and `e`, returns
`./plan.html#m=${meso.s}..${meso.e}&${params}`; otherwise returns `null`.

Using ISO dates (`s..e`) rather than the mesocycle name or list index avoids URL-encoding spaces
and emojis, and stays valid whether the Calendar currently holds the window-sliced button snapshot
(with `mo`) or the full `calendar/index` list.

### 4.3 `miniapp/plan_logic.js`

1. In `planRows(snapshot)`, include `end: meso.e` on each `"meso"` row object alongside
   `date: meso.s`. Existing fields and sort order are unchanged.
2. Add `wantedMeso(hash)`: matches `(?:^|[#&])m=(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})(?:&|$)`
   and returns `{ start, end }`, or `null` when absent or malformed.
3. Add `findMesoRow(rows, target)`: returns the first row in `rows` with
   `row.kind === "meso" && row.date === target.start && row.end === target.end`, or `null` when
   `target` is falsy or no row matches.

### 4.4 `miniapp/plan.js`

- `renderPlan(snapshot)` returns `{ rows, buttonsByRow }` (or stores the button node alongside the
  rendered row, e.g., a `Map` from row object to its `<button>` element) so `start()` can scroll
  the matching mesocycle row into view before opening its sheet.
- In `start()`:
  - Parse `target = logic.wantedMeso(window.location.hash)` and
    `files = storage.storageFromHash(window.location.hash)`.
  - If `target` is non-null, unhide `ui.back` and attach `() => window.history.back()`.
  - Parse `snapshot` with `calendar.snapshotFromHash(window.location.hash)` inside `try/catch`
    (a corrupt `#c=` still fails with the existing error message).
  - If `!snapshot && !files`, fail with `"Open this page from the bot's 🎯 Goals & plan button."`.
  - If `snapshot` is present, draw immediately as today. Otherwise keep `ui.planView.hidden = true`
    and show `"Loading…"` in `ui.problem`.
  - Fetch `storage.PLAN` when `files` is present. On failure: if `snapshot` was already drawn,
    keep it silently (as today); if `!snapshot`, call
    `fail("The plan could not be loaded. Go back and tap again in a moment.")`.
  - On success: compute `at = snapshot ? calendar.later(snapshot.at, file.at) : file.at`, set
    `ui.stamp.textContent = calendar.stamp(at)`, unhide `ui.planView`, hide `ui.problem`, draw
    `renderPlan({ ...file, at })`, enable Guidelines if `file.docs` is non-empty, and if `target`
    is set, find the matching row, scroll its button into view (`scrollIntoView({ block: "center"
    })`), and call `openSheet(match)`.

---

## 5. Touch points

- **`miniapp/storage.js`** — add `storageParams(hash)`.
- **`miniapp/calendar_logic.js`** — add `planMesoAddress(params, meso)`.
- **`miniapp/calendar.js`** — store `let storageQuery = null` alongside `files` and set
  `storageQuery = storage.storageParams(window.location.hash)` in `start()`; in `renderLegend`,
  render each mesocycle row as `<button type="button" class="legend-meso">` with `›` when
  `storageQuery` is present, navigating via `window.location.href`.
- **`miniapp/plan_logic.js`** — add `end: meso.e` to meso rows in `planRows`; add
  `wantedMeso(hash)` and `findMesoRow(rows, target)`.
- **`miniapp/plan.html`** — add `<button class="back-btn" id="back" type="button" hidden>‹
  Calendar</button>` inside `.head-top`.
- **`miniapp/plan.js`** — wire `#back`, support file-only startup (no `#c=`), show `"Loading…"`
  while fetching, and auto-scroll + open the sheet for `wantedMeso`.
- **`miniapp/calendar.css`** — clear vertical padding on `.legend li:has(.legend-meso)`, style
  `.legend-meso` (`display: flex; align-items: center; gap: 8px; width: 100%; min-height:
  var(--tap); padding: 6px 0; border: 0; background: transparent; text-align: left;`) with a
  wrapping label span (`flex: 1; min-width: 0`) and muted `›` chevron (`flex: none; color:
  var(--hint); font-size: 18px; line-height: 1`), and style `.back-btn` (`flex: none; min-height:
  var(--tap); padding: 0 10px; border: 0; border-radius: 10px; background: var(--card); font-size:
  14px; white-space: nowrap`) with `.back-btn:not([hidden]) + h1 { text-align: left; }`.
- **`designs/DESIGN_calendar_miniapp.md`** — brief amendment note under §1 / §3.7 pointing to this
  design.
- **`docs/ARCHITECTURE.md`** — one-clause update in §17 noting Calendar legend mesocycles link into
  `plan.html`.

No Python files change.

---

## 6. Not handled

- **Restoring a non-current month on Back if the WebView reloads:** if the athlete swipes to a
  past month, opens a mesocycle, and taps `‹ Calendar`, bfcache restores that month when the
  WebView keeps it; if the WebView reloads `calendar.html` from scratch, it reopens on today's
  month (the same behaviour as returning from a past gym log in `app.js`).
- **Deload legend rows:** stay non-clickable, matching `plan.html`.
- **Day sheet and List tab:** neither currently displays a mesocycle header; only the Grid tab's
  mesocycle legend becomes clickable.
- **Unpublished (button-only) Calendar:** without bucket storage parameters (`k`, `b`, `f`),
  `plan.html` cannot load the `plan` file, so legend rows stay non-clickable.
- **Both `#c=` and `m=` in one URL:** neither the bot nor the Calendar creates such an address;
  `m=` is applied after `storage.PLAN` loads.
- **Two mesocycles with identical start and end dates:** impossible on a periodized timeline;
  `findMesoRow` takes the first match.

---

## 7. Tests

### Unit tests (`node --test miniapp/tests/*.test.mjs`)

- `miniapp/tests/storage.test.mjs`: `storageParams(hash)` extracts `k`, `b`, `f` from a calendar
  hash (including extra Telegram launch params and `#c=`), and returns `null` if any is missing.
- `miniapp/tests/calendar.test.mjs`: `planMesoAddress(params, meso)` builds
  `./plan.html#m=<s>..<e>&<params>` and returns `null` without `params` or `meso`.
- `miniapp/tests/plan.test.mjs`: `planRows` carries `end`, `wantedMeso(hash)` parses valid
  `m=YYYY-MM-DD..YYYY-MM-DD` and rejects missing/malformed values, and `findMesoRow(rows, target)`
  matches by `(start, end)` and returns `null` when absent.

### Browser tests (`miniapp/tests/sendData.test.mjs`)

1. **Happy path (published Calendar → Goals & plan → Back):** serve sealed `calendar/index`,
   month file, and `plan` file; open `calendar.html#c=...&k=...&b=...&f=...`; verify mesocycle
   legend row is a button with `›` and the deload row is not a button; tap the mesocycle; verify
   navigation to `plan.html#m=...&k=...&b=...&f=...`, `‹ Calendar` is visible, `#row-sheet` opens
   automatically with the mesocycle's title, dates, summary, and focus; close `#row-sheet` and
   verify the full timeline is visible; tap `‹ Calendar` and verify return to `calendar.html`.
2. **Failed `plan` fetch from Calendar:** return HTTP 500 for `plan`; verify `plan.html` shows
   the load error message and keeps `‹ Calendar` visible and working.
3. **Unpublished Calendar (no `k`/`b`/`f`):** open `calendar.html#c=...` alone; verify legend
   mesocycle rows are plain `<li>`s with no buttons.
4. **Normal Goals & plan button:** verify existing `plan.html#c=...` test still keeps `#back`
   hidden and opens with no sheet pre-opened.
