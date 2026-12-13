# Page navigation: move between the pages without leaving Telegram

**Status:** Implemented · **Date:** 2026-12-13 · **Branch:** `page-navigation`

This design comes from an interview with the author on 2026-12-13, followed by a two-reviewer
review and a later pass by Gemini. §9 lists what the author ruled, what he accepted, and what
the later pass changed. It builds on DESIGN_miniapp_storage.md (the bucket files) and
DESIGN_calendar_clickable_meso.md (the first link between two pages).

The words this document uses:

- A **page** is one of the five web pages the bot opens inside Telegram: the calendar
  (`calendar.html`), Plan (`plan.html`, titled "Goals & plan"), Progress (`progress.html`), the
  gym page (`index.html`, the gym logger) and the details page (`details.html`, opened by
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

Each page is an island. Two links exist today: a mesocycle on the calendar opens it in Plan,
and a past gym log opens from a day's sheet or the List tab. Every other move goes through the
chat.

## 2. What it does

It is Sunday 13 December, 19:00. She taps 🗓 Calendar. The tab bar sits at the bottom of the
screen, with 🗓 Calendar marked.

She taps last week's numbers. The week's sheet ends with "📈 Open in Progress". She taps it.
Progress opens on the Weeks tab, with the week of 7 December opened and scrolled into view.
Telegram's ← shows at the top left. She taps ←. The calendar comes back with the week's sheet
open, as she left it. She taps ← again and the sheet closes. The calendar was opened from the
keyboard, so ← is hidden now and Telegram shows "Close".

She taps Tuesday 15. The day's sheet starts with a line "Ski Base · 7 Dec – 10 Jan ›". She
taps it. Plan opens on the Ski Base sheet, which ends with "🗓 Open in Calendar" (Ski Base is
still under way, so it has no retrospective record yet). She taps ← to close the sheet, then
taps Autumn Base, the finished mesocycle above it. Its sheet ends with "🗓 Open in Calendar"
and "📈 Its record". She taps "📈 Its record". Progress opens on the Mesocycles tab with Autumn
Base's record sheet open. ← closes the record sheet. ← again returns to Plan with Autumn Base's
sheet open. ← closes that sheet, ← returns to the calendar with Tuesday's sheet open, and ←
once more closes it.

She taps the 🏋️ Gym tab. The gym page opens Tuesday's session, the same one the 🏋️ keyboard
button opens. On Tuesday at the gym she starts the session and ticks two sets. She wants last
week's squat, so she taps 📈 Progress in the tab bar and then the Strength tab. She taps
🏋️ Gym. The gym page comes back with its timers running and her two sets ticked: the page
keeps them on the phone by date, as it does today.

On Wednesday the coach proposes moving Thursday's ride. Under the message she taps
"🔎 Tell me more". The details page shows each changed session with "🗓 Open the day ›". She
taps Thursday's. The calendar opens on Thursday's sheet, showing the schedule as it stands now,
before she answers. Telegram never lets a window opened from a button under a message send
anything to the bot. So in this window the calendar shows no "📌 Add a signal", no
"💬 Full day in chat" and no 🏋️ Gym tab. ← closes Thursday's sheet, and ← again takes her back
to the details page.

## 3. The rules

### 3.1 The tab bar

- It is pinned at the bottom of every page but the details page. The tab of the page on
  screen is marked, and tapping it does nothing.
- It shows only where the pages are published. A tab opens its page from the bucket files,
  and without them that page has nothing to draw.
- Tapping a tab replaces the page on screen and drops ← (§3.2): switching tabs starts fresh on
  that tab.
- The 🏋️ Gym tab shows exactly when the 🏋️ keyboard button would: when a gym session is coming
  in the next 7 days (§3.3). A window opened from the details page never has one.
- A past log or another upcoming gym day opened from the calendar is not the coming session,
  so on it the 🏋️ Gym tab is not marked, and it opens the coming session. Opening the coming
  day itself from the calendar marks the 🏋️ Gym tab while keeping ←.
- An open sheet covers the tab bar, like the rest of the page. When the tab bar is shown,
  `nav.css` adds enough bottom padding on `body` (including `env(safe-area-inset-bottom)`) that
  the pinned bar never covers bottom legends, cards or gym actions.

### 3.2 ←

← undoes the last tap on an object: first an open sheet, then the page that link opened.
Tapping a bottom tab starts fresh on that tab, with no ←.

- On every page, when a sheet is open, ← does what the sheet's own ‹ or ✕ would do. On the
  calendar it goes from the signal form or LLM export back to the day's sheet, and from a day
  opened from a week back to the week. On Plan and Progress it closes the open sheet. On the
  gym page it closes whichever of its five sheets is open (search, 🕘, Order, import, the log
  to copy), so one rule holds on every page. With no sheet open, ← leaves a past log as
  "‹ Calendar" does today (§10).
- When no sheet is open and a link opened the page, ← returns to the page before it.
- Otherwise ← is hidden, and Telegram shows its own "Close".

A page knows that a link opened it because its address carries `bk=1`. A link sets `bk=1`, and
a tab drops it. Because the tab page has no `bk=1`, ← hides immediately: tapping 🗓 Calendar in
the tab bar after following a link to Plan never loops Calendar back onto itself, and tapping
🏋️ Gym never leaves ← pointing back to Calendar. If she later follows a new link from that tab,
← returns to that tab and stops there, so pre-tab history never leaks back in. In a details
window, switching tabs on the calendar therefore ends the ← path back to the details page;
closing the window returns straight to the message in chat. Each page in the window's history
keeps its own address, so a yes or no is all ← needs. `history.length` would not do: it counts
the pages ahead too, and on Telegram Web the history of web.telegram.org itself.

The two "‹ Calendar" buttons inside the pages go: one on Plan (opened from a mesocycle), one on
the gym page (a past log). ← replaces them. Outside Telegram, the browser's own back does the
same job.

`nav.js` ignores ← once it has started leaving the page, so a quick second tap cannot move
web.telegram.org itself back.

### 3.3 Every page can start without its keyboard button

A tab or a link opens a page with no keyboard button behind it.

- Plan, Progress and the details page already start from the bucket files.
- **The calendar.** When the address has no `#c=` (the snapshot a keyboard button carries),
  the calendar starts from the index file. The index file holds everything the snapshot holds
  except the days, week numbers, week sheets and `fit` (`calendar_files.index_file`), and the
  month files bring those. The page seeds empty `days`, `weeks`, `sheets` and `loaded` objects
  and marks that it has no snapshot, so `inWindow` stays false: unloaded days render dimmed as
  outside, `daySheet` never shows "This day's details did not fit.", and a List-tab month load
  failure says "This month could not be loaded." without telling her to switch to Grid. It
  shows "Loading…" until the index file arrives, and fetches its month file only then, since a
  month file merges into the data the index file starts. If the index file cannot be had, it
  says "This could not be loaded. Try again in a moment." Plan's failed-load message uses the
  same "Try again in a moment." wording, since a page opened from a tab has no ←.
- **The gym page.** Where the pages are published, the 🗓 Calendar keyboard button also
  carries the 🏋️ button's session, packed as the 🏋️ button packs it, as `gym=`. In a window the
  🏋️ button opened, its own `z=` counts as `gym=`. `nav.js` copies `gym=` onto every link and
  tab, and the Gym tab opens `index.html#z=<gym>`. The key is not `z=` itself: the gym page
  reads `z=` before `s=`, so a past log's link would open the wrong session.

The bot rebuilds the whole keyboard on every send. After a chat command whose reply went out,
it also sends a fresh one when the 🏋️ button's session changed (`_refresh_gym_button`). So
the Gym tab opens the session the 🏋️ button of the same keyboard opens. It works with no
network, since the session rides in the address and her ticked sets are on the phone. A
window opened earlier keeps the session its own keyboard carried (§10).

The calendar button's address grows by `gym=`, up to about 1.9 KB. Telegram refuses a
keyboard past about 9.9 KB in all (DESIGN_calendar_miniapp.md §8). Where the pages are
published, the "Goals & plan" button and its 2 KB leave the keyboard. `calendar_page.calendar_url`
gets those 2 KB added to its budget and counts `gym=` inside it, as it counts the storage keys.
The snapshot keeps the room it has today, and the keyboard's total stays the same. Counted
outside the budget, `gym=` could push the keyboard past the limit, and every send would fail.

### 3.4 A window that cannot send

Telegram lets a page send to the bot (`sendData`) only in a window opened from a keyboard
button. Today the details page is the only page opened from a button under a message.

A window opened on the details page reads and never sends.

The details page adds `ro=1` ("read only") to its links, and `nav.js` copies it onto every
later link and tab, as it copies the storage keys. A page whose address carries `ro=1`
treats sending as a plain browser does today. On the calendar, it hides "📌 Add a signal",
signal editing, "💬 Full day in chat" and "📅 Today's sessions". On the gym page, `app.js`
keeps `inTelegram` (native alerts and confirms) separate from `canSend` (`sendData`,
"Import from text", and choosing between Telegram's bottom button and the browser copy sheet):
a past gym log or an upcoming gym session opened in a `ro=1` window browses in memory without
touching `DeviceStorage` and shows its text to copy, as in a browser, without calling
`sendData`. The gym page's line for a session of another version (`showOutOfDate`)
replaces the page's content and not the whole body, and `nav.js` starts before it. So that
page keeps the tab bar, and a past log keeps ← once `#back` is gone. The details page's buttons
carry no `gym=`, so there is no Gym tab either.

Telegram documents no field that tells how a window was opened, so the page does not guess.
The mark lives in the address and not in session storage: on Telegram Web every window is a
frame inside the same browser tab, so session storage would carry Monday's mark into
Tuesday's 🏋️ window, and its log would never reach the bot.

### 3.5 A page keeps its place

As a link leaves a page, `nav.js` writes that page's place into its own address, once
(`history.replaceState`), keeping any `#c=` snapshot the address already carries. The place is
the page's tab, month or span, and the sheet or row the link sits in: the open day or week on
the calendar (both, for a day opened from a week), the open sheet on Plan, the opened week on
Progress's Weeks tab, or the open mesocycle sheet on Progress's Intensity tab. A tab needs no
such write: a page left by a tab is replaced, and ← never comes back to it.

Why: when going back, Telegram's window often loads the page again instead of restoring it.
The page reads its address and draws itself where she left it. The keys are the ones a link
uses (§5), so one reader serves both.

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

`/start`, `/help` and the routed `"help"` intent (`chat/messages.py`) send a published variant
of the welcome and help cards (`keyboards.SIMPLE_WELCOME`, `SIMPLE_HELP`), which says:
"🗓 Calendar — your weeks at a glance; the bar at its bottom opens 🎯 Plan and 📈 Progress".
The tab is "🎯 Plan" everywhere in the published text.

Three chat replies name a button that leaves the keyboard. `routing.PUBLISHED_PAGE_REPLIES`,
which the bot reads before `ROUTER_PAGE_REPLIES`, gets:

- `show_progress`: "Open 🗓 Calendar below, then 📈 Progress at its bottom, to see how your
  weeks went."
- `show_plan`: "Open 🗓 Calendar below, then 🎯 Plan at its bottom, to see your plan."
- `show_goals`: "Open 🗓 Calendar below, then 🎯 Plan at its bottom, to see your goals."

### 3.7 Telegram's settings, set by each page as it loads

Telegram keeps its buttons and settings from one page to the next in the same window, and
`telegram-web-app.js` sends nothing at start-up. So each page, as it loads, sets them itself
through `nav.js`:

- ← from `bk=` and its open sheet (§3.2).
- Telegram's bottom button (`MainButton`) hidden. The gym page then shows it as it does today
  (when `canSend` is true and no sheet is open). This replaces `backToCalendar`'s hiding
  before it leaves, and covers ← and Android's back key too.
- Vertical swipes off (`disableVerticalSwipes`, Bot API 7.7). The gym page already turns them
  off. On the other pages, scrolling up from the top of a long page can close the window
  today. A swipe on the window's header still closes it.

The closing question "Close anyway?" (`enableClosingConfirmation`, Bot API 6.2) is set by the
gym page on a live session when sending is allowed (`canSend`): on while a started session has
not been sent, off otherwise. A past log and a `ro=1` window never touch it, and an untouched
non-coming upcoming day opened from the calendar never turns it off, so peeking at Friday
mid-workout never clears Tuesday's guard. "Started" means the clock was started or a set
ticked, two of the signs `logic.keepsSaved` already reads. Telegram keeps the setting for the
rest of the window, so on Tuesday at 18:40, with two sets ticked and Progress on screen,
closing the window still asks first. Without the question, Wednesday's 🏋️ would open
Friday's session, and Tuesday's log would stay on the phone, never sent.

Telegram does not document that it keeps the setting from page to page. The phone check of
§11 confirms it. If it does not, the question guards the gym page only, and that is not
handled.

## 4. The links

Every cross-page link shows only where the pages are published (the address carries `k`, `b`
and `f`), including the four links on Plan, which still runs unpublished from its keyboard
button. Inline and row links carry a trailing `›` with a tap-sized target (`min-height: 44px`);
action buttons inside bottom sheets carry no `›`. Inside multi-card lists (Details proposal
cards, Progress Mesocycles cards, Progress Weeks opened rows), links use a subtle secondary
row rather than the solid accent `.full-day` button.

| From | The object | Opens | Today |
|---|---|---|---|
| Calendar, Grid | A mesocycle in the legend (`›`) | Plan, its sheet | exists |
| Calendar, List | A mesocycle banner (`›`) | Plan, its sheet | exists |
| Calendar, day's sheet | "🏋️ Open the gym log" | Gym page, the past log | exists |
| Calendar, day's sheet | "🏋️ Open the gym logger" | Gym page, live upcoming session (unlogged) | added 2026-12-13 |
| Calendar, List (sets block) | "🏋️ Open the gym log" | Gym page, the past log | exists |
| Calendar, day's sheet | First line: "Ski Base · 7 Dec – 10 Jan ›" | Plan, its sheet | new |
| Calendar, week's sheet | "📈 Open in Progress", on a graded ended week | Progress, Weeks, that week opened | new |
| Plan, mesocycle's sheet | "🗓 Open in Calendar", when its month is on or before `plan.last` | Calendar, the month it starts, or today's month while it runs | new |
| Plan, mesocycle's sheet | "📈 Its record", once it has ended | Progress, Mesocycles, its card (opening its sheet when written) | new |
| Plan, goal's sheet | "🗓 Open the day", on a live goal on or before `plan.last` | Calendar, the goal's day sheet | new |
| Plan, timeline | The "Today, 13 Dec ›" row | Calendar, today's day sheet | new |
| Progress, Weeks | "🗓 Open the week ›", under an opened row | Calendar, the week's sheet | new |
| Progress, Mesocycles | A row "🎯 Open in Plan ›" under each mesocycle card | Plan, its sheet | new |
| Progress, Intensity | "🎯 Open in Plan", in a mesocycle's sheet | Plan, its sheet | new |
| Progress, Strength | A day's heading ("Tue 8 Dec ›") | Calendar, that day's sheet | new |
| Details, a proposal | "🗓 Open the day ›", on each changed card that carries `d` | Calendar, that day's sheet | new |
| Details, a day | "🗓 Open in Calendar" | Calendar, that day's month (no sheet) | new |

Details of the conditions above:

- A day's sheet shows the mesocycle line only on a day inside a mesocycle.
- A week's sheet shows "📈 Open in Progress" only when the week has ended and has a grade
  (`!week.now && week.grade.length`), because Progress's Weeks tab skips ungraded weeks.
- On Plan, "🗓 Open in Calendar" and "🗓 Open the day" hide when the target month lies past
  the calendar's `last` month carried on `plan` (falling back to `today + 42 days`,
  `calendar_page.DAYS_AHEAD`, on older files — amended 2026-12-13), and called-off
  goals (which do not appear on the calendar) omit "🗓 Open the day". "📈 Its record" shows
  only once the mesocycle has ended (`meso.e < today`), since an in-progress mesocycle has no
  retrospective record yet.
- On Progress's Mesocycles tab, "🎯 Open in Plan ›" is a row of its own under each mesocycle
  card (whether or not the card opens a sheet, since a button cannot hold a button). Plan-level
  retrospective cards (`plan: 1`, §6) omit this row and are skipped when matching `m=`, so a
  link to a plan's first mesocycle never collides with its plan-level record.
- In Progress, the Strength day heading is a link with `›` on Progress only. The gym page's
  🕘 sheet draws the same heading, and there it stays plain text with no `›`, so a tap
  mid-session does not leave the gym page.
- On Details, a proposal card without `d` (saved before this change deploys) omits its link.
  On a day's details page, "🗓 Open in Calendar" opens that day's month without popping up the
  day's sheet again, since the details page already showed that sheet.

When the target is not where the link expected:

- **A day or a week whose month file has not arrived.** The sheet opens at once with
  "Loading…" and fills when the file arrives, as stepping from day to day does today. If the
  file cannot be had, the existing "This month could not be loaded." shows. When an incoming
  `#d=` link opens a day that has nothing scheduled yet (for example, a proposal adding a
  session to a blank day in a `ro=1` window), `openSheet` is called with `allowEmpty: true` so
  the sheet still opens and shows "Nothing on this day."
- **Returning to a cross-month day or a month outside `#c=`.** When `#c=` is present alongside
  `mo`, `d` or `w` outside the 10-week snapshot window, the calendar waits for `loadIndex()`
  before clamping or judging out of range. When `d` sits in a different month from `mo` (a day
  opened from a cross-month week), `start()` loads `d`'s month as well as `mo`.
- **A date outside the calendar's months.** A safety net for stale links or dates before the
  calendar's first month. A date before the first month opens the first month; a date past the
  last month opens the last month — both with no sheet and the line
  "The calendar holds <first month> to <last month>."
- **A week or a mesocycle outside Progress's span.** Progress picks the narrowest span offered
  by `spansOffered(file)` that holds it: 4 weeks, 3 months, This plan (when a governing plan
  exists), Everything.
- **A week with no grade, or a mesocycle with no record.** The tab opens at its top, with no
  error.
- **A mesocycle no longer in the plan.** For example, a `plan generate` replaced it. The
  timeline opens with no sheet (DESIGN_calendar_clickable_meso.md §3.3).
- **Two goals on the same day.** The first one's sheet opens.

## 5. Addresses

One new module, `miniapp/nav.js`, owns what every page shares. It builds each link and the tab
bar, runs ←, and answers "can this window send". Each page's own keys are read by its
`*_logic.js`.

Every address is `<page>.html#<page keys>&k=…&b=…&f=…[&gym=…][&ro=1][&bk=1]`.

`nav.js` builds every link, the existing ones included (`calendar.js` `openMeso`, and both
`loggedAddress` call sites — day sheet and List tab). Links copy `k`, `b`, `f`, `gym` and `ro`
and set `bk=1`; tabs copy `k`, `b`, `f`, `gym` and `ro` and drop `bk=1`. Today `loggedAddress`
builds `./index.html#s=…&l=…` with no storage keys and `openMeso` no back mark, so the past
log could show neither ← nor the tab bar.

| Page | Keys |
|---|---|
| `calendar.html` | `mo=YYYY-MM` the month shown; `t=list` (Grid when absent); `sub=planned` (Done when absent); `d=YYYY-MM-DD` the open day; `w=YYYY-MM-DD` the open week, by its Monday. `d` or `w` sets the month when `mo` is absent. `c=` stays the keyboard button's snapshot. |
| `plan.html` | `m=` a mesocycle's start (exists); `goal=` a goal's date. |
| `progress.html` | `t=` the tab; `sp=` the span; `w=` a week's Monday (opens its row on Weeks); `m=` a mesocycle's start (its card and record sheet on Mesocycles; on Intensity, "By mesocycle" with its sheet open, the only place Intensity has a link). |
| `index.html` | `z=`, `s=`, `l=` as today, now beside the shared keys. |
| `details.html` | Unchanged. |

## 6. Bucket files

- **The proposal file's cards gain `d`**, each card's date (`proposal_lines.page_content`
  already sorts by it, then drops it).
- **The progress file's plan-level records gain `plan: 1`** (`progress_page._record`, when
  `record["level"] == "plan"`), so `progress_logic.js` can tell plan-level retrospectives from
  mesocycle retrospectives that share the same start date.

