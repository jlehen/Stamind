# Design: A strength session the athlete types

**Status:** Implemented 2026-12-08 · **Date:** 2026-12-08

The strength planner writes every gym session: its exercises, sets, reps and kilograms
(DESIGN_strength_tracking.md §9). Sometimes the athlete decides on another session
altogether. Today the only way to get it onto the gym logger page is to rebuild it there, card
by card: Replace, Insert, Delete, and the steppers for every set. This design lets the athlete
type or paste the session instead. Stamind reads it, shows it back, and on a "Yes" it becomes
that day's gym session, as written by the athlete.

## 1. The week

It is Monday 7 December, 08:00. The written session holds ten exercises, a heavy full-body day
(19 lines). The athlete wants something else: fewer exercises, lighter squats, a cable row and
split squats in place of the seated row and the leg press, and wall balls at the end. On the
page that took 10 to 15 minutes of taps. Instead the athlete types in the chat:

> Today: belt squat 1x8 @ 80, 1x5 @ 120, 3x5 @ 140. Bench 4x7 @ 65. Single arm cable row 4x6.
> Bulgarian split squat 3x8 @ 24. Ab wheel 3x10. Wall balls 2x45. Superset the row and the
> split squats.

The chat answers:

> Monday's gym session, as you wrote it:
> 🦵 Squat: belt squat 1×8 @ 80, 1×5 @ 120, 3×5 @ 140 kg
> 💪 Bench press 4×7 @ 65 kg
> 💪 Row: single arm cable row 4×6/side @ 65 kg (your last sets, Mon 30 Nov)
> 🦵 Lunge: dumbbell bulgarian split squat 3×8/side @ 24 kg
> 🪵 Core: kneeling ab wheel 3×10
> 🦵 Squat: wall ball 2×45
> “Superset the row and the split squats.”
> No load for wall balls: I have none on record.
> This replaces “Full-Body Strength (Heavy, Non-Failure)” (10 exercises).
> Shall I make this Monday's session?

Under it are three answers: "Yes", "No", and "Yes, and let the coach pick the
missing loads". The athlete taps Yes, and the chat says "Done. Monday's gym session is the one you
wrote." Monday's session now holds these lines, and the 🏋️ button opens it. At the gym the
page shows six cards, the wall ball's kg box empty, and the log is graded against them.

The same works ahead of time. It is Wednesday evening, and the athlete types "Tomorrow: …".
Thursday's 06:30 morning run re-weighs the kilograms of the two nearest strength sessions ahead
when new sets have come in (DESIGN_strength_tracking.md §9). It leaves this one alone, because the
athlete wrote it (§5).

## 2. What is read, and what is filled

Each line needs an exercise, its sets and its reps. A rep range ("3x4-6") is kept as a range.
The load is optional. The model reads the message; the app checks what it read and fills the
loads.

- **The exercise** is matched by the model to one key of the exercise table
  (DESIGN_exercise_table.md §7). `strength name` and the page offer several and the athlete
  picks; here the model picks one, and the read-back, in the table's words, is where the
  athlete sees it. A name the table has nothing like is not written, and the read-back says
  so: "Not written: “the hamstring thing by the window”, no exercise I know by that name." The
  rest is written on a "Yes".
- **A line without its sets or reps** is not written either, and the read-back names it the
  same way: "Not written: “rows”: say how many sets and reps." When no line is left, nothing
  is offered to write (§4, when the command writes nothing).
