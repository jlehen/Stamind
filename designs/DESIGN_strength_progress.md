# Design: strength progress, by date, by movement and by muscle

**Status:** Designed, not built · **Date:** 2026-12-08 · **Branch:** `worktree-strength-progress`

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
  log (`gym_logs.payload`) and shown nowhere.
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
months, this plan, everything; DESIGN_progress_page.md §3).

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
four weeks: 13 groups, Glutes holding 7 lifts.

### 3.4 A group

A group is a folded row: its region icon (DESIGN_exercise_table.md §3.9), its name, and one line
"5 sessions, 3 exercises · last Mon 7 Dec" ("isolation · " before it for a muscle group of By
movement). A tap opens it in place: its days newest first, each with the group's lifts of that
day, as in §3.1. Several groups can be open at once.

Body parts (Back, Legs, Arms, Core) were mocked and dropped: they need a map from Garmin's 17
muscle words to six parts that Stamind would make up, and they answer By muscle's question
again (D3).

## 4. The three places

### 4.1 The Strength tab

`miniapp/progress.html`, a fifth tab after Intensity. Under the span picker, a row of three:
By date · By movement · By muscle, drawn as Intensity's "By week / By mesocycle" row. Then one
grey line saying what the view groups by, then the days (§3.1) or the folded groups (§3.4).

An athlete with no strength set on record sees the sentence `strength log` prints today in that
case (`cli/strength_log.py`).

### 4.2 The 🕘 sheet on a gym card

A new button on every gym card, in the card's grid of buttons (DESIGN_gym_logger.md §1). A tap
opens a bottom sheet titled with the exercise's words, "· last 4 weeks" or the span in force,
then a line naming its group ("In Vertical pull."), then the group's days as the Strength tab
shows them. Under By muscle a lift with two main muscles has a section per muscle (the belt
squat: Glutes, then Quads). ✕ closes it.

The sheet shows what the Strength tab would show for that group: the same grouping (the last of
By movement and By muscle), the same span.

### 4.3 The Replace search

The card's Replace (DESIGN_gym_logger.md §1) filters by the card's group, not only its pattern:

- **By movement:** a main lift's pattern, as today (the lat pulldown: the 27 vertical pulls). An
  isolation lift: the isolation exercises whose main muscles include every one of its own (the
  flye: 37 chest exercises, where today it is all 389 isolation lines).
- **By muscle:** the exercises whose main muscles include every main muscle of the card. A lat
  pulldown lists every lats exercise, rows included; a reverse grip pulldown (lats, biceps) lists
  the chin-ups, not the curls.

"Search every exercise" stays and lifts the filter, as today, and the line beside it names the
filter in force ("— only vertical pull", "— only lats").

The list has two parts. **Done before**: the exercises of the filter that are on the athlete's
record, the most recently done first, each with its last day, that day's sets and its card note,
over the whole record. **Not done yet**: the rest, in today's order. The search's cap of 40
results (`SEARCH_LIMIT`) cuts the end of the list, so it never cuts Done before.

The chip's Replace and Chain with (DESIGN_strength_combos.md §6) are unchanged.

## 5. The marks

Each lift line is compared with the same exercise's **previous day that was not light**, over
the whole record. Kilograms compare inside one exercise only (DESIGN_exercise_table.md §3.4): a
single arm pulldown at 65 kg per side is never "less" than a lat pulldown at 120.

- **kg:** the heaviest load of the day against the previous day's: "▲ 5 kg", "▼ 10 kg", nothing
  when equal. On a bodyweight exercise the load is the added load; with none added, no kg mark.
- **vol:** reps × kg over the day's main sets (§6), against the previous day's: "▲ 12% vol",
  rounded, nothing when it rounds to 0%. A bodyweight exercise with nothing added counts reps; a
  timed one, seconds.
- **new:** the exercise was never done before.
- **light:** the day was a light week's session, the strength planner's `light` flag on its
  prescribed sets (DESIGN_strength_tracking.md §10). No arrows: lower is the plan. A later day
  skips it when it looks for its previous time, as the strength history skips it.

