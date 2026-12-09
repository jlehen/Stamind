# Design: A constraint about to end

**Status:** Built 2026-12-09, the six-note check of §9 not run · **Date:** 2026-12-09

The design was reviewed by Gemini Neon and by Claude, and the code by Claude.

Written by Claude after an exchange with the author about his tennis elbow. The author's
rulings of 2026-12-09:

- He asked for this question to be designed.
- The length of a "long" constraint is a `config.yaml` key (§2, choice 2).
- Every long constraint is asked about (choice 1).
- The same key sets the length of a constraint written with no end date (choice 8), and the
  chat's sentence is built from the key's number (§4.2).
- An extension writes the end date directly, with one reply line and no question after it
  (§3.2, choice 10).
- A constraint that has already ended is never asked about (§3.4).
- The strength planner's blind spot is fixed apart from this design (§3.2).
- "🗑 Remove one" ends a constraint under way and keeps its past, where it deleted the row
  (§6). His words: "Yes, design that."

Every other choice is listed in §8 for his ruling.

---

## 1. The problem

A constraint is what the athlete asks the coach to work around from one date to another. It
always has an end date. Often the athlete does not know that date. An injury, an illness and
a bike at the repair shop all end "when they end".

Two things go wrong today.

**The athlete names no end.** It is Wednesday 9 December. The athlete writes "I have a tennis
elbow, no HIIT for now." The model call that reads the message must give every constraint two
dates. Its instructions say to use today for both when the message names none. So the chat
offers a constraint that lasts one day, or it reads the sentence as a preference for good and
stores nothing. Neither is what the athlete said.

**The athlete guesses an end.** The athlete writes "tennis elbow until 28 February, no HIIT".
Sunday 28 February comes. The elbow still hurts. On Monday 1 March the week planner no longer
sees the constraint. HIIT is back on the calendar, and nobody asked.

Both come from the same fact. The end date of a long constraint is often a guess, and only the
athlete knows whether it was.

## 2. The rule

> A few days before a long constraint ends, the coach asks whether the end date is still right.
> A constraint written with no end date gets 14 days to start with.

Three parts follow. §3 is the question. §4 is the constraint written with no end date. §6 is
what "🗑 Remove one" does to a constraint that is over before its end date.

"Long" means 14 days or more, first day and last day counted. The 14 is a `config.yaml` key,
`coach.long_constraint_days`, ruled by the author on 2026-12-09. This document says "14 days"
for the default. "A few days" means 3, which is a choice (§8).

The same key sets how long a constraint written with no end date lasts to start with (§4). So
such a constraint is always long enough to be asked about, whatever the key holds.

Nothing changes in how a constraint is stored. It keeps a real start date and a real end date,
so every command that reads constraints by date works as it does today.

## 3. The question

### 3.1 What the athlete sees

It is Thursday 25 February. The constraint "Tennis elbow: no HIIT" ends on Sunday 28 February.
After the morning message, the chat asks:

> 🙋 Quick question
>
> 📌 "Tennis elbow: no HIIT" ends on Sunday. Is that still right?
>
> `[✅ That's right]` `[⏳ Two more weeks]` `[⏳ A month more]` `[Not now]`

- **That's right** writes nothing. The reply is "Okay — it ends on Sunday." The constraint ends
  as written.
- **Two more weeks** moves the end date 14 days later, to Sunday 14 March.
- **A month more** moves the end date 28 days later, to Sunday 28 March.
- **Not now** is the queue's own button. The question comes back the next morning, as every
  queued question does (DESIGN_athlete_queue.md §13.2, rule 5).

The new end date is counted from the old end date, never from the day of the tap. The
constraint then has no gap in it.

### 3.2 What an extension does

An extension writes the new end date on the constraint (`db.update_constraint`) and marks the
constraint as not yet reflected in the schedule (`db.clear_honored`,
DESIGN_constraint_honoring.md §2). It leaves `replan` as it is.

It does not run `constraint edit`. That command prints the expert constraint row, prints the
replan warning on every long span, and opens a replan prompt on a terminal during `sm queue
answer`.

