# Stamind

**A local AI coach that plans your season, writes your workouts, and adjusts
them every morning from your Garmin data.**

You tell Stamind what you are training for and what life is doing to your
week. It builds a periodized plan, turns it into day-by-day sessions, puts them
in your Google Calendar, and then re-reads your recovery every morning to ease,
move or hold the day's workout. It runs on your own machine against a local
SQLite database. The only outside calls are to Garmin Connect, Google Calendar,
and an LLM through OpenRouter.

The coaching philosophy is yours as well. The coach plans from Markdown
guidelines you put in a `science/` directory, and `science.samples/` ships two
ready-made sets, so you start from a real methodology and change what you
disagree with.

```
$ ./sm status
=== STAMIND ATHLETE STATUS ===

Next Goal: Hillcrest hill-climb (CYCLING)
Target Date: 2027-06-13 Sun (34 days remaining)

Active Mesocycle: Hill Power (2027-05-10 Mon to 2027-05-23 Sun)
Cycle Focus:
  Two loading weeks turning the base mesocycle's aerobic work into sustained
  climbing power. Two quality sessions a week, never on consecutive days, each
  preceded by an easy or rest day; the longest ride stays easy ...

Fitness Thresholds:
- Functional Threshold Power (FTP): 262 W (cycling, tested 2027-05-08 Sat, 2d ago)
- Max Heart Rate: 178 bpm (config)
```

Two ways in: a command line for the operator, and a Telegram bot that talks like
a coach, so an athlete who never wants to learn a command can still use it.

## Contents

