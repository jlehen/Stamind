# Page navigation: move between the pages without leaving Telegram

**Status:** Designed, not built · **Date:** 2026-12-13 · **Branch:** `page-navigation`

This design comes from an interview with the author on 2026-12-13. §8 lists what he ruled and
what was chosen for him. It builds on DESIGN_miniapp_storage.md (the bucket files) and
DESIGN_calendar_clickable_meso.md (the first link between two pages).

The words this document uses:

- A **page** is one of the five web pages the bot opens inside Telegram: the calendar
  (`calendar.html`), "Goals & plan" (`plan.html`), Progress (`progress.html`), the gym page
  (`index.html`, the gym logger) and the details page (`details.html`, opened by
  "🔎 Tell me more" under a message).
- The **window** is Telegram's in-app browser that shows a page. A tap on a button opens a
  window. Moving from page to page keeps the same window until the athlete closes it.
- The **tab bar** is the row of four buttons this design pins at the bottom of the pages:
  🗓 Calendar, 🎯 Plan, 📈 Progress, 🏋️ Gym.
- A **link** is a tap on an object (a mesocycle, a day, a week, a goal) that opens another page
  on that object.
- **←** is Telegram's back arrow at the top left of the window (Telegram calls it the
  BackButton). When it is hidden, Telegram shows its own "Close" there.
- The **bucket files** are the encrypted files the pages read from Google Cloud Storage
  (DESIGN_miniapp_storage.md). The **index file** holds what belongs to no month: today, the
  goals, the mesocycles, the first and last month that have a file.
- **Published** means the operator set up the bucket and ran `sm data publish`, so the
  pages can read the bucket files. Both live instances are published.
- A **keyboard page button** is a cell of the chat's keyboard that opens a page. Today there
  are four: 🏋️ (the coming gym session), 🗓 Calendar, 🎯 Goals & plan, 📈 Progress.

## 1. The problem

It is Sunday 13 December. The athlete taps 🗓 Calendar. Last week's numbers in the eighth column
look low, so she taps them. The week's sheet shows the grade. She wants the same week in
Progress, beside the weeks before it. She closes the window, goes back to the chat, taps
📈 Progress, picks the Weeks tab and finds the week of 7 December.

Each page is an island. Two links exist today: a mesocycle on the calendar opens it in
"Goals & plan", and a past gym log opens from a day's sheet. Every other move goes through
the chat.

## 2. What it does

It is Sunday 13 December, 19:00. She taps 🗓 Calendar. The tab bar sits at the bottom of the
screen, with 🗓 Calendar marked.

She taps last week's numbers. The week's sheet ends with "📈 In Progress ›". She taps it.
Progress opens on the Weeks tab, with the week of 7 December opened and scrolled into view.
Telegram's ← shows at the top left. She taps ←. The calendar comes back with the week's
sheet open, as she left it. She taps ← again and the sheet closes. The calendar was opened
from the keyboard, so ← is hidden now and Telegram shows "Close".

She taps Tuesday 15. The day's sheet starts with a line "Ski Base · 7 Dec – 10 Jan ›". She
taps it. "Goals & plan" opens on the Ski Base sheet, which ends with
"🗓 Show in the calendar" and "📈 Its record". She taps "📈 Its record". Progress opens on
the Mesocycles tab at Ski Base's card. ← takes her back to "Goals & plan". ← again takes her
to the calendar, with Tuesday's sheet open.

She taps the 🏋️ Gym tab. The gym page opens Tuesday's session, the same one the 🏋️ keyboard
button opens. On Tuesday at the gym she starts the session and ticks two sets. She wants last
week's squat, so she taps 📈 Progress in the tab bar and then the Strength tab. She taps
🏋️ Gym. The gym page comes back with its timers running and her two sets ticked: the page
keeps them on the phone by date, as it does today.