The reply is one line: "Okay — extended through Sun Mar 14." in the chat, and "Extended #41
through 2027-03-14." on the terminal. The chat asks nothing after it.

What follows:

- **The week planner.** The next morning, the morning run compares what it saw yesterday
  with today. It finds "a constraint changed" and has the week planner look at the week again
  (DESIGN_quiet_morning.md §3). A HIIT session already written for Monday 1 March is replaced
  then.
- **The strength planner.** A gym session already written on an added day was weighed
  without the constraint. The next morning run sees that the constraints on that day changed,
  so the strength planner looks at the session again. It keeps the session when the
  constraint does not touch it, and writes it again when it does
  (DESIGN_strength_tracking.md §9, "A constraint change on that day").
- **The end of a mesocycle.** The tap is on Thursday 25 February. Suppose the mesocycle also
  ends on Sunday 28 February. Friday's morning run stops at the end of the mesocycle, so it
  cannot touch Monday. Monday is the first morning of the next mesocycle: the morning run
  finds "the plan changed" and reads the week with the constraint in it.
- **The 3 days.** The question is asked 3 days before the end, so an athlete who answers on
  time has a morning run before the first added day.

### 3.3 It comes back

After "Two more weeks" the constraint ends on Sunday 14 March. It is still a long constraint.
On Thursday 11 March the chat asks again, about the new end date. An injury of three months
is a tap every two or four weeks.

### 3.4 When the question is queued

A date check runs once a day, at the start of the morning message and of `workout adapt`. It
always works from today's date, never from the date given to `workout adapt -d`. It queues
the question for each constraint that:

- lasts `coach.long_constraint_days` or more (14 unless set), and
- ends today or in the next 3 days.

A failure of the check never stops the morning message or `workout adapt`. The check says so
in the journal, and the next run tries again.

A constraint that has already ended is never queued. It is Wednesday 13 January, and the
athlete writes "my elbow constraint ended yesterday". On Thursday morning the chat does not
ask whether Tuesday is still right. The same holds for a constraint written after the fact
("I was ill from 20 November to 6 December").

The queue kind is `constraint_ending`. The subject is the constraint's id and the end date
asked about, for example `41:2027-02-28`. A subject is queued once, ever
(DESIGN_athlete_queue.md §3). So the question is asked once per end date, and a new end date
is a new question.

### 3.5 When the question closes by itself

It closes without a word when:

- the constraint was removed, or
- its end date is no longer the one asked about (the athlete edited it), or
- that end date is more than 7 days in the past.

Until then it comes back each morning. An athlete who answers three days late can still
extend. The sentence then reads "ended on Sunday" in place of "ends on Sunday". The buttons do
not change, because a queued item's answers are fixed when it is queued.

### 3.6 The terminal

`sm queue` shows the same question with the constraint's id and ISO dates. `sm queue answer`
answers it. No new command.

## 4. A constraint written with no end date

### 4.1 Three kinds of sentence

The model call that reads a note already tells two kinds apart. This adds a third.

| The athlete writes | What it is | What the chat does |
|---|---|---|
| "No run until Friday" | a constraint with dates | asks to store it, as today |
| "No gym on Fridays, ever" | a preference for good | says where a preference belongs, as today |
| "Tennis elbow, no HIIT for now" | a constraint whose end the athlete does not know | **new**, below |

The third kind is a thing that will end, on a date nobody knows yet. "For now", "until it
heals", "until further notice", and an injury or an illness with no date are the signs. The
model call returns it with `"end_unknown": true` and no end date. It never guesses one.

Two things stay as they are:

- **A note about today.** "Only 45 minutes today" names no date either. It keeps today for
  both dates, as now. The third kind is only for a thing that lasts.
- **The two ways a message arrives.** The chat's router may read "tennis elbow, no HIIT for
  now" as a message to the coach or as a new constraint. Both ways read the note with the
  same extraction rules and queue the same question, so the router does not change.

### 4.2 What the athlete sees

It is Wednesday 9 December. The athlete writes "I have a tennis elbow, no HIIT for now."

