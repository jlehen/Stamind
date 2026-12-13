# Calendar: a Telegram Mini App and `sm calendar`, both built on one list of days

**Status:** Implemented · **Date:** 2026-09-25 · **Branch:** `worktree-calendar-miniapp-design`

Amended 2026-12-12: the page gains a `[ Grid | List ]` header switch (with `[ Done | Planned ]`
day cards under **List**); see `DESIGN_calendar_list_view.md`.

This design comes out of an interview with the author, then one review pass and one pass that
weighed each review finding against its cost. What was decided is written here as the
contract. What was left out is in §11.

The calendar is read-only. It shows the sessions, the activities Garmin recorded, the goals,
the constraints, the daily signals and the mesocycles. It changes nothing. Editing from the
calendar, and replacing Google Calendar, are later steps (§11).

In this document "the calendar" is the new page and command. Google Calendar, where Stamind
already pushes the sessions, is always named in full.

## 1. What it does

It is Friday 25 September. The companion athlete taps "🗓 Calendar" in the bot's keyboard.
A page opens inside Telegram on this month's grid, with today outlined. Weeks start on
Monday.

The header says "September 2026". Under it is her goal, worded the way "🎯 Goals" words it
in the chat: "🏃 Sylvesterlauf — on 13 Dec (in 11 weeks)". On the right is a small stamp:
"as of Fri 07:02". That stamp is the time the bot built the button, which is the time of the
bot's last message (§5).

Each day cell shows the sport of the session as an icon, and under it a short name the week
planner wrote with the session: "🏃 Easy", "🚴 Hills". Wednesday's ride was done, so its cell
is tinted green. On Monday she cut an hour of intervals to 25 easy minutes, so its cell is
blue, deep because she did a third of the planned load. Thursday's ride went half an hour
long and hard, so its cell is orange. Last Saturday's session was skipped, so its cell has a
red outline. Next week's cells have no tint, because those sessions have not happened yet.

Last Sunday she also went for a two-hour hike that nothing had planned. That day shows a
faded hiking icon next to the planned session's icon. A ten-minute walk to the shops is too
small to count as training, and the companion never mentions those, so it does not appear
anywhere on the page.

Some cells carry a small mark in the top row. A diamond means a constraint covers that day,
for example "away at a wedding, no training". An emoji marks each distinct signal icon on
that day, for example 🍷 for two drinks the evening before, 🥵 for a hot day, or 📌 for a
custom signal.

A thin coloured strip runs along the bottom of every cell. Its colour says which mesocycle
the day belongs to, and a deload day's strip is dashed (DESIGN_deload_weeks.md §5.1). Under the
grid, a legend gives each colour its mesocycle's name and dates, and a deload its own row.
When the pages are published, tapping a mesocycle row in that legend opens it directly in
"🎯 Goals & plan" with a `‹ Calendar` button to return (amended 2026-12-12,
`DESIGN_calendar_clickable_meso.md`).

She taps Tuesday. A sheet slides up with left and right arrows beside the date to step to the
day before or after (crossing months and loading their files as needed), and three parts, each
made of lines the bot already writes in the chat:

- **Planned:** the session's line, as "📅 Today" writes it: "🏃 2026-09-22 Tue: Easy run
  — 50 min". Not the full workout text, which does not fit in a button (§8). Under it, a
  "💬 Full day in chat" button closes the calendar, and the bot posts that day the way
  "📅 Today" writes it, workout text included (§6). Once the month's file has arrived, the
  workout text is under the line; on a day that is over it is the session's short line, or
  nothing for a session written before short lines existed (amended 2026-10-21,
  DESIGN_short_messages.md §4, D6 and A22).
- **Done:** that day's lines: "✅ 🏃 Easy run — 50 min (you did 32 min)", with the lifted
  sets under a gym session. They were the lines of the chat's "✅ Done lately", which left the
  chat on 2026-12-11 (DESIGN_calendar_week_sheet.md §4).
- **Signals and constraints:** each one on its own line.

She swipes left and sees October, then early November. The page goes as far as the
snapshot does, 6 November, and no further.

The plan and the goals have a page of their own, "🎯 Goals & plan" (§3.7).

## 2. Who uses what

- **The page** is for anyone whose bot runs in companion mode. Both instances do today, the
  author's and the companion athlete's. The page speaks only in companion words.
- **`sm calendar`** is the author's month grid in the terminal, in expert words (§7).
- Both are built on one list of days (§4). The list holds facts: which sessions, which
  activities, which grade. Each view words those facts in the voice it already has. The two
  must agree on the facts. They need not use the same words.

## 3. What the page shows

### 3.1 The day cell

A phone screen is about 390 pixels wide, so each of the seven columns is about 50 pixels.
A cell holds, from top to bottom:

1. The day number, with the constraint diamond and the signal emoji(s) beside it.
2. The sport icon of the session, and its label.
3. The mesocycle strip, dashed on a deload day, with a legend row of its own for the deload
   (DESIGN_deload_weeks.md §5.1).

The label is the session's short name (§3.6). A session without one shows its planned
length: "90′" under 100 minutes, "1h40" or "2h" from 100 minutes on. A session with
neither shows its icon alone. A planned rest day shows 🛌. A day with no session shows
nothing.

**A day with two sessions shows two icons and no label.** There is no room for two labels.
This is the one rule, and there is no switch to turn labels on.

The icons come from `SPORT_EMOJI` in `cli/render/session_lines.py`, the same table the
companion's chat messages use; signal icons come from `SIGNAL_EMOJI` in `stamind/signals.py`,
the same table Google Calendar signal titles use.

### 3.2 The tint

The cell's colour now compares each session with what `workout generate` wrote, and a
corner on a day the coach changed carries the tint below against what the coach asked
(DESIGN_calendar_as_written.md §2). The rules below are how either colour is drawn.

The tint is a picture of `workout compare`: how far each session went from its plan, and
which way. It follows the grade `classify_adherence` gives the session:

- **green:** done within the grader's tolerance, or a planned rest day kept;
- **blue:** trained, but less than planned;
- **orange:** trained, but more than planned, or trained on a rest day;
- **a red outline:** missed. Nothing was recorded, which is not "a lot less";
- **no tint:** a day still ahead.

Blue and orange are the pair people with colour blindness tell apart best. The red outline
is a shape as well as a colour, so a missed day never reads as a deep orange one.

**Which way, and how far.** The grader compares two measures with the plan: the length and
the training load. The load already adds up how long and how hard, so the colour follows
the load when the load is off the plan, and the length only when the load is within
tolerance or there is no load to compare. It is Thursday. The plan says 60 minutes of hard
intervals; she rides 100 minutes easy. The load is half the planned load, so the cell is
blue: the session asked for more than she gave, even though she was out longer.

**The load, like with like.** An activity's load comes from power, from heart rate, or,
when the athlete entered an RPE (her 1–10 rating of how hard it felt), from RPE × 10 × hours
(`load_method` in `analytics/load.py`). The session's planned load is the week planner's
TSS, which is on the power and heart-rate scale. So when the RPE gave the activity's load,
the plan is put on the same scale from its own RPE: a 55-minute gym session planned at
RPE 5 is 46, and done in 51 minutes at RPE 6 it is 51, as planned. Against the planned TSS
of 22 it would read as double. A plan with no RPE gives nothing to compare with, and the
length alone decides. A gym session measured by heart rate alone is compared by its length
alone too: heart rate barely rises while lifting, so it reads a full session as half of one.
A run or a ride measured by heart rate keeps its load.

A gym session logged with the gym logger is graded by its sets instead, neither by length
nor by load (DESIGN_strength_planned_vs_done.md §6). It is green when at least 80% of its
planned sets counted, and blue otherwise, with the share counted as the measure: 9 of 17
sets is 0.53, a deep blue. Exercises added beyond the plan count toward nothing, so a
logged gym session is never orange. Its Done line says "fewer sets than planned", above
the planned-against-done lines the chat already writes under it.

The depth follows how far off the measure is, as |log₂(actual ÷ planned)|: half the plan
and double the plan are both the deepest. Just past the tolerance the colour is pale, never
invisible. The tolerance is the grader's own (`coach.adherence_tolerance`, ±50% for an easy
session down to ±15% for a hard one), so a 45-minute run for a planned 50 stays green.

**The words.** The sheet's Done line says which way it was off, next to what was done:
"✅ 🏃 Intervals — 60 min (you did 100 min, longer but easier than planned)". The words
come from the same measures as the colour (`off_plan_gaps` in `analytics/adherence.py`). Two
measures off the same way are joined
with "and", opposite ways with "but". The ✅ stays: the chat's tone rule leads with what was
done.

A kept rest day turns green only once the day is over; a rest day trained through is orange
at once. On a day with two sessions a missed one wins, then the session furthest from its
plan, then green: a gym session done in the morning and a run still ahead make a green day.
A key under the grid gives the four colours in one line each. On the terminal, `sm calendar`
keeps its marks ✓ ½ ✗ (§7).

### 3.3 Activities nobody planned

`unplanned_kind` in `analytics/adherence.py` sorts an activity that matched no session into
three kinds: minor, unplanned or off-plan. An unplanned or off-plan activity shows as its
sport icon, faded, next to whatever the day planned. In the sheet it is a "➕" line. A minor
one appears nowhere on the page.

