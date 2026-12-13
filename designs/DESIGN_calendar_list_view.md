# Design: integrating "Done lately" into the Calendar (`[ Grid | List ]`)

**Status:** Implemented 2026-12-12 · **Date:** 2026-12-11 · **Second version 2026-12-12,
by Claude (Opus 5.5)** · **Amended 2026-12-12:** List tab parity with Grid (clickable mesocycle
headers linking into `plan.html`, per-day mesocycle left colour bar dashed on deload, `Deload`
pill, RHR/HRV readouts on day headers including Today on Planned when recorded, and the
end-of-schedule note at the foot of Planned).

This version brings in ideas from `DESIGN_calendar_week_sheet.md`, the week's sheet, which is
built and on main since 2026-12-11. The first file,
`DESIGN_calendar_list_view_reviewed_by_claude.md`, is left as it is. §11 lists what was taken
and what was not. The athlete's rulings D1 to D4 are unchanged; D5 and D6 are new. Every choice
this version or the review changed says so in §7, with its old wording.

This design replaces the chat's plain-text "✅ Done lately" dump with a **List** tab inside the
**🗓 Calendar** Telegram Mini App. Every month in the athlete's history can be viewed either as
the existing month grid or as day cards, split into **Done** and **Planned**.

**Built beside the week's sheet, to compare** (choice 20). The chat part is already done: the
week's sheet removed "✅ Done lately" (§5). The List is added to the calendar page as it is on
main. The week's last column still opens the week's sheet. The athlete uses both on a phone,
then picks one, and the other one's code goes (§10).

## 1. The problem

Three of the companion chat's read-only views already live on Telegram Mini App pages:
**🗓 Calendar**, **🎯 Goals & plan** (`Plan | Guidelines`), and **📈 Progress**
(`Fitness | Weeks | Mesocycles | Intensity | Strength`).

**✅ Done lately** is the last multi-day view still printed as a wall of plain text in Telegram
chat (`workout compare -d 7d --no-mark`). It is hard to scan on a phone, floods the
conversation, and is fixed to the last seven days.

Meanwhile, the Calendar page already holds every past day's Done lines, strength set
comparisons, signals, constraints, and gym log links inside each day's bottom sheet
(`DESIGN_calendar_miniapp.md §1, §5`). Reviewing a week on the Calendar today still takes seven
separate taps — one cell at a time — so "✅ Done lately" stayed on the reply keyboard beside it.

That was the state before the week's sheet. Since 2026-12-11 the chat has no look back, and a
tap on a week's last column opens that week's sheet. The List is the other answer to the same
problem.

## 2. The rule

- **"🗓 Calendar" owns both the schedule and what was done.** It gains a two-tab bar in its
  header: **`[ Grid | List ]`**, sharing the existing `‹ Month ›` navigation.
- **Under `List`, a second compact row switches between `[ Done | Planned ]`.**
  - **Done** lists what happened in that month, **newest first**.
  - **Planned** lists what is still ahead in that month, **in date order**.
- **A session reads as on the week's sheet.** Each session done is the week's sheet's card: its
  title, one word, a bar of done against asked, its numbers, all against what the coach last
  asked (§3.4). The List adds its own things around the card: the day's label and badges,
  Garmin's numbers as chips, the sets that unfold, the change note.
- **"✅ Done lately" has left the Telegram reply keyboard**, with the week's sheet (§5).
  Typing "what did I do this week?" (`show_done`) points to **🗓 Calendar**.
- **Zero extra bytes in the keyboard URL.** Structured card data lives only in the encrypted
  month files (`calendar/YYYY-MM`, `DESIGN_miniapp_storage.md §4`), never in the `#c=` snapshot
  in the button's address. When a month's file cannot be had — or on an instance with no files —
  **List** points to **Grid**, which already renders the `#c=` snapshot (§4.3).
- **The terminal does not change.** `sm workout compare` keeps its expert day-by-day report.

## 3. The page

`miniapp/calendar.html` gains two header rows styled with the existing `.choices` / `.choice`
and `.choices.spans` classes from `miniapp/calendar.css` (the same two-row header layout
`miniapp/progress.html` already uses):

```text
‹        December 2026        ›
[     Grid     |     List     ]
[     Done     |   Planned    ]   ← shown on List only
⛷️ Ski Season — by ~10 Apr   as of Tue 13:15
```

### 3.1 A real week on Tuesday 15 December

It is Tuesday 15 December, 13:15. Today's planned session is a 75-minute Tempo Ride that the
athlete has not ridden yet. Yesterday (Monday 14 December) was a strength session logged in the
gym logger. Last week held three sick days (8–10 December) where the coach dropped two rides.

1. She taps **🗓 Calendar**. The page opens on **Grid** for **December 2026**, identical to
   today.
2. She taps **List**. **Done** shows first, and **Planned** sits beside it.
   - **Done** opens with a compact summary bar (`11/12 done`) followed by day cards, newest
     first: **Yesterday · Mon 14 Dec**, **Sun 13 Dec**, **Sat 12 Dec**, …, down to
     **Tue 1 Dec**.
   - Monday 14 December's strength session reads `As asked` in green over a full green bar,
     `15 of 15 sets · 52 min`. Under it, a collapsible row
     (`15 of 15 planned sets · 6 of 6 exercises`). Tapping it expands the planned-vs-done
     exercise comparison and shows **🏋️ Open the gym log**.
   - She taps **Planned**. The summary bar reads `9 sessions planned`, followed in date order by
     **Today · Tue 15 Dec** (`Still ahead today`), **Tomorrow · Wed 16 Dec** (compact rest
     card), **Thu 17 Dec**, …, **Wed 30 Dec**.
3. Later that afternoon she finishes the Tempo Ride and Garmin syncs it. The next time she opens
   **List**:
   - **Today · Tue 15 Dec** now sits at the top of **Done**: `As asked` in green, a green bar
     with a thin blue tip, `74 of 75 min · 34.2 km`, and metric chips (`HR 148`, `RPE 7`,
     `Load 66`).
   - **Planned** now starts on **Tomorrow · Wed 16 Dec**.
4. She taps `‹` to step back to **November 2026**. November has nothing ahead, so **Done** shows
   and **Planned** is disabled; all of November's days render newest first (`30 Nov` down to
   `1 Nov`) once November's encrypted file arrives.
5. She taps `›` twice to step forward to **January 2027**. January has nothing recorded yet, so
   **Planned** shows and **Done** is disabled; January's planned sessions render in date order
   (`2 Jan`, `4 Jan`, …).

