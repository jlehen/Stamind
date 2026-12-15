"""The Telegram process: `ChatBot`, the state its parts share, and what it sends.

`tests/test_bot.py` covers the front-end's pure modules — what a message means, what the
bot draws, when the scheduler fires. This file covers the object that uses them: how it
reads its own configuration and how a command's output reaches the chat.
`tests/test_chat_handlers.py` covers what arrives from the athlete, and
`tests/test_bot_restart.py` how /restart and a SIGHUP restart the bot. The stand-ins all
four use are in `tests/chat_harness.py`.
"""
import ast
import asyncio
import glob
import io
import inspect
import os
import pathlib
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from telegram.error import BadRequest, TimedOut

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests import test_db_path
from tests.chat_harness import _FakeProc, _ScriptedProc, build_chat_bot
from tests.helpers import bind_test_db, save_workout
from stamind import clock, settings
from stamind.chat import keyboards, replies, runner, scheduler, telegram_api
from stamind.chat import app as app_module
from stamind.chat.app import ChatBot
from stamind.cli.render import calendar_page, plan_page, progress_page
from stamind.config import config
from stamind.page_files import sync as page_files
from stamind.sentinels import emit_buttons
from stamind.strength import logger

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class AuthTest(unittest.TestCase):
    """The chat-id allowlist. `_authorized` reads `self.allowed_ids` and nothing else."""

    def _bot(self, allowed):
        return SimpleNamespace(allowed_ids=allowed)

    def test_allowlisted_id_passes(self):
        self.assertTrue(ChatBot._authorized(self._bot([1, 42, 3]), 42))

    def test_unlisted_id_rejected(self):
        self.assertFalse(ChatBot._authorized(self._bot([1, 42, 3]), 99))

    def test_empty_allowlist_rejects_everyone(self):
        self.assertFalse(ChatBot._authorized(self._bot([]), 42))


class ChunkTest(unittest.TestCase):
    def test_short_text_single_chunk(self):
        self.assertEqual(replies.chunk_text("hello"), ["hello"])

    def test_splits_on_line_boundaries(self):
        text = "\n".join(["x" * 90] * 5)
        chunks = replies.chunk_text(text, limit=200)
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 200)
        self.assertEqual("\n".join(chunks), text)

    def test_hard_splits_overlong_single_line(self):
        chunks = replies.chunk_text("y" * 250, limit=100)
        self.assertEqual(len(chunks), 3)
        self.assertEqual("".join(chunks), "y" * 250)


class FormatReplyTest(unittest.TestCase):
    def test_sends_plain_prose_and_escapes_html(self):
        """§6: the client flows it, so no <pre> and no column alignment to protect."""
        parts = replies.format_reply("a < b & c > d")
        self.assertEqual(parts, ["a &lt; b &amp; c &gt; d"])


class CliPathTest(unittest.TestCase):
    """Where the bot looks for the CLI it runs.

    `runner.py` sits two packages deep, so the path walks three directories up. Nothing
    else would notice it being wrong: the bot would spawn a child that exits immediately
    and the chat would answer "(no output)"."""

    def test_it_names_the_cli_beside_the_launcher(self):
        self.assertEqual(
            runner.CLI_PATH, os.path.join(REPO, "stamind_cli.py")
        )
        self.assertTrue(os.path.isfile(runner.CLI_PATH))

    def test_the_child_runs_from_the_repo_root(self):
        # `stamind_cli.py` resolves config.yaml and the database relative to itself, so
        # the working directory the child inherits has to be the repo, not the bot's.
        self.assertEqual(os.path.dirname(runner.CLI_PATH), REPO)


class StartupTest(unittest.TestCase):
    """What a half-configured instance is told, and in which order.

    Three things are checked before the bot can exist: the token, the allowlist, and
    whether python-telegram-bot is installed. The library check has to come before
    anything that draws a keyboard, or a missing install answers with a traceback out of
    whichever builder ran first instead of the line that fixes it."""

    def _configured(self, telegram: dict):
        return (
            mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token"}),
            mock.patch.dict(config.data, {"telegram": telegram}),
        )

    def test_a_missing_token_is_the_first_thing_said(self):
        with mock.patch.dict(config.data, {"telegram": {}}), \
                mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TELEGRAM_BOT_TOKEN", None)
            with self.assertRaises(SystemExit) as caught:
                ChatBot()
        self.assertIn("No Telegram bot token configured", str(caught.exception))

    def test_a_missing_library_is_answered_with_the_line_that_fixes_it(self):
        # `None` in sys.modules is what makes an import of that name fail, so this hides
        # the library from a process that has it installed.
        hidden = dict.fromkeys(("telegram", "telegram.ext", "telegram.constants"))
        env, data = self._configured({"allowed_chat_ids": [42]})
        with env, data, mock.patch.dict(sys.modules, hidden):
            with self.assertRaises(SystemExit) as caught:
                ChatBot()
        self.assertIn("pip install -r requirements.txt", str(caught.exception))