No schema change, and no new bucket file.

## 7. Build order

Two phases, one commit each. Phase 1 can ship alone and stay a while without regressing
existing links.

1. **Moving between pages.** `nav.js` and `nav.css`: the tab bar (with safe-area body padding),
   `bk=` (set on links, dropped on tabs) and ← (every page's sheets, the gym page's five sheets
   included, and the existing links: `openMeso` and both `loggedAddress` call sites), the
   settings of §3.7, the reload from the back cache, and saving/reading the calendar's own
   place (`mo`, `t`, `sub`, `d`) so returning from an existing link never jumps back to today's
   month. The calendar starting from the index file. The Gym tab through `gym=`. The keyboard,
   the published welcome/help cards (including routed `"help"`) and the three replies of §3.6.
2. **The links.** The twelve new links, `ro=1`, Plan and Progress place-saving (§3.5) and keys
   (`goal=`, `w=`, `t=`, `sp=`, `m=`), the proposal cards' `d`, progress records'
   `plan: 1`, the narrowest span, cross-month day loading, and the out-of-range fallback.

## 8. Touch points

- `miniapp/nav.js` (new): every link, the tab bar, `bk=`, `ro=`, `gym=`, ←, the send check,
  the Telegram settings of §3.7, the place written as a link leaves, the reload from the back
  cache.