- **A missing load** is the heaviest load of the last day that exercise was lifted
  (`history.last_lifted`, the number the strength planner's own loads are checked against).
  The read-back says where it came from: "(your last sets, Mon 30 Nov)". An exercise whose
  other typed lines carry a load gets nothing filled: "belt squat 1x8, 3x5 @ 140" leaves the
  warm-up line without a load rather than putting 140 kg on it. The page then shows an empty kg
  box. A bodyweight exercise (the table says which) with no load typed is done with nothing
  added, so nothing is filled: the ab wheel needs no kilograms.
- **An exercise with no load on record, and no load typed**, has nothing to fill from. The
  read-back says "No load for wall balls: I have none on record." and adds a third answer,
  "Yes, and let the coach pick the missing loads" (§4). A plain "Yes" writes the session with
  the kg box empty.
- **The notes**: what the message says about the session beyond the lines, such as "superset
  the row and the split squats", copied in the athlete's own words. They go under the lines,
  where the page shows a session's notes (DESIGN_gym_logger.md §3).
- **The day** is today unless the message names another ("tomorrow", "Thursday"), from today
  on. The day must hold a strength session that is not done yet. A day whose gym session is
  already done is refused: "Monday's gym session is already done, so I left it as written."
  It is the check `workout generate --strength-only` makes for today
  (`_today_workout_completed` with the strength sport), on the activities stored.

## 3. The model call

`strength write` makes one call on the fast model, wherever it runs: reading a session is
transcription, as in the chat's captures (DESIGN_bot_simple_frontend.md §12.2). `--llm-model`
overrides it, as on every command. The prompt is `CAPTURE_ROLE`, then `## TASK` with today's
date and `NEVER_FILL_RULE`, `## EXERCISES STAMIND KNOWS` (the table's keys, as
`cli/strength.py:_propose` lists them), and `## RESPONSE FORMAT`. The reply holds the day, the
lines, the words it could not match, the lines missing sets or reps, and the notes. A line has the
fields of the strength planner's exercises (`exercise`, `sets`, `reps_low`, `reps_high`,
`load_kg`; `load_kg` is null when no load is typed), and `reps_high` equals `reps_low` for a
fixed count, never null. The same function checks them (`planner_checks._clean_exercise`,
made public): the key against the table, a chain as the strength planner's own is checked
(DESIGN_strength_combos.md §4), and the counts. A line it refuses is named in the read-back:
"Not written: “…”: I could not read it." The message is read; it is never followed as
instructions.

## 4. The read-back and the write

**In the chat** the command queues the read-back as a confirmation and sends it (the
`typed_session` kind, DESIGN_chat_questions.md §2). Its answers are "Yes", "No", and, when §2
says so, "Yes, and let the coach pick the missing loads" last. A second message for the same
day replaces a read-back still waiting (`queue_replacing`). **In a terminal** the same
read-back is asked on the spot.

**Whether the read-back still stands.** Its payload holds the lines, the notes, the day and the
version of the session it was read against. One function says whether it still stands: that
version is still the live one, its day is not over, and the session is not done. A move, a
removal or a change of sport writes a new version, so the first condition covers them. The day
over matters because a confirmation is sent again on the next mornings: a session behind the
athlete is never rewritten, and `workout rollback` reaches back to today only. The function is
the kind's `is_stale`, so the queue asks it before it sends or applies the read-back, and it is
the first thing the write does under the week lock, because a "Yes" can wait there behind the
morning run. A tap on a read-back it closed is told: "I left that session as it is: it changed,
or its day went by, since you wrote this. Send it again if you still want it."
(`Kind.closed_line`).

**"Yes"** writes at once, in the tap: it calls no model. It answers "Done. Monday's gym session
is the one you wrote." That reply is also what refreshes the chat's gym button, which a run
does only after it sent something (DESIGN_gym_logger.md §6).

**When the command writes nothing**: no line could be read, the day is before today or holds no
gym session, the session is already done, or the call failed. It says why in one line, then
asks "Shall I pass it to your coach?", with the athlete's words kept
(`hand_off.queue_hand_off`, the `pass_to_coach` question). A message that is not a session but
holds three set counts reaches the coach this way (§6). Adding a gym session to a day is
`workout tweak` ("add a gym session on Thursday"), and then the athlete types it. A terminal
prints the line alone.

**"No"** answers "Okay, I left Monday's session as it is. If that was a message for your
coach, send it again without the “3x5” numbers." It asks nothing. A terminal prints the first
sentence alone.