class CommandMenuTest(unittest.IsolatedAsyncioTestCase):
    """Telegram's own command menu, set when the connection opens.

    python-telegram-bot fires a builder's `post_init` only from `run_polling()`, and
    `_serve` replaces that call (DESIGN_bot_restart.md §5.2), so the opening set has to be
    made by hand — a hook passed to the builder would never run."""

    def test_the_menu_is_set_when_the_connection_opens(self):
        self.assertIn("_set_command_menu", front_end_functions()["_serve"])

    async def test_the_menu_is_the_athletes_short_list(self):
        chat_bot = build_chat_bot(self)
        await chat_bot._set_command_menu()
        self.assertEqual(chat_bot.bot.menus, [keyboards.SIMPLE_MENU_COMMANDS])

    async def test_a_menu_that_will_not_update_is_not_an_error(self):
        """Cosmetic: every command works whether or not it is listed, so a failed update
        must not stop the bot from serving."""
        chat_bot = build_chat_bot(self)
        with mock.patch.object(chat_bot.bot, "set_my_commands",
                               side_effect=RuntimeError("flood wait")):
            await chat_bot._set_command_menu()


class SharedStateTest(unittest.TestCase):
    """What the process reads off itself, where a closure used to read a local name."""

    def test_the_push_chat_is_the_first_allowlisted_chat(self):
        """§4.3: the single-athlete instance model makes the first id the athlete."""
        chat_bot = build_chat_bot(self, allowed=(77, 42))
        self.assertEqual(chat_bot.push_chat_id, 77)

    def test_no_allowlist_means_no_push_chat(self):
        chat_bot = build_chat_bot(self, allowed=())
        self.assertIsNone(chat_bot.push_chat_id)

    def test_every_command_speaks_the_companion_voice_and_wraps_far_past_any_line(self):
        """§6: the client flows the prose, so a phone-width wrap only adds ragged breaks."""
        self.assertIn(
            "cli_env(WRAP_WIDTH, simple=True, source=source)",
            front_end_functions()["_start_command"],
        )
        env = runner.cli_env(runner.WRAP_WIDTH, simple=True)
        self.assertEqual(
            (env["STAMIND_RENDER"], env["STAMIND_WRAP_WIDTH"]), ("simple", "900")
        )


class GymKeyboardTest(unittest.TestCase):
    """The companion keyboard is built per send, so the gym button follows the week
    (DESIGN_gym_logger.md §6).

    Today is a gym day here, so the first row is the button that opens the page with
    today's session packed into its address."""

    BELT_SQUAT = {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
                  "load_kg": 140.0}

    CALENDAR = (keyboards.CALENDAR_LABEL, "https://x/calendar.html#c=eJw")
    PLAN = (keyboards.PLAN_LABEL, "https://x/plan.html#c=eJw")

    def setUp(self):
        self.db = bind_test_db(test_db_path("test_chat_process.db"))
        # The page cells have their own case below; here they are fixed cells.
        patcher = mock.patch.object(ChatBot, "_page_buttons",
                                    return_value=(self.CALENDAR, self.PLAN, None))
        patcher.start()
        self.addCleanup(patcher.stop)

    def plain_rows(self):
        return keyboards.simple_keyboard_rows(calendar=self.CALENDAR, plan=self.PLAN)

    def a_gym_day(self, day):
        save_workout(
            self.db, date=day, sport_type="strength_training",
            title="Gym: lower body strength",
            description="Heavy lower body.\n\nSquat: belt squat 3×4–6 @ 140 kg",
            prescribed_sets=[self.BELT_SQUAT],
        )

    def test_a_gym_day_puts_the_button_above_the_usual_labels(self):
        self.a_gym_day(clock.today_str())
        _kind, rows = build_chat_bot(self)._keyboard(42)
        label, url = rows[0][0]
        self.assertEqual(label, "🏋️ Log today's gym")
        self.assertTrue(url.startswith(logger.PAGE_URL + "#z="), url)
        self.assertEqual(rows[1:], self.plain_rows())

    def test_a_week_with_no_gym_day_keeps_the_plain_keyboard(self):
        _kind, rows = build_chat_bot(self)._keyboard(42)
        self.assertEqual(rows, self.plain_rows())

    def test_with_the_setting_off_there_is_no_button_and_no_database_read(self):
        self.a_gym_day(clock.today_str())
        settings.write(settings.STRENGTH_LOGGER, "off")
        chat_bot = build_chat_bot(self)
        with mock.patch.object(self.db, "get_workouts") as never:
            _kind, rows = chat_bot._keyboard(42)
        self.assertEqual(rows, self.plain_rows())
        never.assert_not_called()


