"""The Telegram process: the bot object, its lifetime, and the state its parts share.

`ChatBot` is what `stamind_bot.py` builds and runs. It reads the `telegram:` section of
config.yaml, builds the client, wires the two update handlers, and then runs until a
signal stops it. The five mixins it is assembled from — running a CLI subprocess, sending
its output back, answering a message, answering a tap, and firing the scheduler — reach
each other and their shared state through `self`: the live sessions, the allowlist, and the
client itself.

Polling runs from start to shutdown, a command in flight or not, which is what lets
/cancel reach a command that is waiting on the coach, and the chat answer while a long run
thinks (DESIGN_bot_stop_button.md §5, DESIGN_long_runs_beside_chat.md §8). `_serve`
therefore drives the Application and the Updater by hand rather than through
`run_polling()`: /restart has to close the long-poll from inside a handler, before its hard
exit, and `run_polling()` does not expose that (DESIGN_bot_restart.md §5.2).
"""
import asyncio
import datetime
import signal
import sys
import traceback
from typing import Dict, List, Optional, Tuple

from stamind import calendar_days, clock, journal, runtime, settings
from stamind.chat import runner, telegram_api
from stamind.chat.callbacks import CallbacksMixin
from stamind.chat.keyboards import (
    CALENDAR_LABEL, GYM_SPORT, PLAN_LABEL, PROGRESS_LABEL, SIMPLE_MENU_COMMANDS, gym_button,
    gym_moved_line, gym_window_end, simple_keyboard_rows,
)
from stamind.chat.messages import MessagesMixin
from stamind.chat.replies import RepliesMixin, SentQuestion
from stamind.chat.runner import RunnerMixin, Session
from stamind.chat.scheduler import SchedulerMixin
from stamind.cli.render import calendar_page, plan_page, progress_page
from stamind.config import config
from stamind.output import warn
from stamind.page_files import sync as page_files
from stamind.strength import logger
from stamind.types import Workout

# What the chat that sent /restart hears once the new worker is up (DESIGN_bot_restart.md
# §5.2).
BACK_NOTICE = "Back 👍"


