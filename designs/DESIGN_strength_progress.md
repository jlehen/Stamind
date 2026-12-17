# Design: strength progress, by date, by movement and by muscle

**Status:** Built · **Date:** 2026-12-08, built 2026-12-09 · **Branch:** `worktree-strength-progress`

Mocks, with the athlete's real lifts of 16 Nov to 7 Dec 2026:
the three places (https://claude.ai/artifact/LeUDysXeBW7MqzFT7Jdtj6), the groupings
(https://claude.ai/artifact/CTem5zUVPVXccQ4mCsgaxN), the progress marks
(https://claude.ai/artifact/RYE5w5vRVs7f4dMmBk5Skn).

## 1. The problem

It is Monday 30 November, at the gym. The athlete has a tennis elbow and has been trying
variations of the vertical pull to find one that does not hurt: the lat pulldown on 16 November,
the reverse grip pulldown on 23 November, and today the single arm lat pulldown. Before he
starts, he wants to know what he did last time for his back, at what weight, and how it went.

Stamind has all of it, and shows none of it where he is:

- The sets are stored, named by the gym logger (DESIGN_gym_logger.md). `sm strength log` prints
  them in a terminal, one lift at a time: the three pulldowns are three separate lists, and the
  phone has no such view at all.
- The note he typed on the reverse grip card, "Elbow sore at the end", is stored inside the raw
  log (`gym_logs.payload`). It shows again only when the calendar reopens that one day's log in
  the gym logger (DESIGN_gym_logger.md §8); no list of past lifts shows it.
- The Replace search on a gym card lists the 27 vertical pulls of the exercise table, ranked by
  their names, with nothing saying which ones he has tried.

The general need, for any athlete: see quickly the recent strength work, the exercises, the
kilograms and the dates, grouped so that the variations of one job sit together, and see whether
each lift went up or down since last time. The elbow is only the example (D1).

## 2. The rule

One sentence each:

- **The Progress page gets a fifth tab, "Strength": your lifts by date, by movement or by
  muscle.** A switch picks the grouping; the page remembers it.
- **Each gym card gets 🕘: what you did lately in that card's group.** The group is the one the
  Strength tab would put the card in.
- **The Replace search lists first the exercises you have done, with your last time.** It filters
  by the same group.
- **Each lift line says how it compares with its previous time: ▲/▼ kg and ▲/▼ volume.**

At the gym, "the grouping" is whichever of By movement and By muscle was last picked on the
Strength tab; By date is a Progress view only (D8).

## 3. The groupings

Three views of the same lifts, over the span the Progress page already offers (4 weeks, 3
months, this plan, everything; DESIGN_progress_page.md §3). 4 weeks is this week and the three
before it, from Monday, as the page's span counts (`progress_logic.js::spanDates`); the 🕘 sheet
and `-w 4` count the same.

### 3.1 By date

One heading per strength day, newest first, the light days marked "light" (§5). Under it, every
lift of the day in the order it was done, each with its sets, its marks and its card note. The
gym log's session note sits under the day heading.

```
Mon 7 Dec
  [Squat] Belt squat           1×8 @ 80, 1×5 @ 120, 3×5 @ 140   ▼ 10 kg ▼ 2% vol
  Bench press                  1×8 @ 40, 1×5 @ 55, 4×7 @ 65     ▲ 55% vol
Fri 4 Dec
  …
```

(The volume figures here count warm-ups; once the log carries the W tag, §6, they count the
main sets only.)

### 3.2 By movement

Each lift once. A lift whose movement pattern is one of the eight main ones (squat, hinge,
single leg, the two pushes, the two pulls, core and carry; DESIGN_strength_tracking.md §4) is
under that pattern. Isolation work, the `accessory` pattern and the lines with no pattern
(DESIGN_exercise_table.md §3.4), is under each of its main muscles (§3.5 there): the one arm
cable flye under Chest, the triceps pressdown under Triceps, the leg curl under Hamstrings. So
the variations of one job line up: Vertical pull holds the lat pulldown, the reverse grip
pulldown and the single arm lat pulldown, each with its own sets.

On the athlete's four weeks: 14 groups. Vertical pull, Horizontal pull, Vertical push,
Horizontal push, Chest, Shoulders, Triceps (💪); Core and carry, Lower back (🪵); Squat, Hinge,
Single leg, Hamstrings, Calves (🦵).

### 3.3 By muscle

Each main muscle in Garmin's words, a lift under every one of its main muscles: the seated cable
row under Lats and under Traps, the belt squat under Glutes and under Quads. On the athlete's
four weeks: 13 groups, Glutes holding 7 lifts. A lift with no main muscle goes under Other here
too.

### 3.4 A group

A group is a folded row: its region icon (DESIGN_exercise_table.md §3.9), its name, and one line
"5 sessions, 3 exercises · last Mon 7 Dec" ("isolation · " before it for a muscle group of By
movement). A tap opens it in place: its days newest first, each with the group's lifts of that
day, as in §3.1. Several groups can be open at once. The tab and `sm progress strength` show only
the groups with a lift in the span, the most recently trained first; groups last trained the same
day keep the order upper (💪), core (🪵), lower (🦵), patterns before isolation muscles (D22).

Body parts (Back, Legs, Arms, Core) were mocked and dropped: they need a map from Garmin's 17
muscle words to six parts that Stamind would make up, and they answer By muscle's question
again (D3).

## 4. The three places

### 4.1 The Strength tab

`miniapp/progress.html`, a fifth tab after Intensity. It opens on 4 weeks, the 🕘 sheet's and
the terminal's span. Entering the Strength tab sets the span to 4 weeks, and leaving it sets 3
months; a switch among the four other tabs keeps the span picked, as today (`progress.js::draw`).
No span is remembered between two visits (D21). Under the span picker, a row of three:
By date · By movement · By muscle, drawn as Intensity's "By week / By mesocycle" row. Then one
grey line saying what the view groups by, then the days (§3.1) or the folded groups (§3.4).

An athlete with no strength set on record sees "No lifts on record yet. They appear the morning
after a gym session." The terminal keeps its own sentences for that case, which name the commands
for the operator (`cli/strength_log.py`) (D20).

The tab downloads the lifts file (§8). If it cannot be had, the tab says the page's "could not be
loaded" sentence (`progress_logic.js::COULD_NOT_LOAD`), and the other four tabs are unaffected.

The grouping picked and the groups left open are kept in the phone's storage, the one the gym
logger keeps its days in (DESIGN_gym_logger.md §1), under one key the gym page reads too. Its
reading and writing move out of `miniapp/app.js` into a module both pages import. The gym page's
one-time wipe of the phone's storage (`app.js::forgetOldDays`) takes that key too (D18).

### 4.2 The 🕘 sheet on a gym card

A new button on every gym card, in the card's grid of buttons (DESIGN_gym_logger.md §1). A tap
opens a bottom sheet titled with the exercise's words and "· last 4 weeks", then a line naming
its group ("In Vertical pull."), then the group's days over the last 4 weeks, as the Strength
tab shows them. A card in several groups has a section per group: two main muscles under By
muscle (the belt squat: Glutes, then Quads), an isolation lift's muscles under By movement, a
chain's movements under either. ✕ closes it. The tab, this sheet and Replace's Done before (§4.3)
draw a lift's line with one shared module, so a line looks the same in all three (Done before
without its marks, choice 10).

The sheet uses the grouping last picked on the Strength tab among By movement and By muscle; By
movement until one of the two is picked. The span is always 4 weeks: the Progress page remembers
no span (it opens on 3 months), and a span shared by its five tabs would change how the four
existing ones open (D16).

The gym page never waits for the lifts (§8). It draws and logs as today; 🕘 and Done before
(§4.3) appear when the lifts file has arrived, and stay hidden when it never does: no signal, a
keyboard drawn before this change, an instance whose pages are not published (D15).

### 4.3 The Replace search

The card's Replace (DESIGN_gym_logger.md §1) lists the exercises that share a group with the
card, in the grouping in force (§8 gives each exercise its groups): under By movement, the lat
pulldown lists the 27 vertical pulls and the flye the 37 isolation exercises for the chest,
where today it is all 389 `accessory` lines;
under By muscle, the reverse grip pulldown (lats, biceps) lists every lats and every biceps
exercise, so the lat pulldowns already tried are there, and the curls too (D14). A card in Other
(388 lines of the table have no main muscle, the band face pull among them) keeps today's pattern
filter.

"Search every exercise" stays and lifts the filter, as today, and the line beside it names the
filter in force in its ids' words, as today ("— only pull vertical", "— only lats, biceps").

The list has two parts. **Done before**: the exercises of the filter that are on the athlete's
record, the most recently done first, each with its last day, that day's sets and its card note,
over the whole record. **Not done yet**: the rest, in today's order. The search's cap of 40
results (`SEARCH_LIMIT`) cuts the end of the list, so it never cuts Done before. Typed words
narrow both parts. With no filter (Search every exercise, or a chain card's ⇆, which has none
today) and nothing typed, the list stays empty, as today.

The chip's Replace and Chain with (DESIGN_strength_combos.md §6) are unchanged.

## 5. The marks

Each lift line is compared with the same exercise's **previous day that was not light**, over
the whole record. Kilograms compare inside one exercise only (DESIGN_exercise_table.md §3.4): a
single arm pulldown at 65 kg per side is never "less" than a lat pulldown at 120.

- **kg:** the heaviest load of the day against the previous day's: "▲ 5 kg", "▼ 10 kg", nothing
  when equal. On a bodyweight exercise the load is the added load; with none added on both days,
  no kg mark.
- **vol:** reps × kg over the day's main sets (§6), against the previous day's: "▲ 12% vol",
  rounded, nothing when it rounds to 0%. A bodyweight exercise counts reps, whatever is added:
  the added load is the kg mark's (D13). A day with a set timed in seconds rather than counted in
  reps (a hold the watch timed), or a set of a loaded lift whose load was not entered, has no
  kg or vol mark, and is never a lift's previous time, like a watch day. A day has one previous
  time, for both marks. A chain is a bodyweight lift when every movement is one; a key the table
  lacks is a loaded lift, under Other.
- **new:** the exercise's first day on the athlete's record, a day only the watch named apart. A
  later day with no previous time (every earlier day was light, timed, or without its load) has
  no mark.
- **light:** the strength planner's `light` flag on the day's prescription: a light week's
  session, or any session of a taper (DESIGN_strength_tracking.md §10,
  DESIGN_strength_season.md §5). No arrows: lower is the plan, and a later day skips a light day
  when it looks for its previous time. One function gives each day its prescription: on a logged
  day, the revision its log names (`gym_logs.revision_id`), so a light session done a day early
  is still light; on any other day, the session of its date, as today (D12). The strength
  history reads it too, so its count of three skips the same days and its two "(light)" marks
  follow; so do its "prescribed …" words, its "(not prescribed)" marks and its NOT DONE lines
  for that day.

A set whose name only the watch guessed (`named_by = watch`, DESIGN_strength_tracking.md §7)
shows with "(watch)", as `strength log` prints it today, carries no mark, and is never a lift's
previous time (D11).

Orange is more and blue is less, the calendar's colours (DESIGN_calendar_miniapp.md §3.2); new
and light are grey. Every mark is text with an arrow, never a colour alone. The marks are worked
out in Python, once, for the page and the terminal alike (§7).

On the athlete's record: the bench press of 7 Dec is 65 kg as on 4 Dec, with more sets at it, so
"▲ 55% vol" and no kg mark; the belt squat of 7 Dec is "▼ 10 kg" against 150 kg on 30 Nov. The
lat pulldown of 4 Dec reads "▼ 12% vol" against 16 Nov. At 07:11 that Monday the morning adapt
made the session light, but the gym button the athlete opened still held the heavy one, and he
lifted it: 3×7 @ 120, more than on 13 Nov. His log names the heavy session, so 16 Nov is not a
light day (D12), and it is the 4 Dec pulldown's previous time.

## 6. The warm-up tag in the log

The gym logger lets the athlete mark a set W, a warm-up, and keeps it on the phone: the log does
not carry it (DESIGN_gym_logger.md §1, §4). Volume needs it, or it moves with the number of
warm-ups done that day: the bench press of 7 Dec had two warm-up sets, that of 4 Dec one. A row
opens as W when the written session holds a heavier row of the same exercise
(DESIGN_gym_logger.md §1), and a tap flips it: `w` is the marks as the athlete left them.

So each entry of the log, one exercise card's line, gains a list of the positions of its
warm-up sets in its `sets`, and the sets stay `[reps, kg, seconds]` (D17):

```
{"n": "BENCH_PRESS/BENCH_PRESS", "p": 3, "sets": [[8,40,60]], "w": [0]},
{"n": "BENCH_PRESS/BENCH_PRESS", "p": 4, "sets": [[5,55,180]], "w": [0]},
{"n": "BENCH_PRESS/BENCH_PRESS", "p": 5,
 "sets": [[7,65,300], [7,65,420], [7,65,540], [7,65,660]], "w": []}
```

The page writes one entry per written line a card's sets stand for (`logic.js::buildLog`), so
the bench press of 7 Dec is three entries. Positions count from 0.

The new page always writes `w`, `[]` when the entry has no warm-up. An entry with no `w` then
means only one thing: a log sent before this change, whose warm-ups are unknown. Nothing new is
stored: the tag stays in the log kept in `gym_logs.payload`.

Today's readers of a stored log read only the keys they know, so a `w` breaks none of them, and a
log from the new page is safe with a bot still running the old code. Three readers learn to use
it:

- `strength/logger.py::parse_log`, the ingest's check: a `w` must list positions of the entry's
  sets;
- `db/strength.py::logged_sets`, which `attach_lifted` runs on every read of activities and the
  ingest's summary on the log just sent: it marks each set from `w`, and keeps an entry's note
  on that entry's sets. The card's note rides on its last entry (`logic.js::buildLog`), so a
  lift's note is the notes of its entries that day, joined with "; ", as the page joins them
  (`logic.js::mergeAdjacent`);
- `miniapp/logic.js::stateFromLog`, which reopens a past log for an edit: it takes the W marks
  from `w` when the entry carries it, and only guesses from the written session when it does not.

A logged day's lifts are read from its log, as `attach_lifted` already reads them
(DESIGN_strength_planned_vs_done.md §8): each set then carries its own tag and its card's note,
whatever `strength reset` or `strength name` did to the rows of `exercise_sets` since. A day with
no log is read from `exercise_sets`.

Volume compares like with like: when any set of either day carries no tag (a day with no gym
log, a log sent before this change, or a day whose second activity was not logged), both days
count every set.

## 7. The terminal

`sm progress strength [EXERCISE] [--by date|movement|muscle] [-p PATTERN] [-w N|all]`, the
Strength tab's twin beside the four views of DESIGN_progress_page.md §6. The lines are the
page's, the exercise in the terminal's words ("squat: belt squat"), as `strength log` printed it,
the marks as text ("▲ 5 kg ▼ 7% vol"), the card notes under their lift.

- Bare, it is By date over the last 4 weeks, the 🕘 sheet's span and the page's first span
  button: every day in full. `-w N` takes N weeks and `-w all` the whole record, with an
  exercise named or not (D19). The `progress` parser sets `weeks=8` for every view
  (`cli/progress.py`), so the strength view sets 4 of its own.
- `--by movement` and `--by muscle` print one line per group, as the page's folded rows (§3.4).
  `EXERCISE` or `-p` narrows them to the lifts named and prints their days.
- `EXERCISE` keeps the lifts whose words contain it, as `strength log` matches today.

`sm strength log [EXERCISE] [-p PATTERN]` prints one line, "`strength log` is now `progress
strength --by movement`.", then runs that with the same exercise, the same pattern and `-w all`
(D9). Bare, it prints the group rows, close to today's index of lifts. `sm strength exercises`,
the exercise table read out, stays; its "•" (on your record) comes from `sets.own_exercises`, so
a name only the watch guessed is no longer marked.

## 8. The lifts file

The lifts go in a page file of their own, label `strength`, beside the month files, the plan, the
proposal and the progress file (DESIGN_miniapp_storage.md §4). It is built in Python with the
terminal's words, and uploaded after a command when it changed, as the others (D15):

| Key | What |
|---|---|
| `v`, `at`, `today` | As the other files |
| `lifts` | One entry per exercise per day, oldest first: the day, the exercise's key and its words (`vocabulary.words`; `strength_lines.js` prints them through `logic.js::shown`), its groups under By movement and under By muscle, the sets as `set_chunks` writes them, "(watch)" when only the watch named it, the marks as words and direction, the card note |
| `days` | One entry per strength day: light or not, the log's session note |
| `groups` | Each group's name, icon and place in the fixed order (upper, core, lower, patterns before isolation muscles; §3.4), for both groupings. The tab uses it to break ties; the 🕘 sheet lists a card's sections in it |

A group's id is the word it is named for: a pattern (`pull_vertical`), a Garmin muscle (`LATS`),
or `other`. One Python function gives an exercise's groups under each grouping (§3.2, §3.3). The
lifts file and `miniapp/build_exercises.py` both call it, so each catalog row carries its groups
as it carries its region icon (`r`), and `tests/test_miniapp.py` keeps the two in step. The pages
never work a group out; a chain card takes the groups of its movements' rows. `groups` lists
every group, those with no lift included, so a card never done before still has its group: on
30 November the single arm lat pulldown's 🕘 shows Vertical pull. A group with no lift in the
last 4 weeks shows one line in the sheet: "Nothing in Vertical pull in the last 4 weeks."

The label joins `NOT_MONTHS` in `page_files/sync.py`, so its upload does not force the index file
up, and goes up last, after the progress file. `miniapp/storage.js` names it too: its labels are
word for word those of `sync.py`, held together by a test.

Both pages read it through `miniapp/storage.js`: the Strength tab, and the gym page, whose button
gains the bucket parameters the other page buttons carry (`page_files/sync.py::button_params`).
They join the address in `strength/logger.py::session_url`, the one function both callers in
`chat/app.py` use: `_gym_button`, which draws the keyboard, and `_refresh_gym_button`, which
compares its address with the chat's after every command and would otherwise resend the button
each time. They add about 80 bytes to the keyboard; `calendar_page.BUDGET_BYTES` is lowered by
128, as the Progress page did for its button (DESIGN_progress_page.md §5), so the keyboard's
worst case does not grow. The catalog the gym page searches, `miniapp/exercises.json`, gains each
exercise's groups under both groupings, for the 🕘 sheet and the Replace filter.

Estimated on the athlete's record (about 30 strength days and 360 lifts since 3 September): about
50 KB of JSON, about 10 KB compressed, growing by about 5 KB a month. To be measured when built.

## 9. Choices made without asking

The author rules on each. A review may object in the last column; it may not remove or change a
choice.

| # | Choice | Why | Chosen over | Review |
|---|---|---|---|---|
| 1 | The Strength tab opens on By date the first time, then on the last choice (§4.1) | By date answers "what did I do lately", the first words of the request | Opening on By movement | Kept by the author (D23) |
| 2 | The choice and the open groups are kept in the phone's storage, under one key both pages read, which the gym page's wipe of old days leaves alone (§4.1, §4.2) | The gym page must know the last choice; the storage is the one the gym logger uses | A setting in the database | Objection (pragmatic review): sparing the key in the wipe means reading it and writing it back inside an async wipe that runs only on a phone's first gym page; instead, one "not handled" line (a new phone forgets the grouping once, one tap). The review withdrew its objection to keeping the open groups: group ids are fixed words, so the stored list never misleads. Ruled by the author (D18): no exception in the wipe; the open groups are kept |
| 3 | Groups are folded at first; a tap opens one in place, several at once (§3.4) | Fourteen groups open at once is a long scroll | All open | Kept by the author (D23) |
| 4 | Group order: 💪, then 🪵, then 🦵; patterns before isolation muscles (§3.2) | Upper, core, lower reads like a session | Most recent first | Ruled by the author (D22): most recently trained first; this order only breaks ties |
| 5 | A lift with no main muscle and no main pattern goes under "Other" (§3.2) | Every lift must be somewhere | Leaving it out | Kept by the author (D23) |
| 6 | A chain (DESIGN_strength_combos.md §3) is one lift under the group of each of its movements, and is compared with the same chain only (§3, §5) | A chain's movements belong to their groups; its sets are rounds of the whole | Splitting a chain into its movements | Kept by the author (D23) |
| 7 | The 🕘 sheet uses the Strength tab's last span, not a fixed one (§4.2) | One sentence: the sheet shows what the tab would show for that group | A fixed 4 weeks | Replaced by D16: the page remembers no span; a fixed 4 weeks |
| 8 | 🕘 takes the free cell left of ⇆ in the card's button grid (§4.2) | No new row on a card | A row under the sets | Changed (red-team finding 11, the author took the designer's pick): only cards with photos have that cell, so every card gets the three-column grid, 🕘 under 📷's column, the top cell empty without photos |
| 9 | Replace under By muscle lists exercises whose main muscles include every one of the card's (§4.3) | A reverse grip pulldown is a lats-and-biceps exercise; a curl is not a substitute | Any shared muscle | Replaced by D14: it hid the lat pulldowns on the reverse grip card |
| 10 | Replace's Done before covers the whole record, the most recent first, without marks (§4.3) | Choosing a variation needs its last time, however old | The span; marks there too | Kept by the author (D23) |
| 11 | The previous time skips light days, over the whole record (§5) | A light day is lower by plan; the strength history leaves light days out of its count of three | The day before, light or not | Kept by the author (D23) |
| 12 | kg is the heaviest load; vol is a percentage, rounded; no mark when equal or 0% (§5) | Short marks; one decimal of percent is noise | Differences in kg for volume | Kept by the author (D23) |
| 13 | Orange more, blue less, grey new and light; always with an arrow (§5) | The calendar's colours; never colour alone | Green and red | Kept by the author (D23) |
| 14 | A warm-up is the fourth element `1` of a set; v stays 2 (§6) | The smallest change a strict parser can accept | A list per entry; a new version | Changed (red-team finding 2): every set from the new page carries 0 or 1, so a log with no warm-up is not read as an old one. Objection (pragmatic review): carry the tag as a list on each entry instead, `"w": [positions of its warm-up sets]`, `[]` for none, absent on a log sent before the change. Today's `parse_log` and `logged_sets` ignore a key they do not know, so a log from the new page cannot break a bot still running the old code: §13's restart-before-push rule goes, and the readers change only to use the tag. Ruled by the author (D17): a list per entry; §6 and §13 rewritten |
| 15 | Volume counts every set on both days when either has no W tags (§6) | Like with like; no false drop the day the tag arrives | Main sets where known | Kept by the author (D23) |
| 16 | The log's session note shows under its day in By date only (§3.1) | It belongs to the day, not to one lift or group | Nowhere (D1 named the card notes) | Kept by the author (D23) |
| 17 | `sm progress strength` defaults to By date and 8 weeks; with an exercise, the whole record (§7) | The tab's default; the other views' window; `strength log` covered all time | One window for both | Objection (pragmatic review): the `strength log` redirect already passes `-w all`, so one window, 8 weeks, with `-w all` for more, drops the view's own default and §7's sentence about the parser. Ruled by the author (D19): one window, 4 weeks; `-w all` for more, with an exercise too |
| 18 | `sm strength log` passes its exercise and `-p` on, with `-w all` (§7) | The old command keeps working | Dropping its arguments | Extended (red-team finding 12, the author took the designer's pick): By movement and By muscle print the group rows unless an exercise or `-p` narrows them, so bare `strength log` stays short |
| 19 | A tab with no strength set on record prints `strength log`'s sentence (§4.1) | One wording for one fact | Hiding the tab | Objection (thorough review): those sentences name terminal commands (`settings set strength-sets-since`, `strength name DATE`), which mean nothing on the companion athlete's phone; the tab needs a phone wording, e.g. "No lifts on record yet. They appear the morning after a gym session." Ruled by the author (D20): that phone sentence; the terminal keeps its own |
| 20 | Both instances get it, nothing to configure (§2) | Designed for athletes in general | A setting | Kept by the author (D23) |
| 21 | A lift's line leads with its region icon on the pages, as a gym card's name does (§3.1, §8); Replace's Not done yet rows keep today's look, without it | §8 puts the icon in the file, and the gym logger already shows it before a name | Leaving the icon out of the file | Made during the code review (2026-12-09). Ruled by the author (D24): no icon on a lift's line, and the file does not carry it |

## 10. Not handled

- Gym logger notes reach the strength planner only (card notes and the session note,
  DESIGN_strength_tracking.md §8–§10); they do not reach the week planner, `data reflect` or
  cycle retrospectives, and the page's session note is not copied into `session_notes`
  (amended from D10).
- A pain or elbow score: the card note is the athlete's record of how a lift went (D1).
- A training max or an estimated 1RM: the marks compare like with like and derive no strength
  number (DESIGN_strength_tracking.md §12).
- An instance whose pages are not published has no lifts file: its gym page shows no 🕘 and no
  Done before, and the Strength tab does not exist there, as the Progress page does not (§4.2).
- A log reopened from the calendar for an edit shows no 🕘 and no Done before: that address
  carries no bucket values (`logic.js::loggedAddress`).
- The first gym page on a new phone wipes the bot's storage there once, the grouping picked
  included: the 🕘 sheet groups By movement until it is picked again (D18).
- A log sent before this change, reopened from the calendar and sent again, gets `w` from the
  page's guess alone.
- `strength name` does not change a logged day's lines; reopening its log from the calendar and
  sending it again does.
- The strength history the strength planner reads still lists a session done a day early as not
  done on its planned date, as it does today.

## 11. Code

| Where | What |
|---|---|
| `stamind/strength/progress.py` (new) | The lifts as lines: the day's sets in words, the two groupings, the previous non-light day, the marks. Reads `strength_activities` through `attach_lifted`, so a logged day comes from its log and any other from `exercise_sets`. Discarded activities and sets with no name are left out, as in `strength log`. No first day is applied: a gym log counts even when its day is before `strength-sets-since`. The comparison and grouping are pure functions |
| `stamind/db/strength.py` | `logged_sets` marks each set from its entry's `w` and keeps the card's note; `exercise_history` goes, its last reader gone |
| `stamind/strength/vocabulary.py` | One function: an exercise's groups under each grouping (§8) |
| `stamind/strength/logger.py` | `parse_log`: an entry's `w` lists positions of its sets; `session_url` takes the bucket parameters |
| `stamind/strength/history.py` | The prescription function: a logged day's from the revision its log names, else its date's; shared with `strength/progress.py` (§5) |
| `stamind/cli/progress_strength.py` (new) | `sm progress strength` |
| `stamind/cli/progress.py` | The `strength` view word, with a window default of its own |
| `stamind/cli/strength_log.py`, `stamind/strength/sets.py` | `strength log` redirects (§7); `_log_index`, `_sessions_block`, `sets.logbook` and `sets.Logged` go; `strength exercises` marks its "•" from `sets.own_exercises` |
| `stamind/cli/render/strength_page.py` (new), `stamind/page_files/sync.py`, `miniapp/storage.js` | The lifts file and its `strength` label, in `NOT_MONTHS`, uploaded last (§8) |
| `stamind/cli/render/calendar_page.py` | `BUDGET_BYTES` lowered by 128 (§8) |
| `stamind/chat/app.py` | Both callers of `session_url` pass the bucket parameters |
| `miniapp/progress.html`, `progress.js`, `progress_logic.js` | The Strength tab, reading the lifts file |
| `miniapp/app.js`, `logic.js`, `index.html`, `style.css` | `w` on every entry of the log; `stateFromLog` keeps a logged W; 🕘 in the three-column grid and its sheet; the Replace filter and its two lists; the lifts file read without waiting |
| `miniapp/device_storage.js` (new) | The phone's storage, moved out of `app.js`, read and written by both pages (§4.1) |
| `miniapp/strength_lines.js` (new) | A group's days over a span, a lift's line with its marks and note, an exercise's last time: drawn for the Strength tab, the 🕘 sheet and Done before |
| `miniapp/build_exercises.py`, `exercises.json` | Each exercise's groups in the catalog, from `vocabulary.py`'s function |
| `docs/ARCHITECTURE.md` | The module map, the commands table, the change recipes, the log payload, the `page_files` labels |
| `designs/DESIGN_gym_logger.md` §1, §4, §8; `DESIGN_strength_tracking.md` §7; `DESIGN_progress_page.md` §3, §6; `DESIGN_miniapp_storage.md` §4, §8; the comment above `logic.js::toggleWarmup` | Amended where the build changes what they state |

## 12. Tests

- `tests/test_strength_progress.py`: the groupings (a main lift, an isolation lift, a lift with
  two muscles, a chain, no muscle); the marks (kg up and down, vol, new, light, a light previous
  day skipped, a bodyweight lift gaining load, a day counted in seconds, a day with a load not
  entered, a lift never given a load (no mark after its first day), W tags on one day only, a
  set the watch named); the prescription function on a light
  session logged a day early, and the strength history once through it; `vocabulary.py`'s groups
  for a main lift, an isolation lift, a chain and no muscle (the catalog is held to the builder
  by `test_miniapp.py`).
- `tests/test_strength_ingest.py` (`ParseLogTest`): an entry with `w`, with `[]` and without it;
  a `w` naming a set the entry lacks refused. In `tests/test_strength_comparison.py`
  (`DatabaseTest`, which reads `lifted` through `get_completed_activities`): a stored log with
  `w`, its sets marked and each entry's note on its sets.
- `tests/test_strength_progress.py` (`CommandTest`): `progress strength` in each grouping,
  with an exercise, empty; the lifts file built from a real lift.
- `tests/test_strength.py`: `strength log` prints its line and the group rows.
- `tests/test_page_files.py`: the `strength` label in `storage.js`, in `build`'s set, in
  `NOT_MONTHS`, uploaded last. `tests/test_miniapp.py`: the group keys in the allowed row keys,
  equal to `vocabulary.py`'s function.
- The chat: `_refresh_gym_button` sends nothing after a command when the button is current.
- `miniapp/tests/`: the tab's switch and its memory, the span on entering and on leaving the
  Strength tab (the rule is a function of `progress_logic.js`), the sheet's sections (a card
  never done, a card in several groups), Replace by shared group and a card in Other, `w` on
  every entry, a reopened log keeping its W. The gym page drawing with no lifts file and the
  Strength tab alone failing without it live in the DOM layers (`app.js`, `progress.js`), which
  `node --test` does not load: checked in a browser, not by a test.

## 13. After landing

Each of the four landings of the build order: land on main, push so Pages deploys the pages, and
restart both bots, in any order. Old code ignores a log's `w` (§6, D17), and the old page reads
its session only up to the first `&` (`logic.js::sessionFromHash`), so it ignores the gym
button's bucket values. The restart puts the new code in the bot process, which reads stored logs
itself whenever it builds a reply's keyboard (`_keyboard` → `calendar_days.gather` →
`attach_lifted`); from the gym page's landing on, it also puts the bucket values on the gym
button. Each log is ingested by a fresh `sm bot strength_ingest` run from the checkout
(`chat/messages.py`).

After the landing that adds the lifts file: `sm status` on each instance, which uploads it.

After the gym page's landing and its restart, the chat keeps its old gym button until the bot's
next plain message: send the bot any message, and 🕘 shows. `STATE_VERSION` and the names of the
keys saved on the phone do not change, so a session in progress survives each deploy.

## Decisions Log

| ID | Topic | Decision | Rationale | Source | Date |
|---|---|---|---|---|---|
| D1 | How a variation is judged | The card notes are shown beside the sets; nothing new is recorded; the design stays general, not about the elbow | The notes exist and no list of past lifts shows them; "don't anchor too much on the elbow" | Interview | 2026-12-07 |
| D2 | Where | The Progress tab, a 🕘 sheet on each gym card, and the Replace search | Look back at home, look up at the gym, choose a variation where it is chosen. Told: the sheet overlaps Replace and adds a button per card | Interview | 2026-12-07 |
| D3 | Groupings | By movement (isolation work by muscle) and by Garmin's main muscles, behind a switch; body parts dropped | Two different questions; body parts need a made-up map and repeat By muscle | Interview | 2026-12-08 |
| D4 | The Replace filter | Follows the switch; "Search every exercise" stays | One grouping across the three places, no new control | Interview | 2026-12-08 |
| D5 | A lift's line | Every set as done, equal sets collapsed | Exact, no guess at which set was a warm-up | Interview | 2026-12-08 |
| D6 | Progress marks | Two marks: kg and volume, against the lift's previous time | Both weight and volume asked for; chosen over one mark (kg, then reps at that load) | Interview | 2026-12-08 |
| D7 | Warm-ups in volume | The log carries the W tag; volume counts the other sets | From the athlete's own tag, not a guess from the kilograms | Interview | 2026-12-08 |
| D8 | By date | A third view on the Strength tab; at the gym, the last of By movement and By muscle | "What did I do lately" is a list of days; a day means nothing on one card | Interview | 2026-12-08 |
| D9 | The terminal | `sm progress strength`; `sm strength log` redirects to its By movement view with an info line | `--by movement` repeated `strength log --pattern`; one command, no drift | Interview | 2026-12-08 |
| D10 | The coach | The gym notes do not reach the coach in this design | Kept to the view; a later design | Interview | 2026-12-08 |
| D11 | Names only the watch guessed | Shown with "(watch)", no marks, never a lift's previous time | A guess would become a previous time and draw a false arrow | Red Team | 2026-12-08 |
| D12 | Where "light" comes from | A logged day: the session its log names; a day with no log: by date. The strength history shares the reader | A light session done a day early would read ▼ then ▲ | Red Team | 2026-12-08 |
| D13 | Volume of a bodyweight lift | Reps only; the added load is the kg mark's | Reps × added kg counts a bodyweight set as 0 | Red Team | 2026-12-08 |
| D14 | The Replace filter | Exercises sharing any main muscle with the card; a card with no main muscle keeps the pattern filter | "Every muscle" hid the lat pulldowns on the reverse grip card, and let all 388 muscle-less lines through | Red Team | 2026-12-08 |
| D15 | The gym page without the lifts | It never waits; 🕘 and Done before appear when the lifts arrive. The lifts get a file of their own, about 10 KB | No signal, an old button or no bucket must not stop logging; the whole Progress file is too much for the gym | Red Team | 2026-12-08 |
| D16 | The 🕘 sheet's span | A fixed 4 weeks; only the grouping is shared, By movement until one is picked | The page remembers no span, and sharing one would change how the other tabs open | Red Team | 2026-12-08 |
| D17 | The W tag's shape (choice 14) | A list of warm-up positions on each entry, `[]` for none, absent on an old log; the sets keep three numbers | Old code ignores an unknown key, so a new log cannot break a bot still running the old code, and the landings need no order | Interview | 2026-12-09 |
| D18 | The gym page's wipe (choice 2) | No exception: a new phone forgets the grouping once; the open groups are still kept | One tap once per phone, against extra code in an async wipe | Interview | 2026-12-09 |
| D19 | The terminal's window (choice 17) | `sm progress strength` shows 4 weeks; `-w all` for more, an exercise named or not | The 🕘 sheet's span and the page's first button; 8 weeks by date is a long terminal page | Interview | 2026-12-09 |
| D20 | The empty Strength tab (choice 19) | A phone sentence: "No lifts on record yet. They appear the morning after a gym session." | The terminal's sentences name commands the athlete cannot type | Interview | 2026-12-09 |
| D21 | The Strength tab's span | It opens on 4 weeks: entering it sets 4 weeks, leaving it sets 3 months; a switch among the four other tabs keeps the span picked, as today; no span remembered between visits | By date over 3 months is about 36 gym days to scroll; 4 weeks matches the 🕘 sheet and the terminal; the existing tabs behave as before | Interview | 2026-12-09 |
| D22 | Group order (choice 4) | The most recently trained group first; ties in the upper, core, lower order | The group trained last is the one looked at | Interview | 2026-12-09 |
| D23 | Choices 1, 3, 5, 6, 10, 11, 12, 13, 15, 16 and 20 | Kept as written | Ruled one by one in a short list | Interview | 2026-12-09 |
| D24 | A lift's region icon (choice 21) | No icon on a lift's line; the lifts file does not carry it | On a gym card the icon shows a superset's pairs; on a past lift it repeats the group's heading, or the card the 🕘 sheet and Replace belong to, and left Replace with two looks | Interview | 2026-12-09 |

## Dependency Graph & Implementation Order

```
1. W tag in the log ────────────────────┐
   (logger.py, db/strength.py,           │
    logic.js: parse, read, reopen)       ▼
2. strength/progress.py + prescription fn ──▶ 3. sm progress strength + strength log redirect
          │
          ▼
4. The lifts file ──▶ 5. The Strength tab (+ device_storage.js)
          │
          ▼
6. Gym page: session_url params, read without waiting ──▶ 7. 🕘 sheet ──▶ 8. Replace filter
                                                             + Done before (catalog groups)
```

1. **The W tag** (§6): the page writes `w` on every entry, and the three readers of a stored log
   use it. Lands alone, and starts the record of warm-ups before anything shows them.
2. **`strength/progress.py`** (§3, §5) and the shared prescription function: the lines, the
   groupings, the marks, with their tests.
3. **The terminal** (§7): `sm progress strength`, the redirect. Steps 2 and 3 land together.
4. **The lifts file** (§8) and 5. **the Strength tab** (§4.1). Land together.
6. **The gym page's read** of the file, 7. **the 🕘 sheet** (§4.2), 8. **the Replace filter and
   Done before** (§4.3). Land together.