class GymButtonRefreshTest(unittest.IsolatedAsyncioTestCase):
    """It is Monday. The keyboard went out with the heavy lift under 🏋️. The athlete accepts
    a light one, and the reply that says so has an inline button, so it brings no keyboard.
    The bot sends one more line under a fresh keyboard (DESIGN_gym_logger.md §6)."""

    LIGHT = dict(GymKeyboardTest.BELT_SQUAT, load_kg=120.0)

    def setUp(self):
        self.db = bind_test_db(test_db_path("test_chat_process.db"))
        patcher = mock.patch.object(
            ChatBot, "_page_buttons",
            return_value=(GymKeyboardTest.CALENDAR, GymKeyboardTest.PLAN, None))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.today = clock.today_str()
        save_workout(self.db, date=self.today, sport_type="strength_training",
                     title="Heavy lift", prescribed_sets=[GymKeyboardTest.BELT_SQUAT])
        self.chat_bot = build_chat_bot(self)

    def lighten(self):
        save_workout(self.db, date=self.today, sport_type="strength_training",
                     title="Light lift", modification_reason="resting heart rate up",
                     prescribed_sets=[self.LIGHT])

    async def reply(self, *lines):
        await self.chat_bot._drive(runner.Session(42, _ScriptedProc(lines), "t4p"))

    def with_a_button(self):
        out = io.StringIO()
        emit_buttons([{"label": "🔎 Tell me more", "send": "more"}], out=out)
        return out.getvalue()

    async def test_a_reply_with_inline_buttons_is_followed_by_the_new_button(self):
        await self.chat_bot._send_keyed(42, "Good morning.")
        self.lighten()
        await self.reply("Done — your week is updated.\n", self.with_a_button())
        self.assertEqual(self.chat_bot.bot.texts()[1:], [
            "Done — your week is updated.",
            "🏋️ The gym button now opens today's session: Light lift.",
        ])
        _kind, rows = self.chat_bot.bot.sent[-1][2]["reply_markup"]
        light = self.db.get_workout(self.today, "strength_training")
        self.assertEqual(rows[0][0], ("🏋️ Log today's gym", logger.session_url(light)))
        await self.reply("Anything else?\n", self.with_a_button())
        self.assertEqual(len(self.chat_bot.bot.sent), 4)

    async def test_a_reply_under_the_keyboard_needs_no_line(self):
        await self.chat_bot._send_keyed(42, "Good morning.")
        self.lighten()
        await self.reply("Done — your week is updated.\n")
        self.assertEqual(len(self.chat_bot.bot.sent), 2)

    async def test_after_a_start_the_chat_is_taken_to_hold_the_button_of_that_moment(self):
        await self.reply("Good morning.\n", self.with_a_button())
        self.lighten()
        await self.reply("Done — your week is updated.\n", self.with_a_button())
        self.assertEqual(self.chat_bot.bot.texts()[-1],
                         "🏋️ The gym button now opens today's session: Light lift.")

    async def test_a_current_button_with_bucket_values_sends_no_line(self):
        """DESIGN_strength_progress.md §8: the gym button carries the bucket values, and the
        address compared after a command carries them too."""
        storage = "&k=KEY&b=bucket&f=123"
        with mock.patch.object(app_module.page_files, "button_params", return_value=storage):
            await self.chat_bot._send_keyed(42, "Good morning.")
            self.assertTrue(self.chat_bot.gym_shown[42].endswith(storage))
            await self.reply("Anything else?\n", self.with_a_button())
        self.assertEqual(len(self.chat_bot.bot.sent), 2)

    def test_the_line_names_the_day_or_says_the_button_is_gone(self):
        lift = {"date": "2026-11-19", "title": "Light lift"}
        self.assertEqual(keyboards.gym_moved_line(lift, "2026-11-16"),
                         "🏋️ The gym button now opens Thursday's session: Light lift.")
        self.assertEqual(keyboards.gym_moved_line(None, "2026-11-16"), keyboards.GYM_GONE_LINE)


