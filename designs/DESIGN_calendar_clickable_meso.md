# Design: Clickable Mesocycles on the Calendar

**Status:** Implemented · **Date:** 2026-12-12 · **Branch:** `calendar-clickable-meso`

> **Amended 2026-12-13 (`DESIGN_page_navigation.md` §3.2, §5):** The in-page `‹ Calendar` button
> (`#back`) on `plan.html` is removed and replaced by Telegram's `BackButton` (`←`), driven by
> `bk=1` via `miniapp/nav.js`. Failed loads now read `"The plan could not be loaded. Try again in
> a moment."`.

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

She wants to read what `Ski Base` is for — its summary and full focus text (and its strength aim
on the timeline row behind the sheet). Today, the legend row is plain text. She has to close the
Calendar, return to Telegram, tap **🎯 Goals & plan**, scroll to `Ski Base`, and tap it there.

---

## 2. Requirements

These decisions are settled with the author:

1. **Clickable mesocycle legend rows:** on the Calendar's Grid tab, each mesocycle row under
   `Underline colour: the day's mesocycle` is clickable when the page has bucket storage
   parameters (`k`, `b`, `f`).
2. **Leverage the Goals & plan Mini App:** tapping a mesocycle opens `miniapp/plan.html` directly
   on that mesocycle's detail sheet, rather than duplicating a mesocycle detail sheet inside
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
address carries `#c=...&k=...&b=...&f=...` and `files` is non-null.

Under the grid, `renderLegend(month)` draws each mesocycle that touches December as a full-width
`<button type="button" class="legend-meso">` inside its `<li>`:

- left: the mesocycle's coloured `.swatch` (`meso-<index % 6>`);
- middle: `<name> · <start> – <end>`;
- right: a muted `›` chevron using the existing `.list-chev` class (`aria-hidden="true"`).

The `<li>` holding `.legend-meso` clears `.legend li`'s `4px 0` vertical padding so there are no
untappable gaps above or below the button and the swatch stays flush with the deload `<li>` below.

A deload legend row (`Deload · 4 Jan – 10 Jan`) stays a plain non-clickable `<li>`, matching
**🎯 Goals & plan**, where deload rows cannot be tapped (`DESIGN_deload_weeks.md §11.1`).

When the Calendar has **no** bucket storage parameters (an unpublished, button-only copy whose
address holds `#c=...` alone), `files` is `null`. `renderLegend` then draws plain non-clickable
`<li>` rows with no chevron, matching how `renderWeek` leaves the eighth column a plain `<div>`
when no week sheet exists.

### 3.2 Opening Goals & plan (`miniapp/plan.html`)

The athlete taps `Ski Base · 9 Dec – 10 Jan  ›`. The Calendar sets:

```
window.location.href = `./plan.html#m=${meso.s}&${files.query}`;
```

**🎯 Goals & plan** loads:

1. `plan.js` reads the target mesocycle start date (`m=2026-12-09`) and the storage parameters
   (`k`, `b`, `f`) from `window.location.hash`. Because `m=` is present, it unhides
   `<button class="back-btn" id="back" type="button">‹ Calendar</button>` in `.head-top` (wired to
   `window.history.back()` in `wire()`). When `.back-btn` is visible, `h1` left-aligns beside it
   so the title does not shift off-centre and fits comfortably even on a 320px screen.
2. There is no `#c=` button snapshot in the address. Instead of failing immediately, `plan.js`
   accepts starting from `files` alone (just like `progress.html` and `details.html`). While
   `storage.fetchFile(files, storage.PLAN)` is in flight, it displays `"Loading…"` in `#problem`
   and keeps `#plan-view` hidden.
3. When the `plan` file arrives:
   - `#problem` hides and `#plan-view` shows;
   - `#stamp` displays `calendar.stamp(file.at)`;
   - `renderPlan(file, target)` renders the full timeline (all kept mesocycles, deloads, goals,
     Today line) and enables the **Guidelines** tab when `file.docs` is non-empty, exactly as
     today;
   - inside its row loop, `renderPlan` matches the first `"meso"` row with `row.date === target`
     (`"2026-12-09"`) and returns `{ row, button }`. `start()` scrolls `button` into view
     (`block: "center"`) and opens its bottom sheet (`openSheet(row)`), showing the title
     `Ski Base`, dates `9 Dec – 10 Jan`, summary, and full focus text.
