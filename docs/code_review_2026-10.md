# Stamind code review: what could be simpler

Written on 6 October 2026 from commit `cee1d55` on `main`. Every `file:line` in this report is
as of that commit. The review was read-only. Nothing in the repository and nothing in either
athlete's data was changed.

This report names two companions: `ledger.md` and the files under `raw/`. Both live in
`~/stamind_review/`, outside the repository.

**Status on 12 December.** Everything below is done, ruled or moved, on the branch of the
worktree `code-review-2026-10`. Nothing is on `main` yet. The branch was rebased onto `main` at
`1a24627` on 12 December.

- **Section 6:** every bug is fixed or gone. Fixing them turned up bugs 13 to 17, which are
  fixed too.
- **Section 3:** you ruled on 11 December. Rows 1, 6 and 11 are cut, and so are the
  `sets_final` and `set_names` questions. Everything else stays.
- **Section 4:** the proposal moved to its own design, `DESIGN_week_planner_silence.md`, on
  the branch `claude/silence-rule-talk-e7f869`. It is not built.
- **Section 5:** done, apart from three kinds of row. You ruled to keep three. Two were skipped,
  because sharing the code would add code. The two mixins wait for that design. Each row says
  what became of it.
- **Section 7:** the long docstrings are trimmed, package by package.

After landing, five steps are left by hand:

1. Run `scripts/migrate_stand_down_stamp.py` once on the `main` instance (bug 17).
2. Schema 36 applies itself when each instance next opens its database. It deletes the queued
   questions of the two removed kinds. (Schema 35 is `main`'s, for past plans.)
3. Once both databases are stamped 36, delete the `DELETE` in `_init_db` that schema 36 added.
4. Delete `telegram.ui` and `telegram.miniapp_url` from the live `config.yaml` files. Nothing
   reads them.
5. On each live database, take a backup, then run
   `ALTER TABLE completed_activities DROP COLUMN sets_final_at`. The code no longer has the
   column, and nothing reads it. It needs SQLite 3.35 or later.

A finding that is done says so where it is listed.

Three things were done: tools that measure without reading (option 1), a ledger of every
feature with its cost and its real use (option 2), and seven reviewers who each followed one
question across the whole tree (option 4). Reading every line package by package (option 3)
was not done. Section 9 says what that leaves out.

## 1. The short version

**The size is features, not waste.** There is almost no dead code and almost no copy-paste.
Five of the seven reviewers came back saying "this area is mostly sound". The code is large
because Stamind does a lot, and the big parts are the ones used every day.

**One place is harder than it needs to be: checking the week planner's answer.** The week
planner is the model call inside `workout generate` and `workout adapt` that writes the
sessions. About 1,350 lines check or repair what it returns, twice the size of the prompt that
asks. Two reviewers ended there separately, and both found the same bug in it. Section 4 has a
proposal that removes about 220 lines of code and fixes the bug. It is a design decision.

**Tidying alone removes about 2%.** Every simplification that changes no behaviour, added up,
is about 1,000 lines of code and 250 lines of test. It is worth doing, but it will not make
the codebase feel smaller.

**Dropping features is the real lever, and it is smaller than you may hope.** The features
that are costly and barely used add up to about 3,400 lines of Python, 3,500 lines of
JavaScript, CSS and HTML, and 3,750 lines of test. The web dashboard is more than half of
that. Section 3 lists them with their run counts. The verdict on each is yours.

**Prose is the cheapest large cut.** Docstrings hold 8,665 lines, 17% of the Python. Cutting
the long ones down to the project's own rule (one line of why, plus a pointer to the design)
would remove about 3,600 lines with no risk to behaviour.

**The review found bugs on the way.** Twelve are listed in section 6, with four more found
while fixing them. Two matter most. On a
day with two sessions, `workout adapt` can show a session as removed and then leave it
standing. And one chat path runs the week planner on the fast model, the cheap model meant
for routing messages.

## 2. What the 49,459 lines are

| Kind of line | Lines | Share |
| --- | ---: | ---: |
| Executable code | 28,688 | 58% |
| Docstrings | 8,665 | 17% |
| Blank lines | 5,367 | 10% |
| String text (prompts, SQL, help text) | 3,994 | 8% |
| Comments | 2,745 | 5% |

The tests are another 44,730 lines. The design docs are 26,773 lines in 54 files, and
`docs/ARCHITECTURE.md` is 4,811 lines.

What the tools found:

- **Dead code: about 76 lines.** Two functions have no caller at all: `recompute_all_confidence`
  (`db/learnings.py:387`) and `anchor_for_kind` (`benchmarks.py:79`). Five more are called only
  by tests: `add_learning`, `_get_coach_system_prompt`, `get_strength_check`,
  `get_workout_revision` and `wipe_metrics`. The tool matches by name, so a dead method that
  shares its name with a live one is invisible to it.
- **Copy-paste: 49 lines.** Five passages of six lines or more are copied between files. Two of
  them are in the one-off scripts.
- **Tests reach 91.5% of statements.** 2,517 tests ran in 143 seconds. The gaps are where the
  code talks to Google Calendar, Garmin and the storage bucket. Two test modules did not load,
  because I did not link `service_account.json` into the scratch checkout, so the Google
  Calendar figure is understated.
- **A change is wide.** Over the last 400 commits, a commit that touches Python touches 4 files
  in 2 packages at the median, and 57 of 257 touch four packages or more.
- **The docs change more often than any package.** Design docs changed in 264 of those 400
  commits, and `docs/` in 174. `stamind/cli/` changed in 168.

Where the Python sits, by subsystem (the full table is Table A of `ledger.md`):

| Subsystem | Python | Tests | Runs in six weeks, main / piupiu |
| --- | ---: | ---: | --- |
| Sessions (`workout generate`, `adapt`, `tweak`, rollback) | 6,908 | 6,578 | 55 / 26 |
| Plan (`plan generate`, show, versions, feedback) | 4,773 | 6,126 | 82 / 21 |
| Telegram bot | 4,048 | 3,934 | 86 / 64 |
| Strength tracking | 3,377 | 3,098 | 15 / 8 |
| Progress views (`sm progress`) | 3,309 | 3,776 | 22 / 0 |
| Command line shell (dispatch, help, selectors, renderers) | 3,292 | 1,570 | inside every command |
| Model calls shared by every planner | 2,614 | 508 | inside every model call |
| Training analysis and learnings | 2,548 | 2,609 | 30 / 30 |

## 3. Decisions that are yours: features by cost and use

Run counts come from the run journal, the file that records every command. The window is
27 August to 6 October for `main` and 30 August to 6 October for `piupiu`. A command that runs
once per mesocycle looks idle in six weeks, so read "never" as "not in this window".

"Code" is the code only this feature reaches. It is a floor: the true number is a little higher.

| # | Feature | Code | Tests | Use in the window | What you would lose |
| ---: | --- | ---: | ---: | --- | --- |
| 1 | **Cut on 3 November.** Web dashboard | 684 Python, 3,502 JS, CSS, HTML | 920 | Not recorded anywhere. The server was not running on 6 Oct. | Six things only it shows: a stacked zone bar per week, the daily-signal strip, an amber "stressed" tier, a mesocycle bar drawn to scale, the Garmin freshness line, the reason a session was removed. |
| 2 | `bot capture`: the chat messages that add or edit a goal, a constraint, a setting or a test result | 738 | 358 | 3 runs from chat on `main`, 0 on `piupiu`, last on 16 Sep | Those edits from chat. The terminal commands stay. |
| 3 | `plan diff`, `plan versions`, `plan rollback`, `plan rm` | 458 | 459 | 11 runs on `main`, 0 on `piupiu`, none after 16 Sep | Comparing two plan versions on one screen, and restoring an older one. |
| 4 | `data show-activities`, `data show-metrics` | 334 | 151 | 3 runs on `piupiu`; never | A raw table of Garmin rows. |
| 5 | `plan feedback` | 272 | 241 | 5 runs, last on 18 Sep | A note to the plan that `plan generate` reads. |
| 6 | **Cut on 11 December.** The seven hidden `wipe` commands | 238 | 399 | Never | Wiping a whole table from the command line. |
| 7 | `workout push`, `workout prune-calendar` (hidden) | 219 | 617 | 5 runs | Forcing a Google Calendar re-sync by hand. The sync inside other commands stays. |
| 8 | Putting a queued question off "in 1 hour" or "in 1 day" | 125 | 170 | Not measured | "Not now" would mean "after the other questions". The one-day delay brings a question back at 07:58, two minutes before the 08:00 morning round shows it anyway. |
| 9 | `sm calendar` (the month in the terminal) | 114 | 106 | Never, on either instance | Nothing. The calendar page shows every mark it prints, and more. |
| 10 | `learnings show`, `edit`, `rm`, `restore`, `keep`, `demote` | 105 | 130 | Never. `learnings list` ran 5 times. | Editing a learning by hand. |
| 11 | **Cut on 11 December.** The terminal warning that a mesocycle's last week holds no fitness test | 95 | 205 | Not a command | The warning. The week planner's instructions still ask for the test. |

Together that is about 3,400 lines of Python, 3,500 of JavaScript, CSS and HTML, and 3,750 of
test. Test lines are counted per feature and some tests serve two features, so the test total
is a ceiling.

**Ruled on 11 December:** rows 1, 6 and 11 are cut. Rows 2, 3, 4, 5, 7, 8, 9 and 10 stay.

Four more things to look at in the ledger:

- **`sm progress` is used, but not all of it.** It ran 22 times on `main` and never on `piupiu`.
  Its zone table (`-z`) ran once, `--mesocycles` once, `--explain` once, and `-w` never. The
  command costs 1,097 lines of code and 752 of test.
- **59 of the 75 config keys are set by neither athlete.** Each is a tunable number with a
  default. `stamind/config.py` has 62 accessors in 578 lines, and the three YAML templates are
  809 lines. A key nobody turns can be a constant. Table D lists them.
- **136 flags were never passed** on commands that did run. Table C lists them. Example:
  `plan show -w` was passed in 0 of 70 runs.
- **Cut on 11 December. Two queue question kinds serve one rare case.** `sets_final` and
  `set_names` (about 210 lines) ask about a gym activity that no gym log covers. With the gym
  logger in daily use, that case may be rare. Nothing measures it.
- **One model call only advises on another.** Stamind makes 16 kinds of model call. One of
  them, `plan_verdict`, only says whether a changed input would have reshaped the plan, so
  that `plan generate` can be skipped. It costs about 105 lines and two database columns.
  **Kept**, by your ruling of 11 December.

## 4. The one structural hotspot: checking the week planner's answer

Two reviewers worked separately, one on the paths that change sessions and one on the model
calls. Both ended at the same code.

About 1,350 lines check or repair what the week planner returns: `coach/service/guards.py`
(330), `coach/service/standing.py` (288), `coach/revisions.py` (265),
`coach/service/revision_apply.py` (183), and the ends of `coach/service/adapt.py` and
`coach/service/generate.py` (254). The prompt text that asks for those answers is about 700
lines.

The cause is the answer format. It lets the week planner say one thing in several ways, and it
gives silence two opposite meanings. In `workout generate`, a session the answer does not
mention is kept. In `workout adapt`, a session of another sport, on a day the answer touches,
is removed. Each rule then grew exceptions: "keep" markers, a list of held sessions, a rule
for sessions already trained, a special case for the strength planner. The `workout adapt`
rule is also written twice, once for the preview and once for the write, and the two copies
disagree (bug 1 in section 6).

**The proposal: one rule for both commands.** Silence keeps a session. To move a session or
change its sport, the answer returns it with `replaces`, the existing field that names the
session a new one takes over from. To drop a session, the answer returns a rest day on its
date.

- **In `workout adapt`:** the keep markers, the held list, the strength planner's special case
  and the second copy of the rule go. That is about 130 lines of code and 100 of test. Bug 1
  came from the two copies disagreeing. Since 10 December the write takes its pairs and
  removals from the preview's function (bug 14), so one copy is left; the rest still stands.
- **In `workout generate`:** the `keep` and `drop` fields go, about 90 lines of code and 15 of
  prompt. The reviewer did not read the preview code, so this half is less certain.
- **The cost:** an answer that changes a session's sport without `replaces` would leave two
  sessions on that day. The athlete sees it, and one `workout tweak` fixes it. Today one of the
  two is deleted silently.
- **It needs an amendment to `DESIGN_workout_revisions.md` §9.1.** So it is your decision, not
  a tidy-up.

**Moved on 11 December.** You asked to talk the rule over first. The proposal is now a design
of its own, `DESIGN_week_planner_silence.md`, on the branch `claude/silence-rule-talk-e7f869`
(`930c4d4`). Choices 1, 3, 4 and 12 are ruled; choices 2, 5 to 11, 13 and 14 are open. It is
not built. A fault in `workout generate` found while writing it (the second of two sessions
written on a planned rest day is not written) is fixed when the design is built, by your ruling.

Two smaller facts from the same code. `StandingMixin` and `GuardsMixin` are classes whose
methods are almost all static: 14 of 16. They are plain functions wearing a class. As module
functions, the imports would show where each one lives (about 20 lines saved). And
`coach/service/generate.py` calls 17 helpers on `self` that are defined in seven other files,
which is why that file is hard to read alone. Both are left for the design above.

## 5. Simplifications that change no behaviour

Each line gives the lines of code removed, then the lines of test. "Checked" says who verified
it: **me** means I re-read the code or re-ran the count; **reviewer** means a reviewer read
every site and I did not repeat it.

### Leftovers from earlier changes (about 300 code, 105 test)

| What | Where | Code | Tests | Checked |
| --- | --- | ---: | ---: | --- |
| **Removed on 11 December.** Two notices that explain how `-d/-m/-M/-g` behaved before 24 Aug. The design calls them "transitional". | `cli/workouts/generate.py:191-233`, `coach/service/planning.py:99-115` | 57 | 55 | reviewer |
| **Removed on 11 December.** Branches for plans older than the snapshot columns, and a fallback to `lifeevents_snapshot`, a column the schema no longer has | `plan_versions.py:49-52`, `cli/plans/versions.py`, `cli/plans/show.py`, `static/plan.js:40` | 63 | 5 | me (the fallback) |
| **Removed on 11 December.** `CoachService.replan`: no command calls it. Seven test call sites do. | `coach/service/planning.py:405-435` | 31 | +7 | me |
| **Removed on 3 November**, with bug 7. A guard an earlier pass made unreachable (see bug 7) | `coach/service/guards.py:205-234` | 26 | 27 | reviewer |
| **Gone with the dashboard.** `/api/plan`: no page fetches it | `stamind_web.py:465-487` | 23 | 24 | me |
| **Used since 11 December.** `workout_changes.macrocycle_id`: written, never read. It now holds the called-off plan on a stand-down, which reinstating reads (bug 17); no other change writes it. | `db/workout_change.py:307,331-335` | 12 | 0 | me |
| **Removed on 11 December.** The two functions with no caller | `db/learnings.py:387`, `benchmarks.py:79` | 14 | 0 | me |
| **Done on 11 December.** Five functions only tests call. Their tests need another way in: `add_learning` alone has 22 test call sites. `add_learning` moved to `tests/helpers.py`; the other four are removed. | `db/learnings.py:76`, `coach/service/athlete_context.py:336`, `db/strength.py:367`, `db/workout_history.py:51`, `db/wipes.py:134` | 62 | changed | me |
| **Removed on 11 December.** A loop over `phase`, a column mesocycles do not have | `plan_versions.py:139-143` | 8 | 0 | reviewer |
| **Gone on 11 December**, with the seven outcome lines below. The chat renderer's "discarded" line, which chat can no longer reach | `cli/render/companion.py:57-58` | 3 | 1 | reviewer |
| **Fallback removed on 11 December**; the two keys are deleted by hand after landing (see the status). Config keys read by nothing: `telegram.ui`, `telegram.miniapp_url`. A fallback to the renamed key `coach.replan_hard_span_days`. | live `config.yaml` files, `config.py:273-276` | 3 | 0 | me |

### One job written by hand in many places (about 360 code, 0 test)

| What | Sites | Code | Checked |
| --- | --- | ---: | --- |
| **Done on 12 December**: `strptime` outside `clock.py` went from 72 to 8. Display formats and date-and-time parses stay. Moving a day by N days, counting days, walking a range. `stamind/clock.py` already has `shift`, `days_between` and `date_range`. | 74 hand-written `strptime` and 74 `strftime` outside `clock.py`; 45 copies of `shift` against 18 callers | 80 | me (the counts) |
| **Gone with the dashboard.** Five small helpers that exist once in `stamind_web.py` and once in a CLI file (`_weeks_arg` and four more) | see `raw/sweep_surfaces.md`, finding 4 | 27 | reviewer |
| **Done on 12 December.** Small copies inside `miniapp/`: one regex four times, base64 decode twice, a DOM builder three times | `logic.js`, `calendar_logic.js`, `storage.js` | 30 | reviewer |
| **Skipped.** The three sites differ in what they print and in what order, so one function would add code. "What becomes of the week planner's answer when nobody is asked on the spot" | `cli/workouts/adapt.py:153-193`, `cli/bot/views.py:191-201`, `cli/workouts/strength_only.py:57-68` | 20 | reviewer |
| **Gone on 11 December**, with the wipe commands. The wipe confirmation, seven times, differing only in the noun | seven `cli/` files | 17 | reviewer |
| **Done on 12 December.** "The next goal", found six times with a sort the query already did | `stamind_web.py`, `status.py`, `windows.py` and three more | 15 | reviewer |
| **Done on 12 December.** The planned-versus-done verdict, worked out once and then again by five callers | `analytics/adherence.py` and five callers | 15 | reviewer |
| **Done on 12 December.** The Monday of a week: 8 sites in 5 files, no shared function | `analytics/progression.py`, `db/learnings.py`, `coach/service/analysis.py` | 14 | reviewer |
| **Done on 12 December**; the two "Mon Sep 7" renderers stay, one looks back and one ahead. Short date words ("Tue Sep 7", "Saturday's") and the rule "weekday name within a week, date after" | `strength/questions.py`, `cli/bot/test_result.py`, `retrospective_question.py` | 12 | reviewer |
| **Done on 12 December.** "Edit the keyboard, log a failure": the same four lines six times | `chat/callbacks.py` | 12 | reviewer |
| **Done on 12 December.** Minutes as "8h20": two formatters, "45min" against "45m" | `cli/plans/show.py:140`, `analytics/zone_tables.py:37` | 8 | reviewer |
| **Done on 12 December.** How long ago a stored time was: three copies | `freshness.py`, `cli/status.py`, `cli/settings.py` | 8 | reviewer |
| **Done on 12 December.** The rejected pairings: two accessors, no difference | `coach/service/matching.py:63`, `db/activities.py:212` | 6 | reviewer |
| **Two done on 12 December.** Two differ on purpose; two could not be found, because `raw/` is outside the repository. Six small repeats in prompt and context code: two builders of the mesocycle text, one loop with two tag functions, the session fields of the answer format typed twice, two paragraphs each written twice | see `raw/sweep_model_calls.md`, finding 3 | 95 | reviewer |

### Two mechanisms where one would do (about 250 code, 130 test)

| What | Where | Code | Tests | Checked |
| --- | --- | ---: | ---: | --- |
| **Kept**, by your ruling of 12 December. A plan stores three hashes of its inputs beside the snapshots they were hashed from. Two other inputs already compare the snapshot alone. | `plan_inputs.py`, `coach/service/staleness.py`, `db/schema.py:354-356` | 45 | 100 | me (the columns) |
| **Gone with the dashboard.** The dashboard grades recovery in JavaScript, and formats activities, durations and zone cells in JavaScript, when Python already does both (see bug 4) | `static/dashboard.js:127-193`, `static/workouts.js`, `static/progress.js` | 65 | 0 | me (the grading) |
| **Kept**, by your ruling of 12 December: shrinking it needs a one-off on each database. The Google Calendar "has this changed" hash covers 12 fields of a row that can never change, and one of the 12 is the row's id | `workout_state.py:40-78` | 25 | 0 | reviewer |
| **Done on 12 December**, with a fourth, `progress`. Three renderer methods that have only a terminal form, and three printers with one caller | `cli/render/expert.py:153-155,322-326` | 25 | 0 | reviewer |
| **Done on 12 December.** Service functions that only forward a call | `coach/service/adapt.py:75-86`, `coach/service/revision_apply.py:342-352` | 20 | 5 | reviewer |
| **Gone on 11 December**, with the `sets_final` kind. A "drop" answer that writes, used by one queue kind, which made `Kind` grow two fields | `queue_kind.py`, `strength/questions.py:115-128` | 12 | 3 | reviewer |
| **Kept**, by your ruling of 12 December: it is the only record of every constraint a plan was written with. `all_constraints_snapshot`: stored for display in `plan show -v` only | `plan_inputs.py:194-208` | 40 | 24 | reviewer |
| **Left for the silence design** (section 4). `StandingMixin` and `GuardsMixin`: functions wearing a class (section 4) | `coach/service/standing.py`, `coach/service/guards.py` | 20 | 0 | reviewer |

### Needs your yes, because the words on screen change (about 80 code, 20 test)

- **Seven outcome lines differ only in tone** between terminal and chat. Example: "Adaptations
  discarded." against "Okay, nothing changed." One sentence each would remove 14 methods and 45
  lines. The terminal would then say the chat sentence.
  **Done on 11 December.** The terminal now says the chat's sentence. The no-change line reads
  "All clear — your week stands as it is. 💪", by your ruling.
- **Two queue questions are worded twice** for no reader's benefit: the retrospective question
  and the test-result question (25 lines of code, 10 of test).
  **Done on 11 December.** Each has one wording, the chat's.
- **"Show my goals" and "remove a goal" draw the goals through two code paths.** Constraints
  already use one view for both (7 lines of code, 10 of test).
  **Dropped on 11 December.** The finding was out of date: since 1 November "show my goals"
  opens the goals page, so one path is left.

## 6. Bugs found on the way

1. **`workout adapt` can show a session as removed and leave it standing.** It is Wednesday.
   Thursday holds a tempo run and a gym session. The athlete says "can't train Thursday". The
   week planner answers with one rest day. The preview shows the run replaced and the gym
   session removed. After "yes", the run is gone and the gym session still stands beside the
   rest day. The preview (`coach/revisions.py:226-242`) lists every session the answer does not
   name. The write (`coach/service/revision_apply.py:219`) keeps only the first one per date.
   Two reviewers found it separately.
   **Fixed on 8 October.** A test reproduced it first: the preview listed the gym session as
   removed, and after the write it was still live. The write now removes every session the
   preview shows as removed. The rule itself did not change, so the proposal in section 4 is
   still open. Committed on 3 November.
2. **One chat path runs the week planner on the fast model.** The athlete writes "make my long
   run shorter". The fast model routes it as a goal edit. `bot capture`, the command behind
   that route, sets the shared model client to the fast model for its own reading of the
   message (`cli/bot/capture.py:350`). It then finds the message is about a session, and on
   "yes" it runs `workout adapt -m` in the same process (`cli/bot/edit.py:34-40`). Nothing sets
   the model back. So the week planner and the strength planner write the change on the fast
   model. Both live instances have a fast model set. `bot capture` ran 3 times in the window,
   so it is rare. On today's `main` that chat path asks "Shall I pass it to your coach?"
   through the queue instead, so it no longer runs the week planner in the same process. The
   leak stayed on the terminal: `sm queue answer` walks its questions in one process, so a
   test-result answer followed by a "Yes" to passing a message on ran `workout adapt` on the
   fast model.
   **Fixed on 8 October.** The fast model now applies only to the one call that reads the
   athlete's message. The model client goes back to what it was as soon as that call returns.
   A test checks that the client is back on the thinking model as soon as a capture call
   returns. Committed on 3 November.
3. **A stored time is shown as the wrong day near midnight.** Sixteen sites take the first ten
   characters of a UTC time as the athlete's day. An athlete in New York eases a session at
   21:00 on Tuesday. It is stored as Wednesday 01:00 UTC. On Wednesday morning the week planner
   is told the session was eased "TODAY". In Paris the same slip needs a run between midnight
   and 02:00. `clock.local_day` exists for this and has 2 callers. I checked
   `coach/formatting.py:82`; the other sites are the reviewer's.
   **Fixed on 3 November.** Each site now converts the stored time to the athlete's day with
   `clock.local_day`, and the two copies of that conversion written out by hand are gone. A
   test pins the easing tag in New York.
4. **The dashboard and `sm status` can disagree about the same morning.** With a resting heart
   rate baseline of 50 and today at 53, the dashboard says "Stressed". `sm status` prints
   it as normal, because Python uses a different margin. I checked both rules.
   **Gone on 3 November**, with the dashboard.
5. **The dashboard's "config changed" banner checks one of the five things that make a plan
   stale.** A new threshold 8% up makes `sm status` say the plan is stale, and the banner stays
   hidden. Reviewer's finding. **Gone on 3 November**, with the dashboard.
6. **`plan show` counts every revision as a session.** A ride adapted once prints as two
   workouts with twice the minutes. The listing of old revisions is intended by the design; the
   total is what looks wrong. I read the code. The total prints on every `plan show`, not only
   with `-w`.
   **Fixed on 10 December.** A ride eased from 60 to 45 minutes and a removed run printed
   "4 workouts · 3h05"; it now prints "1 workout · 45min". The same cause also left out the
   sessions a `workout generate` kept after a `plan generate`, and counted rest days. A plan
   version now shows its schedule as it stood when it ended (now, for the current one), one
   session per day and sport, removals and rest days left out. `-w` lists exactly those
   sessions; the "superseded" and "cancelled" lines of earlier revisions are gone.
7. **A fitness test can be dropped in favour of an ordinary session.** When the week planner
   returns two same-sport sessions on one date, an earlier pass keeps the first. If the ordinary
   ride is listed before the test, the test is the one dropped. The guard written for this case
   runs later and never sees two. Reviewer's finding; the second half is inferred, not run.
   **Fixed on 3 November.** A test reproduced it. The pass that keeps one session per day and
   sport now puts the fitness test first, so the test is kept and the ordinary ride is dropped.
   The guard that could never run is deleted.
8. **The `workout adapt` prompt names a tag that no longer exists.** It tells the week planner
   that eased sessions are tagged "[ALREADY EASED by a prior adaptation ...]"
   (`coach/engine/adapt.py:68`). The formatter now writes "[first prescribed as 90m … eased
   once …]". One test asserts the old tag is absent, which is always true. I checked both.
   **Fixed on 8 October.** The prompt now describes the tag the formatter writes. The test
   checks for the real tag, on the eased session and again after the rollback. Committed on
   3 November.