- `miniapp/nav.css` (new): the tab bar and body bottom padding with safe-area inset, linked by
  the four pages that show it. The gym page reads `style.css` and the others `calendar.css`,
  so the bar's style lives in neither.
- `miniapp/calendar.js`, `calendar_logic.js`, `calendar_list.js`, `calendar_list_logic.js`:
  start from the index file (no-snapshot mode), read the keys of §5, cross-month and
  `loadIndex`-deferred range handling, the mesocycle line in a day's sheet, the link in a
  graded week's sheet, `openMeso` and both `openGym` call sites through `nav.js`, send buttons
  through the send check (`allowEmpty` on incoming `#d=`).
- `miniapp/logic.js`: `loggedAddress` takes the tail `nav.js` builds.
- `miniapp/plan.js`, `plan_logic.js`, `plan.html`: the three sheet links (hidden when
  unpublished, out of range, called off or not ended), the tappable "Today ›" row, `goal=`,
  drop `#back`, updated load-failure copy.
- `miniapp/progress.js`, `progress_logic.js`: the three links, `t=`, `sp=`, `w=`, `m=`,
  the narrowest span over `spansOffered`; `recordCards` and `intensity` keep each mesocycle's
  start date and respect `plan: 1`.
- `miniapp/strength_lines.js`: `dayElement` takes an optional tap for its heading (adding `›`
  only when tappable).