class ChatBot(RunnerMixin, RepliesMixin, MessagesMixin, CallbacksMixin, SchedulerMixin):
    """One long-polling Telegram front-end over the CLI. Build it, then call `run`."""

    def __init__(self) -> None:
        token = config.telegram_bot_token
        if not token:
            sys.exit(
                "No Telegram bot token configured. Set TELEGRAM_BOT_TOKEN or add a "
                "telegram.bot_token to config.yaml (see config_template.yaml)."
            )
        self.allowed_ids: List[int] = config.telegram_allowed_chat_ids
        if not self.allowed_ids:
            warn(
                "telegram.allowed_chat_ids is empty — the bot will refuse every message. "
                "Add your numeric chat id to authorize yourself."
            )
        self.prompt_timeout = config.telegram_prompt_timeout
        self.command_timeout = config.telegram_command_timeout

        # First call into python-telegram-bot, and deliberately before anything else that
        # needs it: a missing install is answered with the line that fixes it, not with a
        # traceback out of whichever builder happened to run first.
        self.application = telegram_api.build_application(
            token, config.telegram_send_retry_seconds
        )
        self.bot = self.application.bot
        self.updater = self.application.updater
        telegram_api.register_handlers(
            self.application, self.on_message, self.on_callback, self.on_web_app_data,
            self._on_error,
        )

        # A chat's own place, the second one that holds a long run, and the long runs kept
        # to start when it ends, as (argv, quiet, which long run)
        # (DESIGN_long_runs_beside_chat.md §2, §7).
        self.sessions: Dict[int, Session] = {}
        self.long_runs: Dict[int, Session] = {}
        self.kept: Dict[int, List[Tuple[List[str], bool, str]]] = {}
        # Chat state: chats that just tapped "💬 Talk to me" (chat_id →
        # monotonic arm time, cleared after one message, /cancel or the prompt timeout);
        # the tap only keeps an unroutable message from bouncing (§5.2). Plus the live
        # SM-BUTTONS payload per chat (chat_id → (token, buttons), valid until replaced
        # by the next push, §4.4).
        self.armed: Dict[int, float] = {}
        self.ui_actions: Dict[int, Tuple[str, List[dict]]] = {}
        # The questions sent since this start, per chat and item, so a typed answer can
        # edit the one it answers; it empties with a restart (DESIGN_athlete_queue.md §14.3).
        self.sent_questions: Dict[int, Dict[str, SentQuestion]] = {}
        # The address of the gym button each chat's keyboard last carried, None for no
        # button; it empties with a restart (DESIGN_gym_logger.md §6).
        self.gym_shown: Dict[int, Optional[str]] = {}
        # Held until each ends: asyncio keeps only a weak reference to a running task.
        self.outside_tasks: set = set()
        self.garmin_check_failing = False
        # The instant of the athlete's last own message or tap in the push chat. None
        # until the first one after a start (DESIGN_athlete_queue.md §13.2 rule 4).
        self.last_input_at: Optional[datetime.datetime] = None

        # The one remaining stop on the long-poll is /restart's, which closes it before
        # the process exits (DESIGN_bot_restart.md §5.2); the lock guards against that
        # stop racing _serve's own.
        self.polling_lock = asyncio.Lock()

        # The morning push goes to the first allowlisted chat — the single-athlete
        # instance model makes that the athlete (§4.3).
        self.push_chat_id: Optional[int] = self.allowed_ids[0] if self.allowed_ids else None

    def _authorized(self, chat_id: int) -> bool:
        """True only when chat_id is on the allowlist. An empty allowlist authorizes
        no one, which is what an unconfigured instance gets."""
        return chat_id in self.allowed_ids

    def _gym_session(self) -> Optional[Tuple[str, Workout]]:
        """The gym button's label and the session it opens, or None when the
        `strength-logger` setting is off or no gym session is coming (DESIGN_gym_logger.md §6)."""
        if not settings.strength_logger():
            return None
        today = clock.today_str()
        workouts = runtime.db.get_workouts(
            today, gym_window_end(today), sport_type=GYM_SPORT
        )
        return gym_button(workouts, today)

    def _gym_button(self) -> Optional[Tuple[str, str]]:
        """The gym button's label and the address it opens, or None (§6)."""
        found = self._gym_session()
        if found is None:
            return None
        label, workout = found
        return label, logger.session_url(workout, page_files.button_params(runtime.db))

    async def _refresh_gym_button(self, chat_id: int) -> None:
        """Sends one line under a fresh keyboard when the gym button the chat holds no longer
        opens the session it should: a reply with inline buttons brings no keyboard
        (DESIGN_gym_logger.md §6). A chat with no keyboard since the start is taken to hold
        the right one. A failure is journalled: the run's own reply is already out."""
        try:
            found = self._gym_session()
            workout = None
            address = None
            if found is not None:
                workout = found[1]
                address = logger.session_url(workout, page_files.button_params(runtime.db))
            if address == self.gym_shown.setdefault(chat_id, address):
                return
            await self._send_keyed(chat_id, gym_moved_line(workout, clock.today_str()))
        except Exception as exc:
            journal.record("bot.event", f"gym button not refreshed: {exc}", lvl="warn",
                           chat=chat_id)

    def _page_buttons(self) -> Tuple[Tuple[str, str], Tuple[str, str],
                                     Optional[Tuple[str, str]]]:
        """The calendar's and the "Goals & plan" page's (label, address) cells, both
        carrying this moment's snapshot of one list of days (DESIGN_calendar_miniapp.md §5,
        §3.7), and the way to the pages' files once they are published
        (DESIGN_miniapp_storage.md §8). Then the Progress page's cell, which carries no
        snapshot, only where they are published, else None (DESIGN_progress_page.md §5)."""
        today = clock.today_str()
        start, end = calendar_page.window(today)
        cal = calendar_days.gather(runtime.db, start, end, today)
        now = clock.now()
        storage = page_files.button_params(runtime.db)
        progress = None
        if storage:
            progress = (PROGRESS_LABEL, progress_page.progress_url(storage))
        return ((CALENDAR_LABEL, calendar_page.calendar_url(cal, now, storage)),
                (PLAN_LABEL, plan_page.plan_url(cal, now, storage)), progress)

    def _keyboard(self, chat_id: int):
        """The §5.1 reply keyboard, rebuilt on every send so the gym button follows the week
        and the pages carry a fresh snapshot (DESIGN_gym_logger.md §6,
        DESIGN_calendar_miniapp.md §5). Records the gym button's address as the chat's: a
        keyboard Telegram refuses would be refused again under any later line."""
        gym = self._gym_button()
        calendar, plan, progress = self._page_buttons()
        keyboard = telegram_api.reply_keyboard(
            simple_keyboard_rows(gym, calendar, plan, progress)
        )
        self.gym_shown[chat_id] = None
        if gym is not None:
            self.gym_shown[chat_id] = gym[1]
        return keyboard

    def _log(
        self, chat_id: Optional[int], direction: str, msg: str, lvl: str = "info"
    ) -> None:
        """The bot's own timeline: printed live, and journalled (DESIGN_logging.md §8).

        Also journalled, not instead: an operator watching ./sm-bot in a terminal keeps
        the view they have today. Where that stdout goes depends entirely on how the
        supervisor was launched, which in practice means nowhere. No chat for what the
        process itself hit, such as a failed poll."""
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        chat = "" if chat_id is None else f" [{chat_id}]"
        print(f"{ts}{chat} {direction} {msg}", flush=True)
        journal.record("bot.event", f"{direction} {msg}", lvl=lvl, chat=chat_id)

    def _on_polling_error(self, exc: Exception) -> None:
        """One line per failed poll, in place of the library's full traceback.

        python-telegram-bot retries the poll forever with a backoff capped at 30 seconds,
        so a Telegram outage such as a 502 Bad Gateway needs no action from us."""
        msg = f"polling failed, retrying: {type(exc).__name__}: {exc}"
        self._log(None, "!!", msg, lvl="warn")

    async def _on_error(self, update, context) -> None:
        """The failure a handler ended in. Telegram staying unreachable past the retry
        window is one line, like a failed poll; anything else is ours and keeps its
        traceback (DESIGN_telegram_send_retry.md §2)."""
        exc = context.error
        chat_id = getattr(getattr(update, "effective_chat", None), "id", None)
        summary = f"{type(exc).__name__}: {exc}"
        if telegram_api.is_network_error(exc):
            self._log(chat_id, "!!", f"telegram unreachable, gave up: {summary}", lvl="warn")
            return
        self._log(chat_id, "!!", f"handler failed: {summary}", lvl="error")
        traceback.print_exception(exc)

    async def _pause_polling(self) -> None:
        async with self.polling_lock:
            if self.updater.running:
                await self.updater.stop()

    async def _set_command_menu(self) -> None:
        """Sets the list of commands Telegram offers in its own menu.

        Purely cosmetic — every command works whether or not it is listed — so a failure
        is journalled and never stops the caller."""
        try:
            await self.bot.set_my_commands(telegram_api.command_menu(SIMPLE_MENU_COMMANDS))
        except Exception as exc:
            journal.debug("bot.event", f"command menu not updated: {exc}")

    async def _say_back(self) -> None:
        """After a /restart, tells the chat that asked that the bot is back, under a keyboard
        this worker built: the old one's calendar button carries the old code's snapshot
        (DESIGN_bot_restart.md §5.2). A failure is journalled; the bot serves anyway."""
        chat_id = runner.take_restart_note()
        if chat_id is None or not self._authorized(chat_id):
            return
        try:
            await self._send_keyed(chat_id, BACK_NOTICE)
        except Exception as exc:
            journal.record("bot.event", f"back notice not sent: {exc}", lvl="warn",
                           chat=chat_id)

    async def _serve(self) -> bool:
        """Runs the bot until SIGINT, SIGTERM or SIGHUP. True when it was SIGHUP, which asks
        for a restart (DESIGN_bot_restart.md §5.3)."""
        stop_signals: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            loop.add_signal_handler(sig, stop_signals.put_nowait, sig)
        async with self.application:
            # The opening work python-telegram-bot would have done through `post_init`,
            # which it runs only from `run_polling()` — the call this method replaces.
            await self._set_command_menu()
            await self.application.start()
            await self.updater.start_polling(
                allowed_updates=telegram_api.all_update_types(),
                error_callback=self._on_polling_error,
            )
            await self._say_back()
            # Started whenever there is a chat to push to: the `push` setting is checked
            # per tick inside the loop, so a `settings set push off` turns it off live
            # (DESIGN_settings.md §5).
            push_task = (asyncio.create_task(self._push_loop())
                         if self.push_chat_id is not None else None)
            stopped_by = await stop_signals.get()
            if push_task is not None:
                push_task.cancel()
            if self.updater.running:
                await self.updater.stop()
            await self.application.stop()
        return stopped_by == signal.SIGHUP

    def run(self) -> None:
        """Polls Telegram until interrupted."""
        print("Stamind Telegram bot started. Press Ctrl-C to stop.")
        # One long-lived run for the whole process, so the bot's own lifetime is a readable
        # timeline and every subprocess it spawns names it as their parent
        # (DESIGN_logging.md §8). It gets a `run.end` only on a clean shutdown: a /restart
        # hard-exits and a supervisor kill takes it with no warning, which is the normal way
        # it ends and the reason the `?` outcome exists (§3).
        journal.start_run(["sm-bot"], source="bot")
        restart = asyncio.run(self._serve())
        journal.end_run("ok")
        if restart:
            sys.exit(runner.RESTART_EXIT_CODE)