9. **A learning's evidence week can land a week off.** `db/learnings.py:192-194` takes the
   Monday of the UTC day. Reviewer's finding.
   **Fixed on 3 November**, with bug 3. A test adds a learning at 23:30 on a Sunday in New York
   and checks that its evidence lands in that week. On 11 December the function turned out to
   be called only by tests. It moved to `tests/helpers.py`, and its own test went with it.
10. **`workout push -f` over past days can lose the planned-versus-done mark on an event**, and
   `workout compare --mark` then cannot restore it. Reviewer's finding, inferred.
   **Fixed on 10 December.** A test reproduced it. A push now records the mark it sent, none for
   an ordinary push, so the next marking pass writes it again; `workout push` runs that pass
   over the past days of its range, so the mark is back before the command ends.
11. **The morning run skips one check that a chat run makes**: whether a session was written
   while the week planner was thinking. No design asks for the difference. Reviewer's finding,
   inferred.
   **Gone by 9 December.** The week lock of 20 October holds the morning run from its start to
   its save, as it holds a chat run, and both save their proposal with the same stamp a tap
   checks.
12. **A fragile spot.** `calendar_page._done_lines` removes a day prefix by rebuilding the same
    date format that `simple_compare_lines` writes. A format change in one breaks the other
    silently. Reviewer's finding.
    **Gone on `main`.** On 11 December `main` took "✅ Done lately" out of the chat
    (`baffd03`). `simple_compare_lines` now writes the calendar's day lines, with no day word,
    so nothing is stripped. This branch's own fix was dropped in the rebase.
