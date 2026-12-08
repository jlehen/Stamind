# Design: A strength session the athlete types

**Status:** Proposed, not built · **Date:** 2026-12-08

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
> No load for wall balls: you have never logged them.
> This replaces “Full-Body Strength (Heavy, Non-Failure)” (10 exercises).
> Shall I make this Monday's session?

Under it are three answers: "Yes", "Yes, and ask the strength planner for the loads", and
"No". The athlete taps Yes. Monday's session now holds these lines, and the 🏋️ button opens
it. At the gym the page shows six cards, the wall ball's kg box empty, and the log is graded
against them.

The same works ahead of time. It is Wednesday evening, and the athlete types "Tomorrow: …".
Thursday's 06:30 morning run re-weighs the kilograms of every strength session ahead when new
sets have come in (DESIGN_strength_tracking.md §9). It leaves this one alone, because the
athlete wrote it (§5).

## 2. What is read, and what is filled

Each line needs an exercise, its sets and its reps. A rep range ("3x4-6") is kept as a range.
The load is optional. The model reads the message; the app checks what it read and fills the
loads.

- **The exercise** is matched to a key of the exercise table, as the gym logger page and
  `strength name` do (DESIGN_exercise_table.md §4). The read-back shows the table's words, so a
  wrong match is visible. A name the table has nothing like is not written, and the read-back
  says so: "Not written: “the hamstring thing by the window”, no exercise I know by that name."
  The rest is written on a "Yes".
- **A line without its sets or reps** is not written either, and the read-back names it the
  same way: "Not written: “rows”: say how many sets and reps."
