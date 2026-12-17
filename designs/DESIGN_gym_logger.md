# Gym logger: a Telegram Mini App that pushes the session and pulls back what was done

**Status:** Prototype, built to be tried in one gym visit before any design decision ·
**Date:** 2026-09-22 · **Branch:** worktree-gym-logger

This document is the contract the prototype is built against. It is deliberately short.
Every mechanism in it is the simplest one that closes the loop; what a real design would
have to decide is listed in §7 and not decided here.

## 1. What it does

It is Thursday, a gym day. At 07:00 the bot sends the morning message. Under the text
field, the companion keyboard has a new first row: "🏋️ Log today's gym". The button holds
a web address, and the address carries today's session: the exercises, sets, rep ranges
and kilograms the strength planner wrote.

At 18:00 the athlete taps the button in the gym. A page opens inside Telegram and draws
the session as a checklist. The athlete ticks sets, changes reps or kilograms, adds a
fourth set, swaps the belt squat for a leg press, removes the curls, moves the rows around,
appends an exercise the session did not ask for, and types a note. After every tap the
page saves its state on the phone, so a closed Telegram reopens where it left off.

The state is saved under the session's date, not its revision. It is Monday. The athlete
logs from a button built before the coach made the lift light, and sends the log. The bot's
summary brings a button that carries the light revision. Tapped, it opens the log just sent,
not the light session: a saved state the athlete has started (clock running or a set ticked)
wins over a newer revision of its day. One nobody has started gives way to it, with no undo.
When the kept cards are not finished and their revision differs from the button's, a line under
the header (`#changed-note`) says the session changed since they started and points at Start
over; Undo brings the old cards and the line back (DESIGN_gym_import.md §3.3).