On Wednesday the coach proposes moving Thursday's ride. Under the message she taps
"🔎 Tell me more". The details page shows each changed session with "🗓 Open the day". She
taps Thursday's. The calendar opens on Thursday's sheet, showing the schedule as it stands now,
before she answers. Telegram never lets a window opened from a button under a message send
anything to the bot. So in this window the calendar shows no "📌 Add a signal", no
"💬 Full day in chat" and no 🏋️ Gym tab. ← takes her back to the details page.

## 3. The rules

### 3.1 The tab bar

- It is pinned at the bottom of every page but the details page. The tab of the page on
  screen is marked, and tapping it does nothing.
- It shows only where the pages are published. A tab opens its page from the bucket files,
  and without them that page has nothing to draw.
- Tapping a tab replaces the page on screen. It adds no step to ← (§3.2).
- The 🏋️ Gym tab shows when the `strength-logger` setting is on and the window can send
  (§3.4).
- An open sheet covers the tab bar, like the rest of the page.

### 3.2 ←

← undoes the last tap on an object: first an open sheet, then the page that link opened.

- When a sheet is open, ← does what the sheet's own ‹ or ✕ would do. For example, from the
  signal form it goes back to the day's sheet, and from a day opened from a week it goes back
  to the week.
- When no sheet is open and a link opened the page, ← returns to the page before it.
- Otherwise ← is hidden, and Telegram shows its own "Close".

A page knows that a link opened it because its address carries `n=`, the number of links
behind it. A link adds one, and a tab keeps the number it found. So when she goes
Calendar → (link) Plan → (tab) Progress, ← from Progress returns to the calendar.

The two "‹ Calendar" buttons inside the pages go: one on "Goals & plan" (opened from a
mesocycle), one on the gym page (a past log). ← replaces them. Outside Telegram, the
browser's own back does the same job.

`nav.js` ignores ← once it has started leaving the page. A second quick tap could otherwise
run `history.back()` twice, and on Telegram Web a back with no earlier page moves
web.telegram.org itself back.

### 3.3 Every page can start from the bucket files

A tab or a link opens a page with no keyboard button behind it. So every page must be able to
draw from the bucket files alone.

- "Goals & plan", Progress and the details page can already.
- **The calendar.** When the address has no `#c=` (the snapshot a keyboard button carries),
  the calendar starts from the index file. The index file holds everything the snapshot holds
  except the days and the week numbers, and the month files bring those
  (`calendar_files.index_file`). It shows "Loading…" until the index file arrives, and fetches
  its month file only then, since a month file merges into the data the index file starts.
- **The gym page.** When the address carries no session (`z=` or `s=`) but carries the
  storage keys, the gym page reads the session from the index file's new `gym` field (§6).
  That field holds the same session the 🏋️ keyboard button would carry. When there is none,
  the page says "No gym session in the next 7 days." A bare address, with no storage keys
  either, still shows the demo session.
- **An index file that cannot be had.** The calendar and the gym page say "This could not be
  loaded. Go back and tap again in a moment.", as "Goals & plan" does.

### 3.4 A window that cannot send

Telegram lets a page send to the bot (`sendData`) only in a window opened from a keyboard
button. Today the details page is the only page opened from a button under a message.

A window opened on the details page reads and never sends.

The details page adds `ro=1` ("read only") to its links, and `nav.js` copies it onto every
later link and tab, as it copies the storage keys. A page whose address carries `ro=1`
treats the window as it treats a plain browser today. It hides "📌 Add a signal", signal
editing, "💬 Full day in chat", "📅 Today's sessions" and the 🏋️ Gym tab. A past gym log
opened there shows its text to copy, as in a browser.

Telegram documents no field that tells how a window was opened, so the page does not guess.
The mark lives in the address and not in session storage: on Telegram Web every window is a
frame inside the same browser tab, so session storage would carry Monday's mark into
Tuesday's 🏋️ window, and its log would never reach the bot.

### 3.5 A page keeps its place

Each page writes where it is into its own address (`history.replaceState`). The calendar
writes its month, Grid or List, Done or Planned, and the open day or week; a day opened from
a week writes both, so ← after a reload goes back to the week. "Goals & plan" writes its tab
and its open sheet. Progress writes its tab, its span, the open record and the opened week.