### 3.2 Which tab an item sits on

**One rule.** An item still ahead (`g` is `ahead`, §4.2) belongs to **Planned**. Every other
item belongs to **Done**. The month file keeps the two apart already: the week's sheets hold
every item behind us, and a day's `ahead` holds its items still ahead (§4.2). A day has a card
on a tab when it has an item there, plus **Planned** for a goal dated strictly after `today`, or
dated `today` when `today` has no **Done** card (so a finished race on `today` moves to **Done**
without leaving an empty goal-only card on **Planned**).

Nothing in the rule names today: a past day has no item ahead, a later day has nothing else,
and today can have both. On a single-session day, Today sits at the top of **Planned** before
she trains and at the top of **Done** once the activity is recorded. On a two-session day with
the gym done and the run still ahead, the gym is on **Done**'s first card and the run on
**Planned**'s first. Neither disappears and neither is shown twice.

`today` is the page's `snapshot.today`, as on the Grid: the button's, replaced by the index
file's once it arrives, and never the phone's clock. The stale note (`renderStale`, "This
calendar is from Tue 15 Dec.") sits in the shared header, so it shows on both tabs.

### 3.3 Which days have an item

- **A day inside the schedule that would otherwise have no item is a rest day**, as its day
  sheet already says ("Rest day — enjoy it 🎉", `calendar_page.sheet` with `in_schedule`). It
  gets one rest item, graded like a written rest day. The second athlete's November has eight
  such days. Without the item, Wednesday 18 November would be missing from the List while a
  written rest day beside it reads `🛌 Rest day · As asked`, and a 🤒 on the 18th would show
  nowhere on the List. The week's sheet already gives a day behind us this card
  (`calendar_files.cards`, its choice 23); a day from today on gets a rest item still ahead.
- A day outside the schedule with only a constraint diamond (such as a multi-week constraint
  over blank days past the schedule) has no item and no card; signals and constraints appear as
  badges on any day card that is shown, and remain visible on every cell in **Grid**.

### 3.4 Day card layout

A **day card** is one day as the week's sheet draws it (DESIGN_calendar_week_sheet.md §2): a
label line, then one **session card** per item. The session card is the week's sheet's own
card, drawn by the same code (`renderCard`, `.card.day-card` in `miniapp/calendar.css`). The
day card has no box and no border of its own (choice 8).

```text
Yesterday · Mon 14 Dec                                       ›
[ 🏋️ Strength — Legs                              As asked ]
[ ████████████████████████████████████████████████████████ ]
[ 15 of 15 sets · 52 min                                    ]
  ▸ 15 of 15 planned sets · 6 of 6 exercises
Sun 13 Dec                                                   ›
  Long ride: cut from 150 to 120 min
[ 🚴 Long ride                                       Longer ]
[ ██████████████████████████████████████████████▓▓▓▓▓▓      ]
[ 135 of 120 min · 58.1 km                                  ]
  ↑ 610 m   HR 131   RPE 6   Load 142
Sat 12 Dec · 🛌 Rest day · As asked
```

- **Mesocycle headers, left bar, and Deload pill:** whenever consecutive days enter a different
  mesocycle, a clickable mesocycle header (`[swatch] <name> · <start> – <end> ›`) sits above that
  group and opens `plan.html#m=<meso.s>&<files.query>` directly on that mesocycle's sheet
  (`DESIGN_calendar_clickable_meso.md`). Each day inside a mesocycle carries a 3px left colour bar
  in that mesocycle's slot (dashed vertically on deload days, matching `.rail.deload` on
  **🎯 Goals & plan**), and deload days show a `Deload` pill beside the date label. Days outside
  any mesocycle carry no header and no left bar.
- **The label line:** day label (`Today · Tue 15 Dec`, `Yesterday · Mon 14 Dec`, `Tomorrow · Wed
  16 Dec`, else `Sun 13 Dec`), signal emoji badges (`🤒`), constraint diamond (`◆`), optional
  `Deload` pill, right-aligned RHR/HRV recovery readout (`RHR 46 · HRV 41↓`, green within baseline,
  red `↑`/`↓` when unusual, grey when no baseline yet — matching the week sheet, shown on both
  **Done** and **Planned** whenever `day.m` is recorded, such as Today's morning recovery before a
  scheduled session), and a `›` chevron. Today's label is in the accent colour. On a goal's date
  its line (or lines, from `goalsOn`) sits under the label. Tapping the label line opens the
  existing bottom **day sheet** (`openSheet(iso)`), giving the full planned text, coach-change
  reasons, signals, constraints, and gym log link. Closing the day sheet shows the List again.
- **A session card on Done** is the week's sheet's card as built (its §3):
  - The title, and one word in the card's colour (choice 9): `As asked` (green); the line's
    own gap words with a capital, `Shorter`, `Longer but easier`, `Fewer sets`, `Harder`
    (blue when less, orange when more); `Missed` (red outline); `Trained`, a rest day trained
    through (orange); `Extra`, an activity no session asked for (grey).
  - The bar of done against asked: green for what was done, a blue end for what was left, an
    orange end for what was added. It counts sets when the gym log grades the session, else
    minutes. No bar when nothing was asked.
  - The numbers: `74 of 75 min · 34.2 km`, `15 of 17 sets · 38 min`, `50 min asked` on a
    miss, `65 min · 1.2 km` on an activity no session asked for.
  - A tap on it opens the day sheet, as a tap on the label line does.
- **A session card on Planned:** the title, and the word `Still ahead today` on `today`, else
  `Planned`, in the neutral colour (`--hint`); the minutes asked (`75 min`); the session's
  `summary` short line under them when present. No bar.
