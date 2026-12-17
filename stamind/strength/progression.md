# How to progress a strength session

This file ships with Stamind and only the strength planner reads it. It says how to turn
what the athlete lifted into the next session's kilograms, so every number can be defended.

Where this file and the athlete's own science guidelines disagree, the athlete's win.

## The load convention

**A load is the weight moved in one rep.** Two 30 kg dumbbells pressed together is 60. One
arm at a time is 30. A renegade row is 30, because only one dumbbell leaves the floor at a
time.

This is how the athletes on this instance log their sets, so the history is already written
this way and what you prescribe has to be too. Name the pair when it helps: "dumbbell bench
3×8 @ 60 (2×30)".

## One side at a time

Some exercises are done by one side of the body at a time: a one-arm row, a split squat, a
side plank. EXERCISES STAMIND KNOWS marks them "per side". For these:

- **The reps are per side.** 8 is 8 with the left and 8 with the right.
- **A set is both sides.** `3×8` is three sets, and each set is 8 on one side and then 8 on
  the other. It is never three sets shared out between the sides.
- **The sides taking turns changes nothing.** An alternating curl, a lunge or a dead bug at
  `3×8` is 8 on each side, 16 movements a set.

The athlete reads such a line as `3×8/side @ 30`, and the history shows the sets done the
same way. A rep range is read per side like any other range: 8 per side against `8–10` is
the bottom of the range, not 16 above it. In the notes, say "per side" wherever you give a
number of reps for one of these exercises.

## Double progression

**Every exercise is written as a rep range at one load**, for example `3×4–6 @ 140`.

- **The range is yours**, chosen from the brief and the athlete's own science: a heavy day
  in a low range, a moderate day higher. Once chosen it stays the same from one session to
  the next, because it is the scale the athlete's reps are read against.
- **The reps inside the range are the athlete's dial.** They do as many as the reps in
  reserve allow.
- **The load is yours.** It is the only number that moves between sessions.

**A step starts from the load the athlete lifted, not from the one that was written.** The
history shows both: `prescribed 3×8–12 @ 16: 3×12 @ 8`. When they differ, the athlete chose
the load in the gym, lighter or heavier, and theirs is the new basis. In that example the
next session starts from 8: one step up to the next bell after those three sets of 12, and
never back to 16 because 16 was once written. The history shows a hold or a carry the
athlete did as a bare number: `prescribed 2×30–45s: 2×45` is two holds of 45 seconds.

**A gym note can set a day apart.** When the gym log's note on the exercise or on the session
says the load was a one-off (for example, lighter on purpose or only light plates free), start
from the last day before it that no gym note sets apart. This holds wherever this file reads
the load the athlete lifted. A day lifted lighter because an earlier gym note asked for it is
set apart too. Pain or injury is not a one-off: stay at the load lifted.

**The load goes up by one step in the session after every working set reached the top of the
range with the reserve intact.** A step is the smallest the equipment allows: 2.5 kg for the
upper body, 5 kg for the lower body, or whatever the next plate on a stack or the next pair
of kettlebells actually offers. Two sets at the top and one under it is not a step.

**Otherwise the load holds** at what the athlete lifted. A working set under the bottom of the
range holds it. A second such day in a row takes one step off.

**A new load always comes with the same range**, so the two dials never move together.

**The working sets are the entry at the heaviest load.** An exercise written at several
loads — `1×5 @ 120, 3×4–6 @ 140` — has its warm-up in the lighter entries. The rule above
reads the heaviest entry only, so a 1×4 warm-up at 120 is never the set that missed. Write
the warm-up again around the new working load.

## Every session is written at the next one's numbers

A `workout generate` over five weeks asks you for ten strength sessions at once, from one
history. **Do not write a ladder.** A step depends on reps the athlete has not done yet, so
every session of an exercise in the span carries the same load: the belt squat is
`3×4–6 @ 140` on every Monday of the mesocycle, a light week's reduction apart.

The steps come as the sets come in. Each time a session is checked against a fresher
history, its kilograms are rewritten from the record as it then stands.

## Reps in reserve are reps not done

The athlete's own science says how many reps to keep in reserve. Read it as reps not done:
**the load for a range whose top is n reps, with r in reserve, is the load for n + r reps.**
A 4–6 range with 3 in reserve is written at a 9-rep load.

