# Settings: one command for every preference

## The problem

Two knobs had grown their own top-level command — `model` (DESIGN_model_selection.md) and
`timezone` (DESIGN_user_timezone.md) — and three more were about to want one: the morning
push time, its catch-up deadline, and the fast model the simple chat front-end
classifies with. Those three lived only in `config.yaml`, which means they could not be
changed from Telegram at all; the companion athlete has no editor and no shell.

A top-level command per preference does not scale. Seven of them would crowd out the
commands that are about training, and each would carry its own listing, its own set/reset
pair and its own help text for what is, every time, the same three operations.

## The shape

| Part | Job |
| --- | --- |
| `config.yaml` | The **install default** — what a fresh instance ships with |
| DB → `settings` table | The **athlete's override** — what they changed, from anywhere |
| `stamind/settings.py` | The **registry** — what a setting is, how it is validated, how the two combine |
| `settings` command | Show them, change one, forget one |

The registry is the single list. Adding a preference is one `Setting(...)` entry: it
appears in the listing, in `settings set`, in the structural tests, and in the athlete's
vocabulary without another line of command code.

## §1 — What is a setting, and what is not

A knob earns a row when the athlete might reasonably change it from a phone. That is the
whole test, and it is what keeps the listing at seven rows rather than fifty.

In: which model the coach reasons with, which model routes free text, the timezone, and
the four morning-push knobs (on/off, time, deadline, adapt-first).

Amended 2026-09-14 (DESIGN_learning_doubt_nudge.md §3.4): `learning-questions`, in the Coach
group, says whether the coach asks the athlete before it leans less on something it
learned. It is on by default, and the athlete can change it from chat.

Amended 2026-09-19 (DESIGN_output_verbosity.md §9): `terse`, in the Coach group, keeps what
the coach says about a change short. It is off by default, and the athlete can change it
from chat. Removed 2026-10-21 (DESIGN_short_messages.md §8): short is the rule for everyone.

Amended 2026-09-20 (DESIGN_change_heads_up.md §4): `change-delay`, in a group of its own
called Week changes, is how many minutes a change to one of today's sessions waits before
the athlete is told. It is 20 by default. It is a row here because the operator retunes it
by feel after living with it, not because the athlete would: like `commitment-days` and
`strength-sets-since`, it stays off `ROUTABLE_SETTINGS`, so it cannot be changed from chat.

Amended 2026-09-24 (DESIGN_gym_logger.md §6): `strength-logger`, in the Strength group, says
whether the companion keyboard offers the gym logger button. It is on by default. The page's
address is built into the code, so the switch is the only thing to set. Like `change-delay`,
it stays off `ROUTABLE_SETTINGS`: the operator turns it off for an instance whose athlete
does not lift.

Amended 2026-10-13 (DESIGN_athlete_queue.md §13.5, choice 9): `evening-time`, in the Morning
push group beside `morning-time`, is the local time from which the bot sends nothing on its
own: no queued question and no notice about a changed week, until the morning time. It is
21:00 by default, and `telegram.push.evening_time` seeds it. The athlete can change it from
chat, like `morning-time`.

Amended 2026-10-14 (DESIGN_chat_questions.md §2, DESIGN_long_runs_beside_chat.md §5):
`confirmation-days`, in the Morning push group, is on how many mornings after the day it was
asked a question about what the athlete just wrote comes back after the morning message. On
the next morning it is closed. It is 3 by default, and `telegram.confirmation_days` seeds it.
Like `change-delay`, it stays off `ROUTABLE_SETTINGS`: the operator tunes it.

Amended 2026-12-08: `router-intent`, in the Coach group beside `fast-model`, sends the router's
chosen intent name (`→ [<intent>]`) as its own italic line above the normal reply on every
routed message in Telegram chat. It is off by default and stays off `ROUTABLE_SETTINGS`: it is
an operator inspection knob.

Out, and staying in `config.yaml`: credentials (`llm.api_key`, `garmin.password`), file
paths (`database`, `science_dir`, `service_account_file`), the web bind address, the
Telegram plumbing (`bot_token`, `allowed_chat_ids`, timeouts, `wrap_width`), and every
coaching threshold calibrated against the science (`adherence_tolerance`, the PMC
constants, the staleness windows). None of those is a preference; several are dangerous
to change by accident, and the thresholds are calibrated as a set.

`telegram.ui` is deliberately not here either. `/ui` flips the persona in memory and a
restart returns to what `config.yaml` says — that ephemerality is the design
(DESIGN_bot_simple_frontend.md §5.6), and storing it would quietly reverse it.

Amended 2026-09-28: `telegram.ui`, `/ui` and `telegram.wrap_width` are removed with the
expert persona (DESIGN_bot_simple_frontend.md §3).

## §2 — The registry

`stamind/settings.py`. One `Setting` per knob:

```python
Setting(
    name=MORNING_TIME,                              # what the athlete types
    key="push_morning_time",                        # the settings-table row
    group="Morning push",                           # the listing heading
    summary="Local time the morning push fires",
    value_hint="HH:MM",                             # shown in the closing hint
    parse=parse_hhmm,                               # token -> stored form, or ValueError
    config_path=("telegram", "push", "morning_time"),
    fallback="08:00",                               # built-in default
)
```