13. **`workout adapt` can also lose a fitness test to an ordinary session.** Found on
    3 November while fixing bug 7. It is Wednesday. `workout adapt` returns Saturday's FTP test
    first, then an easy ride, both cycling. `workout adapt` does not share the pass that fixes
    bug 7: it writes every session it gets, in order, so the later one stands. Saturday shows
    the easy ride. The easy ride may also inherit the test's flag, because each revision carries
    the flag forward. Read, not run.
    **Fixed on 10 December.** A test reproduced both halves. `workout adapt` and `workout tweak`
    now keep one entry per day and sport before the preview and the write, a fitness test first
    and a keep marker last. The "Two … sessions came back" line goes to the terminal and the
    journal, no longer to the chat, in `workout generate` too.
14. **`workout adapt` gives the wrong history to a second swap on one day.** Found on
    9 December. Saturday holds a run and a swim, and the answer is a ride and a gym session. The
    preview shows run → ride and swim → gym. The write handed on only the run's history: the
    swim ended in a bare removal, and the gym session started a history of its own, with a new
    Calendar event and "dropped" instead of "replaced" when the week is graded.
    **Fixed on 10 December.** A test reproduced it. The write now takes its pairs and its
    removals from `pair_revisions`, the preview's function.
15. **`plan rollback` can restore nothing.** Found on 10 December while fixing bug 6. Version A
    has a Thursday ride and a Friday run. Version B's `workout generate` writes its own Thursday
    ride and drops the run. The removal carries A's tag, so the rollback took B's change for A's
    last write and undid nothing.
    **Fixed on 10 December.** A test reproduced it. The rollback no longer reads the tag. It
    undoes every change from the first `workout generate` or rollback written after A was
    replaced, from today on, so an adapt or a tweak made before the new plan wrote sessions is
    kept.