Why: when going back, Telegram's window often loads the page again instead of restoring it.
The page reads its address and draws itself where she left it. A page rewrites only its own
keys and keeps the rest of the address. The keys are the same ones a link uses (§5), so one
reader serves both.

A page the browser restores from its back cache (`pageshow` with `persisted`) loads itself
again. Its address already says where it was. Without this, its start-up code would not
run, and Telegram's ← and bottom button would keep the state of the page she just left:
`telegram-web-app.js` tells Telegram only of a change from what that page last sent.

### 3.6 The chat keyboard

Where the pages are published, the keyboard keeps 🏋️ (when a gym session is coming),
📅 Today, 💬 Talk to me and 🗓 Calendar. 🎯 Goals & plan and 📈 Progress leave it: the tab bar
reaches them. `simple_keyboard_rows` drops the "📈 Progress" text cell there, which would
otherwise come back and run the terminal's chart in the chat. Where the pages are not
published, the keyboard stays as it is today, and no page shows a tab bar.

`/start` and `/help` (`chat/messages.py`) send a published variant of the welcome text
(`keyboards.SIMPLE_WELCOME`), which says: "🗓 Calendar — your weeks at a glance; the bar at its
bottom opens 🎯 Plan and 📈 Progress". The tab is "🎯 Plan" everywhere in the published text.

Three chat replies name a button that leaves the keyboard. `routing.PUBLISHED_PAGE_REPLIES`,
which the bot reads before `ROUTER_PAGE_REPLIES`, gets:

- `show_progress`: "Open 🗓 Calendar below, then 📈 Progress at its bottom, to see how your
  weeks went."
- `show_plan`: "Open 🗓 Calendar below, then 🎯 Plan at its bottom, to see your plan."
- `show_goals`: "Open 🗓 Calendar below, then 🎯 Plan at its bottom, to see your goals."

### 3.7 Telegram's settings, set by each page as it loads

Telegram keeps its buttons and settings from one page to the next in the same window, and
`telegram-web-app.js` sends nothing at start-up. So each page, as it loads, sets them all
itself through `nav.js`:

- ← from `n=` and its open sheet (§3.2).
- Telegram's bottom button (`MainButton`) hidden. The gym page then shows it as it does today.
  This replaces `backToCalendar`'s hiding before it leaves, and covers ← and Android's back
  key too.
- Vertical swipes off (`disableVerticalSwipes`, Bot API 7.7). The gym page already turns them
  off. On the other pages, scrolling up from the top of a long page can close the window
  today. A swipe on the window's header still closes it.
- The closing question "Close anyway?" (`enableClosingConfirmation`, Bot API 6.2): on only on
  the gym page, while a started session has not been sent. "Started" means the clock was
  started or a set ticked, two of the signs `logic.keepsSaved` already reads. Every other page turns
  it off, so it does not follow her to Progress.

## 4. The links

| From | The object | Opens | Today |
|---|---|---|---|
| Calendar, Grid | A mesocycle in the legend | Plan, its sheet | exists |
| Calendar, List | A mesocycle banner | Plan, its sheet | exists |
| Calendar, day's sheet | "🏋️ Open the gym log" | Gym page, the past log | exists |
| Calendar, day's sheet | First line: "Ski Base · 7 Dec – 10 Jan ›" | Plan, its sheet | new |
| Calendar, week's sheet | "📈 In Progress ›", on an ended week | Progress, Weeks, that week opened | new |
| Plan, mesocycle's sheet | "🗓 Show in the calendar" | Calendar, the month it starts, or today's month while it runs | new |
| Plan, mesocycle's sheet | "📈 Its record", once it has started | Progress, Mesocycles, its card | new |
| Plan, goal's sheet | "🗓 Show the day" | Calendar, the goal's day sheet | new |
| Plan, timeline | The "Today, 13 Dec" line | Calendar, today's day sheet | new |
| Progress, Weeks | "🗓 Open the week", under an opened row | Calendar, the week's sheet | new |
| Progress, Mesocycles | "🎯 In Goals & plan", in a record's sheet, or in the mesocycle under way's card, which opens a sheet holding only that link | Plan, its sheet | new |
| Progress, Intensity | "🎯 In Goals & plan", in a mesocycle's sheet | Plan, its sheet | new |
| Progress, Strength | A day's heading ("Tue 8 Dec") | Calendar, that day's sheet | new |
| Details, a proposal | "🗓 Open the day", on each changed session | Calendar, that day's sheet | new |
| Details, a day | "🗓 Open in the calendar" | Calendar, that day's sheet | new |