class CalendarKeyboardTest(unittest.TestCase):
    """The page cells carry this moment's snapshot: the calendar where "🗓 My week" was,
    and "Goals & plan" where "🎯 Goals" and "🧭 My plan" were
    (DESIGN_calendar_miniapp.md §5, §6, §3.7)."""

    def setUp(self):
        self.db = bind_test_db(test_db_path("test_chat_process.db"))

    def test_the_calendar_cell_opens_the_page_with_today_packed_in(self):
        save_workout(self.db, date=clock.today_str(), sport_type="running", title="Easy run",
                     duration_minutes=40)
        _kind, rows = build_chat_bot(self)._keyboard(42)
        label, url = rows[0][1]
        self.assertEqual(label, keyboards.CALENDAR_LABEL)
        head, packed = url.split("#c=")
        self.assertEqual(head, calendar_page.PAGE_URL)
        payload = calendar_page.unpack(packed)
        self.assertEqual(payload["today"], clock.today_str())
        self.assertEqual(payload["days"][clock.today_str()]["x"][0]["l"], "40′")
        plan = rows[1][1]
        self.assertEqual(plan[0], keyboards.PLAN_LABEL)
        self.assertTrue(plan[1].startswith(plan_page.PAGE_URL + "#c="), plan[1])
        self.assertEqual(rows, keyboards.simple_keyboard_rows(calendar=(label, url), plan=plan))

    def test_where_the_pages_are_published_keyboard_uses_two_compact_rows_and_carries_gym(self):
        """DESIGN_page_navigation.md §3.3, §3.6: published keyboard puts Gym + Calendar on
        row 1 (Calendar carrying `gym=`), and Today, Talk, bucket-only 🎯 and 📈 on row 2."""
        save_workout(
            self.db, date=clock.today_str(), sport_type="strength_training",
            title="Gym A", prescribed_sets=[GymKeyboardTest.BELT_SQUAT],
        )
        storage = "&k=key&b=pages&f=1"
        with mock.patch.object(page_files, "button_params", return_value=storage):
            _kind, rows = build_chat_bot(self)._keyboard(42)
        self.assertEqual(len(rows), 2)
        gym_label, gym_url = rows[0][0]
        self.assertEqual(gym_label, "🏋️ Log today's gym")
        expected_packed = gym_url.split("#z=")[1].split("&k=")[0]
        cal_label, cal_url = rows[0][1]
        self.assertEqual(cal_label, keyboards.CALENDAR_LABEL)
        self.assertIn(f"{storage}&gym={expected_packed}", cal_url)
        self.assertEqual(rows[1][:2], ["📅 Today", keyboards.PUBLISHED_TALK_LABEL])
        plan_label, plan_url = rows[1][2]
        prog_label, prog_url = rows[1][3]
        self.assertEqual(plan_label, keyboards.PUBLISHED_PLAN_LABEL)
        self.assertEqual(plan_url, f"{plan_page.PAGE_URL}#k=key&b=pages&f=1")
        self.assertEqual(prog_label, keyboards.PUBLISHED_PROGRESS_LABEL)
        self.assertEqual(prog_url, f"{progress_page.PAGE_URL}#k=key&b=pages&f=1")

    def test_where_the_pages_are_published_without_gym_calendar_carries_no_gym_param(self):
        storage = "&k=key&b=pages&f=1"
        with mock.patch.object(page_files, "button_params", return_value=storage):
            _kind, rows = build_chat_bot(self)._keyboard(42)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(rows[0]), 1)
        self.assertEqual(rows[0][0][0], keyboards.CALENDAR_LABEL)
        self.assertNotIn("&gym=", rows[0][0][1])
        self.assertEqual(rows[1][:2], ["📅 Today", keyboards.PUBLISHED_TALK_LABEL])
        self.assertEqual(rows[1][2], (keyboards.PUBLISHED_PLAN_LABEL,
                                      f"{plan_page.PAGE_URL}#k=key&b=pages&f=1"))
        self.assertEqual(rows[1][3], (keyboards.PUBLISHED_PROGRESS_LABEL,
                                      f"{progress_page.PAGE_URL}#k=key&b=pages&f=1"))


class BackAfterRestartTest(unittest.IsolatedAsyncioTestCase):
    """It is 10:40. The athlete sends /restart. The old worker leaves a note naming her
    chat; the new one tells her it is back, under a keyboard the new code built, so the
    calendar button carries the new snapshot (DESIGN_bot_restart.md §5.2)."""

    def setUp(self):
        self.data_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data_dir, True)
        self.chat_bot = build_chat_bot(self)
        patcher = mock.patch.dict(config.data, {"data_dir": self.data_dir})
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_the_chat_that_asked_hears_back_under_a_fresh_keyboard(self):
        runner.leave_restart_note(42)
        with mock.patch.object(ChatBot, "_keyboard", return_value="the new keyboard"):
            await self.chat_bot._say_back()
        self.assertEqual(self.chat_bot.bot.sent,
                         [(42, "Back 👍", {"reply_markup": "the new keyboard"})])
        self.assertEqual(os.listdir(self.data_dir), [])

    async def test_a_start_that_was_no_restart_says_nothing(self):
        await self.chat_bot._say_back()
        self.assertEqual(self.chat_bot.bot.sent, [])

    async def test_a_note_for_a_chat_off_the_allowlist_is_dropped(self):
        runner.leave_restart_note(99)
        await self.chat_bot._say_back()
        self.assertEqual(self.chat_bot.bot.sent, [])
        self.assertEqual(os.listdir(self.data_dir), [])