Four fields carry the behaviour:

- **`parse`** maps a typed token to the stored form and raises `ValueError` with a
  ready-to-print message. It is the *only* validator: `settings set` calls it, and so does
  the config reader (§3), so a value can never enter the system unchecked. Existing
  validators are reused rather than re-written — `clock.resolve` for the zone (with its
  "did you mean Europe/Paris?" search), `llm_models.resolve_token` for both model roles.
- **`config_path`** is the nested key in `config.yaml`, or `config_default` when the
  default is not a plain key (the thinking model's default is the *first entry* of
  `llm.models`).
- **`fallback`** is the built-in default; `None` means "unset" is itself a meaningful
  state, and `unset_label` then says what unset means — `(this machine)` for the timezone,
  `(follows thinking-model)` for the fast model.
- **`on_change`** drops whatever cache the new value invalidates: the resolved zone
  (`clock.reset_cache`), the model the OpenRouter client resolved on first use.

The storage key stays owned by the module that reads it — `clock.TIMEZONE_SETTING`,
`llm_models.LLM_MODEL_SETTING` — and the registry points at it, so neither the key nor
the resolution rule is written twice.

## §3 — Resolution

Highest wins:

1. `--llm-model <id>` — this invocation only, for the model roles (unchanged).
2. The `settings` row — what the athlete set.
3. `config.yaml` — what the install shipped with.
4. The built-in `fallback`.

`resolve(name)` returns the value *and* where it came from (`db` / `config` / `default`),
which is what the listing's third column prints. `value(name)` coerces: a bool for an
on/off knob, the string otherwise.

Config values go through the setting's own parser, which matters more than it sounds.
An unquoted `morning_time: 07:30` is the integer 450 to PyYAML, and a `fast_model:`
naming a model that is not on `llm.models` is off the one allowlist (§4). Neither takes
the command down: the value is ignored, the built-in default applies, and the listing
names the problem under "Ignored in config.yaml". A key emptied out (`fast_model: ""`)
says nothing at all, exactly like an absent one.

The `settings` table needed no migration — it already existed for `llm_model` and
`timezone`, and `db/wipes.py` (removed 2026-12-11) left it alone: a data wipe is about training
history, not about when the athlete wants to be woken.

## §4 — The command

```
settings                       # the table, same as `settings list`
settings list                  # the table
settings list <name>           # one setting in detail, with its menu or its clock
settings set <name> <value>    # validate, store, say what changed
settings reset <name>          # drop the row, fall back to config.yaml
```

`list`/`set`/`reset` rather than `show`/`set`/`reset`, so every sub-command keeps a
one-letter prefix. A bare `settings` lists rather than printing help — the read-only-family
exception (DESIGN_cli_noargs.md §a3) the `model` and `timezone` commands used to take.
Names take unambiguous prefixes the same way commands do: `settings set morning-d 12:00`
works, `settings set morning 12:00` lists the two it could mean.

```
=== SETTINGS ===

Coach
    thinking-model    anthropic/claude-opus-5  set 3d ago
    fast-model        (follows thinking-model) default

Clock
  * timezone          Europe/Paris             set today

Morning push
    push              on                       default
    morning-time      07:30                    config.yaml
    morning-deadline  15:00                    default
    adapt-first       off                      default
```

`settings list <name>` adds what the generic listing cannot say: for `thinking-model` the
numbered menu, with the entry each role holds marked `thinking` or `fast`; for `timezone` the
local date and time the zone produces, so it can be checked against a watch rather than
trusted by name. Those renderers live in `stamind/cli/settings.py`, keyed by name, so
the registry stays free of display code.

### §4.1 — One allowlist for both model roles

`llm.models` is the menu, and both `thinking-model` and `fast-model` pick from it by number
or identifier. An off-menu identifier is refused for either role; `--llm-model` remains the
escape hatch for a one-off. The alternative — free-form identifiers for the fast model only —
would have bought one less config edit at the cost of the rule that makes the menu an
allowlist at all. Putting the cheap fast model on the menu is the price, and the
`thinking-model` detail view marks which role each entry currently holds.

## §5 — The bot reads it live

`settings set` runs in a CLI subprocess; the bot is a long-lived process. Every knob it
reads is therefore re-read on each tick of the push loop (at most five minutes), next to
the `forget_timezone()` that was already there for the same reason. The push task is now
started whenever there is a chat to push to, with `push`, the persona and the window all
checked inside the loop — so `settings set push off` takes effect without a restart, the
way a `/ui` flip already did.

## §6 — What this replaced

`model` and `timezone` are gone as top-level commands; their behaviour is intact under
`settings`. `stamind/cli/models.py` and `stamind/cli/timezone.py` are deleted.
`llm_models.py` and `clock.py` keep the domain logic — the menu, the zone maths — and lose
their writers: one writer (`settings.write`) validates, stores and drops the cache for
every setting. `Config` loses the five accessors that only wrapped a key path
(`telegram_push_*`, `router_llm_model`) and gains `raw(*path)`, which the registry uses to
tell "absent" from "set to the default".