16. **A kilogram change can bring back a session `workout adapt` swapped away.** Found on
    10 December while reviewing bug 14. Thursday holds a swim and the gym. The week planner
    writes a ride in place of the swim and keeps the gym; the strength planner raises the belt
    squat. The hold meant for a day only the strength planner touched held the swim too, so
    Thursday ended with three sessions.
    **Fixed on 10 December.** A test reproduced it. The hold now skips a day the week planner
    wrote for.

17. **Calling a goal off can leave its sessions standing.** Seen on 10 December while fixing
    bug 15, checked on 11 December. A session carries the tag of the plan version whose
    `workout generate` last wrote it, and a session that a later `workout generate` keeps
    keeps its old tag. Calling a goal off took the sessions by that tag. So a goal's session
    kept from an older plan version stayed on the calendar after the goal was called off, and
    reinstating the goal could bring back sessions another goal had removed.
    **Fixed on 11 December** (`4b6ecad`). Calling a goal off now takes the sessions on the
    dates its plans cover. A session on a day past every plan still follows its tag. Each
    removal records the plan version that was active when the goal was called off, and
    reinstating brings back only those removals. A one-off script records it on the removals
    made before the fix.

## 7. Prose: docstrings and docs

**Docstrings.** There are 2,429 definitions (modules, classes, functions). 570 of their
docstrings are six lines or longer, and those hold 5,370 lines. 152 of them are module
docstrings, holding 1,683 lines. 106 functions have a docstring longer than their body.
AGENTS.md already asks for "one line of why plus the pointer". If each long docstring came
down to three lines, about 3,600 lines would go. The files that hold the most:
`analytics/intensity.py` (119 of 452 lines), `coach/service/mesocycle_context.py` (95 of 319),
`cli/argparse_ext.py` (88 of 456).
**Done on 12 December.** One commit per package, each reviewed by Fable for a lost fact. The
docstrings went from 8,944 lines to 5,752. The long ones went from 551 to 64. Most of the 64
are package maps that `docs/ARCHITECTURE.md` points to, or carry several design pointers. A
fact found nowhere else stayed, cut to one sentence. The docstrings that described the code
wrongly were corrected, and so were pointers to design sections that do not exist.