4. The athlete reads the sheet and taps `✕` (or the backdrop). The sheet closes, leaving her on
   the full **Goals & plan** timeline right at `Ski Base`, where she can also see its strength
   aim, neighbouring mesocycles, goals, or the Guidelines tab.
5. She taps `‹ Calendar` in the header. `window.history.back()` returns her to the Calendar.

### 3.3 Failure and mismatch cases

- **The `plan` file fails to download or decrypt** (and there is no `#c=` snapshot): `plan.js`
  calls `fail("The plan could not be loaded. Go back and tap again in a moment.")`. Because
  `fail()` leaves `<header class="head">` visible, `‹ Calendar` stays on screen so she can go back.
- **The tapped mesocycle is no longer in the `plan` file** (for example, she opened an older
  Calendar button from before a `plan generate` replaced that mesocycle with different dates):
  `renderPlan` returns `null`. `plan.html` renders the full current **Goals & plan** timeline
  cleanly with no sheet opened and no error.
- **Opened from the bot's "🎯 Goals & plan" button** (carries `#c=...` and no `m=`): `#back` stays
  `hidden`, the snapshot renders immediately, and `storage.PLAN` upgrades it when it arrives —
  identical to today.
- **Opened bare with neither `#c=` nor storage parameters**: `plan.js` fails with the existing
  message `"Open this page from the bot's 🎯 Goals & plan button."`.

---

## 4. Address and logic contract

### 4.1 `miniapp/storage.js`

In `storageFromHash(hash)`, include `query` on the returned object alongside `{ key, bucket,
folder }`:

```js
query: `k=${encodeURIComponent(key)}&b=${encodeURIComponent(bucket)}`
  + `&f=${encodeURIComponent(folder)}`
```

Because `storageFromHash` already extracts `k`, `b`, and `f` and returns `null` when any is
missing, `files` and `files.query` stay in lockstep with no second hash parse or global.

### 4.2 `miniapp/plan_logic.js`

Add `wantedMeso(hash)`: reads `m` from `hash` and returns the `YYYY-MM-DD` string when valid, or
`null` when absent or malformed (matching `details_logic.js::wantedDay`). Leave `planRows`
unchanged: each `"meso"` row already carries `date: meso.s`, and `db.get_mesocycle_timeline()`
enforces non-overlapping spans (`DESIGN_keep_past_plans.md §2.2`), so start dates are unique.

### 4.3 `miniapp/plan.js`

- Wire `ui.back` once in `wire()` (`() => window.history.back()`).
- `renderPlan(snapshot, target = null)` checks `target && row.kind === "meso" && row.date ===
  target` inside its existing row loop and returns the first `{ row, button }` match, or `null`.
- In `start()`:
  - Parse `target = logic.wantedMeso(window.location.hash)` and
    `files = storage.storageFromHash(window.location.hash)`.
  - Set `ui.back.hidden = !target`.
  - Parse `snapshot` with `calendar.snapshotFromHash(window.location.hash)` inside `try/catch`
    (a corrupt `#c=` still fails with the existing error message).
  - If `!snapshot && !files`, fail with `"Open this page from the bot's 🎯 Goals & plan button."`.
  - If `snapshot` is present, draw immediately as today. Otherwise keep `ui.planView.hidden = true`
    and show `"Loading…"` in `ui.problem`.
  - Fetch `storage.PLAN` when `files` is present. On failure: if `snapshot` was already drawn,
    keep it silently (as today); if `!snapshot`, call
    `fail("The plan could not be loaded. Go back and tap again in a moment.")`.
  - On success: compute `at = snapshot ? calendar.later(snapshot.at, file.at) : file.at`, set
    `ui.stamp.textContent = calendar.stamp(at)`, unhide `ui.planView`, hide `ui.problem`, enable
    Guidelines if `file.docs` is non-empty, draw `const match = renderPlan({ ...file, at },
    target)`, and if `match` is non-null, call `match.button.scrollIntoView({ block: "center" })`
    and `openSheet(match.row)`.

