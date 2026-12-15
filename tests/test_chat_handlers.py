"""What the bot does with what the athlete sends: a message, a tap, the gym logger's
page, or nothing at all.

A real `ChatBot` is built against the stand-ins in `tests/chat_harness.py` and driven
through `on_message`, `on_callback` and `on_web_app_data`. That is what these cases are
for: the allowlist, the live sessions, the armed chats and the row of buttons a chat was
last offered are attributes on one object, and a handler reading the wrong one would
still pass every test of the pure modules in `tests/test_bot.py`.
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.chat_harness import (
    _FakeProc, _FakeQuery, build_chat_bot, callback_update, message_update,
    record_commands, routes_to, web_app_update,
)
from stamind import clock
from stamind.chat import keyboards, messages, routing, runner, scheduler, telegram_api
from stamind.config import config


class MessageHandlerTest(unittest.IsolatedAsyncioTestCase):
    """What `on_message` does with what the athlete typed."""

    async def test_an_unlisted_chat_is_refused_and_nothing_runs(self):
        chat_bot = build_chat_bot(self, allowed=(42,))
        started = record_commands(self, chat_bot)
        update, replied = message_update(chat_id=99, text="/status")
        await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(started, [])
        self.assertIn("Not authorized", replied[0][0])
        self.assertIn("99", replied[0][0])

    async def test_start_answers_with_the_welcome_card(self):
        chat_bot = build_chat_bot(self)
        record_commands(self, chat_bot)
        with mock.patch.object(messages.page_files, "pages_published", return_value=False):
            update, replied = message_update(text="/start")
            await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(replied[0][0], keyboards.SIMPLE_WELCOME)

    async def test_published_start_help_and_routed_help_send_published_cards(self):
        chat_bot = build_chat_bot(self)
        record_commands(self, chat_bot)
        with mock.patch.object(messages.page_files, "pages_published", return_value=True):
            u_start, r_start = message_update(text="/start")
            await chat_bot.on_message(u_start, SimpleNamespace(bot=chat_bot.bot))
            u_help, r_help = message_update(text="/help")
            await chat_bot.on_message(u_help, SimpleNamespace(bot=chat_bot.bot))
            with routes_to(chat_bot, "help"):
                u_routed, _ = message_update(text="what can you do?")
                await chat_bot.on_message(u_routed, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(r_start[0][0], keyboards.PUBLISHED_SIMPLE_WELCOME)
        self.assertEqual(r_help[0][0], keyboards.PUBLISHED_SIMPLE_HELP)
        self.assertEqual(chat_bot.bot.texts()[-1], keyboards.PUBLISHED_SIMPLE_HELP)

    async def test_a_keyboard_label_runs_its_fixed_argv(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        update, _replied = message_update(text="📅 Today")
        await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(
            started, [(42, ["bot", "today"], False, "bot")]
        )

    async def test_a_message_with_a_leading_slash_is_a_command_line(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        update, _replied = message_update(text='/workout adapt -m "tired today"')
        await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(
            started, [(42, ["workout", "adapt", "-m", "tired today"], False, "bot")]
        )

    async def test_free_text_rides_the_router_and_says_where_it_went(self):
        # Where the pages are not published, a progress question runs its command
        # (DESIGN_progress_page.md §5).
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        with mock.patch.object(messages.page_files, "pages_published", return_value=False), \
                routes_to(chat_bot, "show_progress"):
            update, _replied = message_update(text="how's it going")
            await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(started, [(42, ["progress", "--chart"], False, "bot")])
        self.assertEqual(chat_bot.bot.texts(), ["<i>→ showing your progress</i>"])

    async def test_where_the_pages_are_published_page_intents_point_through_calendar(self):
        for intent, expected in routing.PUBLISHED_PAGE_REPLIES.items():
            with self.subTest(intent=intent):
                chat_bot = build_chat_bot(self)
                started = record_commands(self, chat_bot)
                with mock.patch.object(messages.page_files, "pages_published", return_value=True), \
                        mock.patch.object(chat_bot, "_keyboard", return_value="fresh-keyboard"), \
                        routes_to(chat_bot, intent):
                    update, _replied = message_update(text="show me")
                    await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
                self.assertEqual(started, [])
                self.assertEqual(chat_bot.bot.sent, [(
                    42, expected, {"reply_markup": "fresh-keyboard"},
                )])

    async def test_page_read_intents_point_to_the_keyboard_without_running_a_command(self):
        for intent, expected in routing.ROUTER_PAGE_REPLIES.items():
            with self.subTest(intent=intent):
                chat_bot = build_chat_bot(self)
                started = record_commands(self, chat_bot)
                with mock.patch.object(
                    messages.page_files, "pages_published", return_value=False,
                ), mock.patch.object(
                    chat_bot, "_keyboard", return_value="fresh-keyboard",
                ), routes_to(chat_bot, intent):
                    update, _replied = message_update(text="show me")
                    await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
                self.assertEqual(started, [])
                self.assertEqual(
                    chat_bot.bot.sent,
                    [(42, expected, {"reply_markup": "fresh-keyboard"})],
                )

    async def test_the_talk_to_me_tap_arms_the_chat_for_one_message(self):
        """§5.2: the tap only keeps an unroutable message from bouncing, and it is spent
        by the next message whether the router placed it or not."""
        for label in ("💬 Talk to me", "💬 Talk"):
            with self.subTest(label=label):
                chat_bot = build_chat_bot(self)
                started = record_commands(self, chat_bot)
                update, replied = message_update(text=label)
                await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
                self.assertEqual(started, [])
                self.assertIn(42, chat_bot.armed)
                with routes_to(chat_bot, "unclear"):
                    update, _replied = message_update(text="the boiler broke")
                    await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
                self.assertEqual(
                    started, [(42, ["bot", "capture", "note", "the boiler broke"], False, "bot")]
                )
                self.assertNotIn(42, chat_bot.armed)

    async def test_router_intent_setting_sends_intent_before_any_reply_or_command(self):
        cases = [
            ("coach_message", [
                "<i>→ [coach_message]</i>", "<i>→ passing that on to your coach</i>",
            ]),
            ("show_week", [
                "<i>→ [show_week]</i>", routing.ROUTER_PAGE_REPLIES["show_week"],
            ]),
        ]
        for intent, expected in cases:
            with self.subTest(intent=intent):
                chat_bot = build_chat_bot(self)
                record_commands(self, chat_bot)
                with mock.patch.object(messages.settings, "router_intent", return_value=True), \
                        routes_to(chat_bot, intent):
                    update, _replied = message_update(text="something")
                    await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
                self.assertEqual(chat_bot.bot.texts(), expected)
                self.assertEqual(chat_bot.bot.sent[0][2].get("parse_mode"), "HTML")

        # Pure typed answer sends the intent line before spawning `bot queue`.
        chat_bot = build_chat_bot(self)
        record_commands(self, chat_bot)
        events = []
        orig_send = chat_bot.bot.send_message
        orig_start = chat_bot._start_command

        async def track_send(**kw):
            events.append(("send", kw.get("text")))
            return await orig_send(**kw)

        async def track_start(chat_id, argv, *args, **kw):
            events.append(("start", list(argv)))
            return await orig_start(chat_id, argv, *args, **kw)

        with mock.patch.object(chat_bot.bot, "send_message", track_send), \
                mock.patch.object(chat_bot, "_start_command", track_start), \
                mock.patch.object(messages.settings, "router_intent", return_value=True), \
                routes_to(chat_bot, "answer", {"item": 12, "action": "a1"}):
            update, _replied = message_update(text="yes")
            await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(events, [
            ("send", "<i>→ [answer]</i>"),
            ("start", ["bot", "queue", "12", "a1", "--text=yes"]),
        ])

    async def test_an_unroutable_message_without_the_tap_is_turned_away_gently(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        with routes_to(chat_bot, "unclear"):
            update, _replied = message_update(text="the boiler broke")
            await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(started, [])

    async def test_a_waiting_change_is_told_before_the_message_is_acted_on(self):
        """DESIGN_change_heads_up.md §4: it is the wiring that matters here — the helper
        has to be called from `on_message`, ahead of anything the message would start."""
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        with mock.patch.object(scheduler.heads_up, "waiting", return_value=True):
            update, _replied = message_update(text="/status")
            await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(started, [
            (42, ["bot", "changes"], True, "push"), (42, ["status"], False, "bot"),
        ])

    async def test_a_second_command_is_refused_while_one_runs(self):
        chat_bot = build_chat_bot(self)
        chat_bot.sessions[42] = runner.Session(42, _FakeProc(), "n0nce")
        update, replied = message_update(text="/status")
        await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertIn("still running", replied[0][0])

    async def test_cancel_with_nothing_running_says_so(self):
        chat_bot = build_chat_bot(self)
        update, replied = message_update(text="/cancel")
        await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(replied[0][0], "Nothing to cancel.")

    async def test_cancel_kills_a_command_that_is_computing(self):
        chat_bot = build_chat_bot(self)
        session = runner.Session(42, _FakeProc(), "n0nce")
        chat_bot.sessions[42] = session
        update, replied = message_update(text="/cancel")
        await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(replied[0][0], "Cancelling…")
        self.assertTrue(session.proc.killed)

    async def test_a_message_answers_an_open_text_prompt(self):
        chat_bot = build_chat_bot(self)
        session = runner.Session(42, _FakeProc(), "n0nce")
        session.awaiting = {"id": "p1", "type": "text"}
        session.answer_future = asyncio.get_running_loop().create_future()
        chat_bot.sessions[42] = session
        update, _replied = message_update(text="five sets of eight")
        await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(session.answer_future.result()["answer"], "five sets of eight")


class GymLogHandlerTest(unittest.IsolatedAsyncioTestCase):
    """The one message the gym logger's page sends (DESIGN_gym_logger.md §6).

    It is Thursday, 19:05, and the athlete has just tapped "Finish" in the gym. The bot
    keeps the message as a file and hands it to `bot strength_ingest`; it never reads it
    itself, because every write goes through the CLI."""

    LOG = json.dumps({
        "v": 2, "r": 727, "d": "2026-09-24", "st": "18:02", "en": "19:05",
        "x": [{"n": "SQUAT/BELT_SQUAT", "p": 1, "sets": [[5, 120, 40], [6, 140, 210]]}],
    })

    def setUp(self):
        self.data_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data_dir, True)
        patcher = mock.patch.dict(
            config.data, {"data_dir": self.data_dir, "logging": {"dir": "logs"}})
        patcher.start()
        self.addCleanup(patcher.stop)

    def gym_logs(self):
        return os.path.join(self.data_dir, "logs", "gym_logs")

    async def test_the_log_is_written_to_a_file_the_ingest_is_then_given(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        update, _replied = web_app_update(data=self.LOG)
        await chat_bot.on_web_app_data(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(len(started), 1)
        chat_id, argv, quiet, source = started[0]
        self.assertEqual((chat_id, quiet, source), (42, False, "bot"))
        self.assertEqual(argv[:2], ["bot", "strength_ingest"])
        self.assertEqual(os.path.dirname(argv[2]), self.gym_logs())
        self.assertTrue(argv[2].endswith(".json"), argv[2])
        self.assertTrue(os.path.basename(argv[2]).startswith(clock.today_str()), argv[2])
        with open(argv[2], encoding="utf-8") as handle:
            self.assertEqual(handle.read(), self.LOG)

    async def test_a_log_pasted_in_the_chat_goes_to_the_ingest_too(self):
        """Telegram did not close the page, so the athlete copied the log and pasted it in
        the chat. It lands where a sent one does (DESIGN_gym_logger.md §6)."""
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        update, _replied = message_update(text=self.LOG)
        await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual([s[1][:2] for s in started], [["bot", "strength_ingest"]])
        with open(started[0][1][2], encoding="utf-8") as handle:
            self.assertEqual(handle.read(), self.LOG)

    async def test_an_unlisted_chat_is_refused_and_nothing_is_written(self):
        chat_bot = build_chat_bot(self, allowed=(42,))
        started = record_commands(self, chat_bot)
        update, replied = web_app_update(chat_id=99, data=self.LOG)
        await chat_bot.on_web_app_data(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(started, [])
        self.assertIn("Not authorized", replied[0][0])
        self.assertFalse(os.path.exists(self.gym_logs()))

    async def test_a_log_arriving_while_a_command_runs_is_told_to_wait(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        chat_bot.sessions[42] = runner.Session(42, _FakeProc(), "n0nce")
        update, replied = web_app_update(data=self.LOG)
        await chat_bot.on_web_app_data(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(started, [])
        self.assertEqual(replied[0][0], messages.BUSY_NOTICE)
        self.assertIsNotNone(replied[0][1]["reply_markup"])
        self.assertFalse(os.path.exists(self.gym_logs()))

    async def test_the_calendar_asks_for_a_day_and_writes_no_log(self):
        """Wednesday: the athlete taps Saturday in the calendar, then "💬 Full day in chat".
        The bot posts Saturday the way "📅 Today" writes a day
        (DESIGN_calendar_miniapp.md §6)."""
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        update, _replied = web_app_update(data='{"calendar_day": "2026-09-26"}')
        await chat_bot.on_web_app_data(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual([s[1] for s in started], [["workout", "show", "-d", "2026-09-26"]])
        self.assertFalse(os.path.exists(self.gym_logs()))

    async def test_calendar_signal_add_and_rm_dispatch_and_write_no_log(self):
        """DESIGN_calendar_signals.md §5.3: signal add/rm payloads dispatch straight to the
        CLI without writing a gym log."""
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        add_data = json.dumps({"calendar_signal": {
            "op": "add", "start": "2026-12-10", "end": "2026-12-12",
            "metric": "illness", "value": 38.5, "note": "sore throat",
        }})
        update, _replied = web_app_update(data=add_data)
        await chat_bot.on_web_app_data(update, SimpleNamespace(bot=chat_bot.bot))

        rm_data = json.dumps({"calendar_signal": {
            "op": "rm", "date": "2026-12-10", "metric": "alcohol",
        }})
        update, _replied = web_app_update(data=rm_data)
        await chat_bot.on_web_app_data(update, SimpleNamespace(bot=chat_bot.bot))

        self.assertEqual([s[1] for s in started], [
            ["signal", "add", "illness", "-d", "2026-12-10..2026-12-12",
             "--value=38.5", "--label=sore throat"],
            ["signal", "rm", "--metric=alcohol", "-d", "2026-12-10", "-y"],
        ])
        self.assertFalse(os.path.exists(self.gym_logs()))

    async def test_malformed_calendar_signal_replies_error_and_writes_no_log(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        bad_data = json.dumps({"calendar_signal": {
            "op": "add", "start": "2026-12-10", "end": "2026-12-08", "metric": "alcohol",
        }})
        update, replied = web_app_update(data=bad_data)
        with mock.patch.object(chat_bot, "_keyboard", return_value="fresh-keyboard"):
            await chat_bot.on_web_app_data(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(started, [])
        self.assertEqual(replied[0][0], "Could not read that signal — try again from the calendar.")
        self.assertEqual(replied[0][1]["reply_markup"], "fresh-keyboard")
        self.assertFalse(os.path.exists(self.gym_logs()))

    async def test_gym_import_dispatches_with_typing_and_writes_no_log(self):
        """DESIGN_gym_import.md §4.3: gym_import runs strength write pinned to the session's day."""
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        payload = json.dumps({"gym_import": {
            "d": "2026-12-12",
            "text": "  Goblet squat 3x10 @ 24 kg\nRow 3x10 @ 40 kg  ",
        }})
        update, _replied = web_app_update(data=payload)
        await chat_bot.on_web_app_data(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual([s[1] for s in started], [[
            "strength", "write", "-d", "2026-12-12", "--",
            "Goblet squat 3x10 @ 24 kg\nRow 3x10 @ 40 kg",
        ]])
        self.assertEqual(chat_bot.bot.actions, [(42, "typing")])
        self.assertFalse(os.path.exists(self.gym_logs()))

    async def test_malformed_gym_import_replies_error_and_writes_no_log(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        bad = json.dumps({"gym_import": {"d": "2026-12-12", "text": "   "}})
        update, replied = web_app_update(data=bad)
        with mock.patch.object(chat_bot, "_keyboard", return_value="fresh-keyboard"):
            await chat_bot.on_web_app_data(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(started, [])
        self.assertEqual(chat_bot.bot.actions, [])
        self.assertEqual(
            replied[0][0], "Could not read that workout — try again from the gym logger.",
        )
        self.assertEqual(replied[0][1]["reply_markup"], "fresh-keyboard")
        self.assertFalse(os.path.exists(self.gym_logs()))


class CallbackHandlerTest(unittest.IsolatedAsyncioTestCase):
    """What `on_callback` does with a tap on each of the four button namespaces."""

    async def test_an_unlisted_chat_taps_and_nothing_happens(self):
        """The tap, not the message, is the one that reaches a command: an offer row
        survives on the phone, so the allowlist has to be checked on this path too."""
        chat_bot = build_chat_bot(self, allowed=(42,))
        started = record_commands(self, chat_bot)
        chat_bot.ui_actions[99] = ("tok", [{"label": "x", "send": "status"}])
        query = _FakeQuery(keyboards.ui_callback_data("tok", "0"))
        await chat_bot.on_callback(callback_update(query, chat_id=99), None)
        self.assertEqual(started, [])
        self.assertEqual(chat_bot.bot.sent, [])
        self.assertEqual(query.markups, [])

    async def test_a_prompt_answer_resolves_the_future_the_command_is_parked_on(self):
        chat_bot = build_chat_bot(self)
        session = runner.Session(42, _FakeProc(), "n0nce")
        session.awaiting = {"id": "p1", "type": "confirm", "message": "Proceed?"}
        session.answer_future = asyncio.get_running_loop().create_future()
        chat_bot.sessions[42] = session
        query = _FakeQuery("n0nce:p1:y")
        await chat_bot.on_callback(callback_update(query), None)
        self.assertTrue(session.answer_future.result()["answer"])
        self.assertEqual(query.edited_text, "Proceed?\n\n→ Yes")

    async def test_a_choice_tap_answers_the_value_at_the_position_it_carries(self):
        """The button carries the position of the choice, and the command is answered the
        choice's value: here the key to store (DESIGN_exercise_table.md §7)."""
        chat_bot = build_chat_bot(self)
        session = runner.Session(42, _FakeProc(), "n0nce")
        session.awaiting = {
            "id": "p1", "type": "choose", "message": "Which exercise is “butterfly”?",
            "choices": [{"value": "FLYE/PEC_DECK", "label": "flye: pec deck"},
                        {"value": "none", "label": "none of these"}],
        }
        session.answer_future = asyncio.get_running_loop().create_future()
        chat_bot.sessions[42] = session
        # A position that names no choice answers nothing.
        await chat_bot.on_callback(callback_update(_FakeQuery("n0nce:p1:5")), None)
        self.assertFalse(session.answer_future.done())
        query = _FakeQuery("n0nce:p1:0")
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(session.answer_future.result()["answer"], "FLYE/PEC_DECK")
        self.assertEqual(query.edited_text,
                         "Which exercise is “butterfly”?\n\n→ flye: pec deck")

    async def test_a_tap_from_a_replaced_session_is_dropped_not_answered(self):
        chat_bot = build_chat_bot(self)
        session = runner.Session(42, _FakeProc(), "newer")
        session.awaiting = {"id": "p1", "type": "confirm"}
        session.answer_future = asyncio.get_running_loop().create_future()
        chat_bot.sessions[42] = session
        query = _FakeQuery("stale:p1:y")
        await chat_bot.on_callback(callback_update(query), None)
        self.assertFalse(session.answer_future.done())
        self.assertEqual(query.markups, [None])

    async def test_an_offer_tap_runs_its_utterance_through_the_normal_pipeline(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        buttons = [{"label": "Too tired", "send": "workout adapt -m 'too tired'"}]
        chat_bot.ui_actions[42] = ("tok", buttons)
        query = _FakeQuery(keyboards.ui_callback_data("tok", "0"))
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(
            started, [(42, ["workout", "adapt", "-m", "too tired"], False, "bot")]
        )
        self.assertNotIn(42, chat_bot.ui_actions)
        # A row under the briefing holds nothing else, so the message loses its keyboard.
        self.assertEqual(query.markups, [None])

    async def test_got_it_leaves_tell_me_more_under_its_message(self):
        """A page button stays under its message whatever is tapped beside it
        (DESIGN_short_messages.md §5)."""
        chat_bot = build_chat_bot(self)
        chat_bot.ui_actions[42] = ("tok", [{"label": "👍 Got it", "ack": "Nice"}])
        data = keyboards.ui_callback_data("tok", "0")
        url = "https://x/details.html#d=2026-10-20"
        markup = SimpleNamespace(inline_keyboard=[
            [SimpleNamespace(text="👍 Got it", callback_data=data)],
            [SimpleNamespace(text="🔎 Tell me more", web_app=SimpleNamespace(url=url))],
        ])
        query = _FakeQuery(data, text="🚴 Today: Intervals", markup=markup)
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(query.markups,
                         [[[("🔎 Tell me more", telegram_api.PAGE_CELL + url)]]])
        self.assertEqual(chat_bot.bot.texts(), ["Nice"])

    async def test_a_tap_on_a_row_a_newer_one_replaced_says_the_offer_expired(self):
        """§12.3: the message behind a retired offer was already consumed, so silence
        would lose it twice."""
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        chat_bot.ui_actions[42] = ("newer", [{"label": "x", "send": "status"}])
        query = _FakeQuery(keyboards.ui_callback_data("older", "0"))
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(started, [])
        self.assertEqual(chat_bot.bot.texts(), [keyboards.UI_STALE_TAP])
        self.assertEqual(query.markups, [None])

    async def test_a_queue_tap_runs_bot_queue_quietly_and_echoes_the_choice(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        data = keyboards.queue_callback_data(12, "a2")
        markup = SimpleNamespace(inline_keyboard=[[
            SimpleNamespace(text="Leg press", callback_data=data),
        ]])
        query = _FakeQuery(data, text="🙋 What was it?", markup=markup)
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(started, [(42, ["bot", "queue", "12", "a2"], True, "bot")])
        self.assertEqual(query.edited_text, "🙋 What was it?\n\n→ Leg press")

    async def test_a_tap_on_a_button_sent_before_the_line_runs_the_same_command(self):
        """Its fourth part, the start of its round, is read past
        (DESIGN_athlete_queue.md §13.7)."""
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        query = _FakeQuery("q:12:a2:r1789538400", text="🙋 What was it?")
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(started, [(42, ["bot", "queue", "12", "a2"], True, "bot")])

    async def test_not_now_swaps_in_the_two_later_choices_and_runs_nothing(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        query = _FakeQuery(keyboards.queue_callback_data(12, "n"), text="🙋 What was it?")
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(started, [])
        self.assertEqual(query.markups, [[
            [("⏰ In 1 hour", "q:12:h"), ("⏰ Ask me tomorrow", "q:12:t")],
        ]])

    def proposal_keyboard(self):
        """The morning's one keyboard: a proposal's two answers over the briefing's offer
        (DESIGN_waiting_proposal.md §5)."""
        answers = [("✅ Change it", keyboards.queue_callback_data(4, "a1")),
                   ("💪 Keep it as planned", keyboards.queue_callback_data(4, "a2"))]
        offer = [("😴 Feeling tired", keyboards.ui_callback_data("tok", "0")),
                 ("🕐 Can't today", keyboards.ui_callback_data("tok", "1"))]
        markup = SimpleNamespace(inline_keyboard=[
            [SimpleNamespace(text=label, callback_data=data) for label, data in row]
            for row in (answers, offer)
        ])
        return answers, markup

    async def test_a_queue_item_sent_with_an_offer_is_one_keyboard(self):
        chat_bot = build_chat_bot(self)
        offer = [{"label": "😴 Feeling tired", "send": "workout adapt -m tired"}]
        await chat_bot._send_queue_item(runner.Session(42, _FakeProc(), "n0nce"), {
            "id": 4, "text": "Shall I make these changes?",
            "buttons": [{"label": "✅ Change it", "action": "a1"}], "offer": offer,
        })
        token, live = chat_bot.ui_actions[42]
        self.assertEqual(live, offer)
        [(_chat, _text, sent)] = chat_bot.bot.sent
        self.assertEqual(sent["reply_markup"], [
            [("✅ Change it", "q:4:a1")],
            [("😴 Feeling tired", keyboards.ui_callback_data(token, "0"))],
        ])

    PAGE_URL = "https://x/details.html#p=4&k=secret&b=pages&f=1"

    async def test_tell_me_more_is_a_row_of_its_own_and_never_journalled(self):
        """DESIGN_short_messages.md §5: the button opens a page, is not the chat's live row,
        and its address, which holds the page key, reaches no journal line."""
        chat_bot = build_chat_bot(self)
        logged = []
        with mock.patch.object(chat_bot, "_log",
                               side_effect=lambda *args, **kwargs: logged.append(args)):
            await chat_bot._send_queue_item(runner.Session(42, _FakeProc(), "n0nce"), {
                "id": 4, "text": "Shall I make these changes?",
                "buttons": [{"label": "✅ Change it", "action": "a1"}],
                "page": {"label": "🔎 Tell me more", "url": self.PAGE_URL},
            })
        [(_chat, _text, sent)] = chat_bot.bot.sent
        self.assertEqual(sent["reply_markup"], [
            [("✅ Change it", "q:4:a1")],
            [("🔎 Tell me more", telegram_api.PAGE_CELL + self.PAGE_URL)],
        ])
        self.assertNotIn(42, chat_bot.ui_actions)
        self.assertNotIn("secret", repr(logged))

    async def test_tell_me_more_stays_after_the_answer(self):
        chat_bot = build_chat_bot(self)
        record_commands(self, chat_bot)
        data = keyboards.queue_callback_data(4, "a1")
        markup = SimpleNamespace(inline_keyboard=[
            [SimpleNamespace(text="✅ Change it", callback_data=data)],
            [SimpleNamespace(text="🔎 Tell me more", callback_data=None,
                             web_app=SimpleNamespace(url=self.PAGE_URL))],
        ])
        query = _FakeQuery(data, text="Shall I make these changes?", markup=markup)
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(query.edited_text, "Shall I make these changes?\n\n→ ✅ Change it")
        self.assertEqual(query.edited_markup,
                         [[("🔎 Tell me more", telegram_api.PAGE_CELL + self.PAGE_URL)]])

    async def test_an_offer_tapped_under_a_proposal_leaves_its_two_answers(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        chat_bot.ui_actions[42] = ("tok", [
            {"label": "😴 Feeling tired", "send": "workout adapt -m tired"},
            {"label": "🕐 Can't today", "menu": [{"label": "⏭️ Skip it", "send": "status"}]},
        ])
        answers, markup = self.proposal_keyboard()
        # "Can't today" swaps its choices in under the answers.
        query = _FakeQuery(keyboards.ui_callback_data("tok", "1"), markup=markup)
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(query.markups, [
            [answers, [("⏭️ Skip it", keyboards.ui_callback_data("tok", "1.0"))]],
        ])
        # "Feeling tired" runs, and the answers are what is left.
        query = _FakeQuery(keyboards.ui_callback_data("tok", "0"), markup=markup)
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(query.markups, [[answers]])
        self.assertEqual(started, [(42, ["workout", "adapt", "-m", "tired"], False, "bot")])

    async def test_an_expired_offer_under_a_proposal_leaves_its_two_answers(self):
        """After a bot restart the offer is forgotten, and the proposal still answers."""
        chat_bot = build_chat_bot(self)
        answers, markup = self.proposal_keyboard()
        query = _FakeQuery(keyboards.ui_callback_data("tok", "0"), markup=markup)
        await chat_bot.on_callback(callback_update(query), None)
        self.assertEqual(query.markups, [[answers]])
        self.assertEqual(chat_bot.bot.texts(), [keyboards.UI_STALE_TAP])


class SchedulerDriverTest(unittest.IsolatedAsyncioTestCase):
    """What the scheduler's callbacks do once `ChatBot` supplies them."""

    async def test_a_scheduled_run_goes_to_the_push_chat_and_says_it_is_a_push(self):
        chat_bot = build_chat_bot(self, allowed=(77,))
        started = record_commands(self, chat_bot)
        await chat_bot._run_scheduled(["bot", "morning"], False)
        self.assertEqual(started, [(77, ["bot", "morning"], True, "push")])

    async def test_changes_waiting_are_told_before_the_athletes_own_message(self):
        """DESIGN_change_heads_up.md §4: whatever the hour, and however young the change."""
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        with mock.patch.object(scheduler.heads_up, "waiting", return_value=True):
            await chat_bot._tell_changes_first(42)
        self.assertEqual(started, [(42, ["bot", "changes"], True, "push")])

    async def test_a_chat_that_is_not_the_push_chat_is_told_nothing(self):
        chat_bot = build_chat_bot(self, allowed=(77,))
        started = record_commands(self, chat_bot)
        with mock.patch.object(scheduler.heads_up, "waiting", return_value=True):
            await chat_bot._tell_changes_first(42)
        self.assertEqual(started, [])
        self.assertIsNone(chat_bot.last_input_at)

    async def test_the_athletes_own_input_is_noted_for_the_wakes_that_follow(self):
        """A wake past the evening sends from the queue only while the athlete is in the
        chat (DESIGN_athlete_queue.md §13.5 choice 7). A busy chat counts too."""
        chat_bot = build_chat_bot(self)
        record_commands(self, chat_bot)
        self.assertIsNone(chat_bot.last_input_at)
        chat_bot.sessions[42] = runner.Session(42, _FakeProc(), "n0nce")
        await chat_bot._tell_changes_first(42)
        noted = chat_bot.last_input_at
        self.assertIsNotNone(noted.tzinfo)
        seen = []

        async def wake(_last_run, _busy, _run, _reflect, last_input, _poll, _backup):
            seen.append(last_input)
            raise asyncio.CancelledError

        with mock.patch.object(scheduler, "scheduler_wake", wake):
            with self.assertRaises(asyncio.CancelledError):
                await chat_bot._push_loop()
        self.assertEqual(seen, [noted])

    async def test_a_failing_garmin_check_is_journalled_once_until_it_recovers(self):
        chat_bot = build_chat_bot(self)
        codes = iter([0, 1, 1, 1, 0, 1])

        async def run(argv):
            return next(codes), "Garmin is down"

        with mock.patch.object(chat_bot, "_run_outside_chat", run), \
                mock.patch.object(scheduler.journal, "record") as record:
            for _ in range(6):
                await chat_bot._garmin_check_outside_chat()
        self.assertEqual(record.call_count, 2)

    async def test_a_busy_chat_keeps_its_place_in_the_queue(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        chat_bot.sessions[42] = runner.Session(42, _FakeProc(), "n0nce")
        with mock.patch.object(scheduler.heads_up, "waiting", return_value=True):
            await chat_bot._tell_changes_first(42)
        self.assertEqual(started, [])


class TypedSessionHandlerTest(unittest.IsolatedAsyncioTestCase):
    """Non-slash messages with 3+ set counts bypass the router (DESIGN_typed_strength_session.md
    §6)."""

    PASTE = "Today: belt squat 3x5 @ 140. Bench 4x7 @ 65. Row 4x6."

    async def test_three_set_counts_go_to_strength_write_and_consume_armed_tap(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        chat_bot.armed[42] = 999999999.0
        order = []

        async def tell_first(chat_id):
            order.append("heads_up")

        with mock.patch.object(chat_bot, "_tell_changes_first", side_effect=tell_first), \
                mock.patch.object(chat_bot, "_route_intent") as route:
            update, _ = message_update(text=self.PASTE)
            await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        route.assert_not_called()
        self.assertEqual(order, ["heads_up"])
        self.assertNotIn(42, chat_bot.armed)
        self.assertEqual(started[0][1], ["strength", "write", "--", self.PASTE])

    async def test_slash_command_with_set_counts_stays_a_command(self):
        chat_bot = build_chat_bot(self)
        started = record_commands(self, chat_bot)
        with mock.patch.object(chat_bot, "_tell_changes_first", mock.AsyncMock()):
            update, _ = message_update(text="/workout tweak '3x5 4x6 3x8'")
            await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        self.assertEqual(started[0][1], ["workout", "tweak", "3x5 4x6 3x8"])

    async def test_two_set_counts_still_go_to_router(self):
        chat_bot = build_chat_bot(self)
        record_commands(self, chat_bot)
        with mock.patch.object(chat_bot, "_tell_changes_first", mock.AsyncMock()), \
                mock.patch.object(
                    chat_bot, "_route_intent", mock.AsyncMock(return_value={"intent": "unclear"})
                ) as route:
            update, _ = message_update(text="squat 3x5 and bench 4x7")
            await chat_bot.on_message(update, SimpleNamespace(bot=chat_bot.bot))
        route.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