**`docs/ARCHITECTURE.md`.** About 1,850 of its 4,811 lines restate what the code or `sm help`
already says: the database schema (762 lines, while `db/schema.py` itself is 609), the module
map (710), the CLI reference (155), the web endpoints (136) and the config keys (90). Another
699 lines are "Design Rationale & History", which the design docs also hold. These are the
copies that go stale: one reviewer found the web section still claiming two checks "cannot
drift" after they had drifted (bug 5), and two sections still describing `replan` as a live
path. The file changed in 174 of the last 400 commits.
**Done on `main` on 18 October** (`9e0eb87`): three passes took it from 4,874 lines to 1,982.
It has grown back to 2,108 since.

## 8. Looks duplicated, and is fine

So that nobody raises these again:

- **The terminal renderer and the chat renderer.** 46 method pairs, and no pair prints the same
  words twice. 30 say different things. The data under each pair is already one shared function.
- **`workout adapt` and `workout tweak`.** Already one code path with a flag.
- **The three ways of asking the athlete** (a blocking prompt, the queue, buttons under a
  message). They differ in where the question waits, and a design chose each.
- **The same-named functions in each queue kind** (`_wording`, `_is_stale`, `_apply`). Same
  names, different logic. About 60 of 775 lines are repeated shape.
- **A session's slot and its lineage.** Two notions on purpose: the count of how often a session
  was eased must follow it when it moves.