> Shall I remember this constraint? "Tennis elbow: no HIIT" — today to Tue Dec 22. You
> gave no end date, so I took 14 days. I'll ask you before it ends.
>
> `[✅ Yes]` `[✖️ No]`

The app, not the model, works out the end date. The constraint lasts
`coach.long_constraint_days`, both days counted: with 14, the end is the start date plus 13
days.

The days count from the day of the note when the constraint started before it. It is
Wednesday 9 December, and the athlete writes "my knee has hurt for three weeks, no running
until it heals". The start date is 18 November. Counted from there, the constraint would have
ended on 1 December, before it was stored. Counted from the note, it runs to Tuesday 22
December.

If the model call returns an end date together with `end_unknown`, the end date is kept and
the chat's sentence about "no end date" is left out.

The sentence is built from the key's number: "so I took 14 days", and "so I took 21
days" with the key at 21. Ruled 2026-12-09: "just use the config param number to build the
message." When the athlete's note does not say whether they can train (`can_train`
is `null`, so `ask_training=True`), the no-end-date explanation sits before "Can you train
during it?" so the message still closes on the question the buttons answer:

> Shall I remember this constraint? "Bad back" — today to Tue Dec 22. You gave no end
> date, so I took 14 days. I'll ask you before it ends. Can you train during it?

"Yes" stores an ordinary constraint. Nothing in the database says its end was unknown: it is
exactly long enough for §3 to ask about it.

On Saturday 19 December the chat asks whether Tuesday 22 December is still right. The athlete
taps "A month more". The constraint now ends on Tuesday 19 January, and the question comes
back on Saturday 16 January.

## 5. The same elbow, start to finish

- **Wed 9 Dec.** "Tennis elbow, no HIIT for now." The chat offers 14 days. Yes. The chat
  asks whether to adjust the week, as it does after any new constraint. Yes. The week planner
  removes this week's HIIT.
- **Sat 19 Dec.** "…ends on Tuesday. Is that still right?" The elbow hurts. "A month more."
- **Sun 20 Dec.** The morning run sees that a constraint changed and reads the week again.
- **Sat 16 Jan.** Asked again. "Two more weeks."
- **Sat 30 Jan.** Asked again. The elbow is fine. "That's right." The constraint ends on
  Tuesday 2 February. HIIT comes back from Wednesday 3 February.

An athlete whose elbow heals early does not wait for the question. They tap "🗑 Remove one"
under the constraints view, or they write "my elbow constraint ended yesterday". Both move the
end date to yesterday and keep the past weeks on record (§6).

## 6. "Remove one" ends a constraint under way

### 6.1 The problem

The constraints view lists what the coach works around. Under it stands "🗑 Remove one". A
tap runs `constraint rm`, which deletes the row.

The elbow constraint runs from 9 December to 19 January. On Wednesday 13 January the elbow is
fine. The athlete taps "🗑 Remove one". The row is gone, and with it the five weeks already
behind.

Two model calls read past constraints by date. The weekly analysis (`data reflect`) uses them
to explain odd weeks. The retrospective writer uses them when a mesocycle ends. After the
delete, both see five weeks with no HIIT and nothing that says why.

`goal rm` already keeps the past: it calls the goal off, and only `--purge` deletes.
`constraint rm` is the one that does not.

### 6.2 The rule

> `constraint rm` ends a constraint that is under way, and deletes one that has not started.
> `constraint rm --purge` always deletes.

A constraint is under way when it started before today and has not ended.

| The constraint | What `constraint rm` does |
|---|---|
| started before today, ends today or later | its end date becomes yesterday |
| starts today or later | the row is deleted, as today: there is no past to keep |
| ended before today | nothing; the terminal says to add `--purge`, and the chat says "That one has already ended." |

The button under the view already runs `constraint rm <id>`. So the chat gets the rule with no
change to the button. `--purge` cannot be reached from the chat, as for `goal rm`.

### 6.3 What the athlete sees

It is Wednesday 13 January. The athlete taps "🗑 Remove one", then the elbow.

> Done — "Tennis elbow: no HIIT" ended yesterday, and I'll stop working around it 👍