---

## 5. Touch points

- **`miniapp/storage.js`** — return `query` on `storageFromHash(hash)`.
- **`miniapp/calendar.js`** — in `renderLegend`, when `files` is non-null, render each mesocycle
  row as `<button type="button" class="legend-meso">` with `.list-chev` navigating to
  `` `./plan.html#m=${meso.s}&${files.query}` ``.
- **`miniapp/plan_logic.js`** — add `wantedMeso(hash)`.
- **`miniapp/plan.html`** — add `<button class="back-btn" id="back" type="button" hidden>‹
  Calendar</button>` inside `.head-top`.
- **`miniapp/plan.js`** — wire `#back` in `wire()`, support file-only startup (no `#c=`), show
  `"Loading…"` while fetching, and auto-scroll + open the sheet for `wantedMeso`.
- **`miniapp/calendar.css`** — share `.legend li, .legend-meso, .plan-row` flex layout and clear
  vertical padding on `.legend li:has(.legend-meso)`; style `.legend-meso` as a full-width
  tap-sized (`min-height: var(--tap)`) transparent button with the existing `.list-chev`; style
  `.back-btn` as a tap-sized `var(--card)` pill in `.head-top` with `.back-btn:not([hidden]) + h1
  { text-align: left; }`.
- **`designs/DESIGN_calendar_miniapp.md`** — brief amendment note under §1 / §3.7 pointing to this
  design.
- **`docs/ARCHITECTURE.md`** — one-clause update in §17 noting Calendar legend mesocycles link into
  `plan.html`.

No Python files change. `miniapp/calendar_logic.js` stays untouched.

---

## 6. Not handled

- **Restoring a non-current month on Back if the WebView reloads:** if the athlete swipes to a
  past month, opens a mesocycle, and taps `‹ Calendar`, bfcache restores that month when the
  WebView keeps it; if the WebView reloads `calendar.html` from scratch, it reopens on today's
  month (the same behaviour as returning from a past gym log in `app.js`).
- **Day sheet:** does not display a mesocycle header. (Amended 2026-12-12: the **List** tab's
  mesocycle headers also link to `plan.html` via the same `#m=<meso.s>&<files.query>` address;
  `DESIGN_calendar_list_view.md §3.4`.)

---

## 7. Tests

### Unit tests (`node --test miniapp/tests/*.test.mjs`)

- `miniapp/tests/storage.test.mjs`: assert `found.query` in the existing `storageFromHash` test.
- `miniapp/tests/plan.test.mjs`: `wantedMeso(hash)` parses a valid `m=YYYY-MM-DD` (including
  alongside Telegram params and storage params) and returns `null` when missing or malformed.

### Browser tests (`miniapp/tests/sendData.test.mjs`)

1. **Unpublished vs published Calendar → Goals & plan → Back:** first open `calendar.html#c=...`
   alone and verify `#legend button` count is `0`; then serve sealed `calendar/index`, month file,
   and `plan` file, open `calendar.html#c=...&k=...&b=...&f=...`, verify the mesocycle legend row
   is a button with `›` and the deload row is not a button; tap the mesocycle; verify navigation
   to `plan.html#m=...&k=...&b=...&f=...`, `‹ Calendar` is visible, `#row-sheet` opens
   automatically with the mesocycle's title, dates, summary, and focus; close `#row-sheet` and
   verify the full timeline is visible; tap `‹ Calendar` and verify return to `calendar.html`.
2. **Failed `plan` fetch from Calendar:** return HTTP 500 for `plan`; verify `plan.html` shows
   the load error message and keeps `‹ Calendar` visible and working.
3. **Normal Goals & plan button:** verify existing `plan.html#c=...` test still keeps `#back`
   hidden and opens with no sheet pre-opened.