A day's sheet shows the mesocycle line only on a day inside a mesocycle, and only where the
pages are published. In Progress, the Strength day heading is a link on Progress only. The gym
page's 🕘 sheet draws the same heading, and there it stays plain text, so a tap mid-session
does not leave the gym page.

When the target is not where the link expected:

- **A day or a week whose month file has not arrived.** The sheet opens at once with
  "Loading…" and fills when the file arrives, as stepping from day to day does today. If the
  file cannot be had, the existing "This month could not be loaded." shows.
- **A date outside the calendar's months.** For example, a goal in May when the files reach
  January. The calendar opens on the nearest month it has, with no sheet, and the line
  "The calendar holds <first month> to <last month>."
- **A week or a mesocycle outside Progress's span.** Progress picks the narrowest span that
  holds it: 4 weeks, 3 months, This plan, Everything.
- **A week with no grade, or a mesocycle with no record.** The tab opens at its top, with no
  error.
- **A mesocycle no longer in the plan.** For example, a `plan generate` replaced it. The
  timeline opens with no sheet (DESIGN_calendar_clickable_meso.md §3.3).
- **Two goals on the same day.** The first one's sheet opens.

## 5. Addresses

One new module, `miniapp/nav.js`, owns what every page shares. It builds each link and the tab
bar, runs ←, and answers "can this window send". Each page's own keys are read by its
`*_logic.js`.

Every address is `<page>.html#<page keys>&k=…&b=…&f=…[&gym=1][&ro=1]&n=<links behind>`.

`nav.js` builds every link, the two that exist today included (`calendar.js` `openMeso`,
`logic.loggedAddress`). Each carries `k`, `b`, `f`, `gym`, `ro` and `n` plus one. Today
`loggedAddress` builds `./index.html#s=…&l=…` with no storage keys and `openMeso` no `n=`,
so the past log could show neither ← nor the tab bar.

| Page | Keys |
|---|---|
| `calendar.html` | `mo=YYYY-MM` the month shown; `t=list` (Grid when absent); `sub=planned` (Done when absent); `d=YYYY-MM-DD` the open day; `w=YYYY-MM-DD` the open week, by its Monday. `d` or `w` sets the month when `mo` is absent. `c=` stays the keyboard button's snapshot. |
| `plan.html` | `m=` a mesocycle's start (exists); `g=` a goal's date; `t=guidelines` (Plan when absent). |
| `progress.html` | `t=` the tab; `sp=` the span; `w=` a week's Monday (opens its row on Weeks); `m=` a mesocycle's start (its card on Mesocycles). |
| `index.html` | `z=`, `s=`, `l=` as today, now beside the shared keys. With no session, the session comes from the index file (§3.3). |
| `details.html` | Unchanged. |

`gym=1` is added by `page_files.button_params` when the `strength-logger` setting is on. The
tab bar shows 🏋️ Gym only when the address carries it.

## 6. Bucket files

- **The index file gains `gym`**: `{"s": <session>}`, in the shape `logger.session_payload`
  writes. It is the session the 🏋️ keyboard button carries: the earliest strength session with
  prescribed sets, from today to six days out. It is absent when there is none, or when
  `strength-logger` is off.
  - The pure choice (`keyboards.gym_button`'s loop, `gym_window_end`, `GYM_SPORT`,
    `GYM_WINDOW_DAYS`) moves to `strength/logger.py`, which stays pure, with its tests.
    `keyboards.py` keeps `gym_label`.
  - The read (the setting, then `get_workouts` over the window) moves from
    `chat/app.py::_gym_session` to `page_files/sync.py::coming_gym_session(dbh, today)`. The
    bot already imports `page_files`, so both paths call one function, and nothing outside
    `chat/` imports `chat/`.
  - The index file is rebuilt after every command. Its upload shares a 3-second limit with the
    month files, and the keyboard is also rebuilt on sends that run no command. So the Gym tab
    can lag the keyboard button until the next command, for example from midnight to the next
    Garmin poll. Not handled (§9).