The constraint leaves the view, because the view shows what is current or still to come. For a
constraint that had not started, the reply is the one of today: "Done — I've dropped that one
and will stop working around it 👍".

On the terminal: "Constraint [41] ended on 2027-01-12 (was 2027-01-19). Add --purge to delete
it."

### 6.4 What follows

- **The schedule.** Nothing differs from a delete. The next morning, the morning run finds "a
  constraint changed" and has the week planner look at the week again.
- **The question of §3.** A waiting one closes, because the end date is no longer the one it
  asked about (§3.5). No new one is queued, because the constraint has ended (§3.4).
- **The record.** The weekly analysis and the retrospective writer still read "Tennis elbow:
  no HIIT, 9 December to 12 January".

## 7. Not handled

- **A constraint entered by mistake, with a start date before today.** The athlete notices
  it a day later, or it was written about past days. "🗑 Remove one" ends it and its days
  stay on record. Only `constraint rm --purge` on the terminal deletes it.

- **A constraint with no end date at all.** Not built. Every query reads constraints by
  start and end date, and the vocabulary already says a sentence with no end date is a
  preference.
- **A constraint shorter than `coach.long_constraint_days` whose end was a guess.** "Sprained
  ankle, about a week" ends silently, as today. The athlete writes again.
- **An end date typed in answer to the question.** The buttons add two or four weeks. For
  any other date the athlete writes "extend my elbow constraint to 10 March". That works
  today while the constraint has not ended, and it closes the waiting question (§3.5). After
  the end date only the buttons extend it.
- **Telling the athlete an existing chat edit also needs the week read again.** A typed
  `edit_constraint` from the chat asks no "Shall I adjust your week?" today. This design keeps
  that, and relies on the next morning run.
- **A tap after the end date.** The constraint ended on Sunday 28 February and the athlete
  taps "Two more weeks" on Monday 1 March. Monday's HIIT stays on the calendar that day, and
  the athlete tells the coach about it. Tuesday's morning run fixes the days after. Ruled
  2026-12-09: no "Shall I adjust your week?" after a late tap.
- **A key of 3 or less.** A constraint could then be asked about on its first day. Not
  guarded.

## 8. Decided without asking the author

Each row is a choice I made for him. He rules on each.

