# Design: the week's sheet on the calendar

**Written by Claude (Fable 5.2) · 2026-12-11 · Second version, after Gemini's review · Built 2026-12-11**

This version merges two files, both left as they are: `DESIGN_calendar_week_sheet_claude.md`
(the first version) and `DESIGN_calendar_week_sheet_claude_reviewed_by_gemini.md` (Gemini's
pass over it). §11 lists what changed against the first version.

Amended the same day, after the athlete chose this design (D6). Three ideas and a few
completions come from another design for the same button, left as it is:
`DESIGN_calendar_list_view_reviewed_by_claude.md`. §12 lists them.

Amended 2026-12-12: each card carries three extra keys (`rest`, `m`, and `sets`) for the
Calendar's List tab, which the week's sheet does not read (`DESIGN_calendar_list_view.md` §4.2).

The athlete ruled on six things: D1 to D6 in the Decisions Log. Every other choice in this
document is Claude's or Gemini's, and §7 lists each one for him to rule on.
The mock-ups: https://claude.ai/artifact/KuAPw8sWrQMERV2dJoi1zm.

## 1. The problem

It is Friday 11 December. The athlete taps "✅ Done lately" in the chat. The chat answers with
text: one line per session for the seven days ending today, then a count.

```
🔎 Looking back, Sat Dec 05 to today:
Sat 05 · ✅ 🏋️ Strength — Legs — 50 min (you did 38 min, fewer sets than planned)
      15 of 17 planned sets · 6 of 7 exercises
      …
Sun 06 · ✅ 🚴 Long ride — 150 min (you did 171 min, longer than planned)
Tue 08 · ✅ 🚴 Endurance ride — 60 min (you did 62 min)
Wed 09 · ❌ 🏋️ Strength — Upper body — 50 min
Thu 10 · ✅ 🏃 Easy run — 40 min (you did 31 min, shorter than planned)

4 of 5 sessions done — keep it rolling 💪
```

(The week is invented, the one of the mock-ups.)

Two things are wrong with it.

- **The calendar already says this.** The calendar page colours each of these days, and a tap on
  a day opens its sheet, whose "Done" part holds the same lines. One function writes both
  (`simple_compare_lines`). The chat's text is a second copy, in the one place that cannot show
  a colour or a bar.
- **A line cannot show how much was done.** "You did 31 min" of 40 has to be read and compared.
  The athlete asked for a view where it can be seen.

The calendar lacks one thing the chat's text has: several days on one screen. Reading a week on
the calendar takes seven taps.

## 2. The week's sheet

**A tap on the last column of a week opens that week's sheet** (D1). The last column is the
eighth one, beside Sunday, where an ended week shows its numbers ("🚴 95%", "🏋️ 1/2").

The sheet of the week of 30 November, opened on Friday 11 December:

```
Week of 30 Nov                                             ✕

AGAINST WHAT WAS INITIALLY PLANNED FOR THIS WEEK
🚴 cycling: written 190, done 181 (95%)
🏋️ strength_training: written 2 sessions, done 1, short          (in amber)
🏃 running: written 31, done 32 (103%)

DAY BY DAY, AGAINST WHAT THE COACH LAST REQUESTED
Mon 30
[ 🛌 Rest day                                    As asked ]
Tue 1
[ 🚴 Endurance ride                              As asked ]
[ ██████████████████████████████████████████████████▒▒    ]
[ 58 of 60 min · 26.9 km                                  ]
Wed 2
[ 🏋️ Strength — Upper body                         Missed ]
[ 50 min asked                                            ]
…
Sun 6
[ 🚴 Long ride                                     Longer ]
[ ██████████████████████████████████████████████▓▓▓▓▓▓    ]
[ 171 of 150 min · 71.3 km                                ]
```