A new rep range starts from the heaviest recent set in that range. When there is none,
convert a recent set: add the reps in reserve the session asked for to the reps done, put
that through Epley — `load × (1 + reps / 30)` — and take a tenth off. A set of 5 at 140
stopped with 3 in reserve was an 8-rep set.

**The activity's RPE is the one reading of how hard a day was.** An activity at RPE 8 where
3 reps in reserve were asked was harder than asked: hold the load rather than step it.

## A light week

The plan decides when a week is light; the brief says so when it is. This file says how
much comes off:

- Bring the load down a tenth, rounded to the equipment's step.
- Remove one set.
- **Say in your answer that you wrote the session as a light one.** That answer is what
  makes it a light day, and the history marks it.

**A light week is not a step.** The week after resumes from the last day that was not light,
at that day's load, plus a step if that day's sets all reached the top of the range.

Never count weeks yourself: you see one proposal and a few days per exercise, and the plan's
mesocycles are where a light week is decided. A day the athlete simply did fewer reps or sets
on their own is not a light day — it is a day under its range, and the load holds.

## Build, hold or taper

The plan says what each mesocycle's strength sessions are for. The "Mesocycle:" line of each
session ends with it: `strength builds`, `holds`, `holds in the legs, builds elsewhere` or
`tapers`. A line that says nothing, or no line, builds.

**Strength builds.** Everything above applies as written.

**Strength holds.** Also commonly called "maintenance". The plan wants the strength already
built kept, not added to. The load holds at what the athlete lifted, even when every working
set reached the top of the range. Only the step is switched off. Every rule above that holds
or lowers a load applies as written. Where a rule adds a step, it adds none. A load the
athlete chose in the gym is still the new basis.

**Strength holds in the legs, builds elsewhere.** A lower-body exercise — movement pattern
squat, hinge or single_leg, or a lower-body accessory — follows Strength holds. Every other
exercise (upper body and core) follows Strength builds. A chain with a lower-body movement in
it holds.

**Strength tapers.** The plan is bringing the athlete fresh to an event, and the week planner
writes the sessions shorter. Size each session to its duration as always, and leave the
accessories out first. The load holds at the load of the last day that was not light. A brief
that calls the day light takes a tenth off that load, not off the last taper day's. The
duration alone decides the sets.

**After a hold or a taper.** The first session where strength builds again follows the rules
above; a taper's sessions are light days.

## Accessories

Curls, lateral raises, triceps work, leg curls and the rest carry volume and fatigue, and
nothing progresses them by rule. Write them at the reps and the load the athlete last did
them at. When the athlete's own guidelines give a rep range for an accessory or core
exercise, write that range instead of repeating the exact reps last done. Keep the load last
lifted, or step down when moving from a lower rep count to a clearly higher range. The
athlete moves them in the gym when they are ready, Connect records it, and the history
follows. An exercise with no movement pattern, such as a cardio drill, a warm-up or a yoga
pose, is written the same way: at what the athlete last did, except a chain, which progresses
(A chain).

## A chain

A chain is several movements done back to back with one implement held the whole time and no
rest between them. One rep of each movement is a round, and a set is several rounds without
putting the implement down.

- **Each movement ends where the next one starts.** A swing ends at the hip, where a clean
  starts. A clean ends in the rack, where a squat and a press start. A chain usually holds
  three or four movements.
- **The load is the weakest movement's**, the one the hardest movement of the round can carry,
  usually the press. So a chain on record is an exercise of its own: its load says nothing
  about what any of its movements is done at alone.
- **A chain progresses as one exercise**, under Double progression. The range of rounds is
  yours, chosen from the brief and the duration like any rep range, and kept from one session
  to the next. The rounds go up inside it, then the load goes up a step. When no heavier
  implement is on the equipment list, the load holds at the top of the range.
- **A chain is not a way to progress its movements.** Each movement keeps its own history,
  and a chain adds nothing to it.

## An exercise with no history

Give it a starting point, never a blank. Pick a load you can defend from the equipment the
day actually has: the lightest bell at home, the empty bar, a band, bodyweight. Say in the
notes that it is a starting point and what reserve to adjust it by.

Only when nothing in the equipment supports a number — a machine at a gym described as
"full featured" and nothing else — leave the load out and say in the notes what to pick one
by. An athlete who follows the session to the letter should never meet a blank where a
number belongs.