- **The proposal file's cards gain `d`**, each card's date (`proposal_lines.page_content`
  already sorts by it, then drops it).

No schema change, and no new bucket file.

## 7. Touch points

- `miniapp/nav.js` (new): every link, the tab bar, `n=`, `ro=`, ←, the send check, the
  Telegram settings of §3.7, the reload from the back cache.
- `miniapp/nav.css` (new): the tab bar, linked by the four pages that show it. The gym page
  reads `style.css` and the others `calendar.css`, so the bar's style lives in neither.
- `miniapp/calendar.js`, `calendar_logic.js`, `calendar_list.js`: start from the index file,
  read and write the keys of §5, the mesocycle line in a day's sheet, the link in a week's
  sheet, `openMeso` through `nav.js`, send buttons through the send check.
- `miniapp/logic.js`: `loggedAddress` takes the tail `nav.js` builds.
- `miniapp/plan.js`, `plan_logic.js`, `plan.html`: the three sheet links, the Today line, `g=`
  and `t=`, drop `#back`.
- `miniapp/progress.js`, `progress_logic.js`: the three links, `t=`, `sp=`, `w=`, `m=`, the
  narrowest span; `recordCards` and `intensity` keep each mesocycle's start date; the card of
  the mesocycle under way opens a sheet.
- `miniapp/strength_lines.js`: `dayElement` takes an optional tap for its heading.
- `miniapp/details.js`, `details_logic.js`: the two links, carrying `ro=1`.
- `miniapp/app.js`, `index.html`: start from the index file, drop `#back` and
  `backToCalendar`, the closing question, the send check.
- `calendar.html`, `plan.html`, `progress.html`, `index.html`: the tab bar's slot, `nav.css`
  and `nav.js`. `details.html`: `nav.js` only.
- `stamind/strength/logger.py`: the pure choice of the coming gym session, moved from
  `chat/keyboards.py` with its tests.
- `stamind/page_files/sync.py`: `coming_gym_session`; `button_params` adds `gym=1`.
- `stamind/chat/app.py`: `_gym_session` calls `coming_gym_session`; `_page_buttons` drops the
  plan and Progress cells where published.
- `stamind/chat/keyboards.py`, `chat/routing.py`, `chat/messages.py`: the keyboard rows, the
  published welcome text and the three replies of §3.6.
- `stamind/cli/render/calendar_files.py`: `index_file` takes the session.
- `stamind/cli/render/proposal_lines.py`: `d` on each card.
- `docs/ARCHITECTURE.md` §16, §17 and the module lines; amendment notes in
  DESIGN_calendar_clickable_meso.md (‹ Calendar removed), DESIGN_gym_logger.md §6 and §8,
  DESIGN_progress_page.md §5 and DESIGN_calendar_miniapp.md §3.7 (the keyboard).

## 8. Choices

Ruled by the author on 2026-12-13:

1. The tab bar sits at the bottom of the screen.
2. Where the pages are published, the keyboard keeps 🏋️ and 🗓 Calendar only.
3. ← steps back through taps on objects only. Switching tabs adds no step.
4. The gym page shows the tab bar at all times, mid-session included.
5. A day's sheet links to its mesocycle, and a week's sheet to Progress. Not chosen: a goal on a
   day's sheet linking to "Goals & plan", and "🏋️ Log this session" on a day's sheet.
6. "Goals & plan" gets all four links: mesocycle to calendar, mesocycle to its record, goal
   to calendar, the Today line to calendar.
7. Progress links a week to the calendar, a mesocycle to "Goals & plan", and a Strength day to
   the calendar's day sheet, not straight to the gym log.