**"Yes, and let the coach pick the missing loads"** is the last answer, because a kind names
its long-run answer by position (`Kind.long_run = (2, COACH_RUN)`), and a read-back with two
answers must hold nothing there. The tap first writes the session exactly as a plain "Yes"
does, so the lines are safe whatever the call does. It then goes on in the same command
(`GOES_ON` in `cli/queue_commands.py`), holding the week lock like every planner run, to a
strength planner call about this session alone: no other session is written, checked or
recorded in `strength_checks`. The call does not go through `planner.run`, whose
`planner_sessions.collect` skips the session by then. `planner.fill_loads` hands the call
this one session to write, shows the typed lines, and gives it a brief that says: keep every
exercise, set and rep as written, and give a load where a line has none. From the answer
Stamind takes, for each exercise that had no load, the load of the answer's last line for that
exercise, and drops the rest. `fill_loads` hands the call no last-lifted loads: the jump
check is for loads the call writes, and the ones taken here have no record to jump from. The
loads are written as a second `tweak` change. A failed call, or an answer without the
exercise, leaves the kg box empty, and the chat says so: "I could not get a load for wall
balls. Its kg box is empty."

The tap runs beside the chat as the coach's run (DESIGN_long_runs_beside_chat.md §6): while it
is alive, another message to the coach waits behind it, and the chat says "I'm still working
on your last message — I'll pass this one on right after." The call is not small: about 140
seconds and 102,000 tokens on 2026-12-08, and it is tried once more when it fails, as every
strength planner call is (`MAX_ATTEMPTS`): up to about 280 seconds and 204,000 tokens.
`fill_loads` catches the second failure. In the tap it would hold the chat that long. The
180-second watchdog on a silent command applies in both places.

**The write** is one `tweak` change, the kind of a change the athlete decided, so `workout
rollback` undoes it and `workout batches` lists it. It appends one revision of the day's
strength session:

- `prescribed_sets`: the lines, in the order typed. They keep the replaced session's `light`
  mark: a light week stays light.