Each card has an "Insert" button. It puts the new exercise right after that card, so a
face pull added after the rows does not have to climb up from the bottom one tap at a time.
The buttons that act on the whole exercise sit with its name, in a block of bare icons on the
right: ↑ and ↓ on top, ⇆ (Replace) and a red ✕ (Delete) under them, and a column of its own on
the left: 📷 on top when the exercise has photos, and 🕘 under it, which shows what the athlete
did lately in the card's group once the lifts file has arrived (DESIGN_strength_progress.md
§4.2). ⇆ puts another exercise in the card's place. Its search keeps the exercises that share a
group with the card, and says so beside the "Search every exercise" box that lifts it ("— only
pull vertical"); it lists first, under "Done before", those on the athlete's record with their
last time (DESIGN_strength_progress.md §4.3). Insert and Add search everything.
Under the sets, one row holds four cells: ↶, "Warm-up", "Set" and "⤵ Insert". "Warm-up" and
"Set" are split pills: a tap on the left half, "−", takes a row away, and a tap on the
right half, "+", adds one. "Warm-up" is spelled out, in the amber of the rows marked W, so the
pill says what the W stands for. Each number box says what it holds under the number:
`"reps"` (or `"/side"`) for reps, `"s"` (or `"s/side"`) for timed holds in seconds, `"m"`
(or `"m/side"`) for distance carries in metres, and `"kg"` for load. On `s` and `m` cards
the `−`/`+` buttons step by 5 (`TIMED_STEP`, while typing still accepts any integer from 1
to 999). When a card carries a per-exercise cue, it renders directly under the prescription
line in muted text. An optional card (every line marked `opt`) ends its prescription line
with `· optional` (`2×12–15 @ 20 kg · optional`). The bot marks `opt` on every row of an
exercise whose every row in the session is optional (DESIGN_strength_tracking.md §9), so the
card and the grading follow one rule. Replacing an exercise (`⇆` or a past log swap) keeps
the slot's numbers, unit and optional mark and clears the previous exercise's load and cue.
Above the cards, `#head-notes` grows with the session's notes up to about four and a half
lines and scrolls inside itself past that, preserving line breaks.

✕ takes two taps, because a mistaken tap must not delete a card. It is Tuesday, between two
sets of bench press. The athlete reaches for ↓ and touches ✕ instead. The ✕ turns into a red
box, and nothing is deleted. They tap the weight they meant to change, and the ✕ is back to
normal; it also goes back by itself after 3 seconds, or when anything on the page changes. A
second tap on the red box deletes the card, one step for the header's Undo.

A warm-up and its main sets are one card. The strength planner writes a warm-up as a lighter
row of the same exercise right before the main sets (`stamind/strength/progression.md`), so
rows of the same exercise next to each other make one card; the same exercise with another
between stays two cards. Each set row still stands for its own written line. Here is an
example. It is Thursday, and the session holds "Squat: belt squat 1×5 @ 120, 3×4–6 @ 140" and a
leg press at 200 kg. The belt squat is one card, "1×5 @ 120 kg, 3×4–6 @ 140 kg" under its name,
its four rows marked W, 1, 2 and 3. A row opens as a warm-up when its line has a load and the
session writes a heavier one for the same exercise. A warm-up row is tinted amber, and a tap on
a row's mark switches it between warm-up and main. The athlete wants a warm-up on the leg press
too. They tap the "+" of its "Warm-up" pill: a row marked W appears on top at 200 kg, and they
lower it to 100 kg. That "+" puts a copy of the last warm-up row after it, or a copy of the
first set on top when there is none, and the "−" removes the last warm-up row. The "Set" pill
does the same at the end of the main rows, and neither "−" removes a card's last set. The marks
show on the page, in the Markdown export, and in the log as each entry's `w` (§4), which the
volume of a lift reads (DESIGN_strength_progress.md §6). The comparison ignores them: it already
shows a light set that fits no written line as an extra, never as a miss
(DESIGN_strength_planned_vs_done.md §3).

A tap can be taken back. The header's "Undo" takes back the last change anywhere on the
page, one step per tap, up to the last 50. Each card also has its own ↶ among its
buttons, which takes back only the last change made to that card. Here is an example: the
athlete ticks the third squat set, then raises the pull-up weight. The squat card's ↶
unticks the set and leaves the pull-up weight alone. A removed card has no ↶ left, so only
the header's Undo brings it back.
Undo never takes back a Finish: once a log is sent, the fix is an edit and "Send again".
The undo history is saved on the phone with the rest, so a reopened page can still undo.
Telegram gives a bot about 5 MB on each phone, and one day with its undo history can take
300 KB, so the saves would fail after a few weeks if nothing were removed. Each time the page
opens from a session's button, it keeps the sessions dated a week ago or later, and the session
it opens on whatever its date. It removes the older sessions and their undo history.
Telegram cannot list what a bot saved, so the page keeps its own list of the days it saved.
The first time it opens with no list, for instance just after this change ships, it wipes
everything it saved on the phone and writes back the session it opens on. A session of
another day, logged and not sent, is lost then; a sent one is still in the bot and opens from
the calendar. When the phone fails to read the list, the page removes nothing that time.

A card's ↑ and ↓ move it one place. A card is a third of a screen tall, so a longer move
goes through the header's "Order" button. It opens a sheet with one short line per card: its
name and its heaviest load, with a ✓ once every set is ticked. A tap picks a line, and a tap
on another line makes the two cards trade places; a second tap on the picked line lets it go.
Each trade is one Undo step. Here is an example. It is Monday, and the session pairs the hip
thrust with the shoulder press and the lunge with the row. The shoulder press bench is taken.
The athlete opens Order and taps the shoulder press, then the row: two taps, warm-ups
included, and the hip thrust now goes with the row and the lunge with the shoulder press.

Two buttons at the top of the sheet say what the two taps do: "Trade places", which the sheet
opens on, and "Move above". Under "Move above" the first tapped card goes right above the
second, and the cards between keep their order; a line "Put it at the end" shows under the
list while a card is picked. A trade cannot do this. The same Monday, the athlete does the
Romanian deadlift, the lateral raise and the flye before the hip thrust, because the hip
thrust machine is taken. They tap "Move above", then each of the three and the hip thrust:
six taps. Trading would scatter the four cards the three jumped over. A move is one card at
a time: not handled, picking several cards to move together.

The clock does not run when the page opens. At 17:50, in the changing room, the athlete
sees the leg press is out of order and swaps it before walking in. Both timers sit in the
top-right at 00:00, muted, and the header's action row holds a "Start" button. At 18:00 they
tap it: the total timer counts from there and the log's start time is 18:00, while the rest
timer stays at 00:00 until a set is ticked. Every ticked set resets the rest timer to 00:00
and counts up from that set while the total keeps counting. If they forget to tap Start and
tick the first set at 18:04, that tick starts the clock, so the set is stamped at 0 seconds
and the log starts at 18:04. The header stays pinned at the top while scrolling the cards.
Because the header stays in reach, its reset and resume buttons (Reset timer, Resume timer,
and Start over) take two taps within 1 second, like a card's ✕: the first tap fills the
button solid (red for Start over, blue for the others) and does nothing, a tap elsewhere or
1 second lets it go, and a second tap runs the action. Undo, Order, Start, and Edit stay
single-tap.

The header also has "Reset timer", shown in place of Start while the clock runs. It puts the
Start button back and keeps every ticked set ticked. Here is an example: the athlete taps
Start at 17:50 by mistake, ticks a set at 18:05, then taps "Reset timer" and taps Start again
at 18:10. The 18:05 set came before the new start, so it counts as 0 seconds; a set ticked at
18:12 counts as 2 minutes.
"Start over", also in the header, goes back to the session as written and puts the Start
button back; Undo brings back what it threw away.

After the last set the athlete taps "Finish". The page sends one text message of at most
4,096 bytes to the bot and closes. The bot writes the text to a file and runs
`sm bot strength_ingest <file>`. The CLI stores the sets as if Garmin had recorded them with
every set named, and replies with a summary: what was done, and where it departed from
what was written.

Inside Telegram, Finish is Telegram's own button at the bottom of the screen, not a button
of the page. So it hides while the exercise search or the log's sheet is open: a tap on it
would send the session from behind the sheet.
A tap on it also leaves the cursor where it was, and a note field
is saved when the cursor leaves it. So Finish first takes the cursor out of the field it is
in: a note typed just before the tap goes out with the log.

When Telegram takes the log it closes the page. A page still open two seconds after Finish
shows the log with a "Retry" button and a "Copy" button, and says the log may not have
reached the bot. A slow phone can still be closing, so the log may well have arrived; a
second send is safe, because the bot keeps the last one. A log copied from the sheet and
pasted in the chat reaches the bot the same way as a sent one (§6).

Finish stops the clock, and the page keeps the log. In the changing room the athlete
notices a mistyped weight, opens the page again from the same button, fixes it and taps
"Send again". The log goes out with the same start and end, and the bot replaces the
evening's log instead of adding a second; its summary opens with "Updated the log of".

After Finish, "Resume timer" takes the place of "Reset timer" in the header. Here is an
example: at 18:30, halfway through, the athlete taps Finish by mistake and the page closes.
They open it again from the same button. The header reads "total 30:00", with no rest timer,
and stands still. They tap "Resume timer": the total runs again from the 18:00 start, the
rest timer comes back counting from the last ticked set, and the button reads "Finish"
again. At 19:10 they tap Finish, and the bot replaces the 18:30 log with the full one. A set
ticked before the resume is stamped at 18:30, like any set ticked after Finish.

The athlete also keeps their own training notes in a text file. Under "Add an exercise" is
"Export to Markdown", which copies the session to the clipboard as a few lines of Markdown:
a `### 2026-09-24 [Gym: lower body strength]` heading, the clock times, the coach's note,
then one line per exercise such as "- [Squat] Belt squat: 1x5 (130 kg), 2x6 (140 kg)", its
warm-up sets on a line of their own ahead of it, "- [Squat] Belt squat (warm-up): 1x5
(120 kg)". The exercise's note follows a dash on its last line, and the session note comes
last. Before any set is ticked it copies the session as the page holds it, so the athlete
can paste the day's workout ahead of time; once a set is ticked it copies only the ticked
sets, the way the log does. A phone that refuses the clipboard gets the same sheet the log
uses, with the text to select by hand.

Under "Export to Markdown", when the encrypted month file carries a matching revision for the
day (`day.llm`, hidden on past logs opened from the calendar), "Export for LLM" opens the same
bottom sheet with a selectable read-only text box and a "Copy all" button holding the scheduled
session, its brief, and training context to paste into an external LLM
(DESIGN_gym_llm_export.md).

A card's title is chips, one per movement. A tap on a chip boxes it with Replace, Remove and
Chain with, and Chain with on a plain exercise starts a chain: several movements done back
to back as one set, drawn and logged as one card (DESIGN_strength_combos.md §6).

The next morning the pull finds Garmin's activity for that day. Instead of reading
Garmin's sets, half of them unnamed, it hands the logged sets to that activity. Garmin
supplies heart rate, duration and RPE; the log supplies the sets. Nothing is asked.

## 2. Where things live

- `miniapp/` — the page: `index.html`, `app.js` (the DOM), `logic.js` (the pure logic,
  under node tests in `miniapp/tests/`), `markdown.js` (the export button), `style.css`,
  `exercises.json`. Static, no build step, no server. Served by GitHub Pages at
  `https://jlehen.github.io/Stamind/miniapp/` through `.github/workflows/pages.yml`, which
  deploys the folder on every push to the branch; the site root stays free. The page names
  its files with `?v=dev`, and the deploy replaces `dev` with the commit. Telegram keeps a
  file for ten minutes, so without this a phone could run the old `app.js` under the new
  `index.html`, and the new header buttons would have no style and do nothing.
  `exercises.json` is the exercise table as the page shows and searches it, written by
  `miniapp/build_exercises.py`. What a row of it holds, and the commit mark it is fetched
  with, are in DESIGN_exercise_table.md §8.
- Photos. It is Thursday and the strength planner has written a Romanian deadlift the
  athlete has not done before. Its card has a 📷 beside the name, and a tap shows two photos
  of the lift under it; the 📷 looks pressed until a second tap hides them. They come from
  Free Exercise DB, a public-domain set of about 870 exercises with two photos each, loaded
  from its GitHub repository; nothing is copied into this one. The exercise table's fifth
  column holds the entry's id (DESIGN_exercise_table.md §3.7). A row gets one only when the
  entry is the same exercise, so a belt squat, which the set lacks, has no button rather than
  a photo of another squat. The links came from a Gemini Flash and Sonnet comparison of the
  two lists, kept for the main movement patterns and checked by hand; an exercise without
  one is linked by hand when it is wanted.
- `stamind/strength/logger.py` — the two payloads (§3, §4): the session encoded into the
  button's URL, and the log decoded and validated. Pure functions, no database.
- `stamind/cli/strength_ingest.py` — `bot strength_ingest FILE` (hidden under `bot`), a file
  of its own.
- `stamind/chat/` — the keyboard button and the handler for the page's data message.
- The page's address is built in, as `logger.PAGE_URL`. The `strength-logger` setting, on by
  default, turns the button off for one instance: `sm settings set strength-logger off`.

## 3. The session payload (bot → page)

The gym button's URL is `<PAGE_URL>#z=<base64url(zlib(JSON))>` (level 9 `zlib.compress`),
so a full session with cues and an 800-character note still fits inside Telegram's 9.9 KB
reply-keyboard budget. The hash fragment is never sent to the host serving the page. The page
reads both `#z=` and uncompressed `#s=` (`readSession`), because the calendar's day sheet
builds `#s=` addresses to open past logs (`#s=…&l=…`) and upcoming gym sessions (`#s=…`). Only
an address with no
`z=` and no `s=` draws the demo session (`carriesSession`); one whose session cannot be read
shows the out-of-date line, so the athlete never logs against the demo. The page's deploy
must be live before the bots restart on code that writes `#z=`: a page deployed before knows
only `#s=` and shows the demo session for a `#z=` address.

```json
{"v": 2, "r": 727, "d": "2026-09-24", "t": "Gym: lower body strength",
 "x": [{"n": "SQUAT/BELT_SQUAT", "s": 3, "lo": 4, "hi": 6, "kg": 140,
        "cue": "2–3 RIR; bar speed slows"},
       {"n": "SQUAT/BODY_WEIGHT_WALL_SQUAT", "s": 2, "lo": 30, "hi": 45, "kg": null,
        "u": "s", "cue": "hard burn; ~90°"},
       {"n": "ROW/FACE_PULL", "s": 2, "lo": 12, "hi": 15, "kg": 20, "opt": true}],
 "notes": "Alternate the squat and the pull-ups."}
```

`r` is the revision id of the session (`workouts.id`), `d` its date, `t` its title, `x` the
`prescribed_sets` rows in position order (`n` the exercise's key, `s` the number of sets,
`lo`/`hi` the count range, `kg` the load or null, optional `u`: `"s"` or `"m"` omitted for
reps, optional `cue` omitted when empty, `opt: true` on every row of an exercise optional in
the session and omitted otherwise), and
`notes` the text under the exercise lines of the description, cut to 800 characters
(`NOTES_LIMIT = 800`). The brief is left out: the page is for the gym, not for reading.

Version 2, the key in `n`, the words the page shows for it, how the notes are found, and
what the page shows for a session of another version are in DESIGN_exercise_table.md §8. An
`n` may be a chain's key, its movements' keys joined with `>`, and `lo`/`hi` then count rounds
(DESIGN_strength_combos.md §3).

## 4. The log payload (page → bot)

Sent through `Telegram.WebApp.sendData`, so it is at most 4,096 bytes. Reference by name
and position, never by copying the prescription back.

```json
{"v": 2, "r": 727, "d": "2026-09-24", "st": "18:02", "en": "19:05",
 "x": [{"n": "SQUAT/BELT_SQUAT", "p": 1,
        "sets": [[5, 120, 40], [6, 140, 210], [5, 140, 390]], "w": [0]},
       {"n": "SQUAT/LEG_PRESS", "p": 2, "sets": [[8, 200, 600]], "w": [],
        "note": "swapped, squat rack busy"},
       {"n": "CURL/BARBELL_BICEPS_CURL", "sets": [[10, 30, 900], [10, 30, 990]], "w": []}],
 "note": "left knee felt off on the squat"}
```

`n` is the exercise's key, and a log of another version is refused
(DESIGN_exercise_table.md §8). A chain's `n` passes when every movement in it is known, and its
reps are rounds; the version stays 2 (DESIGN_strength_combos.md §6).

Each set is `[reps, kg, seconds since the session started]`; `kg` is null for a
bodyweight exercise. `p` is the position of the prescribed row this exercise stands for;
an added exercise has no `p`, a swapped one keeps the `p` of the row it replaced. A card
holding several rows (§1) sends an entry per row its done sets stand for, and one with no `p`
for a set that stands for none; its note rides on its last entry. `w` lists the positions,
from 0, of the entry's sets marked W (§1), `[]` for none; a log sent before the page wrote it
has no `w`, and its warm-ups are unknown (DESIGN_strength_progress.md §6). A prescribed exercise
not done is simply absent. `st` and `en` are local clock times, and
`d` is the day the athlete lifted, from the phone's clock at the first Finish: a session
done a day early or late is logged on the day it happened, and `r` still says which session
it was. A log sent again after an edit carries the same `d`, `st` and `en`, so it lands on
the same day's placeholder (§5). Forty-two sets of twelve exercises take about 1 KB.

## 5. The ingest

`sm bot strength_ingest FILE` reads the log, refuses a name that is not a key of the exercise
table (the page offers keys only, DESIGN_exercise_table.md §8), and then:

1. Upserts a placeholder activity in `completed_activities`: `activity_id = "log:<date>"`,
   `activity_type = strength_training`, `start_time` and `duration_sec` from `st`/`en`,
   `activity_name = "Logged gym session"`. Ingesting the same day twice replaces the
   earlier log.
2. Stores the sets through `store_exercise_sets`, read and frozen at once, one active row
   per logged set with `named_by = athlete`, and a rest row between two sets when the
   timestamps give one. The strength history, the habit count in the strength planner and
   `workout compare` read these rows unchanged.
3. Keeps the raw log in `gym_logs` (`activity_id`, `revision_id`, `received_at`,
   `payload`), so a later grading step has the departures without re-deriving them.
4. Prints the summary: one line per exercise, "Squat: belt squat 5 @ 120, 6 @ 140, 5 @ 140
   (written 3×4–6 @ 140)", then the prescribed exercises not done and the exercises added,
   followed by any exercise or session notes on the log (`📝 ...`) so an edit visibly confirms
   the note arrived. Not handled: a note on a card with no ticked sets never leaves the phone
   (the session note is the place to explain a skipped exercise).

**The takeover.** `sets.read_new_activities` runs before every pull reads Garmin's sets.
For a strength activity dated on a day that has a placeholder, it moves the placeholder's
rows and `gym_logs` row onto the Garmin activity, deletes the placeholder, stamps the
activity read and frozen, and never calls Garmin for its sets. A day the watch split in two
gives the log to the longer activity; the other is read as usual.

The pull ends by deleting every local activity Garmin did not return in the pulled range.
Garmin never returns a placeholder, so that reconcile skips the `log:` ids; without that,
an evening pull would delete the log before the next morning's takeover.

**A log sent again after the takeover.** It is Saturday, and Thursday's log has been on
Garmin's activity since Thursday evening. The athlete fixes a weight and sends the log
again, from the page reopened or from the calendar (§8). The ingest finds the Garmin
activity that holds Thursday's log and replaces the sets and the raw log there. Garmin's
start time and length stay, and no placeholder is made, so the day never holds two gym
activities. The summary opens with "Updated the log of", as for any second send.

## 6. The bot

- The companion keyboard is rebuilt on every send. When the `strength-logger` setting is on and
  a live strength session with prescribed sets exists today, or else within the next seven
  days, the first row is the gym button, labelled with the day ("🏋️ Log today's gym",
  "🏋️ Log Thursday's gym"), a `KeyboardButton(text, web_app=WebAppInfo(url))`. Otherwise
  the keyboard is what it is today.
- A message with inline buttons cannot carry the keyboard, so the gym button can go out of
  date. It is Monday. At 07:11 the athlete accepts a lighter lift, and the reply has a
  "🔎 Tell me more" button. Without more, 🏋️ would still open the heavy session at 10:20.
  So the bot keeps, per chat, the address of the gym button it last sent. After any run
  that sent something, it compares that with the button it would build now. When they
  differ, it sends one line under a fresh keyboard: "🏋️ The gym button now opens today's
  session: Full-Body Strength (Light, Non-Failure)." or "🏋️ The gym button is gone: no gym
  session in the next seven days." The same line comes the morning after a gym day, when
  that morning's messages all have buttons: 🏋️ would still open the day just done.
- A `MessageHandler(filters.StatusUpdate.WEB_APP_DATA, ...)` receives page messages. After
  checking the allowlist and busy guard, it dispatches `calendar_day`, `calendar_signal`, and
  `gym_import` (validated by `logger.import_action` into `strength write -d`,
  DESIGN_gym_import.md §4.3); any other message is a gym log written to
  `logs/gym_logs/<date>-<hhmmss>.json` and handed to `bot strength_ingest <file>` through
  `_start_command`, so the summary reaches the chat the way every command's output does.
- A typed message that starts with `{` is a log the athlete copied from the page and
  pasted (§1). It goes the same way as the page's own message. A broken paste gets the
  ingest's own error in the chat.

> **Amended 2026-12-13 (`DESIGN_page_navigation.md` §3.3, §3.6, §3.7):** Where the pages are
> published, the Calendar keyboard button also carries the coming gym session as `gym=`, so the
> bottom tab bar's 🏋️ Gym tab opens `index.html#z=<gym>` from any page. The gym page enables
> Telegram's closing confirmation while a live coming session is started and unsent, and
> Telegram's `BackButton` closes all five gym sheets before leaving.

## 7. Not decided here

- Whether the log or Garmin wins on a day with both, beyond the takeover rule above.
- Grading a session set by set: DESIGN_strength_planned_vs_done.md.
- What the strength planner is shown of a log: decided in DESIGN_strength_tracking.md §8–§10
  (sets, card notes and session note reach the strength planner only).
- A rest timer that alerts: the page cannot notify while the phone is locked.
- Refreshing the button after a `workout adapt` run from the terminal: nothing reaches the
  chat, so the button stays as it was until the bot's next message.
- After a bot restart, the bot takes the chat to hold the button of that moment. The first
  run after it that changes the gym session, with a reply under inline buttons, sends no line.

## 8. A past log, opened from the calendar

It is Saturday 3 October. The athlete opens the calendar and taps Thursday 24 September, a
gym day. The sheet's "Done" part names the five exercises done as written on one line, so
it does not say how many reps and kilograms each set had. Under the sheet is a button,
"🏋️ Open the gym log". A tap opens the gym logger in the same window, on Thursday's log.

The page draws the log's entries in the order it holds them. Each set shows its reps and
kilograms, ticked. A written set of the entry's line that was not done follows the done ones,
unticked. A written line that was not done at all comes after the last logged entry,
unticked. Entries next to each other with the same exercise then make one card, as in the
gym (§1). A log sent before a warm-up shared its main sets' card opens too: a warm-up done
apart from its main sets, with another exercise between, stays a card of its own. The header
shows the session's length, "total 38:00".

The page opens locked. The steppers, the ticks, the card buttons and the notes are out of
reach, and there is no button to send. The header has two buttons. "‹ Calendar" goes back
to the calendar. "✏️ Edit" unlocks the page: it then works as it does in the gym, and the
button to send reads "Send again". The athlete raises one set from 55 to 57.5 kg and taps
it. Telegram closes the page, and the bot answers "Updated the log of 2026-09-24 Thu…"
(§5). "🔒 Lock" locks the page again without sending.

> **Amended 2026-12-13 (`DESIGN_page_navigation.md` §3.2, §3.4, §5):** The in-page "‹ Calendar"
> button is removed; Telegram's `BackButton` (`←`) closes any open gym sheet first and returns to
> the calendar on `bk=1`. Calendar now opens past logs through `nav.openLink("index.html",
> { s, l })`, carrying the shared navigation tail (`k`, `b`, `f`, optional `gym=`, `ro=1`, `bk=1`)
> so past logs keep the tab bar and `←` (including on out-of-date sessions), and `ro=1` windows
> treat sending as a browser copy sheet.
>
> **Amended 2026-12-13 (upcoming gym days from the calendar):** Unlogged scheduled gym days from
> today onward also carry `gym_session` (`logger.session_payload(workout)`) in the month file. The
> calendar day sheet shows **"🏋️ Open the gym logger"** beside **"📋 Export gym for LLM"** (omitted
> once the day has a saved `gym` log) and opens the live logger via `nav.openLink("index.html",
> { s: encodeSession(session) })`, in both normal and `ro=1` windows. The bottom **🏋️ Gym** tab
> stays unmarked on any day other than the coming session (`logic.isComingSession`), so tapping it
> still jumps to the coming session, while `←` returns to that day's sheet on the calendar.

**Where the log comes from.** The calendar's month file carries, on each day that has a
gym log, `gym`: `{"s": …, "l": …}`, the session as §3 writes it and the log as §4 stored
it (DESIGN_miniapp_storage.md §4). Both name an exercise by its key, and the page shows
its words (DESIGN_exercise_table.md §8). The button's address is `index.html#s=…&l=…`, each
part base64url of its JSON, like `s=` alone in the gym. The calendar button's own data
carries no log: a log with its session is 1.8 to 3.3 KB on the author's database, and that
button has 5 KB for ten weeks of days. So "🏋️ Open the gym log" shows once the month's file
has arrived, and an instance with no bucket does not have it.

**The bot's log wins.** An opened log is drawn from the address. The page does not read
the state it saved on the phone during the session, and it saves nothing on the phone. A
change that is not sent is lost when the page closes.

**The day and the clock times stay.** A log sent again from here carries the `d`, `st` and
`en` it was opened with, so it replaces that day's log. "Reset timer", "Resume timer" and
"Start over" are not offered on an opened log: each restarts the clock, and the next send
would be dated today. A set ticked here is stamped at the session's end, like any set ticked after Finish.

**The warm-up marks** are the log's `w` (§4). A log sent before the page wrote it has none, so
the page gives a set the mark §1 gives its written line, and a set that stands for no line is a
warm-up when it is lighter than the heaviest load the session writes for its exercise.

Not handled:

- A past session the watch recorded alone has no log, so its day has no "🏋️ Open the gym log"
  button (on today, an unlogged session still gets "🏋️ Open the gym logger").
- A log written against another revision than the session the calendar shows on that day
  has no "🏋️ Open the gym log" button (on today, it falls back to "🏋️ Open the gym logger"
  for the current revision). It is Thursday. The athlete logs from a button built before a
  `workout adapt` run rewrote the session. The log's positions point at lines the calendar's
  session does not have, so the page would have nothing to hang the cards on.
- A skipped warm-up on a replaced exercise. It is Thursday. The belt squat's card holds its
  warm-up line and its main sets. The athlete replaces the belt squat by the leg press, skips
  the warm-up row, ticks the main sets and finishes. The log holds no warm-up row, so nothing
  in it says the warm-up was replaced too. Opened from the calendar, the page shows the leg
  press card, and the unticked warm-up as a card of its own under "Belt squat", after the
  last logged exercise.
- A log in a month the calendar's window no longer touches. A send from there is stored,
  but that month's file is built again only by `sm data publish`
  (DESIGN_miniapp_storage.md §4), so the calendar keeps showing the earlier log.
- A month's file built before the exercise names became keys. Its gym logs do not open
  until the file is built again. The page says "This log is out of date and cannot be
  opened." and shows one button, "‹ Calendar", which goes back (DESIGN_exercise_table.md
  §8, §9).
- Not verified on a phone: `sendData` from a page reached by a link inside the Mini App.
  The page was opened from the calendar's keyboard button, which is what `sendData` asks
  for, and Telegram's script keeps its launch parameters across the link. The browser test
  drives the same path with a stub in Telegram's place.