class SendGuardTest(unittest.IsolatedAsyncioTestCase):
    """A keyboard that cannot be built or sent never costs the athlete her answer: the
    same text goes again without one, and the error is journalled
    (DESIGN_calendar_miniapp.md §6)."""

    def setUp(self):
        self.chat_bot = build_chat_bot(self)
        self.session = runner.Session(42, _FakeProc(), "n0nce")
        patcher = mock.patch("stamind.chat.replies.journal.record")
        self.journalled = patcher.start()
        self.addCleanup(patcher.stop)

    def errors(self):
        return [call.args[1] for call in self.journalled.call_args_list
                if call.kwargs.get("lvl") == "error"]

    async def test_a_keyboard_that_fails_to_build_sends_the_text_without_one(self):
        with mock.patch.object(ChatBot, "_keyboard", side_effect=RuntimeError("no db")):
            sent = await self.chat_bot._flush_output(self.session, ["your week"])
        self.assertTrue(sent)
        self.assertEqual(self.chat_bot.bot.texts(), ["your week"])
        self.assertNotIn("reply_markup", self.chat_bot.bot.sent[0][2])
        self.assertEqual(self.errors(), ["sent without the keyboard: no db"])

    async def test_a_keyboard_telegram_refuses_is_dropped_and_the_text_sent_again(self):
        real_send = self.chat_bot.bot.send_message

        async def refuse_keyboards(chat_id=None, text="", **kw):
            if kw.get("reply_markup") is not None:
                raise BadRequest("keyboard too long")
            return await real_send(chat_id=chat_id, text=text, **kw)

        with mock.patch.object(ChatBot, "_keyboard", return_value="a keyboard"), \
                mock.patch.object(self.chat_bot.bot, "send_message", refuse_keyboards):
            await self.chat_bot._flush_output(self.session, ["your week"])
        self.assertEqual(self.chat_bot.bot.texts(), ["your week"])
        self.assertEqual(self.errors(),
                         ["sent without the keyboard: keyboard too long"])

    async def test_a_reply_to_the_athletes_message_is_guarded_too(self):
        replied = []

        async def reply_text(text=None, **kw):
            if "reply_markup" in kw:
                raise BadRequest("Bad Request")
            replied.append(text)

        await self.chat_bot._send_keyed(42, "Hi!", send=reply_text)
        self.assertEqual(replied, ["Hi!"])

    async def test_a_timeout_is_not_sent_twice(self):
        attempts = []

        async def time_out(text=None, **kw):
            attempts.append(text)
            raise TimedOut()

        with mock.patch.object(ChatBot, "_keyboard", return_value="a keyboard"):
            with self.assertRaises(TimedOut):
                await self.chat_bot._send_keyed(42, "Hi!", send=time_out)
        self.assertEqual(attempts, ["Hi!"])


class WebAppButtonTest(unittest.TestCase):
    """The gym button is the one reply-keyboard cell carrying an address, so it is drawn
    as a web-app button rather than a plain label (DESIGN_gym_logger.md §6)."""

    def test_a_label_and_url_pair_becomes_a_web_app_button(self):
        try:
            import telegram  # noqa: F401 -- only to skip where it is not installed
        except ImportError:
            self.skipTest("python-telegram-bot is not installed")
        markup = telegram_api.reply_keyboard(
            [[("🏋️ Log today's gym", "https://jlehen.github.io/Stamind/#s=e30")],
             ["📅 Today", "📈 Progress"]]
        )
        gym, plain = markup.keyboard[0][0], markup.keyboard[1][0]
        self.assertEqual(gym.text, "🏋️ Log today's gym")
        self.assertEqual(gym.web_app.url, "https://jlehen.github.io/Stamind/#s=e30")
        self.assertEqual(plain.text, "📅 Today")
        self.assertIsNone(plain.web_app)