8. The details page links each day to the calendar, shows no tab bar, and its window never
   sends.

Chosen for the author, to rule:

9. Where the pages are not published, nothing changes: no tab bar, four keyboard buttons.
10. The two in-page "‹ Calendar" buttons go, and ← replaces them.
11. ← closes an open sheet before it leaves the page.
12. Each page keeps its place in its own address (§3.5).
13. The Gym tab shows only when `strength-logger` is on (`gym=1`) and the window can send.
14. The Gym tab with no session coming opens a page that says
    "No gym session in the next 7 days."
15. Every page turns off vertical swipes, as the gym page already does.
16. The gym page asks before closing while a started session has not been sent, and no other
    page asks.
17. The calendar reached by a tab shows "Loading…" until the index file arrives. It keeps no
    copy of the keyboard button's snapshot to draw from meanwhile.
18. The details page marks its window as one that cannot send, with `ro=1` in the address
    that every later link and tab copies. The page does not guess this from Telegram's launch
    data.
19. A date outside the calendar's months opens the nearest month, with a line saying which
    months the calendar holds.
20. Progress picks the narrowest span that holds a link's target.
21. "🗓 Show in the calendar" on a mesocycle opens a month, not the week's sheet.
22. The wording of the welcome text and of the three replies (§3.6), and the tab's name
    "🎯 Plan".

## 9. Not handled

- The scroll position on return. Only a link's target is scrolled into view.
- The Fitness and Intensity charts' bars are not links: they are too thin to tap.
- No animation between pages. Each change loads a page, then its bucket files.
- Opening the gym page for any session but the coming one.
- With no network, a tab opens a page that cannot load. Only the page a keyboard button
  opened has the button's snapshot to fall back on. At a gym with no network, the Gym tab
  cannot reopen the session she left: she closes the window and taps 🏋️.
- The Gym tab can lag the 🏋️ keyboard button until the next command (§6).
- A change of `strength-logger` reaches a page with the next keyboard. Details buttons under
  older messages keep their `gym=1`, which means nothing there.

## 10. Tests

**Node unit tests** (`miniapp/tests/`):

- `nav.js`: building and reading an address, `n=` after a link and after a tab, `ro=1` copied
  onto every link and tab, the send check with and without it.
- The calendar's start from an index file, and its keys.
- Progress's narrowest span, and its `w=` and `m=`.
- `plan_logic`: `g=` and `t=`.

**Python tests:**

- The index file carries `gym` when a session is coming, and not when `strength-logger` is off.
- The bot's 🏋️ button and the index file pick the same session from one
  `coming_gym_session`.
- Proposal cards carry `d`.
- The keyboard rows, published and not.
- `button_params` adds `gym=1` only when `strength-logger` is on.
- The published replies name no button the published keyboard lacks, and the published
  welcome names every published keyboard label (the check `test_welcome_names_every_keyboard_label`
  makes today).

**Browser tests** (`miniapp/tests/sendData.test.mjs`, with Telegram stubbed):

1. The tab bar shows on the four pages with the current tab marked, and not on the details
   page.
2. The calendar opened by a tab, with no `#c=`, draws from the index file and a month file.
3. The chain of §2: calendar week → Progress → ← → calendar with the week's sheet open → ←
   closes it → ← hidden.
4. A page loaded again after ← draws where it was left.
5. A window marked by the details page: the calendar hides the send buttons and the Gym tab.
6. The Gym tab opens the index file's session, and says so when there is none.
7. Every page loaded after the gym page hides Telegram's bottom button.
8. The past log opened from a day's sheet shows ← and the tab bar.
9. The calendar opened by a tab with an index file that cannot be had says so.

**On a phone** (cannot be tested here):

- Android's back key presses ←.
- Telegram keeps its launch values from page to page (its own script reads them back from
  session storage).
- A page restored from the back cache loads itself again.
- The bottom button does not linger over the next page.
- Vertical swipes are off, and the header swipe still closes the window.
- The closing question shows mid-session.
