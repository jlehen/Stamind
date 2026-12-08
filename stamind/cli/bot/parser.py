"""Argparse wiring for the `bot` command group.

Each sub-parser binds its handler with set_defaults(func=...), so the flags and the
function that reads them are defined together. `stamind_cli` imports `add_bot_parser`
from here and names nothing else in this package.
"""
from stamind.cli.bot.capture import CAPTURE_INTENTS, run_bot_capture
from stamind.cli.bot.route import run_bot_route
from stamind.cli.bot.morning import run_bot_morning, run_bot_today
from stamind.cli.bot.views import (
    run_bot_changes, run_bot_constraints, run_bot_garmin_check, run_bot_goals,
)
from stamind.cli.queue_commands import run_bot_queue
from stamind.cli.strength_ingest import run_strength_ingest


def add_bot_parser(subparsers):
    # bot command & subparsers — hidden: the Telegram bot spawns these
    # (DESIGN_bot_simple_frontend.md §8).
    bot_parser = subparsers.add_parser(
        "bot", advanced=True,
        help="Telegram-bot support commands (spawned by the bot, not typed)",
    )
    bot_subparsers = bot_parser.add_subparsers(dest="subcommand", help="Bot sub-commands")

    # bot morning
    b_morning = bot_subparsers.add_parser(
        "morning",
        help="Render the morning push message (idempotent per day)",
        description=(
            "Render the simple-mode morning message for today — the session(s) or the "
            "rest-day line — and emit the follow-up button row. Records "
            "push_morning_last in the settings table and exits silently when already "
            "sent today, so the bot's scheduler can fire it repeatedly without "
            "double-sending. With telegram.push.adapt_first, waits for Garmin to have "
            "the night's sleep score, until two hours after morning-time "
            "(DESIGN_morning_waits_for_night.md), then asks the week planner first "
            "when something is new since the last workout adapt run or a night since "
            "then is not normal (DESIGN_quiet_morning.md). A session it would change is "
            "sent after the briefing as a proposal the athlete answers with a tap; "
            "nothing is written before that."
        ),
    )
    # A try that waits for the night leaves no run in the journal.
    b_morning.set_defaults(func=run_bot_morning, names_its_run=True)
    b_morning.add_argument(
        "-f", "--force", action="store_true",
        help="Send even when already recorded as sent today, and without waiting for the night",
    )

    # bot today
    b_today = bot_subparsers.add_parser(
        "today",
        help="What the chat's 📅 Today runs: the morning message, else today's sessions",
        description=(
            "Send today's morning message while it has not gone out, else show today's "
            "sessions. With telegram.push.adapt_first, the message waits for Garmin to have "
            "the night's sleep score, and the sessions then carry one line saying so "
            "(DESIGN_morning_waits_for_night.md §4, §5)."
        ),
    )
    b_today.set_defaults(func=run_bot_today)

    # bot changes
    b_changes = bot_subparsers.add_parser(
        "changes",
        help="Send the changes to the athlete's week not yet told, one message each",
        description=(
            "Print one message per change to the athlete's week that they have not been "
            "told about yet, oldest first, and record each as told. The bot's scheduler "
            "runs it when the changes are due, and the bot runs it before acting on the "
            "athlete's own tap or message (DESIGN_change_heads_up.md §4)."
        ),
    )
    b_changes.set_defaults(func=run_bot_changes)

    # bot garmin-check
    b_garmin_check = bot_subparsers.add_parser(
        "garmin-check",
        help="Pull today's activities when Garmin lists a new one, and queue its questions",
        description=(
            "Ask Garmin for today's activity list. When it holds a new activity that lasts "
            "at least garmin.min_activity_minutes, pull today's activities and queue the "
            "questions about it. The bot's scheduler runs it every garmin.poll_minutes."
        ),
    )
    b_garmin_check.set_defaults(func=run_bot_garmin_check, names_its_run=True)

    # bot route
    b_route = bot_subparsers.add_parser(
        "route",
        help="Classify one free-text chat message into a fixed intent (JSON on stdout)",
        description=(
            "Ask the fast model (llm.fast_model, falling back to the active "
            "thinking model) which intent one chat message carries, and print "
            "{\"intent\": ...} as one JSON line. Never fails: errors degrade to "
            "'unclear'."
        ),
    )
    b_route.set_defaults(func=run_bot_route)
    b_route.add_argument("text", help="The chat message to classify")

    # bot capture
    b_capture = bot_subparsers.add_parser(
        "capture",
        help="Read one chat message into a typed proposal, preview it, and ask",
        description=(
            "The write path behind the free-text router: a second, domain-focused LLM "
            "call (on the fast model) extracts the values one intent can fill, the "
            "proposal is previewed in companion prose rendered from real rows, and a "
            "confirm makes it real. The model never authors a command — it fills typed "
            "fields and may nominate an object from rows this command gave it."
        ),
    )
    b_capture.set_defaults(func=run_bot_capture)
    b_capture.add_argument("intent", choices=CAPTURE_INTENTS, help="What to capture")
    b_capture.add_argument("text", help="The chat message to read")

    # bot constraints
    b_constraints = bot_subparsers.add_parser(
        "constraints",
        help="Render the simple constraints view with its remove picker",
        description=(
            "Render the athlete's current and upcoming constraints in companion "
            "prose and emit a button picker whose leaves each run `constraint rm "
            "<id>`. The free-text router maps show_constraints and "
            "remove_constraint here."
        ),
    )
    b_constraints.set_defaults(func=run_bot_constraints)

    # bot goals
    b_goals = bot_subparsers.add_parser(
        "goals",
        help="Render the simple goals view with its call-off picker",
        description=(
            "Render the goals still ahead in companion prose and emit a button picker "
            "whose leaves each run `goal rm <id>` — which archives, keeping the plan "
            "history. The free-text router maps remove_goal here."
        ),
    )
    b_goals.set_defaults(func=run_bot_goals)

    # bot queue — the handler lives with the rest of the queue (DESIGN_athlete_queue.md §6.2)
    b_queue = bot_subparsers.add_parser(
        "queue",
        help="Act on one tapped queue item, or send the next item of the line",
        description=(
            "Run by a tap on a queued item's button: check the item is still waiting and "
            "still worth asking, apply the action, then send the next item when none is "
            "out. With --next, run by the bot's scheduler, only send the next item when "
            "none is out."
        ),
    )
    b_queue.add_argument("item_id", metavar="ID", type=int, nargs="?", help="The tapped item")
    b_queue.add_argument(
        "action", metavar="ACTION", nargs="?",
        help="The tapped button: a<n> for an answer, d, s, h, t or b",
    )
    b_queue.add_argument(
        "--text", help="What the athlete typed, used by an answer that asks for words",
    )
    b_queue.add_argument(
        "--next", action="store_true",
        help="Send the first item of the line, unless an item is out",
    )
    b_queue.set_defaults(func=run_bot_queue)

    # bot strength_ingest — the handler lives beside the other strength commands
    # (DESIGN_gym_logger.md §5).
    b_ingest = bot_subparsers.add_parser(
        "strength_ingest",
        help="Store a gym log from the logger page as that day's sets",
        description=(
            "Read the JSON the gym logger page sent, store it as the day's sets with every "
            "set named, and say what was done and where it departed from what was written. "
            "Ingesting the same day twice replaces the earlier log. The next pull hands "
            "the sets to Garmin's own activity for that day."
        ),
    )
    b_ingest.add_argument("file", metavar="FILE", help="The log the page sent, as JSON")
    b_ingest.set_defaults(func=run_strength_ingest)
    return bot_parser