Orange is more and blue is less, the calendar's colours (DESIGN_calendar_miniapp.md §3.2); new
and light are grey. Every mark is text with an arrow, never a colour alone. The marks are worked
out in Python, once, for the page and the terminal alike (§7).

On the athlete's record: the bench press of 7 Dec is 65 kg as on 4 Dec, with more sets at it, so
"▲ … % vol" and no kg mark; the belt squat of 7 Dec is "▼ 10 kg" against 150 kg on 30 Nov; the
lat pulldown of 4 Dec equals 13 Nov exactly (16 Nov was light), so it has no mark.

## 6. The warm-up tag in the log

The gym logger lets the athlete mark a set W, a warm-up, and keeps it on the phone: the log does
not carry it (DESIGN_gym_logger.md §1, §4). Volume needs it, or it moves with the number of
warm-ups done that day: the bench press of 7 Dec had two warm-up sets, that of 4 Dec one.

So a set of the log becomes `[reps, kg, seconds]` for a main set and `[reps, kg, seconds, 1]` for
a warm-up. The ingest accepts both shapes. Nothing new is stored: the tag stays in the log kept
in `gym_logs.payload`, which is already where the planned line of each set is read from
(DESIGN_strength_planned_vs_done.md §8).

Volume compares like with like: when either of the two days has no W tags (a day with no gym
log, read from Garmin, or a log sent before this change), both days count every set.

## 7. The terminal

`sm progress strength [EXERCISE] [--by date|movement|muscle] [-p PATTERN] [-w N|all]`, the
Strength tab's twin beside the four views of DESIGN_progress_page.md §6. Bare, it is By date
over the last 8 weeks, the default of the other views. The lines are the page's, the marks as
text ("▲ 5 kg ▼ 7% vol"), the card notes under their lift. `EXERCISE` keeps the lifts whose words
contain it, as `strength log` matches today; with an exercise and no `-w`, the window is the
whole record.