- **The first part is the week's grade**, drawn as the Progress page's Weeks tab draws an
  opened week. One line per sport, with its icon, in amber when the sport fell short. Under a
  sport that fell short, one indented line per session that is no longer as `workout generate`
  wrote it, with the coach's reason: `Thu 5 Nov Light gym: replaced by Rest Day, changed Wed 4
  Nov: "sore knee"` (invented). It answers "why does the column say 🏋️ 1/2?". Only an ended
  week has it.
- **The second part is one card per session**, day by day (D3). The day's name ("Mon 30") sits
  above its cards, so a card has the sheet's whole width. §3 says what a card shows.
- **A tap on a card opens that day's sheet**, the one a tap on the day's cell opens: the
  session's text, the sets of a gym session, "🏋️ Open the gym log". The day's sheet is not
  changed by this design.
- **Closing that day's sheet goes back to the week's sheet.** It is Monday. The athlete opens
  last week, taps Saturday's gym card and reads the sets. The ✕ brings the week back, and
  Sunday's ride is one tap away. The ✕ of the week's sheet then goes to the grid. A day's sheet
  opened from its cell closes to the grid, as today.
- **A sheet always opens at its top**, whatever was scrolled before.

**The week under way.** Its last column is empty today. It now reads "so far". Its sheet is
titled "Week of 7 Dec, so far". It has no first part, since a week is graded only once it has
ended. Its cards run from Monday to today. A session still ahead has no card: on Friday morning
the sheet stops at Thursday.

**Which weeks open.** Every week that has begun. Its last column ends with a "›" on a line of
its own, under the numbers or under "so far", so the column reads as something to tap. A week
still ahead shows nothing and opens nothing. The "›" appears with the month's file (§6), a
moment after the grid.

**A week with no card** opens too. The week under way says "Nothing done yet this week." An
ended week says "Nothing recorded for this week." Only a week outside the schedule can end
with no card: inside the schedule, a day with no session is a rest day and has its card (§3).

**It is Monday 14 December, 08:00.** The athlete wants last week. The week under way reads "so
far" and its sheet says "Nothing done yet this week." Last week is the row above. Its column
shows "🚴 95%" with a "›" under it, and a tap opens it. That is one tap more than "✅ Done
lately" needed, and it reaches any past week, which "✅ Done lately" never did.

## 3. A card

A card is one session, or one activity that matched no session. It compares with **what the
coach last asked**, as the chat's lines do and as the corner of a calendar cell does. It does
not compare with what `workout generate` wrote: that is the cell's colour and the sheet's first
part. The two headings of §2 say which is which, in the words of the calendar's own key.

| What happened | Title | Word | Colour | Bar | Numbers |
|---|---|---|---|---|---|
| Done, nothing off | the session's title | As asked | green | done of asked | "62 of 60 min · 28.4 km" |
| Done, off what was asked | the session's title | the line's own words: "Shorter", "Longer but easier", "Fewer sets" | blue when less, orange when more | done of asked | "31 of 40 min · 5.2 km" |
| A gym session graded by its sets | the session's title | as the two rows above | as above | sets counted of sets asked | "15 of 17 sets · 38 min" |
| Done, with no length or no set asked | the session's title | as above | as above | none | what was done alone: "35 min · 5.1 km" |
| Missed | the session's title | Missed | red outline | none | "50 min asked"; nothing when no length was asked |
| Rest day kept | Rest day | As asked | green | none | none |
| A day inside the schedule with no session | Rest day | As asked | green | none | none |
| Rest day trained through | Rest day | Trained | orange | none | "🚴 Evening Ride — 90 min" |
| An activity no session asked for | the activity's name | Extra | grey | none | "30 min · 1.2 km" |
| A session still ahead today | no card | | | | |

- **The word** is not new vocabulary. For a session off what was asked, it is the words the
  line already uses ("shorter than planned", "longer but easier than planned") without "than
  planned", with a capital. "As asked", "Missed", "Trained" and "Extra" are the four new ones.
- **The colour** is the one the day's corner would have: green, blue, orange, a red outline.
  One function gives both (`calendar_page.glyph`). When length and load pull opposite ways
  ("Longer but easier"), the load decides, as it does on the calendar: blue.
- **A gym session graded by its sets** is one whose gym log the calendar grades it by. A gym
  session with no gym log counts minutes, like a ride. The card asks the same function the
  calendar's colours ask, so the two never differ.
- **An activity too small to mention** gets no card, as it gets no line today (amended 2026-12-13:
  unmatched activities appear from load 10 via `calendar_days.MIN_UNPLANNED_LOAD`, while coaching
  adherence and rest-day violations stay at `minor_activity_load_threshold`, 25;
  `DESIGN_calendar_miniapp.md §3.3`).
- **A rest day nobody wrote** gets the rest day's card (choice 23). The week planner writes
  some rest days and leaves other days empty. Inside the schedule an empty day is a rest day:
  its day sheet already says "Rest day — enjoy it 🎉". It is Monday 7 December. In the week of
  30 November, Monday 30 holds a written rest day and Friday 4 holds nothing. Both read "Rest
  day", "As asked". Without this, Friday would be missing from the week.
  - A rest day, written or not, gets its card once the day is over. Today's has none.
  - An empty day with an activity reaching the coaching cutoff (not minor, load ≥ 25) gets that
    activity's "Extra" card alone, as it gets one line today. Amended 2026-12-13: when every
    unmatched activity on an empty day is below the coaching cutoff (load 10–24.9), the day keeps
    its "Rest day · As asked" card beside the "Extra" card(s), matching a written rest day.
  - A day outside the schedule gets no card: outside every mesocycle, or after the last day
    that holds a written session.
- **The numbers** are minutes, or sets, then the distance in km to one decimal. An activity
  with no distance shows none: Garmin's 0 for an indoor ride is not printed as "0.0 km". No
  load, no effort rating, no heart rate: the companion's views keep them out
  (DESIGN_bot_simple_frontend.md §6).

**The bar** (D4). Its whole length is the larger of what was done and what was asked. There is
no bar when nothing was asked: a session with no length, or a gym session whose exercises are
all optional.

- Green is what the athlete did of what was asked.
- A blue end is what was left: 31 of 40 minutes is green for 78% of the bar, then blue.
- An orange end is what was added: 171 of 150 minutes is green for 88% of the bar, then orange.

The colours keep the meaning they have in the calendar's legend: blue less, orange more, and
red only for a missed session. The bar follows the numbers alone. A ride of 58 minutes for 60
is "As asked", within the tolerance the colours use, and its bar still ends with a thin blue
tip.

**The bar counts minutes, or sets, and nothing else.** So the word and the bar can say two
different things (choice 21).

- Tuesday asks for 60 minutes. The athlete rides 60, at a higher load than asked. The card
  says "Harder" in orange, over a bar that is all green.
- Sunday asks for 150 minutes. The athlete rides 171, easy. The card says "Longer but easier"
  in blue, over a bar that ends in orange.

The word says what the bar cannot show.

## 4. The chat

- **"✅ Done lately" leaves the keyboard** (D2). The keyboard becomes: "📅 Today" and
  "🗓 Calendar"; "📈 Progress" and "🎯 Goals & plan"; "💬 Talk to me" alone on the last row.
- **The chat's text of §1 is deleted**, on every instance (choice 12). After this design the
  chat has no wording of its own for a look back.
- **Typing "what did I do this week?"** gets one line under a fresh keyboard: "Open
  🗓 Calendar below to see how your last days went." This is what a typed "show me my week"
  already does. The line is true on an instance that publishes no pages too: its calendar
  opens each day's sheet, and no week's sheet (choice 22).
- **A chat that still shows the old keyboard.** A tap on its "✅ Done lately" sends those words
  as a typed message. The router reads them like any other message and the same line comes
  back, with the new keyboard.
- **`/workout compare` typed in the chat** prints the terminal's report, as `/plan show`
  does. No button and no typed question leads to it.
- **The card `/start` shows** loses its "✅ Done lately" line. Its Calendar line becomes
  "🗓 Calendar — your weeks at a glance, and how each one went". Its "📈 Progress" line moves
  above its "🎯 Goals & plan" line, so the card lists the buttons in the keyboard's order.

## 5. What does not change

- The day's sheet and its lines. `simple_compare_lines` still writes its "Done" part.
- The calendar's cells, corners, numbers and legend.
- The button's address. The week's sheets travel in the files only (§6), so the address stays
  the size it is.
- One file per month shown. The page fetches no second file to open a week.
- `sm calendar`, and `workout compare` in the terminal.
- The Progress page, Google Calendar, the morning message.

## 6. Code

The calendar page reads two things. The **address** is the button's own snapshot, capped near
4.7 KB. The **month files** are one encrypted file per month in the bucket, with no cap
(DESIGN_miniapp_storage.md §4).

**The rule: a month's file carries the whole sheet of every begun week that touches the
month.** The week of 30 November touches November and December, so both files hold its sheet.
The week's numbers already travel this way (`weeks`, DESIGN_calendar_as_written.md §6). The
page opens a week from the file of the month on screen. Python writes the sheet; the page
draws it.

```
"weeks": {"2026-11-30": [["🚴", "95%", 0], …]},
"sheets": {
  "2026-11-30": {
    "grade": [{"icon": "🚴", "line": "cycling: written 190, done 181 (95%)",
               "short": false, "changed": []}, …],
    "days": [["2026-11-30", [{"i": "🛌", "t": "Rest day", "w": "As asked", "g": "ok"}]],
             ["2026-12-01", [{"i": "🚴", "t": "Endurance ride", "w": "As asked", "g": "ok",
                              "b": [58, 60], "n": "58 of 60 min · 26.9 km"}]], …]},
  "2026-12-07": {"now": 1, "days": […]}}