> **Amended 2026-12-13:** Calendar display is decoupled from `coach.minor_activity_load_threshold`
> (25), which stays the coaching cutoff for rest-day violations, adherence discrepancies and
> waking the morning week planner. `Day.worth_showing()` in `stamind/calendar_days.py` shows every
> unmatched activity whose load reaches `MIN_UNPLANNED_LOAD` (10) — as well as any activity
> `unplanned_kind` already grades non-minor — everywhere on the calendar (Grid faded icons, day
> sheet `➕` lines, week sheet and List grey `Extra` cards, and `sm calendar`). Easy rides, short
> runs, swims and long walks appear while short warm-ups and light yoga stay hidden. When a Grid
> cell holds three or more icons, `.icons.tight` scales them down and wraps cleanly so none clips.

### 3.4 The plan view

The plan view became a page of its own, "Goals & plan" (§3.7). The calendar shows the
month grid only.

### 3.5 Goals

Every goal that is not archived is marked 🎯 on its date, in the grid and on the
"Goals & plan" page (§3.7).
The header shows the nearest goal still ahead, through `simple_goal_line` in
`cli/render/plan_lines.py`. That function already says "on 13 Dec" for an event, a day
something happens, and "by ~22 Dec" for a horizon, a date the training aims at. So the
header needs no rule of its own for the two kinds.

Tapping a 🎯 day opens its sheet with a "Goal" part first, in the same words as the header:
"🏃 Sylvesterlauf — on 13 Dec (in 11 weeks)". A goal's day with nothing else on it opens a
sheet too. The page builds this part from the goals the snapshot already carries, so it
costs no byte.

### 3.6 The short name

A session gets a new field, `short_name`: at most five characters that say what kind of
session it is. The week planner writes it with the title, in the same answer, so it is
never guessed from the title afterwards. Nothing else sets it.

It is Monday. `workout generate` writes Thursday's run as "Hill repeats, 6×90 s" with the
short name "Hills". On Tuesday she says Thursday is short on time, and `workout adapt`
writes the run again as "Short hill repeats, 4×90 s". The new version of the session
carries the short name the week planner gave it in that answer, "Hills" again.

The rules:

- **The week planner writes it** in `workout generate`, `workout adapt` and `workout
  tweak`. The prompt asks for at most five characters and gives examples: "Easy", "Long",
  "Hills", "Tempo", "Z2", "VO2", "Gym". The value is stored as written. The cell cuts
  anything past its width.
- **It is taken as given, like the title.** `WorkoutChange.append` takes `short_name` as
  it takes `title`: a caller that omits it writes none, and it never carries forward from
  the previous version. So a recovery spin that replaces a "VO2" session never inherits
  "VO2". The strength planner's `_write`, which builds some rows by hand from the live
  session, copies it from that session. Rollback and restore copy it with every other
  column.
- **It alone is not a change.** A new version of a session is saved only when one of the
  prescription fields changes (`PRESCRIPTION_FIELDS` in `db/workout_change.py`), and
  `short_name` is not one of them. A rewrite whose only difference is the short name is
  dropped, like a restated session. `prescription_matches` in `coach/revisions.py`, which
  mirrors that rule for the preview, stays without it too. Google Calendar never shows it,
  so it is not among the fields that make an event stale.
- **A rest day has none**, and its cell shows 🛌 alone.
- **A session written before the field existed** had none. A later `workout generate` or
  `workout adapt` would not give it one unless it changed the session, because a rewrite
  that differs only in the short name is dropped (the rule above). So a one-off script,
  `scripts/backfill_calendar_texts.py`, asks the fast model once for the short name of
  every live session without one, from its title and description, and writes it onto the
  live revision in place. A session it misses shows its length.

**The migration.** A one-off script adds the column, `ALTER TABLE workouts ADD COLUMN
short_name TEXT`, whenever the column is missing, whatever version the database is stamped
with. `SCHEMA_VERSION` moves to 22. The script runs on the author's and the
companion's databases before either bot is restarted on the new code, because
`_init_db` only creates tables and never adds a column.

### 3.7 Goals & plan: a page of its own

One button, "🎯 Goals & plan", replaces two: "🎯 Goals" (`goal list`) and "🧭 My plan"
(`plan show`). Both answered "where am I going", and two buttons whose difference takes more
than a sentence to explain is what the companion keyboard avoids.