| # | Choice | Why | Chosen over |
|---|---|---|---|
| 1 | Every constraint of 14 days or more gets the question. Nothing is stored about whether the end was a guess. **Ruled 2026-12-09: "Yes, every long one."** | No new column, no new flag. The app cannot know whether an end date was firm, so it asks. It also covers the athlete who typed a guessed date. | A column `end_unsure` set from the athlete's words: asks only where needed, but misses a guessed date and adds a column, an extraction field and a CLI flag. |
| 2 | "Long" is 14 days by default. **Ruled 2026-12-09: "make the 14 days a config param."** It is `coach.long_constraint_days`. | Most trips are shorter than two weeks, so they are not asked about. | A default of 7 days (asks about most holidays) or 21 days (misses "about two weeks"). |
| 3 | The cost of choice 1: a three-week holiday with a firm end gets one needless question, settled by one tap. | One tap per long constraint is small next to HIIT on a sore elbow. | Asking nothing for constraints that force rest or that came from a calendar. |
| 4 | Asked 3 days before the end. | Time to answer before it lapses, and one morning run before the first added day. | 1 day (an answer the next day comes after the constraint lapsed). 7 days (too early to know). |
| 5 | Two extension buttons: two weeks and a month. | An injury lasts months; a month halves the taps. Costs one more answer in the payload. | One button. A typed date (needs a model call to read it). |
| 6 | The extension counts from the old end date. | No gap in the constraint, whatever day the athlete taps. | Counting from the day of the tap. |
| 7 | The question lives until 7 days after the end date. | An athlete away from the chat for a few days can still extend. The retrospective question uses the same 7 days. | Closing on the end date (the late athlete must write the constraint again). |
| 8 | No end date means `coach.long_constraint_days`: 14 days by default. One key sets both lengths. **Ruled 2026-12-09: "sounds good."** | A second number could be set below the first, and a constraint with no end date would then never be asked about. A check every two weeks is also how often an injury is worth asking about. | A fixed two weeks beside the key. Asking "until when?" at once (the athlete just said they do not know). |
| 9 | The app works out the working end date; the model call only returns `end_unknown`. | Date arithmetic belongs to the app, and the question can then say "you gave no end date". | A prompt line telling the model to add two weeks. |
| 10 | An extension writes `end_date` and clears `honored_at` directly, leaving `replan` untouched. It replies with one line and asks nothing after it, on time or late. **Ruled 2026-12-09.** The question after a late tap was cut the same day on his "ok". | It keeps the expert row and the terminal's replan prompt out of the answer, and there is one path for every tap. | Calling `run_constraint_edit` (prints the expert row and the replan prompt). "Shall I adjust your week?" after a late tap: a second path for an athlete who left the question four mornings. |
| 11 | The question is an ordinary item of the line: "🙋 Quick question", "Not now", back each morning. | It is not about what the athlete just wrote, so it is not a confirmation. | A confirmation at the front of the line. Asked once then closed. |
| 12 | "That's right" is the only way to settle it with no change. No drop button. | Every answer settles it (DESIGN_athlete_queue.md §8). | A drop button "let it end", which would say the same thing twice. |
| 13 | The date check runs in the morning message and in `workout adapt`. | Those are the two commands an instance runs every day. | Every command. The nightly `data reflect`. |
| 14 | The wording: "…ends on Sunday. Is that still right?", "✅ That's right", "⏳ Two more weeks", "⏳ A month more", and the sentence of §4.2. | The same buttons read correctly before and after the end date. | "Is it over?", which reads oddly for a holiday. |
| 15 | The key is read from `config.yaml` only. It is not a setting the athlete can change from the chat. | The author said "config param". It is the operator's tuning, like `coach.replan_rest_span_days`. | A registry entry in `stamind/settings.py`. |
| 16 | The two extension buttons stay "two weeks" and "a month", whatever the key holds. | They are how much longer the athlete thinks it lasts, not how long counts as long. | Buttons sized from the key. |
| 17 | `constraint rm` itself changes, for the terminal and the chat alike, and `--purge` is the delete. | One command, one behaviour, and the same shape as `goal rm`. AGENTS.md asks a destructive command to default to the reversible action. | A chat-only command behind the button, with `constraint rm` left as a delete. |
| 18 | "Under way" means started before today. A constraint that starts today is deleted. | Ending it yesterday would put its end before its start. A constraint added by mistake a minute ago is the common case, and it leaves no trace. | Ending it today (it would still bind today's sessions). |
| 19 | The end date becomes yesterday, not today. | A tap this morning frees today's session. | Today (the athlete who feels fine this morning is still told no HIIT today). |
| 20 | The button keeps its name, "🗑 Remove one". | For the athlete the constraint leaves the list either way. | "✅ One is over". Two buttons, one to end and one to delete. |
| 21 | A mistake noticed a day later is ended, not deleted (§7). | Asking "was it a mistake?" is one more question for a rare case. | A queued question after the tap. Deleting when the constraint was created in the last day. |
| 22 | On a constraint that already ended, `constraint rm` changes nothing and names `--purge`. | `learning rm` does the same on an archived learning. | Deleting it. |
| 23 | The chat reply of §6.3. | It says what happened in the athlete's words: it ended, and the coach stops working around it. | The reply of today, which says "dropped". |
| 24 | A constraint with no end date that started before the note counts its days from the note (§4.2). Found by the code review. | Counted from its start, a knee that has hurt for three weeks would be stored already ended, and the chat would say nothing. | Counting from the start date, as first written. |
| 25 | An end date the model call returns wins over `end_unknown` (§4.2). Found by the code review. | A date the athlete gave is better than 14 days, and a long constraint is asked about anyway. | `end_unknown` winning, as first built. |
| 26 | On its end date the question reads "ends today". The builder's choice. | "Ends on Wednesday" on a Wednesday reads as next week. | The weekday. |
| 27 | The terminal's wordings: "Kept #41 ending on 2027-02-28.", the question with the id and the ISO date, and "no end date given: 14 days" in the candidate question. The builder's choice. | The design gave none. | — |
| 28 | The question's payload also keeps the title. The builder's choice. | `sm queue list --closed` must still word a question whose constraint was purged. | Reading the title from the row only. |

## 9. Touch points

No schema change. No migration.

| File | Change |
|---|---|
| `stamind/constraint_ending.py` (new) | The `constraint_ending` kind: wording from the stored row, the check of §3.5, the answers. `date_check(db, today)` queues per §3.4. An extension updates `end_date` via `runtime.db.update_constraint`, calls `runtime.db.clear_honored` and returns the one reply line. |
| `stamind/athlete_queue.py` | One more entry in `KINDS`. |
| `stamind/cli/bot/morning.py`, `stamind/cli/workouts/adapt.py` | Call `date_check(runtime.db, today_str())` beside `retrospectives_step` (never `args.date`). |
| `stamind/coach/engine/notes.py` | The third kind of sentence in the extraction rules, and `"end_unknown"` in the reply's JSON shape. |
| `stamind/config.py`, `config_template_full.yaml` | `long_constraint_days`, read from `coach.long_constraint_days`, 14 when absent, beside `replan_rest_span_days`. The template documents the key. |
| `stamind/cli/candidates.py` | A candidate with `end_unknown` gets its end date from its start date and `config.long_constraint_days`, written onto the candidate once, because `_span` and `capture_message_constraint` both read it there. The candidate question is told the day count. |
| `stamind/cli/render/companion.py`, `expert.py` | The reply lines of the question's answers, in each voice: "Okay — it ends on Sunday." and "Okay — extended through Sun Mar 14." (§3.1, §3.2); the expert's are "Kept #41 ending on 2027-02-28." and "Extended #41 through 2027-03-14.". `constraint_candidate_question` builds the "no end date" sentence of §4.2 with the key's number and places it before "Can you train during it?" when `ask_training=True`. |
| `stamind/cli/constraints.py` | `run_constraint_rm` follows the table of §6.2, and `constraint rm` takes `--purge`. |
| `stamind/cli/render/companion.py`, `expert.py` | One more line each, for a constraint that was ended (§6.3). `constraint_removed` stays for a delete. |
| `designs/DESIGN_bot_simple_frontend.md` §5.5 | One amended paragraph: the picker's tap ends a constraint under way. |
| `designs/DESIGN_athlete_queue.md` §8 | One amended paragraph naming the new kind. |
| `designs/DESIGN_constraints.md` §8 | One amended paragraph on `end_unknown`. |
| `docs/ARCHITECTURE.md` | One module line, which names the kind (the file keeps no list of kinds), one sentence in step 5 of the `workout adapt` data flow on `end_unknown`, the key in the configuration table, and the `constraint rm` row of the command table. |
| `tests/` | The date check (boundaries of the key and of the 3 days, a constraint already ended, with the key pinned by `patch.dict` on `config.data`), each answer (a `replan = 1` constraint stays `replan = 1`), the three closing cases, a candidate with `end_unknown`, with and without `ask_training`, `constraint rm` on each row of §6.2, with and without `--purge`, and the three places that call the date check. |

The extraction rules cannot be checked by a unit test. Before landing, six notes are
read with real calls of the fast model and checks what comes back:

| The note | What must come back |
|---|---|
| "I have a tennis elbow, no HIIT for now" | one constraint, `end_unknown` true, no end date |
| "Tennis elbow until 28 February, no HIIT" | one constraint, with that end date |
| "No gym on Fridays, ever" | `open_ended` true, as today |
| "Only 45 minutes today" | one constraint, today for both dates, as today |
| "Felt flat today" | no constraint, as today |
| "I have a cold" | no constraint lasting 14 days: nothing, or a signal, as today |

Two constants live in `constraint_ending.py`: `ASK_DAYS_BEFORE = 3` and `LIVES_DAYS_AFTER = 7`.
They are not configuration.