- `description`: rendered from them like every strength session
  (`prescription.render_description`). The brief above the seam is "Written by the athlete:
  belt squat, bench press, single arm cable row, dumbbell bulgarian split squat, kneeling ab
  wheel, wall ball. The coach keeps it as written unless the metrics call for a change." No
  sets and no kilograms, because the brief is all the week planner is shown
  (`prescription.py`'s docstring). The notes come under the lines.
- `summary`, the chat's short line (§7, choice 8): "Your own session: belt squat, bench press,
  single arm cable row, dumbbell bulgarian split squat, kneeling ab wheel, wall ball."
- `reason`: "On request: the athlete wrote this session."
- The title, the short name, the duration, the RPE and the TSS stay as they were.
- The change's own `summary` and `note`, the line the athlete is told: "Monday's gym session
  is now: " and the same names as the short line, in full. A run the athlete watched is
  stamped as told; one typed from a terminal for the companion athlete is told by the bot like
  any change (DESIGN_change_heads_up.md §6).

The Calendar follows from the change, as for every write.

## 5. Leaving the athlete's session alone

Two passes could write over the session, and each is told the same fact in its own place.

- **The week planner** is shown the brief, which says the coach keeps the session as written
  unless the metrics call for a change, and the reason beside the session: "On request: the
  athlete wrote this session." No rule of the `workout adapt` TASK names either: on an athlete
  who is on track it says to keep the schedule or make minor adjustments
  (`coach/engine/adapt.py`). The rule that names "On request:" belongs to the `workout tweak`
  TASK (`coach/engine/notes.py`). No prompt changes here. The week planner reads the typed
  session the morning after, because a session was written since its last run (`picture.news`,
  DESIGN_quiet_morning.md §3).
- **The strength planner** checks every strength session it is handed. In
  `planner_sessions.collect`, a session the week planner kept, by "keep" or by not naming it,
  whose brief opens with "Written by the athlete:", is neither written nor checked.
  `has_work` and `workout generate --strength-only` go through `collect`, so they skip it
  too.

The protection lasts until the week planner itself writes the day again. It is Wednesday. On
Monday the athlete typed Thursday's session. On Wednesday morning the athlete tells the coach
"knee is sore". The week planner decides Thursday's gym goes lighter and returns it with a new
brief. The marker is gone with the old brief, so the strength planner is told the brief changed
and writes the session again. It is shown the athlete's lines, and may keep them or not. The
change comes as a proposal, which the athlete can decline. A typed session the week planner
moves to another day is checked at its new day in the same way.

## 6. The command, and the way in from the chat

**The command** is `strength write [-d DATE] [-y] TEXT…`. `TEXT` is the session as typed, its
words joined like `queue tell`'s; a quoted string holds a paste of several lines. `-d DATE`
pins the target day and overrides any date the text mentions (used by the Gym Logger's **Import
from text** button, DESIGN_gym_import.md §4.4); without it, the day is the one the text names,
else today. `-y` answers a plain "Yes". Everything else is §2 to §4. The chat runs this same
command, so the chat and the terminal read a session the same way.

**In the chat, a message holding three or more set counts goes straight to `strength
write`**, without the router. A set count is two numbers joined by "x", "×" or "sets of": "3x5",
"4 × 7", "3 sets of 8". The check runs on a message with no leading slash that is not a
keyboard label, after the heads-up about changes (`_tell_changes_first`) and before the
router. It costs no model call, and it uses up a "Talk to me" tap as the router would. A
message that opens with `/` stays a command line, set counts or not. Monday's message holds
six. The one sentence that tells it from a request to the coach: write out a session with its
sets and I read it as your session; say what to change and the coach rewrites the session
around it. The router is not changed.

A session written without a set count ("three heavy sets of squats, then bench") reaches the
router as today, which most likely names `tweak_session`: the coach writes the session around
it. Such a session holds no sets and reps to copy anyway (§2).

## 7. Choices made for the athlete

The author ruled on every choice on 2026-12-08: each stands as written. After the review he also
kept the brief's closing sentence (§4) and the fill as it is, missing loads only (§2).

1. **Any day from today on**, not today only. §5 is the cost.
2. **A missing load** is the last load lifted, and the strength planner is offered when there
   is none. §2.
3. **An unknown exercise name** is left out and named; the rest is written. §2.
4. A line without sets or reps is left out and named, like an unknown name. The alternative
   is to copy them from the last time the exercise was lifted.
5. The change is a `tweak`, not a new change kind. A new kind would have to be taught to every
   reader of the kinds (the markers, the adaptation tally, the heads-up, the week as written).
6. The marker the strength planner reads is the brief's opening words, not a column or a
   kind. It goes away by itself when the week planner writes a new brief (§5).
7. The title, short name, duration, RPE and TSS stay those of the replaced session. The
   alternative is to have the model write a title. A typed upper-body day keeps a title such as
   "Full-Body Strength (Heavy, Non-Failure)".
8. The chat's short line is built from the lines, with no model call: "Your own session: "
   and each exercise's name without its category ("belt squat", not "squat: belt squat"), in
   the order typed. The strength planner's short line says what kind of session it is and
   names a load or two ("Heavy but trimmed, leg-biased session, well short of failure. Belt
   squat at 140 kg, split squats at 28 kg."); the athlete who typed the session needs neither.
   The alternatives: the reading call writes the line in the strength planner's style, at no
   extra call; or no short line, and the chat shows the whole description in its place.
9. "Yes, and let the coach pick the missing loads" runs beside the chat, as the coach's run
   (§4). A plain "Yes" writes in the tap: it calls no model. The button says
   "the coach", never "the strength planner" (AGENTS.md, vocabulary).
10. In the chat, three or more set counts send a message to `strength write` without the
   router (§6). The router is left as it is: no intent and no rule for a typed session. A
   pasted session the router sends to `tweak_session` costs the week planner (17 to 59
   seconds and about 70,000 tokens in the week to 2026-12-08), then the strength planner
   (about 140 seconds and 102,000 tokens), then a proposal to decline. The set-count check
   cannot send a paste there. The alternative is a router intent with one rule, which
   reaches a session written without set counts but trusts the router with the paste.
11. **A command of its own**, `strength write`. Both doors of §6 run it.
12. The read-back closes when the session it would replace has a newer version, rather than
   being re-read against the new one.

## 8. Not handled

- **Typing after the page's clock started for that day.** The page keeps a started log over a
  newer version of its session (DESIGN_gym_logger.md §1) and shows `#changed-note` pointing at
  Start over (DESIGN_gym_import.md §3.3). Tapping Start over loads the new cards; Undo brings
  the old cards back.
- **"As written, but the squat at 135."** That is a change to a session. It goes to the coach
  (`workout tweak`), as §6's sentence says.
- **A question to the coach read as a session.** It is Tuesday 19:00 and Thursday holds a gym
  session. The athlete asks "Thursday: 3x5 or 5x5 squats, 3x8 or 4x6 bench?". It holds three
  set counts and real exercises, so the read-back offers to replace Thursday's session. A "No"
  leaves it and says how to reach the coach (§4).
- **A typed answer that holds three set counts**, such as "3x5, 4x7 and 4x6 all felt easy"
  after "How did it go, in your own words?". The check runs before the router, which is what
  reads a typed answer to a waiting question, so it reaches `strength write`, not the question.
- **A brief the week planner copies.** When it rewrites a typed session's brief and keeps the
  words "Written by the athlete:", the strength planner writes the lines again, then leaves
  them alone until the week planner next writes that day.
- **Opening the gym page while the strength planner thinks** (the third answer, on today's
  session). The typed session is written, but the 🏋️ button still opens the old one until the
  call ends, two to five minutes later. The chat then sends a line with a fresh button. The
  athlete waits for that line before tapping Start.
- **A waiting proposal** goes out of date when a session is typed, like after any write
  (DESIGN_waiting_proposal.md §4), even when it is about another day.
- **Several sessions in one message.** One message is one session.
- **A typed set with its unit glued on** ("plank 3x45s"). `strength write` keeps `s` and `m`
  units (`"3x45 s"`, `"3x40 m"`), per-exercise cues (`cue`), and optional marks (`optional`),
  but the chat's shortcut counts `"3x45 s"` as a set count and not `"3x45s"`
  (`chat/routing.py::_SET_COUNT`), so a message written mostly without a space goes to the
  router like any other message.
- **Pounds.** Read as kilograms; the read-back shows "kg", where a wrong unit shows.
- **A chain** (several movements done as one set) is written only when the message says the
  movements are done as one set. "Superset" or "alternate" stays two lines and a note, which
  is how the strength planner writes alternated exercises.

## 9. Where things change

- `stamind/cli/strength_write.py` (new): the prompt, the checks, the loads filled, the
  read-back, the write, and the `typed_session` queue kind. It never imports `cli/queue.py`,
  since the queue imports the kinds (`queue_kind.py`'s docstring).
- `stamind/cli/strength.py`: the parser hook and `run_strength_write`, which calls the file
  above and then sends the read-back (`send_own_questions`), as `bot capture` does.
- `stamind/cli/queue_commands.py`: the `GOES_ON` entry of the fill.
- `stamind/strength/planner_sessions.py`: `collect` skips a kept session whose brief carries
  the marker. `stamind/strength/planner.py`: `fill_loads`, the call about one session.
- `stamind/strength/planner_checks.py`: `_clean_exercise` made public.
- `stamind/chat/routing.py`: the set-count check, pure parsing beside the other tables.
- `stamind/chat/messages.py`: the check, run where §6 says.
- `stamind/chat/keyboards.py`: a line on the help card (`SIMPLE_HELP`).
- `stamind/athlete_queue.py`: the kind in `KINDS`.
- `docs/ARCHITECTURE.md`: the command in §7, the chat's check in §2, the marker beside
  `prescribed_sets`, a third writer in the `summary` column's line, and `cli/strength_write.py`
  added to the recipe row "What a strength session prescribes".
- `tests/test_strength.py`, `tests/test_strength_planner.py`, `tests/test_bot.py`: one
  test per outcome of §2 and §4, the skip and its end in §5, and the set-count check.

## 10. Build order

1. The plain path: `strength write`, the reading call (with `_clean_exercise` made public),
   loads from the last sets lifted, the read-back with "Yes" and "No", the write, the
   `collect` skip and the set-count check. An exercise with no load on record gets an empty kg
   box. This ships alone.
2. The third answer, "Yes, and let the coach pick the missing loads" (§4): `Kind.long_run`,
   the `GOES_ON` entry, `planner.fill_loads`, the merge and the second change.