- **Under a session card done**, inside the day card:
  - Compact **metric chips** for recorded Garmin stats (`↑ 610 m`, `HR 148`, `215 W`, `RPE 7`,
    `Load 66`). The distance is in the card's numbers, so it has no chip (choice 13).
  - For a strength session with sets: a native `<details>` toggle (with normal `line-height` and
    padding rather than `line-height: var(--tap)`, so a wrapped totals line stays compact, and
    using the browser's own triangle with no literal `▾`), whose summary is the totals line
    (`14 of 18 planned sets · 6 of 7 exercises`). It expands the planned-vs-done comparison rows
    and, on a planned non-rest card (`!card.rest && card.g !== "extra"`) when `day.gym` is
    present, a direct **🏋️ Open the gym log** button. The toggle is omitted when `sets.rows` is
    empty and no gym button is shown. It sits under the card, not inside it: the card is a
    button, and a button cannot hold a toggle.
- **Compact rest cards:** a day card whose only item is a kept or planned rest item (`card.rest`
  and `g` is `ok` or `ahead`, never `Trained` which is `more`) is one slim tappable line that
  opens the day sheet: the label line with its badges (and optional `Deload` pill), then the rest
  card's title and word (`Tue 8 Dec 🤒 · 🛌 Rest day · As asked`), plus a compact second line for
  RHR/HRV when `day.m` is present. Rest days stay visible without wasting vertical space. Any goal
  line or change note sits under it.
- **Change note:** when a session written for the day was dropped, replaced, cut or moved
  (`day.changes` non-empty), a muted one-line summary sits under the label line on both tabs
  (for example, `Easy Aerobic Ride: replaced by Rest Day`, or `Long ride: cut from 150 to 120
  min`). A kept rest day reads `As asked` in green while its Grid cell is blue; the note says why
  at a glance. A note belongs to the day the session was written for, as on the day sheet
  (`DESIGN_calendar_as_written.md §3`).

**One yardstick on the List: what the coach last asked** (choice 8, changed). A session card
grades the session as the week's sheet, the Grid's corner and the day sheet's Done part do. What
`workout generate` wrote stays on the Grid: the cell's fill and the week's last column. Under
its summary bar, **Done** has one line, the week's sheet's second heading, in the words of the
Grid's key: `Day by day, against what the coach last requested`. Sunday 8 November
(`DESIGN_calendar_as_written.md §2`) reads `Longer` in orange over a green bar with an orange
end, `72 of 40 min`, and its change note under the label. Its Grid cell is blue.

### 3.5 Summary bar, navigation, and touch behaviour

- **Summary bar:** sits at the top of `#list-view`, numbers alone:
  - On **Done**: `<done>/<due> done`. `<due>` counts the planned sessions of the list that are
    not rest; `<done>` those among them that are not `miss`, so a session done less or more
    counts as done. This is the closing count of "✅ Done lately" over a month, against what the
    coach asked; the Grid's week column stays against what was written. With nothing due the bar
    is hidden, so Saturday 2 January after a rest day never reads `0/0 done`.
  - On **Planned**: `1 session planned` or `<N> sessions planned` (excluding rest days); hidden
    when N is 0.
- **Which sub-tab shows:** the one she last tapped, **Done** at first, when it has cards; else
  the other one. The empty one is disabled. On Friday 1 January at 09:00, before training,
  **Done** has no card: List shows **Planned**, and yesterday's ride is one `‹` away. When both
  are empty, both are disabled and List says `Nothing in <Month> yet.` (using `monthTitle`, e.g.
  `Nothing in January 2027 yet.`).
- **While a month's file is on its way** (the page has files, and this month's has neither
  arrived nor failed) the rule above waits: List shows `Loading…` alone with both sub-tabs
  enabled and the last-tapped one pressed. A tap on either updates which one she last tapped.
  When a month's file could not be had — or on an instance with no files — List never says
  `Nothing in <Month> yet.`: both sub-tabs are disabled and List shows the one-line pointer to
  **Grid** (§4.3).
- **End-of-schedule note:** on **Planned**, when the shown month runs past `snapshot.end`
  (`endNoteShown(snapshot, month)`), `That's the end of the current schedule.` sits at the foot of
  the list, matching **Grid**.
- **Month stepping (`‹` / `›`):** works identically on **Grid** and **List**, calling
  `loadMonth()` as today. Switching tabs or months scrolls to the top.
- **Touch swipe:** horizontal month swipe stays bound to `#grid-view` only, so vertical
  scrolling in `#list-view` never triggers accidental month turns.
- **A calendar that cannot be read:** `fail()` hides the two header rows and `#list-view` as it
  hides `#grid-view`.

## 4. The month file payload and fallback

### 4.1 Zero growth in the `#c=` keyboard URL

The Calendar button's address fills its budget with day sheets, nearest today first
(`calendar_page.fit`, 4,736 bytes today), so every byte added there would cost a day its sheet.
`calendar_page.snapshot()` and `calendar_page.calendar_url()` do not change at all.

### 4.2 What the month files carry

The week's sheet already put most of it there (DESIGN_calendar_week_sheet.md §6). Each month's
file holds `sheets`: by Monday, the sheet of every begun week that touches the month. A sheet
holds, day by day, one card per item behind us, written by `calendar_files.cards(cal, day)`.
**Done reads those cards** (choice 21). The page takes the days of the month on screen from the
sheets it holds, newest first. Python writes the card; the page draws it.

This design adds three things to the month files:

- **To each card `cards` writes:** `rest`, `m` and `sets`. The week's sheet does not read them.
- **To each day entry from today on:** `ahead`, its items still ahead, for **Planned**.
- **To each day entry with a change:** `changes`.

```json
"sheets": {
  "2026-12-07": {"days": [
    ["2026-12-07", [{"i": "🏋️", "t": "Full-Body Strength (Heavy)", "w": "Fewer sets",
                     "g": "less", "b": [14, 18], "n": "14 of 18 sets · 64 min",
                     "m": ["HR 109", "RPE 5", "Load 14"],
                     "sets": {"h": "14 of 18 planned sets · 6 of 7 exercises",
                              "rows": ["✅ Back Squat; Weighted Pull-Up; Incline DB Press",
                                       "❌ Romanian Deadlift, 3 of 4 sets: 3×6 @ 85 kg",
                                       "❌ Hanging Leg Raise, not done"]}}]],
    …]}},
"days": {
  "2026-12-15": {"x": […], "sheet": […],
                 "ahead": [{"i": "🚴", "t": "Tempo Ride", "g": "ahead", "n": "75 min",
                            "sub": "3 × 12 min at tempo"}]},
  "2026-12-13": {"x": […], "k": […], "sheet": […],
                 "changes": ["Long ride: cut from 150 to 120 min"]}
}
```

`VERSION` stays 1: a page refuses a file of another version (`miniapp/storage.js`), and the
new keys are keys an older page does not read.

Field reference (omitted keys stay absent to keep files compact):