class SendingTest(unittest.IsolatedAsyncioTestCase):
    """What `replies.py` puts into the chat for a running command."""

    def setUp(self):
        self.chat_bot = build_chat_bot(self)
        self.session = runner.Session(42, _FakeProc(), "n0nce")

    async def test_a_flush_sends_the_buffer(self):
        sent = await self.chat_bot._flush_output(self.session, ["one", "two"])
        self.assertTrue(sent)
        self.assertEqual(self.chat_bot.bot.texts(), ["one\ntwo"])
        self.assertTrue(self.session.sent)

    async def test_a_flush_logs_the_words_it_sent(self):
        with mock.patch.object(self.chat_bot, "_log") as log:
            await self.chat_bot._flush_output(self.session, ["one", "two"])
        log.assert_called_once_with(42, "<<", repr("one\ntwo"))

    async def test_an_empty_buffer_sends_nothing(self):
        self.assertFalse(await self.chat_bot._flush_output(self.session, ["", "  "]))
        self.assertEqual(self.chat_bot.bot.sent, [])

    def markup(self, i=-1):
        return self.chat_bot.bot.sent[i][2].get("reply_markup")

    async def test_an_offer_is_remembered_per_chat_and_sent_on_the_text(self):
        """Not edited in after it: Telegram refuses inline buttons on a message sent under
        the reply keyboard, and the bot then fell back to a "👇" message."""
        await self.chat_bot._send_ui_buttons(
            self.session, {"buttons": [{"label": "Too tired", "send": "status"}]},
            ["your week"],
        )
        token, buttons = self.chat_bot.ui_actions[42]
        self.assertEqual(buttons[0]["label"], "Too tired")
        self.assertEqual(self.chat_bot.bot.texts(), ["your week"])
        self.assertEqual(self.chat_bot.bot.edits, [])
        self.assertEqual(self.markup()[0][0][1], keyboards.ui_callback_data(token, "0"))

    async def test_with_no_text_the_row_goes_under_a_pointing_hand(self):
        await self.chat_bot._send_ui_buttons(
            self.session, {"buttons": [{"label": "Too tired", "send": "status"}]}, [],
        )
        self.assertEqual(self.chat_bot.bot.texts(), ["👇"])
        self.assertTrue(self.session.sent)

    async def test_an_empty_row_still_sends_the_text(self):
        await self.chat_bot._send_ui_buttons(self.session, {"buttons": []}, ["your day"])
        self.assertEqual(self.chat_bot.bot.texts(), ["your day"])

    PAGE = {"label": "🔎 Tell me more",
            "url": "https://x/details.html#d=2026-10-20&k=secret&b=pages&f=1"}

    async def test_a_page_button_rides_under_the_row_and_alone_is_no_live_row(self):
        """DESIGN_short_messages.md §5: under "Got it" it is a row of its own; alone, under
        "📅 Today", it leaves the morning's live row as it was; its address is never
        journalled."""
        page_row = [("🔎 Tell me more", telegram_api.PAGE_CELL + self.PAGE["url"])]
        with mock.patch.object(self.chat_bot, "_log") as log:
            await self.chat_bot._send_ui_buttons(self.session, {
                "buttons": [{"label": "👍 Got it", "ack": "Nice"}], "page": self.PAGE,
            }, ["your day"])
            token, live = self.chat_bot.ui_actions[42]
            self.assertEqual([b["label"] for b in live], ["👍 Got it"])
            self.assertEqual(self.markup()[-1], page_row)

            await self.chat_bot._send_ui_buttons(
                self.session, {"buttons": [], "page": self.PAGE}, ["your day"],
            )
            self.assertEqual(self.chat_bot.ui_actions[42][0], token)
            self.assertEqual(self.markup(), [page_row])
        self.assertNotIn("secret", repr(log.call_args_list))

    async def test_the_chart_is_sent_and_its_temp_file_unlinked(self):
        """§7.2: the CLI writes it with delete=False precisely so the bot owns cleanup."""
        handle = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        handle.write(b"png")
        handle.close()
        self.addCleanup(lambda: os.path.exists(handle.name) and os.unlink(handle.name))
        await self.chat_bot._send_photo(
            self.session, {"path": handle.name, "caption": "Fitness"}
        )
        self.assertEqual(self.chat_bot.bot.photos, [(42, "Fitness")])
        self.assertFalse(os.path.exists(handle.name))


def front_end_functions() -> dict:
    """Every function the Telegram front-end defines, name → source text.

    Keyed on the directory rather than a list of files, so a module written into
    `stamind/chat/` tomorrow is read tomorrow. Some invariants about the command loop
    are read from the source because reaching them needs a live Telegram connection."""
    paths = sorted(glob.glob(os.path.join(REPO, "stamind", "chat", "*.py")))
    paths.append(os.path.join(REPO, "stamind_bot.py"))
    found = {}
    for path in paths:
        source = pathlib.Path(path).read_text()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found[node.name] = ast.get_source_segment(source, node)
    return found