It is Wednesday 30 September. She taps "🎯 Goals & plan". A page opens with a timeline: one
list in date order along a rail down the left edge. Each mesocycle is a stretch of the rail
in its colour (the calendar's strip colour), with its name and its dates beside it. Each
goal is a 🎯 marker on the rail at its date, in the header's words, and a ✅ once reached. A
blue dot and a "Today, 30 Sep" line mark today. A mesocycle that has ended is greyed out. A
goal or today that falls inside a mesocycle's dates keeps that mesocycle's colour on the rail
behind it, so her race on Sunday does not look like a gap in the plan. The list runs from
the first mesocycle in the calendar's window to the last goal. An archived goal is not on it.
A deload is a row of its own after its mesocycle, "🔋 Deload · 2 Nov – 8 Nov", which cannot be
tapped, and the rail is dashed beside every row dated inside it (DESIGN_deload_weeks.md §11.1).

She taps "Aerobic base". A sheet shows its dates and one line on what it is for: "Rebuild
the aerobic base and start sprint intervals, ending with an FTP test." Under it,
"💬 Why, in chat" closes the page and the bot posts `plan show`, the reasoning "🧭 My plan"
used to give. A mesocycle's focus text runs to 3–4 KB, so it never fits in the button;
the chat is where it is read. She taps her goal: the sheet shows its line and her
description of it.

**The summary.** `plan generate` writes it, as a `summary` beside each mesocycle's `focus`
in its answer format (`## RESPONSE FORMAT` in `coach/engine/planning.py`): one plain
sentence of at most 90 characters, for the athlete.
It is stored as given in `mesocycles.summary`, and NULL when the model leaves it out. The
same one-off script (§3.6) asks the fast model for the summary of each mesocycle of an
active plan written before this, from its focus. A mesocycle without one shows its name
and dates, and still offers the chat.

**The snapshot.** The same list of days the calendar is built from (§4) gives the page its
payload, packed the same way into its own button's address (`cli/render/plan_page.py`):
`meso` with `n`, `s`, `e`, the deload's first day `d` (§5), the plan's id `p`, the summary
`m` and `a`, what the plan wants of strength, `build` when it said nothing
(DESIGN_strength_season.md §6); `goals` with `t` (`simple_goal_line`), `d`,
the description `x`, and `k` for a completed goal; `at` and `today`. On the author's
database it is about 1 KB. Its budget is 2 KB: past it the summaries and the descriptions
go, the timeline and the deloads stay, and the chat still answers.

**The way back** is the calendar's (§6): `sendData` with `{"plan_why": 10}`, the tapped
mesocycle's plan, which `on_web_app_data` turns into `plan show --macrocycle 10`. It names
the plan because a mesocycle may serve a later goal than the next one: it is Sunday 27
September, the next goal is a climb on Wednesday, and the athlete taps the October
mesocycle of the December goal; a bare `plan show` would answer with the climb's plan.
`--macrocycle` alone shows that plan under its own goal. "my goals" or "my plan" typed in her own words
still reach `goal list` and `plan show` through the router.

Amended 2026-11-01 (ARCHITECTURE.md §15): `"💬 Why, in chat"` (`plan_why`) and the
mesocycle's `"p"` key were removed with the chat plan view. Typed `"my goals"` and `"my
plan"` messages now point to `"🎯 Goals & plan"`.

Amended 2026-12-12 (DESIGN_keep_past_plans.md §4.1–§4.2): the `plan` bucket file now carries
the full kept mesocycle timeline (`db.get_mesocycle_timeline()`, no `"mo"`), while button
snapshots carry the window slice plus `"mo"` so rail colours match across both draws.
Called-off goals with at least one kept mesocycle appear on "Goals & plan" (and nowhere else)
at their last kept mesocycle's `end_date` with `c: 1`, faded on their rail, with `🚫` and
sheet title `"🚫 Goal called off"`.

Amended 2026-12-12 (DESIGN_calendar_clickable_meso.md): `plan.html` also opens from a tapped
mesocycle row in the Calendar's legend via `#m=<start>&k=...&b=...&f=...` without a `#c=`
snapshot, scrolls to and opens that mesocycle's detail sheet, and shows a `‹ Calendar` back
button in its header.

Amended 2026-12-12 (DESIGN_plan_markdown.md §4): each goal in the `plan` bucket file carries
its active macrocycle `strategy` as `"s"` (omitted from `#c=` to preserve the 2 KB button
budget). Tapping a mesocycle renders its `focus` as Markdown, and tapping any goal renders its
**Plan strategy** as Markdown via `miniapp/md_dom.js`.

Amended 2026-12-13 (DESIGN_page_navigation.md §3.2, §3.6, §4): where the pages are published,
"🎯 Goals & plan" leaves the chat keyboard for the bottom tab bar ("🎯 Plan"), and its in-page
`‹ Calendar` button is replaced by Telegram's `BackButton` (`←`). Plan adds `#goal=`,
place-saving, the tappable "Today ›" row, and sheet links to Calendar and Progress.

## 4. One list of days

A new module, `stamind/calendar_days.py`, gathers the facts for a range of dates. It reads
the database and returns one `Day` per date. It writes nothing and never pulls from Garmin.

A `Day` holds:

- `results`: the day's pairing of each live session with its activity, as
  `adherence_window` and `compare_days` in `analytics/compare.py` return it, with each
  session's grade from `classify_adherence`.
- `unplanned`: each activity that matched no session, with its kind from `unplanned_kind`.
- `constraints` and `signals`: the rows that cover the day.

Beside the days, it returns the mesocycles and the goals:

- **Mesocycles** are what `get_governing_mesocycles(start, end)` in `db/mesocycles.py`
  returns, in date order. That call returns the mesocycles of every plan that governs a
  day in the range. It is Friday 25 September on the author's instance. One plan ends on
  30 September and the next starts on 1 October, and the list holds the mesocycles of
  both. The strip colours are numbered along that one list.
- **Goals** are every goal that is not archived, in date order.

The `Day` holds no text. The page's words and the terminal's words are each written by
that view (§5, §7).

## 5. The snapshot (bot → page)

The page has no server behind it, like the gym logger. The bot packs the calendar into the
button's web address, after `#c=`. A browser never sends that part to the host serving the
page. Telegram adds its own launch parameters to the part after the `#`, so the page reads
`c=` with the same regular expression the gym page uses for `s=` (`miniapp/logic.js`).

**The window** is 4 weeks back and 6 weeks ahead of today. On 25 September that is 28
August to 6 November. The mesocycles and goals run further, to the last goal, so the plan
view can show them (§3.4).

**The shape**, before packing:

```json
{"v": 1, "at": "2026-09-25T07:02", "today": "2026-09-25",
 "from": "2026-08-28", "to": "2026-11-06",
 "goal": "🏃 Sylvesterlauf — on 13 Dec (in 11 weeks)",
 "goals": [{"t": "🏃 Sylvesterlauf — on 13 Dec (in 11 weeks)", "d": "2026-12-13"}],
 "meso": [{"n": "Aerobic base", "s": "2026-10-01", "e": "2026-10-18", "d": "2026-10-12"}],
 "end": "2026-10-25", "fit": ["2026-09-11", "2026-10-16"],
 "days": {"2026-09-22": {
    "x": [{"i": "🏃", "l": "Easy", "g": "ok"}],
    "u": [], "c": 0, "s": ["🍷"],
    "sheet": [["Planned", ["🏃 2026-09-22 Tue: Easy run — 50 min", "Easy run in zone 2…"]],
              ["Done", ["✅ 🏃 Easy run — 50 min (you did 32 min)"]],
              ["Signals and constraints", ["🍷 alcohol: 2"]]]}}}
```

- `d` is the first day of the mesocycle's deload, which runs to `e`, when the plan dates one.
  The page builds the "Deload" part of that deload's day sheets from it, after a goal's part
  and before the sessions, so `sheet` does not carry it (DESIGN_deload_weeks.md §11.1).

- `x` is the day's sessions: icon, label and glyph, `ok` (green), `less` (blue), `more`
  (orange), `miss` (red outline) or `ahead`. A session off its plan also carries `r`, the
  actual over planned of the measure its colour follows, to two decimals (§3.2). A rest
  day trained through is `more` with no `r`, the deepest orange.
- `u` is the faded icons, `c` whether the day has a constraint, and `s` the day's distinct
  signal emojis (omitted when empty).
- `sheet` is the day's sheet as heading and lines. The page prints the lines and lets the
  browser wrap them.
- `end` is the last day of the written schedule, when it falls on or before the window's
  last day: a schedule that ended before the window greys the whole window. The page
  prints `SIMPLE_END_NOTE`, "That's the end of the current schedule.", under the grid from
  that day on. Without it, the blank days after it would read as rest (DESIGN_runway_nudge.md
  §6).
- `fit` is the first and last day whose sheet made it in (§5, the budget rule), or null.
  It is what tells a day whose details did not fit from a day that has nothing to show.
- `at` comes from `clock.now()`, in the athlete's time zone. It is what the stamp shows.
- The page works out each day's mesocycle from the dates in `meso`.

**Where the lines come from.** A new renderer, `cli/render/calendar_page.py`, builds the
snapshot from the list of days. It writes no new wording. Each line comes from a function
the companion already uses:

- Planned: `simple_day_lines` for that day, called without grades, so the sheet does not
  say "done" twice, and without descriptions (§8). On a day inside the schedule with no
  session, it returns its rest line, as the chat does.
- Done: the lines `simple_compare_lines` writes for that day, which use
  `simple_activity_line` and `simple_set_lines`.
- Signals: `signals.signal_emoji` and `signals.metric_words` for the metric, then the value,
  then the signal's text. Constraints: the title, then the description.
- The goal: `simple_goal_line`.

**The packing.** The JSON is compressed with zlib, then written in base64url. The page opens
it with the browser's own `DecompressionStream("deflate")`. A Telegram built on a browser
too old for that is not handled.

**The size.** Measured on the author's database on 2026-09-25, this window holds 75
sessions, 38 activities, 10 signals and 4 constraints. Packed with the full workout text, it is
about 47 KB, and most of that is the session descriptions, about 790 characters each. The grid
marks alone are about 2 KB. Telegram does not publish a limit on a button's address, so
step 0 (§8) measures it.

**The rule when it does not fit.** Everything but the sheets always goes in: the grid
marks, the mesocycles and the goals. Then the sheets go in one day at a time, starting
from today and moving outward (today, tomorrow, yesterday, the day after, two days ago…),
until the next sheet would pass the budget that step 0 sets. It is Friday, and the budget
fits five weeks of sheets. Tapping a day from late August then shows: "This day's details
did not fit. Days from 11 Sep to 16 Oct have them."

This is the only rule, and it applies whatever the budget is. A month with long
descriptions just keeps fewer days of sheets.

**Freshness.** The bot builds the keyboard again with every message it sends
(DESIGN_gym_logger.md §6), so the button always carries the snapshot of the bot's last
message. It is Friday afternoon. The morning message went out at 07:02, and she ran at
noon. The calendar still shows the run as not done yet, and the stamp says "as of Fri
07:02". Any message to the bot brings a fresh button.

A copy from an earlier day is worse: it marks the wrong day as today. It is Thursday 1
October, 06:30, and the bot's last message went out on Wednesday. The calendar would open on
September with Wednesday marked as today. So when the phone's date is later than the copy's
today, the page says "This calendar is from Wed 30 Sep." and offers "📅 Today's sessions".
That button sends the phone's date the way "💬 Full day in chat" does (§6): the page closes,
the bot posts Thursday in the chat, and that message brings a fresh button. The page cannot
fetch a fresh copy by itself, because Telegram lets it send one message and then closes it.
A copy from earlier the same day gets no note.

## 6. The button

The calendar takes the place of "🗓 My week" in the companion keyboard, as "🗓 Calendar".
Both answer "what does my week look like"; keeping both would give the athlete two buttons
whose difference takes more than one sentence to explain. The other buttons stay as they
are. "📅 Today" answers in the chat, which works when the page cannot load. "✅ Done lately"
did too, until it left for the calendar's week sheet (DESIGN_calendar_week_sheet.md §4).

"🗓 My week" also carried the offer to plan the next weeks when the schedule runs out
(DESIGN_runway_nudge.md §6). After the swap, that offer comes from the morning push, which
repeats it every morning until she acts, and from "my week" typed in her own words, which
the router still sends to `workout list` (`show_week` in `chat/routing.py`).

The button is a `(label, url)` cell, built in `simple_keyboard_rows` the way the gym cell is,
and turned into a `KeyboardButton` with a `WebAppInfo` by `reply_keyboard` in
`chat/telegram_api.py`. The "🗓 My week" entry leaves `SIMPLE_KEYBOARD`, and the calendar
cell takes its place in the layout. "🎯 Goals" and "🧭 My plan" leave it too, and the
"🎯 Goals & plan" cell (§3.7) takes their place after "📈 Progress". `_page_buttons`
builds both page cells from one list of days. `SIMPLE_KEYBOARD` keeps its shape of label
and command. The companion card, which teaches the keyboard label by label, gets the new
labels.

**When building or sending fails.** Two things could lose a reply today: an exception while
building the calendar button, and a keyboard Telegram refuses as too long. Both would reach
the athlete as "Internal error", and her answer would be gone. So a keyboard that fails to
build is left off, and a send Telegram refuses ("Bad Request") goes again without the
keyboard. The phone keeps the keyboard it already has, and the error goes to the journal.
Any other failure, such as a timeout, is not retried: the text may already have arrived,
and sending it again would show it twice.

**The way back: "💬 Full day in chat".** It is Wednesday. She opens the calendar and taps
Saturday. The sheet shows "🚴 2026-09-26 Sat: Long ride — 3h" and, under it, the button.
She taps it. The calendar closes, and the bot posts Saturday in the chat, full workout text
included. A page opened from a keyboard button can hand the bot one message with
`sendData`, and Telegram closes the page when it does; the page has no way to receive an
answer. The gym logger already uses this way back. The message is
`{"calendar_day": "2026-09-26"}`. `on_web_app_data` recognises it and runs
`workout show -d 2026-09-26`, which prints one day with its full text (amended 2026-10-21:
it was `workout list -d`, the command behind "📅 Today", which the short messages make
short; DESIGN_short_messages.md §4). Amended 2026-12-11 (DESIGN_calendar_signals.md §5):
`on_web_app_data` also recognises `{"calendar_signal": ...}` messages from the day sheet's
signal form and runs `signal add` or `signal rm`. Any other message is still a gym log. The
full-day button shows only under a day that has a session, and only when the page was opened
from Telegram.

**The gym log and upcoming gym logger.** Under a day that has a gym log, the sheet offers
"🏋️ Open the gym log" once that month's file has arrived. It opens the gym logger on that log,
locked, in the same window. Under an unlogged gym day from today onward (`day.gym_session`),
the sheet offers "🏋️ Open the gym logger" instead (including in `ro=1` windows for browsing),
opening the live gym logger. The calendar itself still changes nothing: edits and logs are
sent from the gym logger (DESIGN_gym_logger.md §8).

**Exporting a scheduled gym session.** Under a day from today onward that has a scheduled
strength session with prescribed exercises, once that month's file has arrived (`day.llm`),
the sheet offers "📋 Export gym for LLM" (inside Telegram and in a plain browser). It opens an
in-place view with a selectable read-only text box and a "Copy all" button holding the prompt
to paste into an external LLM (DESIGN_gym_llm_export.md).

The page lives beside the gym logger: `miniapp/calendar.html`, `miniapp/calendar.js` and
`miniapp/calendar.css`. The Pages deploy already copies `miniapp/` and stamps every
`miniapp/*.html` and `miniapp/*.js` with the commit, so it needs no change for files at
that level. The page's address is built in, like the gym logger's `PAGE_URL`.

## 7. `sm calendar`

```
sm calendar [DATE] [--no-pull]
```

It prints the month holding DATE (today by default) as a grid of seven columns, Monday
first, eleven characters each. First it refreshes the Garmin data over the month's days up
to today, the way `workout list` does, with the same `ensure_data` call, so the grades are
current; `--no-pull` skips that, as it does for `workout list`. A cell has two lines:

```
 25 ◆🍷      26
 🚴 Hills ✓  +🥾
```

The first line is the day number, then ◆ for a constraint, 🔋 for a deload day, and each
distinct signal icon. The second is
the icon and the label (§3.1), then the grade in expert marks: ✓ done, ½ partial, ✗ missed.
A kept rest day has no mark. An activity nobody planned is its icon after a "+", and when
the cell has no room for it the label goes first. Two sessions show two icons and no
label, as on the page. When a mesocycle starts inside the month, a line under that week
says "── <name> starts Thu 1 Oct", and under the week a deload starts in, in both months when
that week crosses two, a cyan line says "── 🔋 Deload Mon 2 Nov to Sun 8 Nov"
(DESIGN_deload_weeks.md §11.1). The header gives the month and the nearest goal ahead.

A day's detail in the terminal is `workout list -d <date> -vv`, which already prints the
description, what Garmin recorded, the grade and its reasons. `sm calendar` does not repeat
it.

The command lives in `stamind/cli/calendar.py` and is registered in `stamind_cli.py`. A
command module never imports `cli/render/`, so the grid itself is
`cli/render/calendar_grid.py`, printed through `ExpertRenderer.calendar_month`.

## 8. Step 0: measure the limit

Before the budget is set, the author measures what a button can carry:

- A probe page, `miniapp/probe.html`, prints how many bytes it received after `#`. It is
  published through the Pages deploy, which needs a push the author approves, and deleted
  after the measurement.
- The prototype bot (`STAMIND_CONFIG=config.proto.yaml ./sm-bot`) sends one keyboard with
  four buttons, whose addresses carry 16, 32, 64 and 128 KB of filler. `config.proto.yaml`
  is copied from the gym-logger worktree, where it lives outside git.
- The author taps each button on the phone and in Telegram Desktop, and writes down whether
  the bot could send the keyboard at all, and the largest size that opened with every byte
  intact.

**The result, 2026-09-26.** The Bot API refuses a reply keyboard with "reply markup is too
long" once the whole keyboard passes about 9.9 KB: it took 9,921 bytes of address and
refused 9,984. The limit counts the whole keyboard, so the gym button's address and the
labels share it with the calendar. The budget is therefore 6 KB. With the "Goals & plan"
page's 2 KB (§3.7) and a gym button of up to 1.9 KB, it is 5 KB: on the author's database
the days from 4 September to 19 October keep their sheets, and a day outside them still
offers "💬 Full day in chat".

With the full workout text in each sheet, only five days fit in 6 KB: the grid marks for
the ten weeks take 1.5 KB and each sheet about 900 bytes. The author chose to drop the
workout text from the sheets instead. Without it, the whole window packs into 5.5 KB on the
author's database, so every day in it has its sheet. The budget rule of §5 stays, for a
month with more to say.

> **Amended 2026-12-13 (`DESIGN_page_navigation.md` §3.3, §3.6):** Where the pages are published,
> "🎯 Goals & plan" and "📈 Progress" leave the keyboard for the bottom tab bar, freeing Plan's
> 2 KB. `calendar_page.PUBLISHED_BUDGET_BYTES` adds 2 KB to `BUDGET_BYTES` and counts the coming
> gym session (`&gym=`) inside it so the keyboard total stays within Telegram's ~9.9 KB limit.

## 9. Where things live

- `stamind/calendar_days.py` — the list of days (§4).
- `stamind/cli/render/calendar_page.py` — the page's words, the snapshot, its packing and
  the budget rule (§5).
- `stamind/cli/calendar.py` — `sm calendar` (§7), registered in `stamind_cli.py`.
- `stamind/chat/keyboards.py`, `stamind/chat/app.py`, `stamind/chat/replies.py` — the
  button and the send guard (§6).
- `miniapp/calendar.*` — the page, with node tests beside the gym logger's in
  `miniapp/tests/`. `miniapp/probe.html` for step 0.
- The "Goals & plan" page (§3.7): `cli/render/plan_page.py` for its snapshot, and
  `miniapp/plan.html`, `plan.js` and `plan_logic.js`, which borrow the calendar's CSS and
  snapshot reading. The summary: `## RESPONSE FORMAT` in `coach/engine/planning.py`,
  `save_macrocycle` in `db/periodization.py`, the `mesocycles` table in `db/schema.py`,
  the `Mesocycle` type, and `scripts/migrate_calendar_columns.py`, which adds it and the
  short name.
- The short name (§3.6), everywhere a session's fields are listed by hand:
  - the week planner's answer format: `## RESPONSE FORMAT` in `coach/engine/generate.py`,
    `schema_members` in `coach/engine/adapt.py`, and the "write each session in full"
    line of the tweak task in `coach/engine/notes.py`;
  - `structure_revision` in `coach/revisions.py`, and the `change.append(...)` calls in
    `coach/service/generate.py` and `coach/service/revision_apply.py`;
  - the rows the strength planner builds in `strength/planner.py` `_write`;
  - `WorkoutChange.append` and `REVISION_COLUMNS` in `db/workout_change.py`, `_hydrated`
    in `db/workouts.py`, and the `Workout` type in `types.py`;
  - the `workouts` table in `db/schema.py`, and the one-off migration script under
    `scripts/` (`migrate_calendar_columns.py`).
- `docs/ARCHITECTURE.md` — the new modules, `sm calendar` in the command table, the
  `short_name` column, and the calendar in the row on who reads the adherence grade.

## 10. Tests

The shapes worth pinning: the snapshot's packing survives a round trip; the budget rule
keeps the sheets nearest today; the list of days on a fixed week, including a day with two
sessions and one with an unplanned activity; the keyboard with the calendar cell in place of
"🗓 My week" and the "Goals & plan" cell in place of "🎯 Goals" and "🧭 My plan"; the
"Goals & plan" snapshot, its budget fallback and its "why" reaching `plan show`; the
migration adding both columns once; the send guard sending the text again when the
keyboard fails; "💬 Full day
in chat" reaching `workout list -d`, and a gym log still reaching `strength ingest`; `append`
taking `short_name` as given and never counting it as a change; the migration adding the
column once; a session off its plan getting its colour, its ratio and its words, including
"longer but easier" following the load. On the page, the node tests cover reading `c=` next
to Telegram's own parameters, the tint and its depth, and the two-session rule.

## 11. Not handled, not decided

- **Editing** from the calendar: moving or dropping a session, or adding a constraint on a
  tapped day. (Amended 2026-12-11: daily signals can now be added, updated, and removed from
  the day sheet; see DESIGN_calendar_signals.md.)
- **Replacing Google Calendar.** The daily signals are read from Google Calendar events
  (DESIGN_calendar_signal_ingest.md), so replacing it means a new way to record them first.
- **Offline.** The data is in the address, but the page's files come from GitHub Pages.
  With no connection, the page opens only while Telegram still holds its files. Google
  Calendar stays the offline view.
- **A long constraint** marks every day it covers. A five-week "no long climb nearby" puts
  a diamond on 35 days. It is true on each of them, so it stays.
- **A terminal that draws an emoji one column wide** shifts that row of the grid. If it
  bothers, the fix is letters in the terminal grid.
- **The web dashboard** (`stamind_web.py`) could use the same list of days. Not in this
  design.