| Key | Where | Meaning |
|---|---|---|
| `i`, `t`, `w`, `g`, `b`, `n` | a card | As the week's sheet writes them (DESIGN_calendar_week_sheet.md §3, §6): icon, title, word, grade against what the coach last asked (`ok`, `less`, `more`, `miss`, `extra`), bar `[done, asked]`, numbers |
| `rest` | a card, an `ahead` item | `1` on every rest item, written or not (including a rest day trained through), so `monthSummary` never counts it as due. The page draws the compact slim line only when `rest` is set and `g` is `ok` or `ahead` (never `Trained`, which is `more`) |
| `m` | a card | Recorded metric chips (below), omitted when empty |
| `sets` | a card | `{"h": totals_line, "rows": [...]}` for strength sessions/activities with sets |
| `ahead` | a day, from today on | Its items still ahead, those `calendar_page.glyph` grades `ahead`. Each holds `i`, `t`, `g` (`ahead`), `n` (the minutes asked, `"75 min"`, when > 0), `sub` (the session's `summary` short line, when present), and `rest` on a rest item (a written rest day emits the same `{"i": "🛌", "t": "Rest day", "g": "ahead", "rest": 1}`, with no `n` or `sub`) |
| `changes` | a day | Short `"<title>: <what>"` lines from `day.changes` (`Changed.what`, without the reason the day sheet quotes) |

`glyph` decides which side an item is on. A session dated today is `ahead` until its activity is
recorded, never `miss`. A rest day is `ahead` until the day is over, then `ok`, or `more` at once
when trained through. A day inside the schedule with no session gets a rest item (§3.3): behind
us, the week's sheet's card already does it (`cards`, its choice 23); from today on, `ahead`
holds one rest item (`{"i": "🛌", "t": "Rest day", "g": "ahead", "rest": 1}`) only when
`not day.results` and `not day.has_unplanned_training()`, so an empty day with a training activity
(load ≥ 25) today shows its `Extra` card on **Done** alone, while one with only a lighter activity
(load 10–24.9) keeps `Rest day` on **Planned** (and beside `Extra` once past), matching a written
rest day (amended 2026-12-13; see `DESIGN_calendar_miniapp.md §3.3`).

**Metric chips (`m`) — single source of truth:**
Built from the `completed_activities` row, rounding on display (`AGENTS.md`). The distance is
not a chip: the card's numbers already end with it (choice 13).
- Elevation gain: `f"↑ {round(elevation_gain_m)} m"` when `elevation_gain_m >= 50`
- Average HR: `f"HR {int(avg_hr)}"` when `avg_hr > 0`
- Average power: `f"{int(bike_avg_watts)} W"` when `bike_avg_watts > 0`
- RPE: `f"RPE {int(rpe)}"` when `rpe` is set
- Load: `f"Load {round(load)}"` where `load = analytics.load.activity_load(act)` when
  `round(load) > 0`

**Strength sets (`sets`):**
Built by `calendar_files.strength_sets(w, act)` (`w` is `None` on `_extra` and has no
`prescribed_sets` on a rest violation). When `w` is present and
`strength.comparison.compare_session(w, act)` returns a comparison,
`cli.common.simple_comparison_lines(compared, carries_gym_log(act))` gives the lines: its first
line (`comparison.totals_line`: `14 of 18 planned sets · 6 of 7 exercises`, plus ` · graded by
time and load` when the watch recorded the session alone) becomes `h` and the rest `rows`.
Otherwise `strength.sets.activity_lines(act)` gives what was lifted: when empty or
`[SETS_NOT_READ]` (watch sets not read yet), `sets` is omitted; else `h` is `"Logged sets"` and
every line is a row.

**Size impact:** an estimate, not measured: 3–7 KB of JSON per month before compression (the
upper end for a month with eight gym sessions, whose `sets.rows` repeat lines the `sheet`
already holds), added to month files of about 15 KB compressed. Well inside
`page_files/sync.py`'s 3-second upload window.

### 4.3 When a month file cannot be had (Grid as `#c=` fallback)

A session card needs the encrypted month file. While a month's file is on its way, List shows
`Loading…` alone. When a month's file could not be had (offline or a failed download), List
disables both sub-tabs and shows `This month could not be loaded. Switch to Grid for the days
near today.` On an instance with no files, List shows `Switch to Grid to see the days near
today.` **Grid** already renders the `#c=` snapshot packed in the button's address and opens
every day sheet near today (choice 18, changed).

## 5. The chat and the terminal

**Done on main** by the week's sheet (commit baffd03, DESIGN_calendar_week_sheet.md §4). This
design changes none of it.

- **The keyboard** has five buttons, in the order the week's sheet kept (choice 22):

  ```text
  [   🏋️ Log Monday's gym   ]   ← optional, when a gym session is coming
  [  📅 Today  | 🗓 Calendar ]
  [ 📈 Progress | 🎯 Goals & plan ]
  [       💬 Talk to me      ]
  ```

- **A typed "what did I do this week?"** (`show_done`, in `ROUTER_PAGE_REPLIES`) gets "Open
  🗓 Calendar below to see how your last days went." and runs nothing (choice 17). A tap on an
  old keyboard's "✅ Done lately" arrives as typed text and gets the same line.
- **The welcome card's** Calendar line reads "🗓 Calendar — your weeks at a glance, and how
  each one went" (choice 17). It holds for the List too.
- **`CompanionRenderer.workout_compare` and `calendar_marked` are gone.** `/workout compare`
  typed in the chat prints the terminal's report, like `/plan show`. `sm workout compare` in
  the terminal is unchanged.
- **`simple_compare_lines`** writes only a day sheet's lines: no heading, no count, no ⏳ line.

### 5.1 Freshness trade-off

Tapping **✅ Done lately** asked Garmin first (`ensure_data`, at most once per
`refresh_minutes`). Opening **🗓 Calendar** never does: it shows what the bot last built. During
the day (`morning-time` to `evening-time`), `bot garmin-check` brings a new activity of at
least `garmin.min_activity_minutes` within `garmin.poll_minutes` (default 15), and submitting a
gym log refreshes the files at once. After `evening-time` nothing does. A shorter activity,
yesterday's activity synced today, and an RPE entered in Garmin after the check pulled the
activity wait for the next full pull: the morning message, a message to the coach, or
"📅 Today" on a day that has a session. Tuesday 21:20: she finishes a ride and opens List. It
still reads `Still ahead today`. Typing "what did I do today?" only brings the pointer back.
Tapping "📅 Today" is the way to ask Garmin, under the same `refresh_minutes` limit "✅ Done
lately" had; once it has pulled, the next open shows the ride.

The `as of ...` stamp says when the bot built the button or last changed the files, not when
Garmin was last asked.

## 6. Code

The week's sheet built the file module, the cards and the chat part (DESIGN_calendar_week_sheet.md
§6). What follows is what this design adds on top of main.