```

`g` is `ok`, `less`, `more`, `miss` or `extra`. `b` is absent where §3 gives no bar, `n` where
it gives no numbers. `days` holds only the days with a card. `grade` is absent on the week
under way, which carries `now`. A `grade` entry is the one the Progress file holds for a sport.

- **`stamind/cli/render/calendar_files.py`** (new). `calendar_page.py` is 445 lines, so the
  new code needs a file of its own. That code reads `calendar_page` (its colours), and
  `month_files` calls that code: left where it is, `month_files` would make an import cycle.
  So `month_files` and `index_file` move to the new file, beside the new `cards(cal, day)`
  and `week_sheets(cal, first, last)`. The new file imports `calendar_page`, never the reverse.
  `gym_log` moves with `month_files`, its only caller. `month_label` stays: `sync.py` reads it
  from `calendar_page`, and the new file can too. `VERSION` stays 1: an older page ignores a
  key it does not know, and the page refuses a file of another version.
  - `cards` walks the results `_done_lines` walks (those not still ahead, then
    `day.worth_showing()`). It reuses `off_plan_gaps`, `glyph`, `icon`, `simple_activity_line`
    and `simple_activity_minutes`. A day before today, inside the schedule, that would have no
    card gets the rest day's card (§3). `calendar_page._in_schedule` says which days are inside
    the schedule, and loses its underscore.
  - `week_sheets` gives, by Monday, each week that has begun and touches `first` to `last`:
    its days from Monday to the earlier of Sunday and today.
  - `month_files` adds `sheets` beside `weeks`. It writes a file only for a month whose first
    day the calendar holds.
- **`stamind/page_files/sync.py`**: `build` reads the calendar from the Monday on or before the
  first day of the first month it writes. Without it, that month's first week would lack its
  first days. The index file's `from` and `to` come from the window, so they do not move.
- **`stamind/analytics/adherence.py`**: `_graded_by_sets` loses its underscore. `cards` asks it
  whether the gym log grades the session, and takes the sets counted and asked from its answer.
- **`stamind/cli/render/progress_page.py`**: `_sport` loses its underscore. `week_sheets` calls
  it for each sport of the grade.
- **`stamind/cli/render/session_lines.py`**: `simple_gap_words` is split in two, the bare words
  and the wrapper that adds "than planned", so the card and the line share one function.
- **`miniapp/calendar_logic.js`**: `withMonth` merges a file's `sheets` as it merges its
  `weeks`. `weekSheet(snapshot, monday)` gives what to draw: the title, the grade lines as
  `progress_logic.js` shapes them, each day's name and cards, or the sentence of an empty week.
  `barParts(done, asked)` gives the green share, the end's share and its colour.
- **`miniapp/calendar.js`**:
  - `renderWeek` draws a button when the page holds the week's sheet: the numbers or "so far",
    then "›". With no sheet the column is drawn as today.
  - `openWeek` fills the box the day's sheet uses.
  - A tap on a card opens its day and remembers the week it came from. Closing the day's sheet
    opens that week again.
  - The card of a day in the other month. In December, the week of 30 November shows Monday
    30's card. Its day sheet lives in November's file. If the page does not hold that file yet,
    it fetches it with `loadMonth`, then opens the day. If the athlete closed the week's sheet
    meanwhile, nothing opens. If the file cannot be had, the week's sheet stays and says "That
    day could not be loaded."
  - Both sheets set the box's scroll to the top when they open.
- **`miniapp/calendar.css`**: the card (the `.card` the details page has), the day's name, the
  bar, the word on one line, and the Progress page's `.short` and `.week-lines .under`.
- **`stamind/chat/keyboards.py`**: the "✅ Done lately" row leaves `SIMPLE_KEYBOARD`; the
  welcome card (§4).
- **`stamind/chat/routing.py`**: `show_done` stays in `ROUTER_INTENTS`, so the typed question
  is still recognised. It moves from `ROUTER_INTENT_ARGV` to `ROUTER_PAGE_REPLIES`, and its
  `ROUTER_ECHO` entry goes. `messages.py` needs no change: it already sends the line of any
  name in `ROUTER_PAGE_REPLIES`.
- **`stamind/cli/render/companion.py`**: `CompanionRenderer.workout_compare` goes, so the
  command prints the terminal's report wherever it runs. `calendar_marked` goes with it:
  `run_workout_compare` is its only caller, and left there it would hide "Marked 3 past
  event(s) on Calendar" from a typed `/workout compare`.
- **`stamind/cli/render/session_lines.py`**: `simple_compare_lines` keeps one job, the lines
  of a day's sheet. What only the chat showed goes: the heading ("🔎 Looking back, …"), the
  closing count, the "Nothing to look back on yet" sentence, and the ⏳ line of a session
  still ahead, which the day's sheet never asks for. The `start`, `end` and `today` parameters
  fed the heading alone and go too, with the code in `calendar_page._done_lines` that cut the
  heading and the count off.
- **Comments that name the button**: `calendar_page.py` (`_done_lines`), `strength_ingest.py`
  (line 80), `cli/common.py` (line 113), `chat/keyboards.py` (line 67).
- **Docs, all built and on main**: DESIGN_bot_simple_frontend.md §5.1 and §6,
  DESIGN_progress_page.md D4, DESIGN_calendar_as_written.md §5, DESIGN_calendar_miniapp.md §1,
  §5 and §6, DESIGN_week_as_written.md ("✅ Done lately" in the chat), DESIGN_miniapp_storage.md
  §4, README.md (the companion's surface), `docs/ARCHITECTURE.md` (§2 the companion, §15 "pages
  alone", §17, the new file's row).

## 7. Choices made without asking

The athlete rules on each. A review may object in the last column; it may not remove or change
a choice. Choice 13 was changed by its author in this version, and says so. Choices 19 to 21
are new in this version. The amendment (§12) changed choice 12, which says so, and added
choices 22 to 24. The athlete ruled on choice 10 (D6).

| # | Choice | Why | Chosen over | Review |
|---|---|---|---|---|
| 1 | A short session's bar is green for what was done, then blue for what was left (§3) | One sentence covers both ends of the bar: green done, blue left, orange added | The mock-up's bar: blue for what was done, grey for the rest | |
| 2 | The bar follows the numbers even inside the tolerance: 58 of 60 is "As asked" with a thin blue tip (§3) | "So we can see how much was done"; no second rule for when a tip shows | A full green bar whenever the word is "As asked" | Gemini: on a gap of load alone, the word and the bar differ. Now choice 21. |
| 3 | A missed session has no bar: a red outline, "Missed", "50 min asked" (§3) | Nothing was done, and a full blue bar would say "less", which the calendar never says of a miss | A bar that is all blue | |
| 4 | The card's word is the line's own gap words; four new words in all (§3) | No second vocabulary to keep in step with the day's sheet | A fixed list of status words | |
| 5 | A card compares with what the coach last asked (§3) | It is what the athlete was told to do that day, and what the day's sheet and the corner already use | What `workout generate` wrote, as the cell's colour does | |
| 6 | The sheet opens with the week's grade lines, in the Weeks tab's words (§2) | A column can read "🚴 82%" over a week of green cards, when the coach cut rides; these lines say why | No first part; or new wording for the calendar | Gemini: keep the Weeks tab's look too (icon, amber, indented lines), not a flat list. Taken. Gemini also notes the line prints `strength_training` with its underscore, as the Weeks tab does. |
| 7 | The two headings reuse the words of the calendar's key (§2) | The athlete wrote those words himself (DESIGN_calendar_as_written.md D10) | "As written" and "As asked" | |
| 8 | The week under way reads "so far"; its sheet runs from Monday to today and lists no session still ahead (§2) | A partial "🚴 40%" on a Wednesday would read as a bad grade; the days ahead are on the grid | Numbers so far; or the rest of the week as planned cards | |
| 9 | Every week that has begun opens, and carries a "›" (§2) | A column of small numbers does not look like a button | Only weeks with numbers; no "›" | Gemini: have the page test whether a file predates this design, so an old file opens no blank sheet. Not taken as written: AGENTS.md wants no backward-compatibility code. Not needed either: a file with no sheets opens nothing (choice 20). Gemini's two sentences for an empty week: taken. |
| 10 | The numbers on a card: minutes or sets, and distance in km to one decimal (§3) | Minutes and sets are what the colours compare; distance is the number an athlete remembers a session by | Minutes alone; or load and effort rating too | **Ruled (D6).** The list-view design gave each card Garmin's numbers as chips: distance, climb, heart rate, power, effort rating, load. Asked whether to bring them in, the athlete said no. |
| 11 | The cards and grade lines travel in the month files only (§6) | The address is nearly full, and both instances publish their pages | Cards in the address for the days near today | |
| 12 | **Changed in the amendment.** The keyboard loses the button and the chat loses the text of §1, on every instance. The typed question gets one line. `/workout compare` typed in the chat prints the terminal's report (§4). It was: the text of §1 stays for an instance that publishes no pages, and for a typed `/workout compare` | The text was a second copy of the day's sheet, kept for an instance that does not exist: both publish. Deleting it removes a renderer, a heading, a count, three parameters and a test (§6) | The first wording of this choice; or keeping the button where no pages are published | Gemini: "📈 Progress" keeps its command button where no pages are published, and this does not. The welcome card promises "how each one went" there too. Fine while both instances publish. Cost of the change: an instance with no pages reads a week one day's sheet at a time. |
| 13 | **Changed in this version.** Closing a day's sheet opened from a card goes back to the week's sheet (§2). It was: closing returns to the grid | Gemini's objection: reading two sessions of one week meant opening the week twice | Gemini's own cure, a "← Week of …" button beside the ✕; and the first version's return to the grid | Gemini objected to the first version. This version takes the objection without a new button. |
| 14 | The day's sheet keeps its lines (§5) | It holds the sets and the session's text, which a card has no room for | Cards in the day's sheet too | |
| 15 | The keyboard's order after the removal (§4) | No slot constant changes; "💬 Talk to me" gets a row to itself | "🎯 Goals & plan" before "📈 Progress" | Gemini: the welcome card lists "🎯 Goals & plan" first. Either reorder the card, or set `PLAN_SLOT = 2` and keep "🎯 Goals & plan" first on the keyboard. This version reorders the card. |
| 16 | A rest day trained through reads "Trained", in orange (§3) | The calendar already colours it orange, as more than was asked | Red, as the line's ❌ | |
| 17 | The closing count ("4 of 5 sessions done — keep it rolling 💪") goes with the chat's text (§1) | The column's numbers grade the week; a second count would use another yardstick | A count line at the foot of the week's sheet | |
| 18 | An activity recorded after the evening time is left as §8 says | The fix belongs to the bot's own look for new activities, not to the calendar | Letting that look run after the evening time and hold its questions until morning | |
| 19 | The day's name sits above its cards (§2). Mock-up "C" shows it so; mock-up "2 + C" shows a left column | The card keeps the sheet's whole width, so a long title and "Longer but easier" fit on one line | The left column of mock-up "2 + C" | Gemini's change, made without listing it. Claude agrees. |
| 20 | A month's file carries the whole sheet of every begun week that touches it (§6) | The page opens a week from the file it already has, as it reads the week's numbers. No second fetch to open a week, no "Loading…" in a sheet | The first version and Gemini: cards per day, and the page builds a week from two months' files | Costs: a week across two months is stored twice; the sync reads up to six days earlier; the card of a day in the other month may still need one fetch on a tap (§6). |
| 21 | The bar counts minutes or sets even when the word is about load: "Harder" over a full green bar (§3) | One rule for the bar; the word says the rest | No bar on a gap of load alone; or a second bar for load | Gemini raised it. It reports 15 of the primary instance's 40 sessions off what was asked are off on load alone; not checked, the data is on `vm`. |
| 22 | The line a typed question gets: "Open 🗓 Calendar below to see how your last days went." (§4) | It is true on every instance, so one entry in one table does it. The "›" and the welcome card say that a week opens | "Open 🗓 Calendar below and tap the end of a week to see how it went.", which teaches the tap and is false where no pages are published; or both lines, one per kind of instance | |
| 23 | A day inside the schedule with no session gets the rest day's card, once the day is over (§3) | Its day sheet already calls it a rest day. Without the card the day is missing from the week, while a written rest day beside it reads "As asked" | No card for an empty day, as the first wording had it; or no card for any kept rest day, written or not | From the list-view design, which says the second athlete's November has eight such days; not checked, the data is on `vm`. An empty day trained through reads "Extra", where a written rest day reads "Trained". |
| 24 | Three commits, the chat last (§10) | "✅ Done lately" leaves only once the week's sheet has been seen working on a phone | One commit; or the chat first | From the list-view design. |

## 8. Not handled

- **A session recorded late in the evening.** "✅ Done lately" asked Garmin for news before it
  answered, unless Garmin had been asked in the last 120 minutes. The calendar never asks: it
  shows what the last command left. Between the morning time and the evening time (21:00
  unless set otherwise) the bot looks for new activities by itself, every 15 minutes
  (`garmin.poll_minutes`). It is Thursday, 21:30, and the athlete ends a run. At 22:00 the
  calendar does not show it. It shows after the next command that asks Garmin. "📅 Today" is
  one, when today holds a session and Garmin was last asked more than 120 minutes ago. Failing
  that, it shows on Friday morning.
- **What the bot's own look leaves out**, by day too. It takes an activity of 15 minutes or
  more (`garmin.min_activity_minutes`). A shorter one, an activity of yesterday that the watch
  sent today, and an effort rating entered in Garmin after the look all wait for the next
  command that asks Garmin. A gym log sent from the gym logger does not wait: its card shows
  at once.
- **The "as of" stamp** on the calendar says when the bot built the button. It does not say
  when Garmin was last asked.
- **An instance that publishes no pages** has no week's sheet, and no text in the chat either
  (choice 12). Its calendar opens each day's sheet, 28 days back.
- **When the calendar page cannot open**, the chat has no look back to offer. `/workout
  compare` typed in the chat still prints the terminal's report.
- **A month whose file was written before this is built** has no sheets. Its last column stays
  as it is today until `sm data publish` runs (§10).
- **A week kept in two files** can differ between them, when one file is older and a day of
  that week changed since. The page shows the copy it read last. The week's numbers have the
  same limit today.
- **The Progress page's Weeks tab does not link to the week's sheet.** The calendar takes no
  date in its address.

## 9. Tests

- `cards`: one test per row of §3's table. The word is the line's gap words with a capital. A
  gym session with a gym log counts sets; one without counts minutes. A session with no length
  asked, done or missed, has no bar and clean numbers. A gym session whose exercises are all
  optional has no bar. A distance of 0.0 or 0.04 km prints no km. An empty day inside the
  schedule has the rest day's card once it is over, and none today; with an activity it has the
  "Extra" card alone; outside the schedule it has none.
- `week_sheets` and `month_files`: an ended week has its grade entries, the week under way has
  `now` and none; a week across two months is whole in both files; a week still ahead has no
  sheet; the days stop at today. The calendar read from a Monday in the month before writes no
  file for that month. The address is byte for byte what it was. The tests that call
  `month_files` and `index_file` follow them to the new file: `tests/test_calendar_as_written.py`
  and `tests/test_page_files.py`.
- The chat: the keyboard's rows with and without the page buttons; `show_done` answers with
  its line and runs nothing, wherever the pages are; the welcome card names no button the
  keyboard lacks, in the keyboard's order. Tests that pin the old keyboard: `tests/test_bot.py`
  (lines 228, 238 to 243, 255 and 256), `tests/test_chat_process.py` (line 343).
  `tests/test_chat_coach_run.py` (line 232) uses "✅ Done lately" as its example of a tap
  answered at once, and needs another button.
- The text that goes, in `tests/test_bot.py`: `ALLOWED_PREFIXES` loses `("workout",
  "compare")`; `test_a_look_back_never_stamps_the_calendar` goes, since no tap and no typed
  question reaches the command; `test_page_reply_intents_point_to_keyboard_pages_and_run_nothing`
  gains `show_done`. `test_workout_compare_in_companion_voice`
  (`tests/test_cli_workouts_compare.py`) becomes: under the companion's renderer the command
  prints the terminal's report. `test_the_chat_adds_no_week_line_under_the_days`
  (`tests/test_written_week.py`) goes. `tests/test_simple_render.py` loses its tests of the
  heading and the count. The three test files that call `simple_compare_lines` drop three
  arguments, and their first line is now a session's line, no longer the heading.
- Under node: `barParts` for less, equal, more, and nothing asked. `withMonth` keeps the sheets
  of both files. `weekSheet` for an ended week, for the week under way, and for each empty
  week's sentence. No button without a sheet.

## 10. Build order and landing

Three commits, in this order (choice 24). "✅ Done lately" leaves only once the week's sheet
has been seen working on a phone.

1. **The files.** `calendar_files.py`, `sync.py`, the three renames, the split of
   `simple_gap_words`, and their tests (§6). Once it is on `vm`: restart both bots, since the
   bot keeps the old code in memory, then run `sm data publish` on each instance, so the older
   months' files carry their sheets. The page of today ignores the new key.
2. **The page.** `calendar_logic.js`, `calendar.js`, `calendar.css`, and the tests under node.
   A push to `origin/main` publishes `miniapp/`. Then check on a phone: an ended week opens,
   the week under way opens, a card opens its day, and the ✕ brings the week back.
3. **The chat.** The keyboard, the welcome card, `show_done`, the companion's renderer,
   `simple_compare_lines`, and their tests (§4, §6). Restart both bots, since the bot draws
   the keyboard.

Between 2 and 3 the athlete has both: the button in the chat and the week's sheet. Step 2
before step 1's `sm data publish` would do no harm: a month with no sheet draws its last
column as today.

## 11. Against the first version

Taken from Gemini's review:

- The grade lines keep the Weeks tab's look (§2, choice 6).
- No "0.0 km"; no bar when nothing was asked; a gym session with no gym log counts minutes
  (§3).
- A sheet opens at its top (§2). The "›" sits on a line of its own (§2).
- An empty week says so, in two sentences (§2).
- The welcome card follows the keyboard's order (§4, choice 15).
- "📅 Today" does not always ask Garmin (§8).
- The pinned tests, and the two design docs the first version missed (§6, §9).
- The day's name above its cards (choice 19), and going back to the week (choice 13, without
  Gemini's button).

Not taken from Gemini's review:

- The test for a file that predates this design (choice 9).
- The page building a week from two months' files, with its second fetch on opening a week,
  its "Loading…" and its guards. Choice 20 replaces it.

New in this version, from neither file: choice 20, and the new file `calendar_files.py` that
it and the import cycle call for.

## 12. From the list-view design

`DESIGN_calendar_list_view_reviewed_by_claude.md` answers the same question with another
page: a `[ Grid | List ]` switch on the calendar, and a list of day cards. The athlete chose
this design (D6). What follows was brought in on 2026-12-11.

Taken:

- The chat's text is deleted for good, on every instance (§4, §6, choice 12). This design
  kept it for a typed `/workout compare` and for an instance with no pages.
- A rest day nobody wrote gets a card (§3, choice 23).
- A build order in three commits, the chat last (§10, choice 24).
- Completions with no choice in them: the comments that name the button, the two test files
  that follow `month_files`, `VERSION`, `gym_log` (§6); what the bot's own look leaves out,
  the "as of" stamp, a page that cannot open (§8).

Not taken:

- **Garmin's numbers as chips on a card.** The athlete ruled (D6, choice 10).
- **The `[ Grid | List ]` switch and the Planned list.** D1 chose the week's sheet.
- **The summary bar with hours, and the counts on the tabs.** The column's numbers grade the
  week (choice 17).
- **A second yardstick on a card**, what `workout generate` wrote beside what the coach last
  asked. A card here has one (choice 5).
- **Plain cards from the address when a file is missing.** Here a month with no sheet opens
  no week (choice 11).
- **Sets that unfold inside a card.** Here a card opens the day's sheet (choice 14).
- **A "changed" tag on a card.** The sheet's first part lists the changed sessions (choice 6).
- **"🎯 Goals & plan" before "📈 Progress" on the keyboard.** Choice 15 keeps "🎯 Goals & plan"
  where it is today.

## Decisions Log

| # | Topic | Decision | Why | Source | Date |
|---|---|---|---|---|---|
| D1 | Where the last days go | A sheet per week, opened from the week's last column | His pick over a list of the last seven days under the month (mock-up 2 over 1) | Athlete | 2026-12-11 |
| D2 | "✅ Done lately" in the chat | Removed | His pick over keeping it as a second way into the calendar, or keeping the text | Athlete | 2026-12-11 |
| D3 | What a session shows in the sheet | A card with a bar of done against asked | "C is nice", so that "we can see how much was done"; taken as his pick over plain lines, which he did not confirm in so many words | Athlete | 2026-12-11 |
| D4 | The bar of a session that ran long | What was asked in green, the extra in orange | His first idea was orange then red; Claude objected that red means missed on the calendar; he picked "Green + orange" | Athlete | 2026-12-11 |
| D5 | One design after Gemini's review | This version: the points Claude accepted from Gemini, and whole sheets in each month's file | "Yes, merge", to Claude's account of the review. It approves the merge, not each choice: 13 and 19 to 21 stay his to rule | Athlete | 2026-12-11 |
| D6 | This design against the list-view design | This design is the one to build. Three ideas and the small completions of the list-view design are brought in (§12). Garmin's numbers as chips are not | "…_claude_v2.md is what I want to implement", then "Yes, without the chips". The second approves bringing the ideas in and rules on the chips (choice 10). Choice 12 as changed and choices 22 to 24 stay his to rule | Athlete | 2026-12-11 |