- [Who it is for](#who-it-is-for)
- [Quick start](#quick-start)
- [The words Stamind uses](#the-words-stamind-uses)
- [A week with Stamind](#a-week-with-stamind)
- [Features](#features)
- [The two interfaces](#the-two-interfaces)
- [Setup in detail](#setup-in-detail)
- [The science directory: your coaching philosophy](#the-science-directory-your-coaching-philosophy)
- [Steering the plan](#steering-the-plan)
- [Choosing a model](#choosing-a-model)
- [Going deeper](#going-deeper)
- [Development](#development)
- [License](#license)

## Who it is for

Self-coached endurance athletes who wear a Garmin, keep their week in Google
Calendar, and are comfortable running a command from a terminal. Through
the Telegram bot, also the people they set it up for: a partner or a friend who
wants a coach on their phone, not a command language.

You need:

- Python 3.10 or newer.
- An [OpenRouter](https://openrouter.ai/) API key. Stamind uses OpenRouter so
  you can pick the model. See [Choosing a model](#choosing-a-model).
- A Garmin Connect account. Stamind reads daily metrics and activities
  directly from it.
- A Google service account with access to one Google Calendar. The
  [setup section](#google-calendar-and-the-service-account) walks through it.

What it costs to run: each call to the thinking model carries tens of thousands of
tokens of context. `plan generate` makes one. `workout generate` and `workout adapt`
make one each, and the strength planner one more when the sessions hold a gym day.
The bot's morning message asks the coach only when something is new or the night
went badly. Once a week the bot runs `data reflect`, which reviews your recent
training, and when a mesocycle ends it writes a retrospective of it. Each message you
type to the bot costs one call on the cheap fast model. `./sm journal --cost` rolls
up your own spend by model and by command, so after a week you will know your number.

## Quick start

1. **Install.** The `./sm` wrapper runs the CLI inside the repo's own
   virtualenv and creates it on first run:
   ```bash
   ./sm                                   # first run creates venv/ and stops
   venv/bin/pip install -r requirements.txt
   ```
2. **Configure.** Copy `config_template.yaml` to `config.yaml` and fill in the
   four credential sections: OpenRouter, Google Calendar, Garmin, and your
   athlete profile. Details in [Configuration](#configuration).
3. **Pin Garmin's settings.** Turn off automatic threshold detection and keep
   the default zones on the right basis, once, in Garmin Connect. Why this
   matters is in [One-time Garmin settings](#one-time-garmin-settings).
4. **Pick a coaching philosophy.** Copy the guideline files you like from
   a `science.samples/` set into `science/`, or write your own. Skippable to start,
   since the built-in sports science works alone, but this is where the coach
   learns your methodology
   ([The science directory](#the-science-directory-your-coaching-philosophy)).
5. **Say what you are training for.**
   ```bash
   ./sm goal add "Hillcrest hill-climb" 2027-06-13 cycling
   ```
6. **Record your thresholds.** Skippable: with nothing on record the coach
   prescribes by feel and schedules a test.
   ```bash
   ./sm benchmark record cycling --ftp 250
   ```
7. **Generate.** A plan first, then the sessions. The workouts land in your
   calendar.
   ```bash
   ./sm plan generate
   ./sm workout generate
   ```
8. **Live with it.**
   ```bash
   ./sm data pull && ./sm workout adapt    # every morning
   ./sm status                             # whenever you wonder where you stand
   ```

Any unambiguous prefix works as a command: `./sm wo li` is `workout list`.
`./sm help` prints the commands and sub-commands on one page, and `help --all` adds
the rarely used maintenance ones. `./sm shell` opens an interactive prompt if you
prefer not to retype `./sm`.

## The words Stamind uses

A handful of words come back in every command, message and document. Each one
means one thing.

- **Plan.** The periodization for a goal: the macrocycle, which is the whole arc
  to the goal, cut into mesocycles. `plan generate` writes it and `plan show`
  prints it. The plan says what each stretch of weeks is for. It does not hold
  the day-by-day workouts.
- **Mesocycle.** A few weeks of the plan with one focus, such as "Base" or "Hill
  Power". `workout generate -m 5` writes the sessions of mesocycle 5.
- **Session.** One planned workout on one day, the thing that lands in your
  calendar. The commands call them workouts: `workout list` lists your sessions.
- **Activity.** What your Garmin recorded when you trained. Each session is
  graded against the activity that matches it, which is where `[DONE]`,
  `[PARTIAL]` and `[MISSED]` come from.
- **Week planner.** The model call inside `workout generate`, `workout adapt` and
  `workout tweak` that writes the sessions: a sport, a duration, an RPE, a load, a
  title and a description for each day. `workout generate` asks it to write the
  coming weeks; `workout adapt` asks it each morning which of them to ease, move or
  keep; `workout tweak` asks it for a change you decided.
- **Strength planner.** The model call that writes a gym day's actual session:
  the exercises, the sets, the rep ranges and the kilograms. It reads the sets
  you recorded, on your watch or on the gym logger page, so it knows what you last
  lifted on every exercise ([Strength sessions](#strength-sessions)). The
  week planner decides that Thursday is a 70-minute gym day and what that day is
  for; the strength planner turns that into "Squat: belt squat 3×4–6 @ 140 kg".
- **Brief.** What the week planner writes for a gym day: what the session is for
  and what the plan asks of it, with no exercise, set, rep or load in it. It is
  the first paragraph of the session's description, and the strength planner
  writes the rest underneath it.
- **The coach.** Stamind talking to you, whichever model call wrote the words.
  Every one of those calls runs on the thinking model, see
  [Choosing a model](#choosing-a-model).

## A week with Stamind

Here is what the daily rhythm looks like once a plan is in place. The athlete
and the numbers are fictional, and the transcripts are abridged, but the
shape of every output is the real one.

**Monday morning.** You pull last night's data and let the coach look at it:

```
$ ./sm data pull && ./sm workout adapt
Auto-syncing Garmin…
Querying OpenRouter… this usually takes about 25s.

Decision Summary:
HRV and resting HR sit on baseline and yesterday's ride stayed easy as
prescribed. Today's strength session stands.

All clear — your week stands as it is. 💪
```

**Wednesday.** You slept badly and had two glasses of wine. You say so, in
your own words, and the coach eases the day without rewriting the mesocycle:

```
$ ./sm workout adapt -m "late night, a couple of drinks, feel flat"
Querying OpenRouter… this usually takes about 25s.

Decision Summary:
This morning's low HRV is explained by the late night and the alcohol, so it
reads as lifestyle noise rather than mesocycle fatigue. The intervals move to
Thursday and today becomes an easy spin. The mesocycle's load is untouched.

PROPOSED WORKOUT ADAPTATIONS:
Date        Sport          Original Workout      Proposed Workout
2027-05-12  CYCLING        Hill Repeats 5x4 min  Easy Spin
2027-05-13  REST->CYCLING  Rest Day              Hill Repeats 5x4 min
Apply these adaptations to your schedule and sync to Calendar? [y/N] y
```

The distinction matters. A rough morning that has an explanation does not get
read as "the mesocycle is too hard", so your volume is not cut on a false
signal.

**Thursday.** Work drops a trip on you. That is something you ask for, not a
report, so it becomes a constraint the coach has to work around:

```
$ ./sm constraint add "away, no bike" --start 2027-05-16 --end 2027-05-18
ID: 7 | away, no bike: 2027-05-16 Sun to 2027-05-18 Tue | advisory · not yet in the schedule
Constraint added successfully.
```

An advisory constraint is honored by the coach's judgement. Add `--rest` for a
hard no-training window, and Stamind rests those dates without asking the
model. If a constraint is big enough to reshape the plan, Stamind derives
that from its size and asks whether to run `plan generate`.

**Saturday.** You look at how the week went and what is coming:

```
$ ./sm workout list -d -7d..
=== WORKOUT SCHEDULE ===
ID  | Date           | Sport             | Session              | Result  | Min | TSS | RPE | Flags
-------------------------------------------------------------------------------------------------------------
118 | 2027-05-10 Mon | STRENGTH_TRAINING | Strength: Lower Body | DONE    | 60  | 28  | 6   | SYNCED
121 | 2027-05-11 Tue | YOGA              | Mobility Session     | DONE    | 30  | 4   | 1   | ADAPTED, SYNCED
124 | 2027-05-12 Wed | CYCLING           | Easy Spin            | DONE    | 45  | 28  | 3   | ADAPTED, SYNCED
125 | 2027-05-13 Thu | CYCLING           | Hill Repeats 5x4 min | PARTIAL | 75  | 84  | 8   | ADAPTED, SYNCED
127 | 2027-05-14 Fri | REST              | Rest Day             | REST OK | 0   | 0   | 0   | SYNCED
130 | 2027-05-15 Sat | CYCLING           | Long Easy Ride       | NOT YET | 150 | 95  | 4   | SYNCED
133 | 2027-05-16 Sun | REST              | Rest Day             |         | 0   | 0   | 0   | SYNCED
```

Every session behind you carries a verdict in the Result column: `DONE`,
`PARTIAL`, `MISSED`, `REST OK` or `REST BROKEN`. Today's session reads
`NOT YET` because the day is not over. The same verdict is stamped on the
Calendar event's title, as `[Done]`.

Thursday's hill repeats came in `PARTIAL` and you want to know why.
`./sm workout show 125` prints that one session in full: the workout
description, when it was planned and last adapted, the activity it was graded
against, and how far off it landed. It is `workout list -vv` under a name that
says what it does, and it takes the same filters. With no argument it prints
today's sessions in full. `workout list -v` sits in between: each session's
row, and under it in gray what it asks of you. That is the exercises and
kilograms on a gym day, and the time in each intensity zone on a ride or a run.
`./sm calendar` draws the whole month as a grid, each day marked with how it went.

**Sunday.** You check the bigger picture:

```
$ ./sm progress
FORM today (planned) CTL 39.5 ATL 38.9 TSB -4.9
CTL 8w ▁▄▅█▆█▇▇
🏁 2027-06-13 Sun Hillcrest hill-climb
   projected CTL 40, TSB +7

WEEKLY LOAD plan  ▓done ▒plan  done  adh h.plan h.done
── Base & Threshold ──────────────────────────────────
w/c 04-12    336  ▓▓▓▓▓▓▓▓▓▓▓│  370 110%   8h00   8h00
w/c 04-19    336  ▓▓▓▓▓▓▓░░░░│  215  64%   8h00   4h00
w/c 04-26    336  ▓▓▓▓▓▓▓▓▓▓▓│  364 108%   8h00   8h00
w/c 05-03    202  ▓▓▓▓▓▓▓│░░░░  241 119%   4h48   4h28
── Hill Power ────────────────────────────────────────
w/c 05-10*   239  ▓▓▓▓▓▓▓▓│░░░  272 114%   5h30   5h36
w/c 05-17    330  ▒▒▒▒▒▒▒▒▒▒▒░             7h40
── Sharpening & Attempt Window ───────────────────────
w/c 05-24    331  ▒▒▒▒▒▒▒▒▒▒▒░             7h55
w/c 05-31    264  ▒▒▒▒▒▒▒▒▒░░░             6h20
w/c 06-07    226  ▒▒▒▒▒▒▒░░░░░             4h12
```

The top line is the classic fitness, fatigue and form model (CTL, ATL and TSB,
explained under [Features](#features)). Below it, each training mesocycle is a
band, each week a bar: planned load against what you actually did, how close the
two came, and the hours planned and done.

`progress` has four more views. `progress intensity` prints a time-in-zone table
per sport. A week where your easy days quietly drifted into tempo shows there, even
when the load number says everything went to plan. `progress weeks` grades each week
that has ended, per sport. `progress mesocycles` shows the retrospective written for
each mesocycle that has ended. `progress strength` lists your lifts, each against the
previous time.

**The same week on a phone**, through the Telegram bot. The morning
message arrives by itself:

```
🚴 Today: Hill Repeats 5x4 min — 75 min

[ 👍 Got it ]  [ 😴 Should I rest? ]  [ 🕐 Can't today ]
```

Tapping "Should I rest?" runs the same adaptation as the Wednesday command
above. Typing "no bike Sunday to Tuesday, I'm travelling" saves the same
constraint as the Thursday command, after asking you to confirm.

The rest lives on pages that open inside Telegram. Typing "my week" points you to
the 🗓 Calendar button. Here are the calendar, Monday's gym session in the gym logger,
and the Progress page, for the same fictional athlete:

<p align="center">
  <img src="docs/images/calendar.png" width="250" alt="The Calendar page: May as a grid of done and planned sessions">
  <img src="docs/images/gym-logger.png" width="250" alt="The gym logger: a strength session as cards, two sets ticked">
  <img src="docs/images/progress-page.png" width="250" alt="The Progress page: fitness, fatigue and the weekly load">
</p>

## Features

**Planning**

- **Your philosophy, not the app's.** The built-in guidelines teach mainstream
  sports science but pick no methodology. Markdown files you drop into
  `science/` say how you want to be coached, and `science.samples/` ships two
  worked sets to copy. See
  [The science directory](#the-science-directory-your-coaching-philosophy).
- **Periodized plans.** From your goals, constraints and profile, Stamind
  builds a macrocycle (the whole arc to your goal), its mesocycles (a few
  weeks with one focus each) and the microcycles (your actual weeks). How a
  short run-in or a multi-season build should be structured comes from the
  science guidelines you supply, not from thresholds baked into the app.
- **Event dates and horizon dates.** A race is an event: the plan peaks and
  tapers for it. "Get my FTP to 280 by next summer" is a horizon: the plan ends
  around the date with an ordinary mesocycle, and no taper pinned to a day
  nothing happens on. `goal add --date-type horizon` says which.
- **Plan feedback.** `plan feedback "drop the second FTP test"` files a note
  against the plan. Notes pile up, cost nothing to capture, and the next
  `plan generate` has to address every one. To say it and get the new plan in
  one step, run `plan generate --feedback "drop the second FTP test"`.
- **Versioning and rollback.** A new `plan generate` supersedes the old plan instead
  of destroying it. `plan versions` lists them, `plan diff` compares two, and
  `plan rollback` restores one with its workouts. Workouts have the same undo on
  their own axis: `workout batches` and `workout rollback`.
- **Staleness tracking.** When your profile, goals or thresholds change after a
  plan was generated, `plan show` flags what changed and what to do about it.
  `plan keep` clears the flag when the change would not have altered the plan.

**Daily coaching**

- **Recovery-aware adaptation.** Each morning the coach weighs resting heart
  rate, HRV, sleep and training load against the planned session, and eases,
  moves or holds it. It remembers when a session was already eased, so cuts do
  not compound.
- **Lifestyle noise versus training fatigue.** A poor morning explained by
  alcohol, a late night or stress is treated as noise, not as evidence the
  mesocycle is too hard. You report these as signals: with `signal add`, on the
  day sheet of the calendar page, or in your own words to the bot.
- **A fast-capture inbox.** `workout adapt -m "away with no gym Thursday"` is
  classified and saved as a real constraint you can list and remove. "Felt
  flat, ease today" stays a one-off hint for today's session.
- **Changes you decide.** `workout tweak "Saturday: a hike instead of the
  ride"` asks the coach for a change you have already decided: a session made
  shorter, another sport, other exercises, a day dropped, two days swapped. The
  coach writes it, and only the days you name change.
- **A coach that learns, with evidence.** Stamind keeps durable learnings
  about you, such as how you respond to back-to-back hard days. Each learning's
  confidence is computed from the training weeks that support or contradict it,
  not asserted by the model. Learnings decay if unreinforced. When recent
  weeks contradict one, the coach asks the athlete whether it still fits before
  leaning on it less, through the queue of questions, and `learnings show`,
  `edit`, `rm`, `restore`, `demote` and `keep` let you curate every record. A
  retired learning is archived, not deleted. `data reflect` updates them from what
  happened since the last time.
- **Strength sessions written from what you lifted.** The strength planner reads
  your recent sets and writes each gym day's exercises, sets, reps and kilograms. A
  change you make to a session twice, such as another exercise in place of one, is
  written into the next sessions. See [Strength sessions](#strength-sessions).
- **Questions that wait for you.** When Stamind needs an answer from the athlete,
  such as which session a note was about or whether a constraint's end date still
  holds, it queues a question and carries on. The bot sends the questions one at a
  time between the athlete's morning and evening hours, and a tap answers each one.
  `./sm queue` lists them, `queue answer` goes through them at a terminal, and
  `queue tell "…"` queues a message of your own for the athlete.

**Measurement**

- **A real load model.** Training load per activity uses the best method
  available for that activity: power-based TSS (Coggan), heart-rate TSS (Friel)
  or session-RPE (Foster). Loads roll up into the Performance Management Chart:
  CTL (fitness, a 42-day average), ATL (fatigue, a 7-day average) and TSB
  (form, their difference), plus an ATL:CTL ratio for overload risk. An RPE
  divergence flag marks activities that felt far harder than they measured.
- **Time in zone, per sport.** Because a single load number blends volume and
  intensity, `progress intensity` prints the minutes you spent in each zone, per
  sport, next to what the plan prescribed.
- **Adherence tracking.** Planned versus completed, with misses, load and
  duration mismatches, and rest-day violations, graded once and shown in the
  CLI, the chat and the Calendar event alike.
- **Backward evaluation.** `data bootstrap` reverse-engineers the mesocycles you
  actually trained from your Garmin history and seeds coach learnings, so a new
  install starts warm. `data show-analysis` prints that reconstruction back.
- **A benchmark logbook.** Thresholds (FTP, LTHR, threshold pace, and so on) are
  dated records, not config values. `benchmark record` adds one; the coach
  reads the latest.
- **Retrospectives.** When a mesocycle ends, the bot asks the athlete how it went.
  Then the coach writes what the mesocycle came to against what it was for, with the
  athlete's words in it. The next `plan generate` reads these records.
  `plan retrospective` and `progress mesocycles` print them.

**Integration and safety**

- **Garmin Connect.** Daily metrics and completed activities, pulled directly,
  with a watermark so reads refresh recent data on their own.
- **Google Calendar.** Workouts are written as events, updated when adapted,
  tagged with their verdict afterwards, and tagged signal events are read back
  in. There is no separate sync step.
- **Reversible by default.** `goal rm` calls a goal off but keeps its plan
  history; `--purge` is the irreversible cascade. Sessions that `workout generate`
  replaces are kept, and `workout rollback` brings them back. The Telegram bot
  declines destructive commands unless you pass `-y`.
- **A run journal.** `./sm journal` shows what the app did and when: each
  command, how long it took, what it called and how it ended. `--cost` rolls up
  model calls; `--failed` shows only the runs that broke.
- **Runway warnings.** When the generated schedule is about to run out, every
  daily surface says so and names the command that extends it.

## The two interfaces

Both sit on the same coaching logic and the same database.

**The CLI** (`./sm`) is where everything that changes state lives. `./sm --help`
lists the everyday commands; `./sm help --all` also shows the rarely-used
maintenance ones such as `workout push` and `data backfill-tss`.

**The Telegram bot** (`./sm-bot`) runs every message through the CLI as a
subprocess, so it supports exactly what the CLI does. It is made for an athlete
who does not want a command language. Free text goes through a small intent router
on the fast model: "what's on today" shows the day, "I'm wrecked" goes to the coach,
"no running until Friday" is saved as a constraint after a confirmation. The bot
opens each day with a morning message and three buttons, and replies read as short
prose rather than tables.

What there is to look at lives on pages that open inside Telegram (Telegram calls
them Mini Apps):

- **Calendar.** The month as a grid, or a List tab of day cards. A tap on a day or
  a week opens its sheet: what was planned, what Garmin recorded, how you slept.
- **Goals & plan.** The goals and the mesocycles on a timeline, and the guidelines
  in your `science/` directory.
- **Progress.** Fitness and load, the weeks, the mesocycles and your lifts.
- **The gym logger.** A strength session as one card per exercise. You tick each
  set as you go and send the session to the bot when you finish.

The keyboard under the chat holds 🗓 Calendar, 📅 Today and 💬 Talk to me, plus a 🏋️
button when a gym session is due within the week. Plan and Progress are tabs at the
bottom of every page. The tab bar needs a bucket for the pages' files ([The
pages' files in a bucket](#the-pages-files-in-a-bucket)). Without one, the keyboard
also holds 🎯 Goals & plan and 📈 Progress, which prints a chart in the chat. The
Calendar and Goals & plan pages then show ten weeks without the workout texts,
because their data travels in the button.

The pages are static files from this repository's `miniapp/` directory, served by
GitHub Pages. Every install opens the copy at `jlehen.github.io`. That host never
sees your data: it travels in the part of the button's address that a browser does
not send, or in files encrypted in your own bucket. A fork that changes the pages
points `PAGE_URL` at its own copy, in the four files that set it.

Typed commands still work: a message that starts with a slash is a command line,
such as `/status`, `/workout list -d 1w` or `/help workout`.

Setup:

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Message your bot once, then find your numeric chat id, for example via
   [@userinfobot](https://t.me/userinfobot).
3. Add a `telegram:` section to `config.yaml`:
   ```yaml
   telegram:
     bot_token: "123456789:ABCdef..."   # or set TELEGRAM_BOT_TOKEN
     allowed_chat_ids:
       - 123456789                      # only these chat ids may use the bot
   ```
   `config_template.yaml` shows the morning push settings: when it fires, how
   late a missed one is still sent, and whether it runs the daily adaptation
   first. `config_template_full.yaml` adds `operator_name`, which is how the bot
   refers to the person who set it up.
4. Start the long-polling bot. No public URL is needed:
   ```bash
   ./sm-bot
   ```

Only allow-listed chat ids are served. Because the bot cannot ask for
confirmation, destructive commands such as `rm` are declined unless
you pass their `-y` flag. A command that calls the thinking model first sends you
what it is working from, then tells you how long the wait usually is, then the
answer. The estimate is the median of that command's recent runs on your own
machine.

## Setup in detail

### Configuration

Copy `config_template.yaml` to `config.yaml` and fill it in. The file is
gitignored, so your credentials stay out of git. Three files describe the same
schema at three lengths:

| File | What it is |
| --- | --- |
| `config_template.yaml` | The short template: only what you must fill in. Start here. |
| `config_template_full.yaml` | Every knob the app reads, set to its default, with the reasoning. Copy a section over when you want to change one. |
| `config.sample.yaml` | A realistic filled-in config to imitate. All values fictional. |

The sections you must fill:

- **`llm:`** has `api_key` (an `OPENROUTER_API_KEY` environment variable
  overrides it) and `models`, the list of OpenRouter models this install may
  use. The first entry is the default thinking model;
  `settings set thinking-model` switches at runtime. `fast_model` names the
  cheap model the bot reads chat messages with.
- **`google:`** has `calendar_id`, the calendar your workouts are written to, and
  `service_account_file`, the JSON key used to authenticate.
- **`garmin:`** has your Garmin Connect `email` and `password`.
- **`user_profile:`** describes the athlete: `gender`, `max_hr`,
  `weekly_target_hours`, sport preferences, chronic injuries, free-text
  preferences, and an optional per-day `weekly_schedule` with hours, session
  count, how certain you are to train that day, and what equipment is at hand.
  The plan is built around this section, so fill it honestly rather than
  optimistically. Omit `weekly_schedule` and the coach places sessions on any
  day, sized by `weekly_target_hours`. The free-text `preferences` are
  session-level: how a session is written up, where it happens, what kit, how
  you like to be spoken to. Anything countable, such as how many strength
  sessions a week, belongs in `science/` (next section).

Trainable thresholds do not go in the config. FTP, LTHR and threshold pace live
in the dated benchmark logbook, recorded with `./sm benchmark record`, and that
logbook is what the coach reads.

Everything you might want to change without editing the file by hand lives
behind one command. `./sm settings` lists each preference, its value, and where
it came from. Values are stored in the database and survive restarts, and the
same command works from Telegram, which is the point: the phone has no editor.

```bash
./sm settings                             # the whole list
./sm settings set thinking-model 2        # switch the LLM behind the coach
./sm settings set timezone Europe/Paris   # what "today" means
./sm settings set morning-time 07:00      # when the bot opens your day
./sm settings set commitment-days 7       # how far ahead the week is settled
./sm settings reset morning-time          # back to what config.yaml says
```

Set the timezone if the machine runs on UTC, otherwise the training day rolls
over at the wrong hour. You do not need the exact name: `settings set timezone
paris` lists the matching zones and lets you pick.

### Google Calendar and the service account

If you do not have a Google service account yet, it is a one-time setup:

1. In the [Google Cloud Console](https://console.cloud.google.com/), create or
   pick a project and enable the **Google Calendar API** for it.
2. Create a **service account** (no roles needed), add a **JSON key** to it, and
   save the downloaded file as `service_account.json` in the repo root.
3. In Google Calendar, open the settings of the calendar your workouts should
   land in and **share it with the service account's email** (the
   `…@….iam.gserviceaccount.com` address from the JSON) with **"Make changes to
   events"** permission.
4. That calendar's ID, shown under "Integrate calendar" on the same page, goes
   in `google.calendar_id`.

### The pages' files in a bucket

This is optional. Without it, the calendar and "Goals & plan" pages show what
their button carries: ten weeks, no workout text, and a "💬 in chat" button for
the rest. With it, Stamind keeps an encrypted copy of what the pages show in a
bucket at Google Cloud Storage, and uploads what changed after every command.
The pages read it with the key their button carries. Nothing runs on your
machine for this, and nothing can reach your database.

1. Check that billing is enabled on the Google project of your service account.
   Google asks for a payment method even when nothing is charged. In Frankfurt,
   30,000 uploads a month cost $0.15, and Stamind makes a few hundred.
2. In the Cloud Console, create a bucket for Stamind alone. Its name is public,
   so put nothing personal in it. Pick any region. Untick **"Enforce public
   access prevention on this bucket"**. Unticking "Soft delete policy" is
   optional: with it on, Google keeps each replaced file for seven days, which
   costs under a cent a month.
3. In the bucket's permissions, give the service account (the
   `…@….iam.gserviceaccount.com` address) the role **Storage Object User** on
   this bucket, and no role on the project.
4. In the same place, give **`allUsers`** the role **Storage Legacy Object
   Reader**. It lets anyone download a file whose name they know, and nobody
   list the bucket. Do not use "Storage Object Viewer", which Google's own guide
   names first: it lets anyone list the bucket.
5. Write the bucket's name in `config.yaml`, as `google.storage_bucket`.
6. Restart the bot. It reads `config.yaml` once, when it starts.
7. Run `./sm data publish`. It checks each step above, names the one that is
   wrong, and when all pass uploads every file. The bot's next message carries
   the new buttons. `./sm status` says when the files need attention.

Run `./sm data publish` again after a new bot token, and whenever older months
look wrong: a command after the setup refreshes only the months of the ten
weeks. To switch this off, run `./sm data unpublish`, then remove
`google.storage_bucket` from `config.yaml`.

The bot token now also opens the athlete's files, so keep `config.yaml` and the
service account's file readable by their owner only (`chmod 600`). When a phone
is lost or a button's address has leaked: revoke the token with BotFather, write
the new one in the config, restart the bot, and run `./sm data publish`.

Two instances can share one bucket, since each bot has its own folder in it.
Do steps 5 to 7 once per instance, each with its own config. When the two use
two service accounts, each gets the role of step 3.

### Backups

This is optional. Once a backup bucket is set, the bot uploads up to five files
to it every night from 3 a.m. on the athlete's clock: a compressed snapshot of
the database (`stamind.db.gz`), the config file, the Google service account key
(`service_account.json`), the Garmin token directory (`garminconnect.tar.gz`)
and the `science/` directory (`science.tar.gz`, without `.git`). A missing
`.garminconnect/` or `science/` directory is skipped. The database snapshot is
safe to take while the bot is running. Each run replaces those files, and the
bucket keeps the older copies in its version history. `./sm data backup` does
the same by hand. The files go in a folder named after the athlete
(`user_profile.name`, else the instance directory's name), so two instances can
share the bucket as long as those names differ.

1. In the Cloud Console, create a second bucket, separate from the pages'
   bucket. Its name is public, so put nothing personal in it. This time keep
   **"Enforce public access prevention on this bucket"** ticked: the bucket
   holds your keys, bot token, service account key and Garmin session tokens.
2. In the bucket's "Protection" tab, turn on **Object versioning**. In its
   "Lifecycle" tab, add a rule: action "Delete object", condition "Days since
   becoming noncurrent" = 30. Each replaced copy is then kept 30 days, however
   many times a restarted bot backs up again. The rule never deletes the newest
   copy, so the backups do not vanish if the runs stop.
3. Give the service account the role **Storage Object User** on this bucket.
   When two instances use two service accounts, each gets the role.
4. Write the bucket's name in each instance's config, as
   `google.backup_bucket`.
5. Run `./sm data backup` once to check it. It exits with an error, and says
   which file failed, when something is wrong.
6. Restart the bot. It reads its config file once, when it starts. Each night's
   backup is listed by `./sm journal --command "data backup"`, with its exit
   code.

To restore, stop the bot. Download the copies you want from the bucket's
"Version history" into the instance directory. Unzip the database with `gunzip`,
put it in place of `stamind.db`, and delete the `stamind.db-wal` and
`stamind.db-shm` files beside it. Put the config file and `service_account.json`
back. Remove any existing `.garminconnect/` and `science/` folders, then unpack
`garminconnect.tar.gz` and `science.tar.gz` with `tar -xzf` (pass `-C <parent>`
if a folder is nested or absolute; each restores its basename and permissions).
Run `chmod 600` on the config file and key, and delete the `.tar.gz` files. If
the saved Garmin session has expired, the next `./sm data pull` at a terminal
signs in again. Then start the bot and run `./sm data publish --force`, so the
pages match the restored database. Then run `./sm workout prune-calendar` and
`./sm workout push -f`, so Google Calendar drops the events written since the
copy and shows the restored sessions.

### One-time Garmin settings

Garmin buckets every activity into heart-rate and power zones the moment it is
recorded, using whatever thresholds your profile holds at the time. There is no
raw stream to re-bucket later, and Stamind reads those buckets as they are.
So pin four settings in Garmin Connect before your first pull:

1. Disable **automatic FTP detection**.
2. Disable **automatic lactate-threshold detection**. It is a separate setting.
3. **Power zones**: keep the default %FTP bands (the Coggan 7-zone model).
4. **Heart-rate zones**: set the basis to **%LTHR**, not %max HR, and keep the
   default bands.

Then one habit: whenever `./sm benchmark record` establishes a new FTP or LTHR,
enter the same value in Garmin Connect. Change the anchor values, never the
percentage bands.

Why: Stamind treats your benchmark logbook as the truth about your
thresholds, and its zone vocabulary and load math assume Garmin's default bands
sit on those anchors. If Garmin silently bumps your FTP, the same effort starts
landing one zone lower, and two sessions prescribed identically six months
apart mean different efforts with nothing in the data to show it.

### First pull and bootstrap

The first `data pull` looks at how far back your Garmin history reaches and,
when the gap is large, hands you the backfill command rather than fetching
months of data unannounced. If you arrive with a real training past, run
`data bootstrap` once after backfilling. It reverse-engineers the mesocycles you
actually trained and seeds coach learnings from them, so the first plan is
written against your history rather than a blank page.

### Strength sessions

Stamind reads the sets of each strength activity from Garmin: the exercise, the reps
and the load. Reps and loads are what you entered or corrected, so they can be
trusted. The names are often the watch's guesses: it names free weights fairly well
and cable or machine work almost never. So Stamind reads no sets until you give it
the day from which you started checking the names in Garmin Connect:

```bash
./sm settings set strength-sets-since 2027-05-01
```

A name you picked on the watch or fixed in Connect counts. If you fix one in Connect
after Stamind has read the session, `./sm strength reset DATE` reads it again.
`./sm strength name DATE` names a set in Stamind instead. `strength discard DATE`
keeps a day out of the strength history, and `strength exercises` lists the
exercises Stamind knows.

The gym logger page skips the watch's guesses altogether. The bot's 🏋️ button opens
the session the strength planner wrote. You tick each set as you do it, change a load
or an exercise, and Finish sends the session to the bot with every set named. When
the watch recorded the same session, the log takes its place.

### A second athlete on the same checkout

Every relative path in `config.yaml` resolves against the directory holding the
config file, or against `data_dir:` when that key is set. So a second athlete
gets a complete, separate instance by putting their `config.yaml` in a directory
of its own and pointing every command at it:

```bash
STAMIND_CONFIG=/path/to/other/config.yaml ./sm status
STAMIND_CONFIG=/path/to/other/config.yaml ./sm-bot
```

Their database, logs, science guidelines and Garmin token store all land beside
that file. Keep the Garmin token store per instance: a store that loads is used
as-is, so two instances sharing one would both pull whichever account logged in
last. This is also how one person runs the CLI for themselves and a companion
mode bot for someone else: two configs, two bots, no routing code.

## The science directory: your coaching philosophy

`user_profile:` says who you are. The `science/` directory says how you want to
be coached, and it is the deepest lever you have on the plans the coach writes.

The line between the two is whether the sentence changes a number in the
periodization. "I want two strength sessions a week, every phase" changes
the mesocycle structure, so it is a guideline and lives in `science/`. "Zwift on
weekdays, outdoors at the weekend" changes what a session looks like, not how
many there are, so it is a preference and lives in `user_profile:`. The app
holds you to the split: editing a file in `science/` flags the current plan as
built on old inputs and offers to run `plan generate`, naming the file and
showing the edit; editing `preferences` never does, and the next
`workout generate` simply picks it up.

The quickest start is `science.samples/`: two ready-made sets, one for an
endurance athlete who also lifts and one for a woman in menopause training for
health, described at the end of this section. Copy the files you like into
`science/` and edit them, or imitate their shape for your own.

Every `.md` file in `science/` (gitignored, empty by default) is injected into
the coaching prompts alongside the built-in guidelines (`stamind/coach/science/`
for the coach, and `stamind/strength/progression.md` for the strength planner —
all symlinked under `stamind/science/` for reading).
The built-ins teach mainstream sports science: zones, load math, periodization
theory, benchmarking, recovery metrics. They deliberately do not pick a
methodology. A file in `science/` is where you say which approach the coach
should plan with: how mesocycles are structured, what a hard week looks like,
how you taper. It is also the place for domain knowledge the built-ins lack,
such as how strength work should coexist with endurance mesocycles.

**How to build a file.** Pick the articles, videos or podcasts that reflect the
approach you want, pull their text with
[Link2Text](https://github.com/jlehen/Link2Text), and hand the result to an LLM
to synthesize into one guideline document. Ask it to flag internal
contradictions and to separate what is prescriptive (do this) from what is
merely explanatory, before the coach ever sees it.

**Less is more.** Everything in `science/` rides along on every coaching call.

- A handful of focused documents beats a library. Every page competes with your
  metrics, plan history and learnings for the coach's attention.
- Two documents that quietly disagree do not average out. When you keep
  overlapping ones, say which wins. The samples do this with an **AUTHORITY**
  banner at the top of each file: *prescriptive* (a source of workout
  parameters) or *reference only* (background, never parameters).
- Do not restate the built-ins. Generic zone or periodization theory is already
  there.

**Worked examples.** `science.samples/` holds two sets. Copy the files you like
into `science/` and adapt them.

`cycling_and_strength/` is for an endurance athlete, cyclist first, who also
lifts, and wants a plan built on one named methodology:

- `sustainable_training.md` is the **prescriptive** methodology the coach plans
  from, summarized from Jem Arnold's
  [Sustainable Training](https://sparecycles.blog/2022/01/02/sustainable-training/).
- `strength_integration.md` is **reference only**: how heavy lifting and
  high-intensity endurance work coexist, synthesized from
  [Number One Mistake Cyclists Make with Weight Training](https://www.youtube.com/watch?v=PsEMv2oOscQ),
  [How to mix Weightlifting with High Intensity Cycling?](https://www.youtube.com/watch?v=ThDnA-Ct2DE)
  and [Dr. Andy Galpin's 9 Core Principles of Training](https://www.youtube.com/watch?v=rBlaGSwOXSA).
- `plan_customization.md` is **reference only**: adjusting a plan around real
  life, from TrainingPeaks'
  [Easy Ways to Customize Your Readymade Endurance Training Plan](https://www.trainingpeaks.com/blog/customize-your-training-plan/).
- `athlete_weekly_structure.md` is the athlete's own **prescriptive** override:
  two strength sessions a week in every phase, where the methodology says one.
  It is the shape to copy for any countable guideline of your own.

`menopause_woman_health/` is for a woman in menopause training for health
rather than a race. Its one file,
`mary_claire_haver_exercise_prescription.md`, summarizes Dr. Mary Claire
Haver's "The Exercise Prescription I Give Every Woman in Menopause": weekly
floors of about 150 minutes of moderate cardio and 100 minutes of strength, why
both, and the caveats the article itself states. It shows that a set does not
have to be about performance at all.

## Steering the plan

When life gets in the way, the tool you reach for depends on whether the change
is strategic (it should reshape the plan) or tactical (it affects a day or a
few). Stamind keeps two kinds of record apart: **observations** are things
that happened to you, **constraints** are things you ask the coach to work
around.

| Channel | Reach for it when |
| --- | --- |
| `constraint add` | You want the coach to *work around* something: "no run Thursday", "only 45 min today", a trip, an injury layoff. `--rest` makes it a hard no-training window that rests those dates deterministically; without it the constraint is advisory and the coach honors it by judgement. Whether it is big enough to reshape the plan is derived from its size and confirmed by you, or forced with `--replan`. |
| `signal add`, or the calendar page's day sheet | You are *reporting* something: alcohol, poor sleep, stress, heat. Signals help the morning adaptation read a rough day correctly. They never reshape the plan. |
| `workout adapt -m "…"` | Quick capture in the moment. A durable note ("away, no gym Thursday") is saved as a real constraint; a one-off nudge ("felt flat, ease today") is folded into today's adaptation. |
| `workout tweak "…"` | You have decided the change yourself: "Friday: step-ups instead of belt squats", "swap Thursday and Friday", "drop Tuesday". The coach writes it and changes only the days the request is about. With `workout adapt -m` the coach decides what changes; with `workout tweak` you do. |
| `plan feedback "…"` | You have an opinion about the plan itself: "drop the second FTP test", "Friday sessions should progress duration, not surges". The next `plan generate` must address each note. `-m` files a note to one mesocycle, `--replan` runs `plan generate` on the spot. `plan generate --feedback "…"` does the same as `--replan` for a plan-level note. |

There is no way to edit a session by hand: every change goes through the coach,
and `workout rollback` undoes any of them. A session you asked for carries your
request in its reason, so the next morning's adaptation leaves it alone unless
your recovery demands otherwise. Only completed sessions are locked history.

Three things to know before you run `plan generate` or `workout generate` again:

- **A new plan is not a cold start.** The new plan is fed your previous strategy, a
  planned-versus-actual review of the mesocycles you already trained, and your
  coach learnings, so it refines the arc rather than redrawing it. When the arc
  is the thing you want gone, `plan generate --fresh` withholds only the plan in
  place. `--show-llm-context` shows exactly what the model was shown.
- **`workout generate` replaces the span you name.** Tweaks included, though they
  are recoverable with `workout rollback`. With no flag the span is
  today onward for 28 days; `-m 5` is mesocycle 5's own days; `-g` is a goal's
  whole plan. Because it replaces rather than fills in, it asks twice: once
  before spending the LLM call, naming how many sessions are at stake, and again
  with the week planner's proposal in front of you. `-f` skips both for
  unattended runs. So make strategic changes first (constraint, `plan generate`,
  `workout generate`), then layer tweaks on top, not the other way around. A
  wish that must survive the next `workout generate` is a constraint.
- **The next week does not move under the athlete's feet.** The days they have
  already read — the next 7 by default, `settings set commitment-days N` — are
  not rewritten blind. The week planner is shown every session standing there,
  and has to account for each one: keep it, revise it, move it or drop it, each
  with a sentence written for the athlete. A session it does not mention is kept. `workout generate`
  prints what it will do to each of them before you accept, and prints that
  report under `-f` too. A session it removes in there keeps its Calendar event,
  marked with the reason, rather than vanishing overnight. Past the window, a
  rebuild is a rebuild. `workout generate --fresh` makes the whole span a
  rebuild, for the times you want the week redone rather than kept: the week
  planner is shown none of the sessions already there, and writes every day
  again. `workout generate --strength-only` writes only the gym days again,
  this week's included, each change with its sentence, and leaves every other
  session as it is: for when the way you lift has changed and the gym days
  should follow now.

## Choosing a model

Stamind uses two model roles, both picked from the `llm.models` list in your
config.

- **The thinking model** answers every call that coaches: it writes the plan, it is
  the week planner that writes and adapts the sessions, and it reads your
  history. This is where quality matters. **The recommendation is the most
  recent Claude Opus** (`anthropic/claude-opus-5.5` at the time of writing). The
  author's 2026-08-18 benchmark of fifteen OpenRouter models ran on the same
  two-goal season before Opus 5.5 came out. There, Claude Opus 5 wrote the best
  14-week plan, and the only one derived from the athlete's per-day equipment
  calendar. Be aware of the benchmark's other finding:
  `google/gemini-3.1-pro-preview` ranked first overall because it was the only
  model that reworked the schedule around both constraints dropped on it after
  planning, while Opus 5, like five others, adapted nothing in that scenario. The
  full measured comparison, with wall times, is in
  [docs/model_comparison_2026-08.md](docs/model_comparison_2026-08.md).
- **The fast model** reads free-text chat messages: it sorts each one into one
  of a dozen intents, and copies out the values a message carries (a goal, a
  constraint, a test result). A cheap, fast model is plenty. **The recommendation
  is Gemini Flash** (`google/gemini-3.8-flash`), set with `llm.fast_model` or
  `settings set fast-model`. Unset, the thinking model does this too, which
  works but wastes money and seconds on every message.

```yaml
llm:
  models:
    - model: "anthropic/claude-opus-5.5"    # first entry: default thinking model
    - model: "google/gemini-3.8-flash"
  fast_model: "google/gemini-3.8-flash"
```

`./sm settings list thinking-model` prints the numbered menu and marks which entry
holds which role. `--llm-model <id>` overrides the thinking model for a single
command without storing anything.

## Going deeper

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains how the coaching logic
  and the application fit together. Read it before changing code.
- [docs/DOMAIN_MODEL.md](docs/DOMAIN_MODEL.md) defines every record the app
  keeps: goals, plans, mesocycles, workouts, constraints, signals, learnings.
- [docs/model_comparison_2026-08.md](docs/model_comparison_2026-08.md) is the
  full fifteen-model benchmark.
- `designs/` holds one design document per feature, with the reasoning behind
  each decision. Code comments point at the relevant section rather than
  repeating it.

## Development

Tests run from the repo's virtualenv with the standard library's runner. Run them
under a memory cap: a test stuck in a loop can fill the memory, and the kernel then
kills the whole terminal session. The suite peaks near 200 MB.

```bash
systemd-run --user --scope -q -p MemoryMax=1G -p MemorySwapMax=0 \
    venv/bin/python -m unittest discover -b -s tests -p "test_*.py"
```

The pages in `miniapp/` have their own tests, run with Node. The few that need a
real browser skip themselves when Playwright and Chromium are missing.

```bash
node --test miniapp/tests/*.test.mjs
```

The suite installs two guards before anything else is imported: no test may
open a network socket, and none may open your real training database. A
`config.yaml` still has to exist in the checkout for the modules to load, so
in a fresh clone copy the template first.

`AGENTS.md` records the project's conventions for humans and coding agents
alike: plain language, update the architecture document with the code, prefer
exact values in the database and round only on display, and one-off migrations
rather than backward-compatibility layers, since each install serves one
athlete.

## License

Stamind is released under the [BSD 3-Clause License](LICENSE).