- **`stamind/cli/render/calendar_files.py`** (on main, 191 lines): it holds `cards`,
  `week_sheets`, `month_files`, `index_file` and `gym_log`, and imports `calendar_page`, never
  the reverse. This design adds:
  - `_card` (including its `REST_VIOLATION` branch) and `_extra` put `m` and `sets` on every
    card with an activity; `_rest` puts `rest` (§4.2).
  - `metric_chips(act)` and `strength_sets(w, act)`.
  - `ahead(cal, day)`: the day's items still ahead (with a written rest day emitting the same
    rest item as an empty day), and a rest item on an empty day inside the schedule from today
    on (`calendar_page.in_schedule`) only when `not day.results` and
    `not day.has_unplanned_training()` (amended 2026-12-13).
  - `change_notes(day)`.
  - `month_files` puts `ahead` and `changes` in a day's entry.

  The file grows to about 280 lines.
- **`stamind/cli/render/calendar_page.py`**: unchanged. `snapshot()` and `calendar_url()` are
  untouched.
- **`miniapp/calendar_list_logic.js`** *(new, pure logic under `node --test`;
  `calendar_logic.js` is 668 lines already)*:
  - `splitMonthDays(snapshot, month)` runs on a loaded month (`snapshot.loaded[monthKey(month)]
    === LOADED`; returns empty lists otherwise): **Done** takes the month's days from
    `snapshot.sheets`, newest first; **Planned** takes the month's days with non-empty
    `day.ahead`, plus deduplicated dates in the month with a goal in `snapshot.goals` strictly
    after `snapshot.today`, or on `snapshot.today` when `today` is not in **Done**, in date
    order (§3.2).
  - `listState(snapshot, month, hasFiles, tapped)` returns `{ sub, doneDisabled, plannedDisabled,
    note, endNote, done, planned }`: handles `!hasFiles` (`sub: null`, both disabled, Grid
    pointer), `FAILED` (`sub: null`, both disabled, failed pointer), `undefined`/`LOADING`
    (`sub: tapped`, both enabled, `Loading…`), empty `LOADED` (`sub: null`, both disabled,
    `Nothing in <Month> yet.`), and non-empty `LOADED` (`tapped` when non-empty else the other,
    empty side disabled, `note: ""`, `endNote` set to `END_NOTE` on `planned` when
    `endNoteShown(snapshot, month)` is true).
  - `monthSummary(days, sub)` and `cardModel(snapshot, iso, sub)` (builds a day's label line,
    badges, `meso` via `mesoOn(snapshot, iso)`, `metrics` via `dayMetrics(day)`, `goals` from
    `goalsOn(snapshot, iso)`, change notes, and cards — filling `w` on each `ahead` item as
    `"Still ahead today"` when `iso === snapshot.today`, else `"Planned"`).
  - `withMonth` already joins the sheets of every file the page fetched; `barParts`, `mesoOn` and
    `STRIPS` live in `calendar_logic.js`.
- **`miniapp/calendar_list.js`** *(new)*: the List's DOM (mesocycle headers, left colour bars,
  Deload pill, label lines with RHR/HRV readouts, chips, toggles, summary bar, Planned end note):
  drawing the Grid and drawing the List are two jobs, and `miniapp/calendar.js` is 779 lines
  today. It is handed `element`, `openSheet`, `openGym`, `openMeso`, `renderCard` and
  `renderMetrics`, and imports nothing back from `calendar.js`.