class PollingModelTest(unittest.TestCase):
    """Polling stays live while a command computes — the condition for a Stop tap or
    /cancel to reach a command waiting on the coach (DESIGN_bot_stop_button.md §5)."""

    def test_the_command_loop_never_stops_polling(self):
        self.assertNotIn("_pause_polling", front_end_functions()["_drive"])

    def test_only_the_restart_handler_stops_polling(self):
        """The long-poll is closed for exactly one reason: /restart is about to exit the
        process (DESIGN_bot_restart.md §5.2). Anything else that stops it strands the
        chat with a bot that has gone deaf."""
        callers = sorted(
            name for name, source in front_end_functions().items()
            if "_pause_polling" in source and name != "_pause_polling"
        )
        self.assertEqual(callers, ["_restart"])

    def test_a_failed_poll_is_reported_by_our_own_callback(self):
        self.assertIn("error_callback=self._on_polling_error", front_end_functions()["_serve"])

    def test_a_failed_poll_is_one_line_not_a_traceback(self):
        """A 502 from Telegram is retried by the library, so it is logged as one line."""
        class NetworkError(Exception):
            """Stands in for python-telegram-bot's, which the tests never import."""

        chat_bot = build_chat_bot(self)
        with mock.patch("stamind.chat.app.journal.record") as record, \
                mock.patch("stamind.chat.app.print", create=True) as printed:
            chat_bot._on_polling_error(NetworkError("Bad Gateway"))
        line = printed.call_args.args[0]
        self.assertIn("polling failed, retrying: NetworkError: Bad Gateway", line)
        self.assertEqual(printed.call_count, 1)
        record.assert_called_once()
        self.assertEqual(record.call_args.kwargs["lvl"], "warn")



try:
    from telegram.error import NetworkError, TimedOut
    from telegram.request import HTTPXRequest
except ImportError:  # the rest of this module runs without the library; these cases need it
    NetworkError = TimedOut = HTTPXRequest = None


@unittest.skipIf(NetworkError is None, "python-telegram-bot is not installed")
class SendRetryTest(unittest.IsolatedAsyncioTestCase):
    """DESIGN_telegram_send_retry.md §2: a call Telegram fails to answer is tried again
    after a growing pause, until `telegram.send_retry_seconds` have passed."""

    def setUp(self):
        self.now = 0.0
        self.slept = []

    async def _sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds

    async def _call(self, window, *answers):
        request = telegram_api.retrying_request(
            window, sleep=self._sleep, clock=lambda: self.now
        )
        with mock.patch.object(HTTPXRequest, "do_request", side_effect=list(answers)):
            return await request.do_request("https://api.telegram.org/bot/sendMessage", "POST")

    async def test_a_502_is_tried_again_after_a_growing_pause(self):
        answer = await self._call(180, (502, b""), (502, b""), (200, b"{}"))
        self.assertEqual((answer, self.slept), ((200, b"{}"), [1, 2]))

    async def test_a_dropped_connection_and_a_timeout_are_tried_again_too(self):
        answer = await self._call(180, NetworkError("refused"), TimedOut(), (200, b"{}"))
        self.assertEqual((answer, self.slept), ((200, b"{}"), [1, 2]))

    async def test_an_answer_that_is_not_a_5xx_is_never_retried(self):
        answer = await self._call(180, (400, b"bad"))
        self.assertEqual((answer, self.slept), ((400, b"bad"), []))

    async def test_it_gives_up_once_the_window_has_passed(self):
        with self.assertRaises(NetworkError):
            await self._call(180, *([NetworkError("down")] * 40))
        self.assertEqual(self.slept[:6], [1, 2, 4, 8, 15, 15])
        self.assertEqual(sum(self.slept), 180)

    async def test_a_5xx_that_outlasts_the_window_goes_through_as_it_came(self):
        answers = [(503, b"first"), (503, b"second"), (503, b"third"), (503, b"never")]
        answer = await self._call(5, *answers)
        self.assertEqual((answer, self.slept), ((503, b"third"), [1, 2]))

    async def test_a_window_of_zero_turns_the_retry_off(self):
        with self.assertRaises(NetworkError):
            await self._call(0, NetworkError("down"), (200, b"{}"))
        self.assertEqual(self.slept, [])

    async def test_each_retry_is_a_debug_line_in_the_journal(self):
        with mock.patch("stamind.chat.telegram_api.journal.debug") as debug:
            await self._call(180, (502, b""), (200, b"{}"))
        self.assertEqual(debug.call_count, 1)
        self.assertIn("HTTP 502", debug.call_args.args[1])

    def test_every_call_but_the_poll_goes_through_it(self):
        """The library builds a client of its own for the poll; `.request()` sets the one
        everything else uses."""
        self.assertIn(".request(retrying_request(", front_end_functions()["build_application"])
        self.assertIn("config.telegram_send_retry_seconds", inspect.getsource(ChatBot.__init__))

    def test_the_window_is_read_from_config(self):
        with mock.patch.dict(config.data, {"telegram": {}}):
            self.assertEqual(config.telegram_send_retry_seconds, 180.0)
        with mock.patch.dict(config.data, {"telegram": {"send_retry_seconds": 30}}):
            self.assertEqual(config.telegram_send_retry_seconds, 30.0)