- `miniapp/details.js`, `details_logic.js`: the two links, carrying `ro=1` (tolerating missing
  `card.d`; day view linking to `mo=` without `d=`).
- `miniapp/app.js`, `index.html`: drop `#back` and `backToCalendar`, wire all five sheets to ←
  (using `syncMainButton`'s list), the closing question, separate `inTelegram` from `canSend`,
  initialize `nav.js` before `showOutOfDate`, count `z=` as `gym=`.
- `calendar.html`, `plan.html`, `progress.html`, `index.html`: the tab bar's slot, `nav.css`
  and `nav.js`. `details.html`: `nav.js` only.
- `stamind/chat/app.py`: `_page_buttons` adds the 🏋️ session to the calendar's address and
  drops the plan and Progress cells where published.
- `stamind/cli/render/calendar_page.py`: `calendar_url` takes the session and, where
  published, the 2 KB more budget.
- `stamind/chat/keyboards.py`, `chat/routing.py`, `chat/messages.py`: the keyboard rows, the
  published welcome and help cards (`/start`, `/help` and routed `"help"`) and the three
  replies of §3.6.
- `stamind/cli/render/proposal_lines.py`: `d` on each card.
- `stamind/cli/render/progress_page.py`: `plan: 1` on plan-level records.
- `docs/ARCHITECTURE.md` §16, §17 and the module lines; amendment notes in
  DESIGN_calendar_clickable_meso.md (‹ Calendar removed), DESIGN_gym_logger.md §6 and §8,
  DESIGN_progress_page.md §5 and DESIGN_calendar_miniapp.md §3.7 and §8 (the keyboard and its
  budget).

## 9. Choices

Ruled by the author on 2026-12-13:

1. The tab bar sits at the bottom of the screen.
2. Where the pages are published, the keyboard keeps 🏋️ and 🗓 Calendar only.
3. ← steps back through taps on objects only. Switching tabs adds no step.
4. The gym page shows the tab bar at all times, mid-session included.
5. A day's sheet links to its mesocycle, and a week's sheet to Progress. Not chosen: a goal on a
   day's sheet linking to "Goals & plan", and "🏋️ Log this session" on a day's sheet (later
   reversed for upcoming unlogged gym days on 2026-12-13, see §10).
6. "Goals & plan" gets all four links: mesocycle to calendar, mesocycle to its record, goal
   to calendar, the Today line to calendar.
7. Progress links a week to the calendar, a mesocycle to "Goals & plan" from both the
   Mesocycles and the Intensity tab, and a Strength day to the calendar's day sheet, not
   straight to the gym log.
8. The details page links each day to the calendar, shows no tab bar, and its window never
   sends.

Chosen for the author, accepted by him as written on 2026-12-13:

9. Where the pages are not published, nothing changes: no tab bar, four keyboard buttons.
10. The two in-page "‹ Calendar" buttons go, and ← replaces them.
11. ← closes an open sheet before it leaves the page, on the calendar, "Goals & plan" and
    Progress. The gym page's sheets keep their ✕ only.
12. A page writes its place into its own address as a link leaves it (§3.5).
13. The Gym tab shows exactly when the 🏋️ keyboard button would, and never in a window opened
    from the details page.
14. With no gym session in the next 7 days, the tab bar has three tabs, as the keyboard has no
    🏋️.
15. Every page turns off vertical swipes, as the gym page already does.
16. The gym page asks before closing while a started session has not been sent. The question
    is expected to stay for the rest of the window (§3.7).
17. The calendar reached by a tab shows "Loading…" until the index file arrives. It keeps no
    copy of the keyboard button's snapshot to draw from meanwhile.
18. The details page marks its window as one that cannot send, with `ro=1` in the address
    that every later link and tab copies. The page does not guess this from Telegram's launch
    data.
19. A date past the calendar's months opens its last month, with a line saying which months
    the calendar holds. This is the usual case for a goal or a mesocycle not yet started.
20. Progress picks the narrowest span that holds a link's target.
21. "🗓 Show in the calendar" on a mesocycle opens a month, not the week's sheet.
22. The wording of the welcome text and of the three replies (§3.6), and the tab's name
    "🎯 Plan".

Changed by a later pass (Gemini, 2026-12-13). The author did not rule on these one by one: he
asked for the decision to be made for him, and all eight are accepted. The sections above
follow them. Each line names the earlier choice it changes, and wins over it:

23. A tab drops ←. Before, a tab kept it: after Calendar → (link) Plan → (tab) Progress, ←
    returned to the calendar. That also made Calendar → (link) Plan → (tab) Calendar show a ←
    that led to the calendar again. Changes the second sentence of choice 3.
24. ← closes the gym page's five sheets too. Replaces the exception in choice 11.
25. "📈 Its record" shows once the mesocycle has ended, not once it has started, and opens the
    record's sheet when one is written. Narrows choice 6.
26. Plan hides its calendar links when the target lies past the calendar's months, and on a
    called-off goal. Before, the link showed and opened the last month with a line. Narrows
    choice 6 and replaces choice 19 for the links from Plan. The line stays as the fallback.
27. A week's sheet links to Progress only when the week has a grade. Narrows choice 5.
28. A day's details page opens the calendar on the day's month, with no sheet. Before, it opened
    the day's sheet. Changes choice 8.
29. A plan's own record card on Progress's Mesocycles tab carries no link to Plan. Narrows
    choice 7.
30. The labels "Open in Progress", "Open in Calendar", "Open the day" and "Open in Plan"; `›`
    on rows and not on a sheet's buttons; a quiet row and not a solid button inside a list of
    cards (§4). Replaces the labels of choices 21 and 22.

## 10. Not handled

- The scroll position on return. Only a link's target is scrolled into view.
- The Fitness and Intensity charts' bars are not links: they are too thin to tap.
- **Amended 2026-12-13 (reversing choice 5's gym-link exclusion):** Upcoming unlogged gym days on
  the calendar day sheet now show **"🏋️ Open the gym logger"** beside **"📋 Export gym for LLM"**
  (including in `ro=1` windows for browsing), opening `index.html#s=…&bk=1` live while keeping the
  bottom **🏋️ Gym** tab unmarked on any day other than the coming session (`DESIGN_gym_logger.md`
  §8).
- A window kept open across a coach change to the coming gym session opens the old session
  from the Gym tab, as a 🏋️ window kept open does today.
- With no network, a tab other than Gym opens a page that cannot load. Only the page a
  keyboard button opened has the button's snapshot to fall back on.
- Edits to a past log that were not sent are lost when ← leaves the gym page, as "‹ Calendar"
  loses them today.
- The one week whose Monday falls in the month before the calendar's first month. A link to
  it opens the first month with no sheet, as a date outside the calendar's months does (§4).

## 11. Tests

**Node unit tests** (`miniapp/tests/`):

- `nav.js`: building and reading an address; `bk=1` set by a link and dropped by a tab; `ro=1`
  and `gym=` copied onto every link and tab; `z=` counted as `gym=`; the send check with and
  without `ro=1`.
- The calendar's start from an index file (no-snapshot mode), its keys, a day in another
  month than `mo`, and the fallback on both sides of the calendar's months.
- Progress's narrowest span over `spansOffered`, its `w=` and `m=`, and `plan: 1`
  records skipped by `m=` and omitting the mesocycle link.
- `plan_logic`: `goal=`, calendar-range gating, ended-only record gating, and called-off goals.

**Python tests:**

- Where published, the calendar's address carries the 🏋️ button's session, and the keyboard
  stays under Telegram's limit with the largest session and snapshot.
- Proposal cards carry `d`.
- Progress plan-level records carry `plan: 1` while mesocycle records do not.
- The keyboard rows, published and not.
- The published replies name no button the published keyboard lacks, and the published
  welcome and help cards (`/start`, `/help`, routed `"help"`) name every published keyboard
  label (the check `test_welcome_names_every_keyboard_label` makes today).

**Browser tests** (`miniapp/tests/sendData.test.mjs`, with Telegram stubbed):

1. The tab bar shows on the four pages with the current tab marked, and not on the details
   page.
2. The calendar opened by a tab, with no `#c=`, draws from the index file and a month file,
   and does not show "This day's details did not fit." while loading.
3. The chain of §2: calendar week → Progress → ← → calendar with the week's sheet open → ←
   closes it → ← hidden; and `Calendar → (link) Plan → (tab) Calendar` leaves ← hidden.
4. A page loaded again after ← draws where it was left (including Intensity `By mesocycle`
   sheet, cross-month day from a week, and older month on a `#c=` calendar).
5. A window marked by the details page: the calendar hides the send buttons, there is no Gym
   tab, and an incoming `#d=` link to an empty day still opens its sheet.
6. The Gym tab opens the session `gym=` carries; with no `gym=` there is no Gym tab.
7. Every page loaded after the gym page hides Telegram's bottom button.
8. The past log opened from a day's sheet or the List tab shows ← and the tab bar, its Gym tab
   opens the coming session, and ← closes an open gym sheet instead of leaving the page.
9. The calendar opened by a tab with an index file that cannot be had says so without telling
   the athlete to go back.

**On a phone** (cannot be tested here):

- Android's back key presses ← (closing open sheets on all four pages, gym included).
- Telegram keeps its launch values from page to page (its own script reads them back from
  session storage).
- A page restored from the back cache loads itself again.
- The bottom button does not linger over the next page.
- Vertical swipes are off, and the header swipe still closes the window.
- The closing question shows mid-session, on the gym page and after a tab to Progress.
- On the gym page mid-session, the pinned tab bar stacked above Telegram's native `MainButton`
  ("Finish") and the safe-area bottom padding feel comfortable and do not cause mis-taps.