- **`miniapp/calendar.html`**, **`miniapp/calendar.js`**, **`miniapp/calendar.css`**:
  - The `[ Grid | List ]` and `[ Done | Planned ]` header controls and `#list-view`.
  - `start()` reads `files = storage.storageFromHash(window.location.hash)` before the first
    `renderMonth()`, and `renderMonth()` draws whichever tab is active (`Grid` or `List`,
    including the `[ Done | Planned ]` sub-row when on `List`), so `turn()`, `loadIndex()`,
    `fetchMonth()`, and `stepDay()` (crossing months from inside the day sheet) all keep List in
    sync.
  - `renderCard(card, iso, monday = null)` gains two small changes: it appends
    `<span class="day-card-sub">` when `card.sub` is present, and its tap calls `openSheet(iso)`
    directly when `monday` is falsy (keeping `openCard(iso, monday)` for the week's sheet), so
    closing the day sheet returns to the List.
  - CSS: the line that heads **Done** (`AS_ASKED`, already in `calendar_logic.js`), the label
    line, the chips, the slim rest line, `.g-ahead .day-card-word { color: var(--hint); }`,
    `.day-card-sub`, the sets `<details>` summary (normal `line-height` with padding), and one
    new rule for a disabled sub-tab (`.choice:disabled`, which has no look today). The session
    card's CSS is the week's sheet's (`.card.day-card`, `.bar`).
- **Docs:** `docs/ARCHITECTURE.md` (§17 Calendar Mini App, the two new page files) and
  `README.md` (the calendar's List). One amending line each, pointing here, in the implemented
  designs this touches: `DESIGN_calendar_miniapp.md` (the page gains a tab) and
  `DESIGN_calendar_week_sheet.md` (its cards carry three keys it does not read).

## 7. Choices made without asking

The author rules on each. A review may object, in the last column, but never cuts or changes
one. Rows 8 to 17 are choices the first version made without listing them. Rows 18 and 19 were
made during the review. So was row 4's rule for which rest card is compact: its last column
gives the first version's rule. The second version (2026-12-12, §11) changed rows 8, 9, 13, 14
and 17, each with its old wording, and added rows 20 to 22.

| # | Choice | Why | Chosen over | Review |
|---|---|---|---|---|
| 1 | Calendar opens on **Grid** by default (§3.1) | Preserves muscle memory for **🗓 Calendar**; **List** is one tap at the top | Opening on **List** | No objection |
| 2 | Split Today **per item** across Done and Planned (§3.2) | On a two-session day with one done and one ahead, each appears in the right list with no loss or duplication | Putting all of Today in one tab only | No objection. Two-session days are rare (the author: 2 from October to December; the second athlete: 0). Holes closed: the border of a split card (§3.4; a day card has no border since the second version, choice 8); the rule no longer names today: an item still ahead is in Planned, any other in Done (§3.2) |
| 3 | Elevation chip shown only when `elevation_gain_m >= 50` (§4.2) | Avoids noisy `↑ 3 m` chips on indoor or flat sessions while keeping meaningful climbs and hikes | Showing every non-zero elevation | Mild objection: since 1 November each athlete has one activity with a gain between 0 and 50 m, so the threshold guards one chip in six weeks. Not applied: the author rules |
| 4 | Compact single-line cards for plain kept/planned rest days (§3.4) | Keeps rest days visible without turning a recovery week into tall empty boxes | Full-height cards for rest days, or hiding rest days | No objection to the choice. Holes closed: a rest day with no session row gets its card too (§3.3); a card is compact when its only item is a rest item, so a 🤒 or a constraint rides on the slim line. **Changed during the review:** the first version made a rest day with a signal or a change note a full card and did not say what a constraint did: the author's sick days of 8 and 9 December would have been two tall cards (10 December holds a yoga session, a full card either way). To get the first version back, rule: a rest day with a signal or a change note is a full card |
| 5 | Disable the empty `Done` or `Planned` button on pure past/future months (§3.1) | Keeps the header layout stable across months while making it obvious why the other side was auto-selected | Hiding the sub-bar on past/future months | No objection. Holes closed by one rule: the sub-tab last tapped when it has cards, else the other (§3.5). It covers the 1st of the month, and a month with no card at all has its own sentence |
| 6 | Remove `CompanionRenderer.workout_compare` (§5) | Matches `plan show`, `goal list`, and `progress` in `ARCHITECTURE.md §15`; no dead companion path left behind | Keeping the old companion text formatter alive | Agreed. Two leftovers removed with it. **Second version:** built on main by the week's sheet (§5) |
| 7 | Touch swipe stays on `#grid-view` only (§3.5) | Prevents vertical scrolling through cards from triggering accidental month changes | Horizontal swipe on both tabs | No objection. It costs no code: the swipe is bound there today |
| 8 | **Changed in the second version.** One yardstick, what the coach last asked. A day card has no box and no border: a label line, then the week's sheet's session cards, each with its word, colour and bar against what the coach asked. One line heads **Done**: `Day by day, against what the coach last requested` (§3.4). It was: the card's border follows the Grid's fill (what `workout generate` wrote); the pill follows what the coach asked; the List ends with two key rows | The week's sheet does this and is built: the List reuses its card, its CSS and its bar. A bar against what was asked inside a border against what was written would put two yardsticks on one card. It removes the pairing of `list` with `x`, its test, the split-card rule and one of the two key rows. Was: the card looks like its Grid cell, and the pill reads as "✅ Done lately" did | The first version's two yardsticks; or one bordered box per day holding the session cards | **Objection:** one yardstick, the coach's ask, for border and pill; what was written stays on the Grid. It would remove the List's two key rows and the Sunday 8 November case. **Second objection, on cost:** with one yardstick the border is one line (`tint` over the card's own `g`) and needs no key; two need `list` paired with `x` by position, a test that holds the order, the split-card rule and the two key rows. Sunday 8 November would then be orange with `More`, as the Grid's corner is, and Friday 6 November green with `Rest kept`, `↻ Changed` and its change note. Not applied: the author rules. Holes closed either way: which grade `g` is (§4.2), the border of a split card, the key rows |
| 9 | **Changed in the second version.** The card's word is the week's sheet's: the line's gap words with a capital (`Shorter`, `Longer but easier`, `Fewer sets`), `As asked`, `Missed`, `Trained`, `Extra`; on **Planned**, `Planned` and `Still ahead today` (§3.4). It was: `As planned`, `Less`, `More`, `Missed`, `Planned`, `Still ahead today`, `Unplanned`, `Rest kept`, `Rest broken`, `Fewer sets`, with the gap words on a line of their own | The words are built (`gap_words`, the week's sheet's choice 4); Thursday's 100 easy minutes of 60 read `Longer but easier`, not `Less`. Was: short labels | The first version's ten pill words; the gap words in the pill was its "chosen over" | **Objection:** Thursday, 60 minutes of intervals asked, 100 easy minutes ridden: the card reads `100 / 60 min` beside `Less`, because the colour follows the load. The reviewer would put the gap words in the pill ("Longer but easier") and drop `Less`, `More`, `Fewer sets`. Also: the day sheet calls an `Unplanned` activity "not on the plan". Not applied: the author rules |
| 10 | The summary's `<done>/<due>`: done less or more counts as done; rest days, unplanned activities, dropped written sessions and today's sessions still ahead are not due (§3.5) | It is the closing count of "✅ Done lately", over a month | No count | Keep. **Second version, a note:** the week's sheet left its count out (its choice 17): the week's column grades the week, and a count would use another yardstick |
| 11 | **Cut in review (D6).** No total hours in the **Done** summary bar: `<done>/<due> done` alone (§3.5). It was: `<done>/<due> done · 9h 26m`, which required carrying `a` on every card | Total hours left out minor activities and disagreed with 📈 Progress (`counts_in_hours`), and was the only reason for key `a` on every card | Showing hours beside `<done>/<due> done` | **Ruled (D6):** leave monthly hours out |
| 12 | **Cut in review (D6).** Plain `[ Done \| Planned ]` in the sub-row, no day-card counts (§3). It was: `Done (14) \| Planned (16)` | With rest cards on every scheduled day, `Done (30)` is the days in the month, and `Planned (16)` clashed with `9 sessions planned` right under it | Counts on the sub-tab buttons | **Ruled (D6):** plain `[ Done \| Planned ]` without counts |
| 13 | **Changed in the second version and review (D5, D6).** Metric chips: `↑ <m> m`, `HR <n>`, `<n> W`, `RPE <n>`, and `Load <n>` from `activity_load(act)`; no distance chip (already on the card's numbers) (§3.4, §4.2). It was: a distance chip from 0.1 km, and branching `TSS` vs `Load` on `load_method` | One consistent companion word (`Load`) with the exact same number from `activity_load`; drops the `load_method` branch and the `"measured"` / `rpe_divergence` inconsistency | Branching `TSS` vs `Load`; or fewer chips | **Ruled (D5, D6):** the List keeps its chips, using `Load` |
| 14 | **Changed in the second version.** A tap on the label line or on a session card opens the day sheet (§3.4). It was: a tap on the card's header | One sheet, already built; the session card is a button on the week's sheet already | Opening the card in place | Keep |
| 15 | Labels `Today ·`, `Yesterday ·`, `Tomorrow ·` before the date (§3.4) | The days the athlete looks for first | Dates alone | Keep |
| 16 | A day outside the schedule with only a constraint has no card; a goal's date has a card in Planned when strictly after `today`, or on `today` when `today` has no Done card (§3.2, §3.3) | A card with nothing done or planned is noise, and a finished race on `today` should not leave an empty goal card on Planned | A card for every marked day; or keeping `today`'s goal on Planned after the race | Keep. Bug fixed in two-reviewers pass: race day no longer leaves an empty card on Planned once done |
| 17 | **Changed in the second version.** The words `"Open 🗓 Calendar below to see how your last days went."`, `"🗓 Calendar — your weeks at a glance, and how each one went"` (both built by the week's sheet) and `"Logged sets"` (§5, §4.2). It was: `"Open 🗓 Calendar below to see what you've done lately."` and `"🗓 Calendar — your schedule and what you've done"` | The built lines hold for the List too; changing them again would only move words on the athlete's phone | The first version's two lines | Keep |
| 18 | **Changed in review (D6).** While a month's file is on its way, List shows `Loading…` alone; when the file cannot be had (or on an instance with no files), List points to **Grid**, which renders `#c=` (§4.3). It was: plain-text fallback cards inside List built from `#c=` `day.sheet` | Grid already renders `#c=` on the same page, both live instances publish files, and this removes a second card shape, dual `splitMonthDays` branches, and cross-language `PLANNED`/`DONE` heading pins | Plain-text fallback cards inside List | **Ruled (D6):** Grid as `#c=` fallback, matching Progress, details, and the week's sheet |
| 19 | The summary bar shows numbers alone: `11/12 done`, `9 sessions planned` (§3.5). Made during the review | The first version put a title before them (`December so far`, `Done in November`, `Coming up in December`, `Planned in January`), which repeated the month in the header and the pressed sub-tab | Four titles | — |
| 20 | The List is built on main beside the week's sheet. The athlete uses both, picks one, and the other one's code goes (header, §10). New in the second version | GitHub Pages publishes `miniapp/` from main alone: two pages can be compared on a phone only if both are on main | Building the List from the commit before the week's sheet, which shows one at a time; or removing the week's sheet first | — |
| 21 | **Done** draws the cards the week's sheets already carry in each month file while both views coexist; `ahead` holds the items still ahead (§4.2). If the week's sheet loses, §10 moves Done cards onto `days[iso].done` and drops `sheets` | One function writes a card for both pages with no duplicate bytes during comparison, and avoids keeping dead week-bucketing machinery if the week's sheet goes | A `list` per day from the start; or leaving `sheets` behind forever | **Ruled (D6):** move Done into `days[iso].done` and drop `sheets` if List wins (§10) |
| 22 | The keyboard keeps the order the week's sheet built: "📈 Progress" before "🎯 Goals & plan" (§5). New in the second version | It is the order both athletes have today; the comparison is about the calendar | `PLAN_SLOT` 2, "🎯 Goals & plan" first, as the first version's §5.1 had without listing it | — |

## 8. Not handled

- **No tap pulls Garmin for the List.** The page is read-only; daytime updates ride on `bot
  garmin-check` and `after_command()`, and "📅 Today" is the way to ask (§5.1).
- **When the page cannot open** (an old Telegram client, no route to GitHub Pages), the chat has
  no companion view of the past days. `/workout compare` typed with a slash prints the
  terminal's report.
- **An instance that does not publish** shows **Grid** alone (List points to Grid, §4.3). Both
  instances of today publish.
- **Remembering the last open tab across closes.** Calendar opens on **Grid** each time, just as
  Progress opens on Fitness (`DESIGN_progress_page.md §8`).
- **A rolling cross-month feed (`7 days` / `4 weeks`).** In the first days of a month, **Done**
  holds few cards or none; stepping back with `‹` opens the previous month's full **Done** list.
  On Wednesday 2 December, last week is one `‹` away, where "✅ Done lately" showed it at once.
  While the week's sheet is there, last week is also one tap on its last column.
- **Why a week's column reads "🏋️ 1/2".** The week's sheet answers it with its grade lines. The
  List has no such lines: a day's change note says what the coach changed, day by day. If the
  List wins and the week's sheet goes, the grade lines go with it.
- **A week kept in two month files** can differ between them when one file is older and a day in
  that week changed since; the page shows the copy it read last (same as
  `DESIGN_calendar_week_sheet.md §8`; goes away if the week's sheet is removed in §10).

## 9. Tests

- **Python (`tests/test_page_files.py`, beside the month files' tests):**
  - `calendar_files.cards` puts `m` and `sets` on every card with an activity (including a broken
    rest day `Trained` and an `Extra` activity), and none on a miss or a kept rest day; `rest` on
    every rest card, written or not. Update the exact-dict assertions in
    `tests/test_calendar_week_sheet.py` (`CardsTest` and `GymCardTest`) for `rest`, `m`, and
    `sets`.
  - `calendar_files.ahead`: a session still ahead (with `summary`), today's session before its
    activity is recorded, a written rest day today, an empty day inside the schedule today and
    later (one rest item, omitted when `day.has_unplanned_training()` is true) and outside it
    (none), and nothing on a day behind us.
  - `metric_chips`: elevation ≥ 50 m threshold, HR, watts, RPE, `Load` from `activity_load`
    (rounding > 0), and no distance chip. `strength_sets`: planned comparison vs. unplanned
    `activity_lines`, and omitting `sets` on `[SETS_NOT_READ]`. `change_notes`.
  - `month_files()` puts `ahead` and `changes` in a day's entry; no day of `snapshot()`
    carries either.
- **Node (`miniapp/tests/calendar_list.test.mjs`):**
  - `splitMonthDays` on a past month (Done newest-first from the sheets, Planned empty),
    current month on a single-session day (before and after training), current month on a
    two-session day (one done, one ahead), future month (Done empty, Planned chronological),
    and an unloaded/failed month (empty lists). A week across two months gives each month only
    its own days.
  - Skipping blank / constraint-only days; a goal dated strictly after `today` makes a Planned
    card, a goal dated `today` moves off Planned once `today` has a Done card, and a past goal
    makes no Planned card.
  - `listState` on the 1st of the month before training (Planned), after a tap on Planned and a
    step to a past month and back (Planned again), and on an empty loaded month (`sub: null`,
    both disabled, `Nothing in <Month> yet.`); while loading (`undefined` or `LOADING`), both
    sub-tabs stay enabled with `Loading…`; on `FAILED` or `!hasFiles`, `sub: null`, both
    disabled, and the §4.3 Grid pointer instead of `Nothing in <Month> yet.`.
  - `monthSummary` counts (`<done>/<due> done`, singular `1 session planned` / `<N> sessions
    planned`); a rest card (kept or `Trained`) and an `Extra` card are not due.
  - `cardModel` from the sheets' cards and `ahead` (filling `w` on `ahead`, compact only for a
    lone kept/planned rest item, full card for `Trained`, change notes on both tabs, gym button
    only on a planned non-rest card).

## 10. Build order and landing

Two phases, one commit each, so a new page never meets an old file. Pushing to `origin/main`
publishes `miniapp/` to GitHub Pages at once. The chat part is already done (§5).

1. **The month files** gain the card keys (`rest`, `m`, `sets`), `ahead` and `changes` (§4.2,
   the Python of §6). Push, pull on `vm`, restart both bots (`pkill -HUP -f '[s]tamind_bot.py'`),
   then run `sm data publish` on **both** instances (primary and `piupiu`): ordinary commands
   re-upload only the months of the active 10-week window, and the older months need the command.
   The page of today ignores the new keys.
2. **The page:** `[ Grid | List ]` (§3, §4.3). Push only once phase 1's `sm data publish` has
   run on both instances: a month file without `ahead` has no Planned item to draw. Check on a
   phone.

Then the athlete compares the List and the week's sheet (choice 20). The one not picked goes in
a follow-up cleanup:

- **The List goes:** one commit removes its two page files, its header rows and CSS, `ahead`,
  `changes`, and the three card keys (`rest`, `m`, `sets`).
- **The week's sheet goes:** two commits, so **Done** never goes blank on the live site:
  1. **Files:** write each day's Done cards onto `days[iso].done` *beside* `sheets`, pull and
     restart both bots on `vm`, and run `sm data publish` on both instances. The live page keeps
     reading `sheets`.
  2. **Page and cleanup:** switch List to read `days[iso].done`, remove the week's last-column
     button, `openWeek`, `weekSheet`, `week_sheets`, `sheets`, `now`, `page_files/sync.py`'s
     `week_start(months_from)` lookback, and the §8 two-file drift caveat, and mark
     `DESIGN_calendar_week_sheet.md` superseded. Push (GitHub Pages immediately serves the new
     page against files that already carry `days[iso].done`), then pull/restart on `vm` and run
     `sm data publish` on both instances to drop `sheets` from the bucket.

## 11. From the week's sheet

`DESIGN_calendar_week_sheet.md` answers the same problem with a sheet per week, opened from the
week's last column. It was built on 2026-12-11. What follows was brought in on 2026-12-12.

Taken:

- **The session card**: its word, its colour and its bar of done against asked, against what
  the coach last asked (§3.4; choices 8 and 9, changed). The athlete asked for the bar on the
  week's sheet: "so we can see how much was done" (its D3, D4). The List reuses the card's
  Python, drawing code and CSS.
- **One yardstick on a card** (choice 8, changed). What `workout generate` wrote stays on the
  Grid.
- **The cards the month files already carry**: **Done** reads them while both views coexist
  (§4.2, choice 21).
- **The chat as built**: the keyboard's order, the typed line, the welcome card (§5; choices
  17, changed, and 22).
- **No inline `#c=` fallback**: when a month file cannot be had, List points to **Grid**
  (§4.3, choice 18).
- **Completions with no choice in them**: the code as it is on main (`calendar_files.py`,
  `in_schedule`, the file sizes), a toggle that cannot sit inside a button, the distance said
  once (§3.4, §6).

Not taken:

- **A sheet per week, from the week's last column.** It stays on the page while the two are
  compared (choice 20); it is the other answer, not a part of this one.
- **The week's grade lines.** The List is by month; the change notes say what the coach changed,
  day by day (§8).
- **No chips.** The athlete ruled them out of the week's sheet (its D6). This design's D3 asks
  for them, and the athlete ruled that the List keeps them (D5, choice 13).
- **No count.** The week's sheet has no session count (its choice 17); here choice 10 keeps
  `<done>/<due> done`.
- **Closing a day's sheet back to the week.** A day sheet opened from the List closes onto the
  List, with no code for it.

## Decisions Log

| # | Topic | Decision | Why | Source | Date |
|---|---|---|---|---|---|
| D1 | Where "Done lately" moves | Inside **🗓 Calendar** as a `[ Grid \| List ]` tab sharing `‹ Month ›` navigation | Replaces the last plain-text chat dump; lets every month in history be read as cards | Athlete | 2026-12-11 |
| D2 | Done vs. Planned inside List | Two buttons `[ Done \| Planned ]` right below `[ Grid \| List ]` | Mirrors Progress's two-row header; avoids hiding upcoming days of the current month or mixing two sort orders in one scroll | Athlete | 2026-12-11 |
| D3 | Card richness | Rich structured cards in encrypted month files (status pills, planned vs. actual, metric chips, collapsible strength sets, gym log button) with `#c=` fallback | Modern look with zero extra bytes in Telegram's keyboard URL budget | Athlete | 2026-12-11 |
| D4 | Telegram reply keyboard | Remove **✅ Done lately** (5 buttons total); typed `show_done` points to **🗓 Calendar** | One home per view, matching how Week, Goals, Plan, and Progress moved to pages | Athlete | 2026-12-11 |
| D5 | Chips on the List's cards | The List keeps Garmin's numbers as chips, though the week's sheet has none | "Keep the chips", asked whether the week's sheet's "without the chips" (its D6) carries over to the List | Athlete | 2026-12-12 |
| D6 | Two-reviewers simplifications | Approved all six review cuts: Grid as `#c=` fallback (choice 18), no monthly hours on Done (choice 11), plain `[ Done \| Planned ]` without counts (choice 12), change notes only with no `↻ Changed` badge (§3.4), single `Load` chip label (choice 13), and moving Done onto `days[iso].done` while deleting `sheets` if List wins (choice 21, §10) | Reviewed via side-by-side mock-ups; removes visual clutter, conflicting counts/hours, and dead week-sheet scaffolding | Athlete | 2026-12-12 |