- **`plan diff` drawn in the terminal and on the dashboard.** One structure, two renderers.
- **The five hash schemes.** Each hashes a different thing; a shared helper saves 8 lines.
- **`cli/workouts/generate.py` as the most-changed file.** It was 954 lines and held eight
  commands until 20 September. Since the split, 5 of 142 commits touched it. It has stopped.

## 9. What this review did not cover

- **Every line, package by package.** No reviewer read `analytics/` (3,669 lines), the inside of
  `strength/` (2,593), the query layer in `db/` (4,910), `garmin/`, `gcal/`,
  `cli/argparse_ext.py` (456) or `journal.py` (662) for their own sake. They were read only
  where a question crossed them.
- **The tests.** The 44,730 lines of test were counted, never reviewed for their own repetition.
- **The CSS** (2,597 lines) was not read.
- **Use of the dashboard, the mini app pages and each chat intent.** Nothing records it.

## 10. Files

All three are in `~/stamind_review/`, outside the repository.

- `ledger.md`: every subsystem, command, flag, config key, table, endpoint and chat intent, with
  cost and use. Mark the rows.
- `raw/sweep_*.md`: the seven reviewers' full reports, with every site as `file:line`.
- `raw/`: the tool outputs (`vulture`, `pylint`, `coverage`, composition, churn, docstrings,
  the function index) and the scripts that built the ledger.