`sm strength log [EXERCISE] [-p PATTERN]` prints one line, "`strength log` is now `progress
strength --by movement`.", then runs that with the same exercise, the same pattern and `-w all`
(D9). `sm strength exercises`, the exercise table read out, stays as it is.

## 8. The file

The Progress page's file (DESIGN_progress_page.md §4) gains a `strength` key, built in Python
with the terminal's words:

| Key | What |
|---|---|
| `lifts` | One entry per exercise per day, oldest first: the day, the exercise's key and its words as the page prints them, its region icon, its group under By movement and under By muscle, the sets as `set_chunks` writes them, the marks as words and direction, the card note |
| `days` | One entry per strength day: light or not, the log's session note |
| `groups` | Each group's name, icon and order, for both groupings |

The gym page reads the same file: its button gains the bucket parameters the other page buttons
carry (`page_files/sync.py`), and it reads the file through `miniapp/storage.js`. The catalog it
searches, `miniapp/exercises.json`, gains each exercise's main muscles, for the Replace filter.

Estimated on the athlete's record (about 30 strength days and 360 lifts since 3 September): about
50 KB of JSON, about 10 KB compressed, growing by about 5 KB a month. To be measured when built.

## 9. Choices made without asking

The author rules on each. A review may object in the last column; it may not remove or change a
choice.

| # | Choice | Why | Chosen over | Review |
|---|---|---|---|---|
| 1 | The Strength tab opens on By date the first time, then on the last choice (§4.1) | By date answers "what did I do lately", the first words of the request | Opening on By movement | |
| 2 | The choice and the open groups are kept in the phone's storage, under one key both pages read (§4.1, §4.2) | The gym page must know the last choice; the storage is the one the gym logger uses | A setting in the database | |
| 3 | Groups are folded at first; a tap opens one in place, several at once (§3.4) | Fourteen groups open at once is a long scroll | All open | |
| 4 | Group order: 💪, then 🪵, then 🦵; patterns before isolation muscles (§3.2) | Upper, core, lower reads like a session | Most recent first | |
| 5 | A lift with no main muscle and no main pattern goes under "Other" (§3.2) | Every lift must be somewhere | Leaving it out | |
| 6 | A chain (DESIGN_strength_combos.md §3) is one lift under the group of each of its movements, and is compared with the same chain only (§3, §5) | A chain's movements belong to their groups; its sets are rounds of the whole | Splitting a chain into its movements | |
| 7 | The 🕘 sheet uses the Strength tab's last span, not a fixed one (§4.2) | One sentence: the sheet shows what the tab would show for that group | A fixed 4 weeks | |
| 8 | 🕘 takes the free cell left of ⇆ in the card's button grid (§4.2) | No new row on a card | A row under the sets | |
| 9 | Replace under By muscle lists exercises whose main muscles include every one of the card's (§4.3) | A reverse grip pulldown is a lats-and-biceps exercise; a curl is not a substitute | Any shared muscle | |
| 10 | Replace's Done before covers the whole record, the most recent first, without marks (§4.3) | Choosing a variation needs its last time, however old | The span; marks there too | |
| 11 | The previous time skips light days, over the whole record (§5) | A light day is lower by plan; the strength history skips it too | The day before, light or not | |
| 12 | kg is the heaviest load; vol is a percentage, rounded; no mark when equal or 0% (§5) | Short marks; one decimal of percent is noise | Differences in kg for volume | |
| 13 | Orange more, blue less, grey new and light; always with an arrow (§5) | The calendar's colours; never colour alone | Green and red | |
| 14 | A warm-up is the fourth element `1` of a set; v stays 2 (§6) | The smallest change a strict parser can accept | A list per entry; a new version | |
| 15 | Volume counts every set on both days when either has no W tags (§6) | Like with like; no false drop the day the tag arrives | Main sets where known | |
| 16 | The log's session note shows under its day in By date only (§3.1) | It belongs to the day, not to one lift or group | Nowhere (D1 named the card notes) | |
| 17 | `sm progress strength` defaults to By date and 8 weeks; with an exercise, the whole record (§7) | The tab's default; the other views' window; `strength log` covered all time | One window for both | |
| 18 | `sm strength log` passes its exercise and `-p` on, with `-w all` (§7) | The old command keeps working | Dropping its arguments | |
| 19 | A tab with no strength set on record prints `strength log`'s sentence (§4.1) | One wording for one fact | Hiding the tab | |
| 20 | Both instances get it, nothing to configure (§2) | Designed for athletes in general | A setting | |

## 10. Not handled

- The coach does not read the notes typed in the gym logger: a card note does not reach the
  strength planner's history, and the page's session note is not kept as a session note (D10).
  A later design.
- A pain or elbow score: the card note is the athlete's record of how a lift went (D1).
- A training max or an estimated 1RM: the marks compare like with like and derive no strength
  number (DESIGN_strength_tracking.md §12).
- Five tabs at 13 px on a 390 px phone: "Mesocycles" only just fits.
- A day with no gym log has no card notes and no W tags (§6).

## 11. Code

| Where | What |
|---|---|
| `stamind/strength/progress.py` (new) | The lifts as lines: the day's sets in words, the two groupings, the previous non-light day, the marks. Fed by the db; the comparison and grouping are pure functions |
| `stamind/db/strength.py` | `exercise_history` gains what the lines need: the activity id, to reach its log's W tags and notes |
| `stamind/strength/logger.py` | A set of three or four elements; the fourth is the W tag |
| `stamind/strength/history.py` | Shares its light-day reader with `strength/progress.py` |
| `stamind/cli/progress_strength.py` (new) | `sm progress strength` |
| `stamind/cli/progress.py` | The `strength` view word |
| `stamind/cli/strength_log.py` | `strength log` redirects (§7); `strength exercises` unchanged |
| `stamind/cli/render/progress_page.py` | The file's `strength` key (§8) |
| `stamind/chat/keyboards.py`, `stamind/page_files/sync.py` | The gym button carries the bucket parameters |
| `miniapp/progress.html`, `progress.js`, `progress_logic.js` | The Strength tab |
| `miniapp/app.js`, `logic.js`, `index.html` | The W tag in the log, 🕘 and its sheet, the Replace filter and its two lists, the file's read |
| `miniapp/build_exercises.py`, `exercises.json` | Main muscles in the catalog |
| `docs/ARCHITECTURE.md` | The module map, the commands table, the change recipes, the log payload |

## 12. Tests

- `tests/test_strength_progress.py`: the groupings (a main lift, an isolation lift, a lift with
  two muscles, a chain, no muscle); the marks (kg up and down, vol, new, light, a light previous
  day skipped, a bodyweight lift, a timed one, W tags on one day only).
- `tests/test_strength_logger.py`: a set of three and of four elements; a bad fourth refused.
- `tests/test_cli_progress.py`: `progress strength` in each grouping, with an exercise, empty.
- `tests/test_cli_strength.py`: `strength log` prints its line and the movement view.
- `miniapp/tests/`: the tab's switch and its memory, the sheet's group and sections, the Replace
  filter by movement and by muscle, the log's fourth element.

## 13. After landing

1. Push, so Pages deploys the pages, and restart both bots at once: a log from the new page
   carries four-element sets, which the old ingest refuses.
2. `sm status` on each instance, so the Progress file is rebuilt with its `strength` key.

## Decisions Log

| ID | Topic | Decision | Rationale | Source | Date |
|---|---|---|---|---|---|
| D1 | How a variation is judged | The card notes are shown beside the sets; nothing new is recorded; the design stays general, not about the elbow | The notes exist and are shown nowhere; "don't anchor too much on the elbow" | Interview | 2026-12-07 |
| D2 | Where | The Progress tab, a 🕘 sheet on each gym card, and the Replace search | Look back at home, look up at the gym, choose a variation where it is chosen. Told: the sheet overlaps Replace and adds a button per card | Interview | 2026-12-07 |
| D3 | Groupings | By movement (isolation work by muscle) and by Garmin's main muscles, behind a switch; body parts dropped | Two different questions; body parts need a made-up map and repeat By muscle | Interview | 2026-12-08 |
| D4 | The Replace filter | Follows the switch; "Search every exercise" stays | One grouping across the three places, no new control | Interview | 2026-12-08 |
| D5 | A lift's line | Every set as done, equal sets collapsed | Exact, no guess at which set was a warm-up | Interview | 2026-12-08 |
| D6 | Progress marks | Two marks: kg and volume, against the lift's previous time | Both weight and volume asked for; chosen over one mark (kg, then reps at that load) | Interview | 2026-12-08 |
| D7 | Warm-ups in volume | The log carries the W tag; volume counts the other sets | From the athlete's own tag, not a guess from the kilograms | Interview | 2026-12-08 |
| D8 | By date | A third view on the Strength tab; at the gym, the last of By movement and By muscle | "What did I do lately" is a list of days; a day means nothing on one card | Interview | 2026-12-08 |
| D9 | The terminal | `sm progress strength`; `sm strength log` redirects to its By movement view with an info line | `--by movement` repeated `strength log --pattern`; one command, no drift | Interview | 2026-12-08 |
| D10 | The coach | The gym notes do not reach the coach in this design | Kept to the view; a later design | Interview | 2026-12-08 |

## Dependency Graph & Implementation Order

```
1. W tag in the log ──────────────┐
   (logger.py, app.js, logic.js)   │
                                   ▼
2. strength/progress.py ──▶ 3. sm progress strength + strength log redirect
          │
          ▼
4. The file's strength key ──▶ 5. The Strength tab
          │
          ▼
6. Gym page: bucket read ──▶ 7. 🕘 sheet ──▶ 8. Replace filter + Done before
                                              (exercises.json gains muscles)
```

1. **The W tag** (§6): the ingest accepts four elements and the page sends them. Lands alone and
   starts the record of warm-ups before anything reads it.
2. **`strength/progress.py`** (§3, §5): the lines, the groupings, the marks, with their tests.
3. **The terminal** (§7): `sm progress strength`, the redirect. Steps 2 and 3 land together.
4. **The file** (§8) and 5. **the Strength tab** (§4.1). Land together.
6. **The gym page's read** of the file, 7. **the 🕘 sheet** (§4.2), 8. **the Replace filter and
   Done before** (§4.3). Land together.