- **A missing load** is the heaviest load of the last day that exercise was lifted
  (`history.last_lifted`, the number the strength planner's own loads are checked against).
  The read-back says where it came from: "(your last sets, Mon 30 Nov)". An exercise whose
  other typed lines carry a load gets nothing filled: "belt squat 1x8, 3x5 @ 140" leaves the
  warm-up line without a load rather than putting 140 kg on it. The page then shows an empty kg
  box. A bodyweight exercise (the table says which) with no load typed is done with nothing
  added, so nothing is filled: the ab wheel needs no kilograms.
- **An exercise never lifted with a load, and no load typed**, has nothing to fill from. The
  read-back says "No load for wall balls: you have never logged them." and adds a third
  answer, "Yes, and ask the strength planner for the loads". That answer starts one strength
  planner call beside the chat (§4). Stamind keeps the athlete's lines and takes only the
  missing loads from the call's answer. A plain "Yes" writes it with the kg box empty.
- **The notes**: what the message says about the session beyond the lines, such as "superset
  the row and the split squats", copied in the athlete's own words. They go under the lines,
  where the page shows a session's notes (DESIGN_gym_logger.md §3).
- **The day** is today unless the message names another ("tomorrow", "Thursday"), from today
  on. The day must hold a strength session (§8).

The message may also refer to the written session: "as written, but the squat at 135 and no
curls". The model is shown the day's written lines, so it can spell such a message out in
full.

## 3. The model call

`strength write` makes one call on the fast model, wherever it runs: reading a session is
transcription, as in the chat's captures (DESIGN_bot_simple_frontend.md §12.2). `--llm-model`
overrides it, as on every command. The prompt is `CAPTURE_ROLE`, then `## TASK` with today's
date and `NEVER_FILL_RULE`, `## EXERCISES STAMIND KNOWS` (the table's keys, as
`questions.propose` lists them), `## THE WRITTEN SESSION` (the day's lines, with their keys),
and `## RESPONSE FORMAT`. The reply holds the day, the
lines (key, sets, low and high reps, load or null), the words it could not match, the lines
missing sets or reps, and the notes. Every key is checked against the table, a chain's
movements included (DESIGN_strength_combos.md §3), and a key the table lacks joins the words
not matched.

The message is read; it is never followed as instructions. A failed call ends as a chat capture's
miss does: "I'm not sure what to do with that one", and the offer to pass it to the coach
(`extraction.no_find`).

## 4. The read-back and the write

**In the chat** the command queues the read-back as a confirmation and sends it (the
`typed_session` kind, DESIGN_chat_questions.md §2): "Yes", "No", and the third answer of §2
when it applies. It carries the lines as read, so a "Yes" calls no model and writes at once,
in the tap. It is about the session's lineage: a second message for the same day replaces a
read-back still waiting (`queue_replacing`). It closes without a word once the session it
would replace has a newer version, and after the `confirmation-days` mornings like any
confirmation. **In a terminal** the same read-back is asked on the spot.

**"Yes, and ask the strength planner for the loads"** is the kind's long-run answer
(`Kind.long_run`, DESIGN_long_runs_beside_chat.md §6). The tap runs beside the chat, so the
chat stays free while the call thinks. It is the coach's run: while it is alive, another
message to the coach waits behind it, and the chat says "I'm still working on your last
message — I'll pass this one on right after." (§7 there). The call is not small. On
2026-12-08 each strength planner call took about 140 seconds and read about 102,000 tokens,
which would hold the chat close to its 180-second watchdog if it ran in the tap.

**The write** is one `tweak` change, the kind of a change the athlete decided, so `workout
rollback` undoes it and `workout batches` lists it. It appends one revision of the day's
strength session:

- `prescribed_sets`: the lines, in the order typed.
- `description`: rendered from them like every strength session (`prescription.render_description`).
  The brief above the seam is "Written by the athlete: belt squat, bench press, single arm cable
  row, dumbbell bulgarian split squat, kneeling ab wheel, wall ball." No sets and no kilograms,
  because the brief is all the week planner is shown (`prescription.py`'s docstring). The notes
  come under the lines.
- `summary`, the chat's short line (§7, choice 8): "Your own session: belt squat, bench press,
  single arm cable row, dumbbell bulgarian split squat, kneeling ab wheel, wall ball."
- `reason`: "On request: the athlete wrote this session."
- The title, the short name, the duration, the RPE and the TSS stay as they were.

The Calendar follows from the change, as for every write. The chat's gym button refreshes on
its own after the run (DESIGN_gym_logger.md §6).

## 5. Leaving the athlete's session alone

Two passes could write over the session, and each is told the same fact in its own place.

- **The week planner** reads the revision's reason. "On request:" already tells it a session
  was asked for, and to leave it alone unless the metrics call for a change
  (`coach/engine/notes.py`, DESIGN_workout_tweak.md).
- **The strength planner** checks every strength session it is handed. In `planner._collect`, a
  session the week planner kept, by "keep" or by not naming it, whose brief opens with "Written
  by the athlete:", is neither written nor checked. `workout generate --strength-only` skips it
  too.

The protection lasts until the week planner itself writes the day again. It is Wednesday. On
Monday the athlete typed Thursday's session. On Wednesday morning the athlete tells the coach
"knee is sore". The week planner decides Thursday's gym goes lighter and returns it with a new
brief. The marker is gone with the old brief, so the strength planner checks the session as
any other: it starts from the athlete's lines and may lighten them. That is the coach answering
the knee, which the athlete asked for.

## 6. The command, and the way in from the chat

**The command** is `strength write [-d DATE] [-y] TEXT…`. `TEXT` is the session as typed, its
words joined like `workout tweak`'s message; `-` reads it from standard input, for a paste of
several lines. `-d` names the day and wins over a day the text names. `-y` answers a plain
"Yes". Everything else is §2 to §4. Both doors below run this command, so the chat and the
terminal read a session the same way.

**In the chat, a message holding three or more set counts goes straight to `strength
write`**, without the router. A set count is two numbers joined by "x", "×" or "sets of": "3x5",
"4 × 7", "3 sets of 8". The check sits beside the one that sends a message opening with `{` to
`strength ingest` (DESIGN_gym_logger.md §6), and it costs no model call. Monday's message holds
six. The one sentence that tells it from a request to the coach: write out a session with its
sets and I read it as your session; say what to change and the coach rewrites the session
around it. The router is not changed.

A session written without a set count ("three heavy sets of squats, then bench") reaches the
router as today, which most likely names `tweak_session`: the coach writes the session around
it. Such a session holds no sets and reps to copy anyway (§2).

**The operator** can also type `/strength write …` in the chat, which runs as a command line
(DESIGN_bot_simple_frontend.md §5). That line is split like a shell line, so a paste holding an
apostrophe ("didn't") needs quotes around it.

## 7. Choices made for the athlete

The author has ruled on 1 to 3 and 11. Every other choice is open for a ruling.

1. **Any day from today on**, not today only (ruled). §5 is the cost.
2. **A missing load** is the last load lifted, and the strength planner is offered when there
   is none (ruled). §2.
3. **An unknown exercise name** is left out and named; the rest is written (ruled). §2.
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
9. "Yes, and ask the strength planner for the loads" runs beside the chat, as the coach's run
   (§4). A plain "Yes" writes in the tap: it calls no model.
10. In the chat, three or more set counts send a message to `strength write` without the
   router (§6). The router is left as it is: no intent and no rule for a typed session. A
   pasted session the router sends to `tweak_session` costs the week planner (17 to 59
   seconds and about 70,000 tokens in the week to 2026-12-08), then the strength planner
   (about 140 seconds and 102,000 tokens), then a proposal to decline. The set-count check
   cannot send a paste there. The alternative is a router intent with one rule, which
   reaches a session written without set counts but trusts the router with the paste.
11. **A command of its own**, `strength write` (ruled). Both doors of §6 run it.
12. The read-back closes when the session it would replace has a newer version, rather than
   being re-read against the new one.

## 8. Not handled

- **A day with no strength session.** The reply says "Thursday has no gym session to replace."
  Adding one is `workout tweak` ("add a gym session on Thursday"), and then the athlete types it.
- **Typing after the page's clock started for that day.** The page keeps a started log over a
  newer version of its session (DESIGN_gym_logger.md §1). The athlete types before tapping
  Start.
- **Several sessions in one message.** One message is one session.
- **Seconds and metres** ("plank 3×45 s", "carry 3×40 m"). The lines hold reps only. The
  number goes into the reps, as the strength planner writes a carry today.
- **Pounds.** Read as kilograms; the read-back shows "kg", where a wrong unit shows.
- **A chain** (several movements done as one set) is written only when the message says the
  movements are done as one set. "Superset" or "alternate" stays two lines and a note, which
  is how the strength planner writes alternated exercises.
- **A message to the coach holding three set counts** ("did 3x5, 3x5 and 3x5, and my knee
  hurt"). It reaches `strength write`, whose read-back offers to replace a session. A "No"
  writes nothing, and the athlete sends the message to the coach again.

## 9. Where things change

- `stamind/cli/strength_write.py` (new): `strength write`, with the prompt, the checks, the
  loads filled, the read-back, the write, and the `typed_session` queue kind. A file of its
  own, as `strength_ingest.py` is; split past about 400 lines.
- `stamind/cli/strength.py`: the parser hook.
- `stamind/chat/routing.py`: the set-count check, pure parsing beside the other tables.
- `stamind/chat/messages.py`: the check, run beside the `{` one.
- `stamind/chat/keyboards.py`: a line on the help card (`SIMPLE_HELP`).
- `stamind/strength/planner.py`: `_collect` skips a kept session whose brief carries the marker.
- `stamind/athlete_queue.py`: the kind in `KINDS`.
- `docs/ARCHITECTURE.md`: the command in §7, the chat's check in §2, the marker beside
  `prescribed_sets`, a change recipe line.
- `tests/test_strength.py`, `tests/test_strength_planner.py`, `tests/test_bot.py`: one
  test per outcome of §2 and §4, the skip and its end in §5, and the set-count check.