@unittest.skipIf(NetworkError is None, "python-telegram-bot is not installed")
class ErrorHandlerTest(unittest.IsolatedAsyncioTestCase):
    """DESIGN_telegram_send_retry.md §2: what a handler's failure becomes once the retrying
    client has given up."""

    def setUp(self):
        self.chat_bot = build_chat_bot(self)

    async def _fail_with(self, exc):
        with mock.patch("stamind.chat.app.journal.record") as record, \
                mock.patch("stamind.chat.app.traceback.print_exception") as printed:
            await self.chat_bot._on_error(None, SimpleNamespace(error=exc))
        return record, printed

    async def test_telegram_staying_down_is_one_warning_not_a_traceback(self):
        record, printed = await self._fail_with(NetworkError("Bad Gateway"))
        printed.assert_not_called()
        self.assertEqual(record.call_args.kwargs["lvl"], "warn")
        self.assertIn("telegram unreachable, gave up: NetworkError: Bad Gateway",
                      record.call_args.args[1])

    async def test_our_own_failure_keeps_its_traceback_and_is_an_error(self):
        record, printed = await self._fail_with(KeyError("mesocycles"))
        printed.assert_called_once()
        self.assertEqual(record.call_args.kwargs["lvl"], "error")
        self.assertIn("handler failed: KeyError: 'mesocycles'", record.call_args.args[1])

    def test_the_handler_is_registered(self):
        self.assertIn("add_error_handler(on_error)", front_end_functions()["register_handlers"])
        self.assertIn("self._on_error", inspect.getsource(ChatBot.__init__))


@unittest.skipIf(NetworkError is None, "python-telegram-bot is not installed")
class DriveFailureTest(unittest.IsolatedAsyncioTestCase):
    """DESIGN_telegram_send_retry.md §2: the streaming task's failure never escapes, and a
    channel that just died is not written to again."""

    def setUp(self):
        self.chat_bot = build_chat_bot(self)
        self.session = runner.Session(42, _FakeProc(), "n0nce")

    def test_the_drive_loop_reports_through_it(self):
        self.assertIn("_report_drive_failure(session, e)", front_end_functions()["_drive"])

    async def test_telegram_down_means_no_reply_is_attempted(self):
        with mock.patch("stamind.chat.app.journal.record") as record:
            await self.chat_bot._report_drive_failure(self.session, NetworkError("Bad Gateway"))
        self.assertEqual(self.chat_bot.bot.sent, [])
        self.assertEqual(record.call_args.kwargs["lvl"], "warn")

    async def test_our_own_failure_is_told_to_the_athlete(self):
        with mock.patch("stamind.chat.app.journal.record") as record:
            await self.chat_bot._report_drive_failure(self.session, KeyError("mesocycles"))
        self.assertEqual(self.chat_bot.bot.texts(), ["Internal error: 'mesocycles'"])
        self.assertEqual(record.call_args.kwargs["lvl"], "error")

    async def test_a_reply_that_fails_too_escapes_nowhere(self):
        async def failing(**kwargs):
            raise NetworkError("Bad Gateway")

        self.chat_bot.bot.send_message = failing
        with mock.patch("stamind.chat.app.journal.record") as record:
            await self.chat_bot._report_drive_failure(self.session, KeyError("x"))
        self.assertEqual([c.kwargs["lvl"] for c in record.call_args_list], ["error", "warn"])


class PushLoopTest(unittest.IsolatedAsyncioTestCase):
    """DESIGN_telegram_send_retry.md §2: one wake's failure never ends the push loop."""

    async def test_a_wake_that_raises_is_logged_and_the_loop_goes_on(self):
        class EndTheTest(BaseException):
            """Not an Exception, so the loop's guard lets it out."""

        chat_bot = build_chat_bot(self)
        wakes = []
        slept = []

        async def wake(*args):
            wakes.append(len(wakes))
            if len(wakes) == 1:
                raise RuntimeError("boom")
            raise EndTheTest()

        async def sleep(seconds):
            slept.append(seconds)

        with mock.patch.object(scheduler, "scheduler_wake", wake), \
                mock.patch.object(scheduler.asyncio, "sleep", sleep), \
                mock.patch("stamind.chat.app.journal.record") as record:
            with self.assertRaises(EndTheTest):
                await chat_bot._push_loop()
        self.assertEqual((len(wakes), slept), (2, [60]))
        self.assertEqual(record.call_args.kwargs["lvl"], "error")
        self.assertIn("scheduler wake failed: RuntimeError('boom')", record.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
