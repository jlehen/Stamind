"""The Telegram front-end's pure modules: what a message means, what the bot draws,
and when the scheduler fires. None of it needs the telegram library.

`tests/test_chat_process.py` covers the process that uses them — `ChatBot`, its
handlers, and the state they share."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stamind.chat import keyboards, replies, routing, scheduler


class ParseMessageTest(unittest.TestCase):
    def test_strips_leading_slash(self):
        self.assertEqual(routing.parse_message_to_argv("/status"), ["status"])

    def test_plain_text_is_a_command_too(self):
        self.assertEqual(routing.parse_message_to_argv("status"), ["status"])

    def test_subcommand_and_flags(self):
        self.assertEqual(
            routing.parse_message_to_argv("/workout list -d 1w"),
            ["workout", "list", "-d", "1w"],
        )

    def test_quoted_argument_kept_whole(self):
        self.assertEqual(
            routing.parse_message_to_argv('/workout adapt -m "tired today"'),
            ["workout", "adapt", "-m", "tired today"],
        )

    def test_strips_matching_bot_username_suffix(self):
        self.assertEqual(
            routing.parse_message_to_argv("/status@StamindBot", bot_username="StamindBot"),
            ["status"],
        )

    def test_strips_bot_suffix_when_username_unknown(self):
        self.assertEqual(routing.parse_message_to_argv("/status@SomeBot"), ["status"])

    def test_help_alone_maps_to_help_command(self):
        self.assertEqual(routing.parse_message_to_argv("/help"), ["help"])

    def test_help_with_command_maps_to_command_help(self):
        self.assertEqual(routing.parse_message_to_argv("help workout"), ["workout", "--help"])

    def test_blank_returns_none(self):
        self.assertIsNone(routing.parse_message_to_argv("   "))
        self.assertIsNone(routing.parse_message_to_argv("/"))

    def test_unbalanced_quotes_raise(self):
        with self.assertRaises(ValueError):
            routing.parse_message_to_argv('/workout adapt -m "oops')


class PromptProtocolTest(unittest.TestCase):
    """How a SM-PROMPT request becomes Telegram buttons, and a tap becomes an answer.

    The frame it arrives in is tested in test_sentinels.py, with the writer beside it.
    """

    def test_confirm_buttons_yes_no(self):
        rows = keyboards.prompt_buttons({"id": "p1", "type": "confirm"}, "ab12")
        labels = [label for row in rows for label, _ in row]
        datas = [data for row in rows for _, data in row]
        self.assertIn("✅ Yes", labels)
        self.assertEqual(datas, ["ab12:p1:y", "ab12:p1:n"])

    def test_danger_confirm_uses_warning_label(self):
        rows = keyboards.prompt_buttons({"id": "p1", "type": "confirm", "danger": True}, "ab12")
        self.assertEqual(rows[0][0][0], "⚠️ Confirm")

    def test_choose_buttons_one_per_choice(self):
        req = {"id": "p2", "type": "choose",
               "choices": [{"value": "demote", "label": "Demote"},
                           {"value": "keep", "label": "Keep"}]}
        rows = keyboards.prompt_buttons(req, "n0nce")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], ("Demote", "n0nce:p2:0"))
        self.assertEqual(rows[1][0], ("Keep", "n0nce:p2:1"))

    def test_a_choice_button_carries_its_position_and_fits_telegrams_64_bytes(self):
        """A choice's value can be an exercise's key, and 65 Garmin names are too long for a
        button. The position is not (DESIGN_exercise_table.md §7)."""
        key = "SQUAT/PILATES_PLIE_SQUATS_PARALLEL_TURNED_OUT_FLAT_AND_HEELS"
        self.assertGreater(len(f"a1b2c3d4:p12:{key}".encode("utf-8")), 64)
        req = {"id": "p12", "type": "choose",
               "choices": [{"value": key, "label": "squat: pilates plie squats"},
                           {"value": "none", "label": "none of these"}]}
        rows = keyboards.prompt_buttons(req, "a1b2c3d4")
        for [(_label, data)] in rows:
            self.assertLessEqual(len(data.encode("utf-8")), 64)
        _nonce, _pid, answer = keyboards.decode_callback(rows[0][0][1])
        self.assertEqual(keyboards.tapped_choice(req, answer)["value"], key)

    def test_a_position_that_names_no_choice_is_no_choice(self):
        req = {"id": "p2", "type": "choose", "choices": [{"value": "keep", "label": "Keep"}]}
        for answer in ("1", "-1", "keep", ""):
            self.assertIsNone(keyboards.tapped_choice(req, answer), answer)

    def test_text_prompt_has_no_buttons(self):
        self.assertEqual(keyboards.prompt_buttons({"id": "p3", "type": "text"}, "n"), [])

    def test_callback_roundtrips_through_buttons(self):
        rows = keyboards.prompt_buttons({"id": "p1", "type": "confirm"}, "ab12")
        _, data = rows[0][0]
        self.assertEqual(keyboards.decode_callback(data), ("ab12", "p1", "y"))

    def test_decode_callback_rejects_malformed(self):
        self.assertIsNone(keyboards.decode_callback("only:two"))

    def test_format_prompt_message_strips_ansi(self):
        msg = replies.format_prompt_message({"message": "\033[33mProceed?\033[0m"})
        self.assertEqual(msg, "Proceed?")


class MenuCommandsTest(unittest.TestCase):
    def test_simple_menu_keeps_cancel_reachable(self):
        names = [name for name, _ in keyboards.SIMPLE_MENU_COMMANDS]
        self.assertIn("cancel", names)


class SimpleKeyboardTest(unittest.TestCase):
    """The §5.1 reply keyboard: labels map onto a fixed argv table, nothing else."""

    def test_labels_map_to_fixed_argv(self):
        self.assertEqual(
            keyboards.keyboard_action("📅 Today"),
            ("run", ["bot", "today"]),
        )
        self.assertIsNone(keyboards.keyboard_action("🗓 My week"))
        self.assertIsNone(keyboards.keyboard_action("🎯 Goals"))
        self.assertIsNone(keyboards.keyboard_action("🧭 My plan"))
        self.assertEqual(
            keyboards.keyboard_action("📈 Progress"), ("run", ["progress", "--chart"])
        )

    def test_capture_button_arms_instead_of_running(self):
        self.assertEqual(keyboards.keyboard_action("💬 Talk to me"), ("capture", None))
        self.assertEqual(keyboards.keyboard_action("💬 Talk"), ("capture", None))

    def test_welcome_names_every_keyboard_label(self):
        """The welcome teaches the keyboard, so a relabelled button cannot drift out of it
        (§5.1): its lines name the buttons of the keyboard with its pages, in its order
        (DESIGN_calendar_week_sheet.md §4)."""
        rows = keyboards.simple_keyboard_rows(
            calendar=(keyboards.CALENDAR_LABEL, "u"), plan=(keyboards.PLAN_LABEL, "u"),
        )
        labels = [cell[0] if isinstance(cell, tuple) else cell for row in rows for cell in row]
        buttons = keyboards.SIMPLE_WELCOME.split("Use the buttons below:\n")[1].split("\n\n")[0]
        self.assertEqual([line.split(" — ")[0] for line in buttons.splitlines()], labels)
        self.assertTrue(
            keyboards.SIMPLE_WELCOME.endswith("Or just write to me in your own words.")
        )
        self.assertNotIn("it's the same thing", keyboards.SIMPLE_WELCOME)

    def test_published_welcome_and_replies_match_the_published_keyboard(self):
        """DESIGN_page_navigation.md §3.6: published welcome/help name every published
        keyboard label in order, and published page replies name the compact icon buttons."""
        rows = keyboards.simple_keyboard_rows(
            calendar=(keyboards.CALENDAR_LABEL, "u"),
            plan=(keyboards.PUBLISHED_PLAN_LABEL, "u"),
            progress=(keyboards.PUBLISHED_PROGRESS_LABEL, "u"),
            published=True,
        )
        labels = [cell[0] if isinstance(cell, tuple) else cell for row in rows for cell in row]
        self.assertEqual(labels, [
            keyboards.CALENDAR_LABEL,
            "📅 Today",
            keyboards.PUBLISHED_TALK_LABEL,
            keyboards.PUBLISHED_PLAN_LABEL,
            keyboards.PUBLISHED_PROGRESS_LABEL,
        ])
        buttons = (
            keyboards.PUBLISHED_SIMPLE_WELCOME
            .split("Use the buttons below:\n")[1]
            .split("\n\n")[0]
        )
        self.assertEqual([line.split(" — ")[0] for line in buttons.splitlines()], labels)
        self.assertTrue(
            keyboards.PUBLISHED_SIMPLE_HELP.startswith(keyboards.PUBLISHED_SIMPLE_WELCOME)
        )
        self.assertEqual(
            set(routing.PUBLISHED_PAGE_REPLIES),
            {"show_progress", "show_plan", "show_goals"},
        )
        self.assertIn(
            f"{keyboards.PUBLISHED_PROGRESS_LABEL} below",
            routing.PUBLISHED_PAGE_REPLIES["show_progress"],
        )
        for intent in ("show_plan", "show_goals"):
            self.assertIn(
                f"{keyboards.PUBLISHED_PLAN_LABEL} below",
                routing.PUBLISHED_PAGE_REPLIES[intent],
                intent,
            )
        for intent, reply in routing.PUBLISHED_PAGE_REPLIES.items():
            self.assertNotIn(keyboards.PLAN_LABEL, reply, intent)
            self.assertNotIn(keyboards.PROGRESS_LABEL, reply, intent)

    def test_non_label_text_is_not_a_button(self):
        self.assertIsNone(keyboards.keyboard_action("show me my week"))
        self.assertIsNone(keyboards.keyboard_action(""))

    def test_surrounding_whitespace_is_tolerated(self):
        self.assertEqual(
            keyboards.keyboard_action("  📅 Today  "),
            ("run", ["bot", "today"]),
        )

    def test_returned_argv_is_a_copy(self):
        kind, argv = keyboards.keyboard_action("📅 Today")
        argv.append("--verbose")
        self.assertEqual(
            keyboards.keyboard_action("📅 Today"),
            ("run", ["bot", "today"]),
        )


class GymButtonTest(unittest.TestCase):
    """Which session the gym button carries, and what it says (DESIGN_gym_logger.md §6).

    The week here is the design's: Tuesday 2026-09-22 is "today", and the gym day two
    days out is Thursday 2026-09-24."""

    TUESDAY = "2026-09-22"
    THURSDAY = "2026-09-24"

    def session(self, day, prescribed=True, sport="strength_training"):
        sets = [{"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6}]
        return {"date": day, "sport_type": sport, "title": "Gym: lower body strength",
                "prescribed_sets": sets if prescribed else []}

    def test_today_is_offered_over_a_later_gym_day(self):
        today = self.session(self.TUESDAY)
        found = keyboards.gym_button([self.session(self.THURSDAY), today], self.TUESDAY)
        self.assertEqual(found, ("🏋️ Log today's gym", today))

    def test_the_next_gym_day_is_named_by_its_weekday(self):
        thursday = self.session(self.THURSDAY)
        found = keyboards.gym_button([thursday], self.TUESDAY)
        self.assertEqual(found, ("🏋️ Log Thursday's gym", thursday))

    def test_a_session_past_the_window_is_not_offered(self):
        """Today plus six days: the seventh waits for tomorrow's keyboard."""
        self.assertIsNotNone(keyboards.gym_button([self.session("2026-09-28")], self.TUESDAY))
        self.assertIsNone(keyboards.gym_button([self.session("2026-09-29")], self.TUESDAY))

    def test_yesterdays_gym_day_is_gone(self):
        self.assertIsNone(keyboards.gym_button([self.session("2026-09-21")], self.TUESDAY))

    def test_a_session_with_no_prescribed_sets_has_nothing_to_log(self):
        session = self.session(self.THURSDAY, prescribed=False)
        self.assertIsNone(keyboards.gym_button([session], self.TUESDAY))

    def test_another_sport_is_not_a_gym_day(self):
        session = self.session(self.THURSDAY, sport="cycling")
        self.assertIsNone(keyboards.gym_button([session], self.TUESDAY))

    def test_an_alias_spelling_still_reads_as_strength(self):
        """Older rows spell the sport `strength`; `canonical_sport` is what reconciles
        the two spellings everywhere else."""
        session = self.session(self.THURSDAY, sport="strength")
        self.assertIsNotNone(keyboards.gym_button([session], self.TUESDAY))

    def test_the_gym_row_sits_above_the_companion_labels(self):
        plain = keyboards.simple_keyboard_rows()
        withgym = keyboards.simple_keyboard_rows(("🏋️ Log today's gym", "https://x/#s=e30"))
        self.assertEqual(withgym[0], [("🏋️ Log today's gym", "https://x/#s=e30")])
        self.assertEqual(withgym[1:], plain)
        self.assertEqual(plain, [["📅 Today", "📈 Progress"], ["💬 Talk to me"]])

    def test_the_two_pages_take_the_places_of_my_week_goals_and_my_plan(self):
        """DESIGN_calendar_miniapp.md §6, §3.7: the calendar's (label, url) cell sits
        beside "📅 Today" where "🗓 My week" was, and the "Goals & plan" cell after
        "📈 Progress", where "🎯 Goals" and "🧭 My plan" were. "✅ Done lately" left for the
        calendar's week sheet (DESIGN_calendar_week_sheet.md §4)."""
        calendar = (keyboards.CALENDAR_LABEL, "https://x/calendar.html#c=eJw")
        plan = (keyboards.PLAN_LABEL, "https://x/plan.html#c=eJw")
        gym = ("🏋️ Log today's gym", "https://x/#s=e30")
        rows = keyboards.simple_keyboard_rows(gym, calendar, plan)
        self.assertEqual(rows, [
            [gym],
            ["📅 Today", calendar],
            ["📈 Progress", plan],
            ["💬 Talk to me"],
        ])
        labels = [label for label, _ in keyboards.SIMPLE_KEYBOARD]
        for gone in ("🗓 My week", "🎯 Goals", "🧭 My plan", "✅ Done lately"):
            self.assertNotIn(gone, labels)
        self.assertIsNone(keyboards.keyboard_action(keyboards.CALENDAR_LABEL))
        self.assertIsNone(keyboards.keyboard_action(keyboards.PLAN_LABEL))

    def test_progress_stays_a_command_unpublished_and_uses_compact_rows_when_published(self):
        """DESIGN_progress_page.md §5, DESIGN_page_navigation.md §3.6: unpublished keeps the
        command button; published puts Gym + Calendar on row 1 and Today, Talk, 🎯, 📈 on row 2."""
        self.assertEqual(keyboards.simple_keyboard_rows()[0], ["📅 Today", "📈 Progress"])
        self.assertEqual(
            keyboards.keyboard_action(keyboards.PROGRESS_LABEL), ("run", ["progress", "--chart"])
        )
        self.assertIn("📈 Progress — how your weeks and mesocycles went",
                      keyboards.SIMPLE_WELCOME)
        cal = (keyboards.CALENDAR_LABEL, "https://x/calendar.html#c=eJw")
        plan = (keyboards.PUBLISHED_PLAN_LABEL, "https://x/plan.html#k=1")
        prog = (keyboards.PUBLISHED_PROGRESS_LABEL, "https://x/progress.html#k=1")
        gym = ("🏋️ Log today's gym", "https://x/#z=e30")
        self.assertEqual(
            keyboards.simple_keyboard_rows(
                gym=gym, calendar=cal, plan=plan, progress=prog, published=True,
            ),
            [[gym, cal], ["📅 Today", keyboards.PUBLISHED_TALK_LABEL, plan, prog]],
        )
        self.assertEqual(
            keyboards.simple_keyboard_rows(
                calendar=cal, plan=plan, progress=prog, published=True,
            ),
            [[cal], ["📅 Today", keyboards.PUBLISHED_TALK_LABEL, plan, prog]],
        )

    def test_the_gym_label_is_not_a_command(self):
        """Tapping it opens the page and sends no text, so nothing here should ever see
        it; if Telegram ever did deliver it as text, it must not run anything."""
        for label in ("🏋️ Log today's gym", "🏋️ Log Thursday's gym"):
            self.assertIsNone(keyboards.keyboard_action(label), label)


class TwoLanesTest(unittest.TestCase):
    """The two lanes are taught, not discovered (§12.3). The surface has exactly two
    teachers — the help card and the per-message router echoes — and neither may promise
    a verbatim delivery that no tap performs."""

    def test_the_help_card_names_both_lanes(self):
        card = keyboards.SIMPLE_HELP
        self.assertIn("ask you first", card)             # the recording lane
        self.assertIn("in your own words", card)         # the coach lane
        self.assertIn("your coach", card)                # named as the app, per §5

    def test_the_echoes_say_which_inbox_took_the_message(self):
        self.assertNotEqual(
            routing.ROUTER_ECHO["add_constraint"], routing.ROUTER_ECHO["coach_message"]
        )
        self.assertIn("noting", routing.ROUTER_ECHO["add_constraint"])
        self.assertIn("passing that on", routing.ROUTER_ECHO["coach_message"])

    def test_the_rescue_echo_belongs_to_the_recording_lane(self):
        """The §5.2 window sends unroutable text to `bot capture note`, so its echo must
        not claim the coach heard the words as written."""
        self.assertIn("noting", routing.CAPTURE_RESCUE_ECHO)
        self.assertNotIn("as written", routing.CAPTURE_RESCUE_ECHO)

    def test_a_retired_row_says_so_rather_than_vanishing(self):
        """One live row per chat: the message behind a retired offer was already
        consumed by the capture, so silence there loses it twice (§12.3)."""
        self.assertIn("expired", keyboards.UI_STALE_TAP)
        self.assertIn("send it again", keyboards.UI_STALE_TAP)


class GuardrailTest(unittest.TestCase):
    """§7/§12.9: buttons and router intents reach read-only views, `adapt -m`, the two
    companion pickers (whose leaves offer single-ID `constraint rm` / `goal rm` — pinned
    in tests/test_cli_bot.py) and the capture command, which asks before it writes.
    Nothing plan-shaping, expensive or irreversible is reachable without typing. `bot
    today` may send the morning message, which goes out once a day whoever starts it
    (DESIGN_morning_waits_for_night.md §5)."""

    ALLOWED_PREFIXES = {
        ("workout", "list"), ("progress", "--chart"),
        ("bot", "constraints"), ("bot", "goals"), ("bot", "capture"), ("bot", "today"),
    }

    def test_capture_intents_reach_only_the_capture_command(self):
        for intent, captured_as in routing.ROUTER_CAPTURE_INTENTS.items():
            argv = ["bot", "capture", captured_as, "some message"]
            self.assertIn(tuple(argv[:2]), self.ALLOWED_PREFIXES, intent)

    def test_keyboard_argv_stays_read_only(self):
        for label, argv in keyboards.SIMPLE_KEYBOARD:
            if argv is None:
                continue
            self.assertIn(tuple(argv[:2]), self.ALLOWED_PREFIXES, label)

    def test_router_argv_stays_read_only(self):
        for intent, argv in routing.ROUTER_INTENT_ARGV.items():
            self.assertIn(tuple(argv[:2]), self.ALLOWED_PREFIXES, intent)

    def test_morning_button_utterances_reach_only_adapt_m(self):
        from stamind.cli.bot.morning import SESSION_BUTTONS

        def leaves(buttons):
            for b in buttons:
                if b.get("menu"):
                    yield from leaves(b["menu"])
                else:
                    yield b

        sends = [b["send"] for b in leaves(SESSION_BUTTONS) if b.get("send")]
        self.assertTrue(sends)
        for utterance in sends:
            argv = routing.parse_message_to_argv(utterance)
            self.assertEqual(argv[:2], ["workout", "adapt"], utterance)
            self.assertIn("-m", argv)
            self.assertNotIn("-y", argv)


class RouterTablesTest(unittest.TestCase):
    """`stamind/chat/routing.py` holds both halves: the names the model may pick, and
    what each name runs. They have to agree name for name, so this pins the one file
    against itself (§5.3, reshaped by the writes pass §12.10)."""

    # The two note intents share one inbox. They run the same argv and differ only in
    # the echo, so a misroute between them changes what the athlete is told the coach
    # heard, never what is stored (§12.3).
    NOTE_INTENTS = {"add_constraint", "add_signal"}
    # Intents the bot answers itself; `answer` runs what `bot route` names beside it.
    SPECIAL = {"help", "unclear", "answer"}

    def test_every_cli_intent_lands_somewhere_in_the_bot(self):
        for intent in routing.ROUTER_INTENTS:
            self.assertTrue(
                intent in routing.ROUTER_INTENT_ARGV
                or intent in routing.ROUTER_PAGE_REPLIES
                or intent in routing.ROUTER_CAPTURE_INTENTS
                or intent in routing.ROUTER_MESSAGE_ARGV
                or intent in self.SPECIAL, intent
            )

    def test_bot_tables_name_no_unknown_intent(self):
        for intent in (list(routing.ROUTER_INTENT_ARGV) + list(routing.ROUTER_PAGE_REPLIES)
                       + list(routing.ROUTER_ECHO) + list(routing.ROUTER_CAPTURE_INTENTS)
                       + list(routing.ROUTER_MESSAGE_ARGV)):
            self.assertIn(intent, routing.ROUTER_INTENTS)

    def test_page_reply_intents_point_to_keyboard_pages_and_run_nothing(self):
        self.assertEqual(
            set(routing.ROUTER_PAGE_REPLIES),
            {"show_week", "show_done", "show_plan", "show_goals"},
        )
        for intent, reply in routing.ROUTER_PAGE_REPLIES.items():
            self.assertIn(intent, routing.ROUTER_INTENTS, intent)
            self.assertNotIn(intent, routing.ROUTER_INTENT_ARGV, intent)
            self.assertNotIn(intent, routing.ROUTER_CAPTURE_INTENTS, intent)
            self.assertNotIn(intent, routing.ROUTER_MESSAGE_ARGV, intent)
            self.assertNotIn(intent, routing.ROUTER_ECHO, intent)
            self.assertTrue(
                keyboards.CALENDAR_LABEL in reply or keyboards.PLAN_LABEL in reply, intent
            )

    def test_every_capture_intent_reaches_the_capture_command(self):
        from stamind.cli.bot.capture import CAPTURE_INTENTS
        for intent, captured_as in routing.ROUTER_CAPTURE_INTENTS.items():
            self.assertIn(intent, routing.ROUTER_INTENTS, intent)
            self.assertIn(captured_as, CAPTURE_INTENTS, intent)
            # A capture carries the message, so it can own no fixed argv (§12.2).
            self.assertNotIn(intent, routing.ROUTER_INTENT_ARGV, intent)
            self.assertIn(intent, routing.ROUTER_ECHO, intent)

    def test_note_intents_share_one_inbox_and_differ_only_in_the_echo(self):
        landings = {routing.ROUTER_CAPTURE_INTENTS[i] for i in self.NOTE_INTENTS}
        self.assertEqual(landings, {"note"})
        echoes = [routing.ROUTER_ECHO[i] for i in self.NOTE_INTENTS]
        self.assertEqual(len(set(echoes)), len(echoes))

    def test_the_two_coach_lanes_carry_the_words_to_different_commands(self):
        """State goes to the coach verbatim, records go to capture, which transcribes
        (§12.3). How the athlete is goes to `workout adapt`; a change they decided goes to
        `workout tweak` (DESIGN_workout_tweak.md §3.4). Both carry the text, so neither
        owns a fixed argv."""
        self.assertEqual(
            routing.ROUTER_MESSAGE_ARGV["coach_message"], ["workout", "adapt", "-m"]
        )
        self.assertEqual(routing.ROUTER_MESSAGE_ARGV["tweak_session"], ["workout", "tweak"])
        for intent in routing.ROUTER_MESSAGE_ARGV:
            self.assertNotIn(intent, routing.ROUTER_INTENT_ARGV, intent)
            self.assertNotIn(intent, routing.ROUTER_CAPTURE_INTENTS, intent)
            self.assertIn(intent, routing.ROUTER_ECHO, intent)


class UiCallbackTest(unittest.TestCase):
    def test_roundtrips(self):
        data = keyboards.ui_callback_data("abc123", "2.1")
        self.assertEqual(keyboards.decode_ui_callback(data), ("abc123", "2.1"))

    def test_rejects_malformed_and_foreign_namespaces(self):
        self.assertIsNone(keyboards.decode_ui_callback("nonce:p1:y"))
        self.assertIsNone(keyboards.decode_ui_callback("ui:onlytoken"))
        self.assertIsNone(keyboards.decode_ui_callback(""))
        self.assertIsNone(keyboards.decode_ui_callback("ui::2"))

    def test_resolves_top_level_and_menu_paths(self):
        buttons = [
            {"label": "A", "ack": "ok"},
            {"label": "B", "menu": [{"label": "B1", "send": "status"}]},
        ]
        self.assertEqual(keyboards.resolve_ui_action(buttons, "0")["label"], "A")
        self.assertEqual(keyboards.resolve_ui_action(buttons, "1.0")["label"], "B1")

    def test_unresolvable_paths_return_none(self):
        buttons = [{"label": "A"}]
        self.assertIsNone(keyboards.resolve_ui_action(buttons, "5"))
        self.assertIsNone(keyboards.resolve_ui_action(buttons, "0.0"))
        self.assertIsNone(keyboards.resolve_ui_action(buttons, "0.0.0"))
        self.assertIsNone(keyboards.resolve_ui_action(buttons, "x"))

    def test_morning_buttons_fit_telegrams_64_byte_callback_cap(self):
        from stamind.cli.bot.morning import GOT_IT_BUTTON, SESSION_BUTTONS
        buttons = [GOT_IT_BUTTON] + SESSION_BUTTONS
        token = "aabbcc"  # secrets.token_hex(3) width
        rows = keyboards.ui_button_rows(buttons, token)
        for i, button in enumerate(buttons):
            for menu_row in keyboards.ui_menu_rows(button.get("menu") or [], token, str(i)):
                rows.append(menu_row)
        for row in rows:
            for _label, data in row:
                self.assertLessEqual(len(data.encode()), 64, data)

    def test_top_level_renders_one_row_menu_one_per_line(self):
        buttons = [{"label": "A"}, {"label": "B"}, {"label": "C"}]
        self.assertEqual(len(keyboards.ui_button_rows(buttons, "t")), 1)
        self.assertEqual(len(keyboards.ui_menu_rows(buttons, "t", "2")), 3)

    def test_a_fourth_button_wraps_and_keeps_its_flat_position(self):
        """The morning push gains one when the schedule is running out
        (DESIGN_runway_nudge.md §6); four across would shrink all four past reading."""
        buttons = [{"label": c} for c in "ABCD"]
        rows = keyboards.ui_button_rows(buttons, "t")
        self.assertEqual([len(r) for r in rows], [3, 1])
        self.assertEqual(rows[1][0][1], keyboards.ui_callback_data("t", "3"))


class PushScheduleTest(unittest.TestCase):
    """`next_push_delay` — the §4.3 send/catch-up window arithmetic."""

    def _at(self, hour, minute=0):
        import datetime as dt
        return dt.datetime(2026, 8, 25, hour, minute)

    def test_before_the_window_waits_for_morning(self):
        self.assertEqual(scheduler.next_push_delay(self._at(6), "08:00", "15:00"), 7200.0)

    def test_inside_the_window_fires_now(self):
        self.assertEqual(scheduler.next_push_delay(self._at(8), "08:00", "15:00"), 0.0)
        self.assertEqual(scheduler.next_push_delay(self._at(14, 59), "08:00", "15:00"), 0.0)

    def test_past_the_deadline_skips_to_tomorrow(self):
        delay = scheduler.next_push_delay(self._at(16), "08:00", "15:00")
        self.assertEqual(delay, 16 * 3600.0)  # 16:00 → 08:00 next day

    def test_unparseable_times_fall_back_to_defaults(self):
        self.assertEqual(scheduler.next_push_delay(self._at(9), "morning!", "nope"), 0.0)
        self.assertEqual(scheduler.next_push_delay(self._at(6), "25:99", ""), 7200.0)

    def test_deadline_before_morning_means_no_catchup(self):
        delay = scheduler.next_push_delay(self._at(9), "08:00", "07:00")
        self.assertGreater(delay, 0)  # window already closed for the day


class SchedulerWakeTest(unittest.IsolatedAsyncioTestCase):
    """One wake of the scheduler: the changes to the week, the nightly reflect, then the
    push, or else the next item of the athlete queue (DESIGN_athlete_queue.md §13.2,
    DESIGN_learning_doubt_nudge.md §3.1)."""

    def setUp(self):
        import datetime as dt
        self.now = dt.datetime(2026, 9, 16, 8, 0).astimezone()  # a Wednesday
        patches = [
            mock.patch.object(scheduler, "athlete_now", side_effect=lambda: self.now),
            mock.patch.object(scheduler, "forget_timezone"),
            mock.patch.object(scheduler.settings, "morning_time", return_value="08:00"),
            mock.patch.object(scheduler.settings, "morning_deadline", return_value="15:00"),
            mock.patch.object(scheduler.settings, "evening_time", return_value="21:00"),
            mock.patch.object(scheduler.settings, "adapt_first", return_value=True),
            mock.patch.object(scheduler.settings, "earliest_morning", return_value=None),
            mock.patch.dict(scheduler.config.data, {"garmin": {"poll_minutes": 15}, "google": {}}),
            mock.patch.object(scheduler.settings, "push_enabled", return_value=True),
            mock.patch.object(scheduler.athlete_queue, "next_due", return_value=True),
            mock.patch.object(scheduler.heads_up, "changes_due", return_value=False),
            # The marker `bot morning` writes once the message has gone out.
            mock.patch.object(
                scheduler.morning_message, "sent_on", side_effect=lambda day: day in self.sent
            ),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.ran = []
        self.reflects = []
        self.last_run = {}
        self.sent = set()
        # Whether the next `bot morning` sends, or waits for the night.
        self.night_in = True

    async def run_command(self, argv, wait):
        self.ran.append((argv, wait))
        if argv == ["bot", "morning"] and self.night_in:
            self.sent.add(self.now.date().isoformat())

    def reflect(self):
        self.reflects.append(self.now.strftime("%a %H:%M"))

    async def wake(self, busy=False):
        return await scheduler.scheduler_wake(
            self.last_run, lambda: busy, self.run_command, self.reflect
        )

    async def test_the_garmin_check_starts_once_until_its_time_comes_again(self):
        """It starts beside the chat, so a busy chat does not hold it back."""
        polls = []
        for _ in range(2):
            await scheduler.scheduler_wake(
                self.last_run, lambda: True, self.run_command, self.reflect,
                poll=lambda: polls.append(self.now),
            )
        self.assertEqual(polls, [self.now])

    async def test_a_due_push_runs_alone_and_the_next_wake_sends_from_the_queue(self):
        """The morning message ends by sending from the queue itself. Once it has run, a
        wake sends the next item, as it does on a morning the message stayed silent."""
        await self.wake()
        self.assertEqual(self.ran, [(["bot", "morning"], False)])
        self.assertEqual(self.last_run["push"], self.now.isoformat())
        await self.wake()
        self.assertEqual(self.ran[1:], [(["bot", "queue", "--next"], True)])

    async def test_a_message_waiting_for_the_night_is_tried_again_and_holds_the_queue(self):
        """Thursday of DESIGN_morning_waits_for_night.md §3: the 08:00 try finds no night,
        the wakes in between send nothing from the queue, and the 08:15 try sends."""
        import datetime as dt
        self.night_in = False
        for minute in (0, 5, 10):
            self.now = dt.datetime(2026, 9, 16, 8, minute).astimezone()
            await self.wake()
        self.assertEqual(self.ran, [(["bot", "morning"], False)])
        self.night_in = True
        self.now = dt.datetime(2026, 9, 16, 8, 15).astimezone()
        await self.wake()
        self.assertEqual(self.ran[1:], [(["bot", "morning"], False)])
        await self.wake()
        self.assertEqual(self.ran[2:], [(["bot", "queue", "--next"], True)])

    async def test_the_window_stays_open_for_the_try_at_the_two_hour_mark(self):
        """A morning-deadline at 09:00 would close the window before 10:00. It stays open to
        10:10, and the 10:00 try starts even with the Garmin check's knob at zero."""
        import datetime as dt
        self.night_in = False
        with mock.patch.object(scheduler.settings, "morning_deadline", return_value="09:00"), \
                mock.patch.dict(scheduler.config.data, {"garmin": {"poll_minutes": 0}}):
            for hour, minute in ((8, 0), (9, 30), (9, 55), (10, 0), (10, 5)):
                self.now = dt.datetime(2026, 9, 16, hour, minute).astimezone()
                await self.wake()
        tries = [argv for argv, _ in self.ran if argv == ["bot", "morning"]]
        self.assertEqual(len(tries), 2)

    async def test_with_earliest_morning_the_bot_looks_from_then_and_holds_the_queue(self):
        """Tuesday of DESIGN_morning_waits_for_night.md §3 with `earliest-morning` at 05:00:
        the queue waits from 05:00, and the 05:45 look sends the message."""
        import datetime as dt
        self.night_in = False
        with mock.patch.object(scheduler.settings, "earliest_morning", return_value="05:00"):
            for minute in (0, 15, 30, 40):
                self.now = dt.datetime(2026, 9, 16, 5, minute).astimezone()
                await self.wake()
            self.assertEqual(self.ran, [(["bot", "morning"], False)] * 3)
            self.night_in = True
            self.now = dt.datetime(2026, 9, 16, 5, 45).astimezone()
            await self.wake()
            await self.wake()
        self.assertEqual(self.ran[3:], [
            (["bot", "morning"], False), (["bot", "queue", "--next"], True),
        ])

    def test_a_try_is_due_every_poll_minutes_and_at_the_mark(self):
        import datetime as dt

        def at(hour, minute):
            return dt.datetime(2026, 9, 16, hour, minute).astimezone()

        last = at(8, 0).isoformat()
        due = scheduler.morning_try_due
        self.assertTrue(due(at(8, 0), None, 15, "10:00"))
        self.assertFalse(due(at(8, 10), last, 15, "10:00"))
        self.assertTrue(due(at(8, 15), last, 15, "10:00"))
        self.assertFalse(due(at(9, 0), last, 0, "10:00"))
        self.assertTrue(due(at(10, 0), at(9, 50).isoformat(), 15, "10:00"))
        self.assertTrue(due(at(8, 0), dt.datetime(2026, 9, 15, 8, 0).astimezone().isoformat(),
                            0, "10:00"))

    async def test_the_queue_goes_out_with_the_push_switched_off(self):
        with mock.patch.object(scheduler.settings, "push_enabled", return_value=False):
            await self.wake()
        self.assertEqual(self.ran, [(["bot", "queue", "--next"], True)])

    async def test_past_the_evening_a_wake_says_whether_the_athlete_is_in_the_chat(self):
        """The athlete wrote at 23:28. The wake at 23:30 counts them as in the chat, and
        the one at 23:45 does not (DESIGN_athlete_queue.md §13.5 choice 7)."""
        import datetime as dt
        wrote = dt.datetime(2026, 9, 16, 23, 28).astimezone()
        for minute, here in ((30, True), (45, False)):
            self.now = dt.datetime(2026, 9, 16, 23, minute).astimezone()
            await scheduler.scheduler_wake(
                self.last_run, lambda: False, self.run_command, self.reflect, wrote
            )
            scheduler.athlete_queue.next_due.assert_called_with(here)
        await self.wake()
        scheduler.athlete_queue.next_due.assert_called_with(False)

    async def test_a_wake_with_nothing_to_send_runs_no_command(self):
        with mock.patch.object(scheduler.settings, "push_enabled", return_value=False), \
                mock.patch.object(scheduler.athlete_queue, "next_due", return_value=False):
            await self.wake()
        self.assertEqual(self.ran, [])

    async def test_a_busy_chat_leaves_the_queue_and_the_push_to_the_next_wake(self):
        pause = await self.wake(busy=True)
        self.assertEqual(self.ran, [])
        self.assertEqual((self.last_run.get("push"), pause), (None, 180))
        with mock.patch.object(scheduler.settings, "push_enabled", return_value=False):
            await self.wake(busy=True)
        self.assertEqual(self.ran, [])

    async def test_reflect_starts_once_a_night_from_wednesday_to_sunday(self):
        import datetime as dt
        for day in range(14, 21):  # Monday 14 to Sunday 20 September
            for hour, minute in ((2, 55), (3, 0), (3, 5), (8, 0)):
                self.now = dt.datetime(2026, 9, day, hour, minute).astimezone()
                await self.wake()
        self.assertEqual(self.reflects, [
            "Wed 03:00", "Thu 03:00", "Fri 03:00", "Sat 03:00", "Sun 03:00",
        ])
        self.assertNotIn("data", [argv[0] for argv, _ in self.ran])

    async def test_backup_starts_once_a_night_when_a_bucket_is_set(self):
        """Every day from 03:00; a bot whose config names no backup bucket never starts it."""
        import datetime as dt
        for bucket, expected in (("b", ["Mon 03:00", "Tue 03:00"]), (None, [])):
            backups, self.last_run = [], {}
            with mock.patch.dict(scheduler.config.data, {"google": {"backup_bucket": bucket}}):
                for day in (14, 15):  # Monday 14 and Tuesday 15 September
                    for hour, minute in ((2, 55), (3, 0), (3, 5), (8, 0)):
                        self.now = dt.datetime(2026, 9, day, hour, minute).astimezone()
                        await scheduler.scheduler_wake(
                            self.last_run, lambda: True, self.run_command, self.reflect,
                            backup=lambda: backups.append(self.now.strftime("%a %H:%M")),
                        )
            self.assertEqual(backups, expected)

    async def test_reflect_leaves_the_chat_to_the_push(self):
        """Started outside the chat, reflect neither waits for a busy chat nor holds up a
        push due on the same wake, as after the bot was down overnight."""
        await self.wake(busy=True)
        self.assertEqual(self.reflects, ["Wed 08:00"])
        await self.wake()
        self.assertEqual(self.reflects, ["Wed 08:00"])
        self.assertIn((["bot", "morning"], False), self.ran)

    async def test_changes_go_out_before_the_push(self):
        """DESIGN_change_heads_up.md §4: waited for, so the push finds the chat free."""
        with mock.patch.object(scheduler.heads_up, "changes_due", return_value=True):
            await self.wake()
        self.assertEqual(self.ran, [(["bot", "changes"], True), (["bot", "morning"], False)])

    async def test_changes_go_out_with_the_push_switched_off_and_before_the_queue(self):
        with mock.patch.object(scheduler.heads_up, "changes_due", return_value=True), \
                mock.patch.object(scheduler.settings, "push_enabled", return_value=False):
            await self.wake()
        self.assertEqual(self.ran, [
            (["bot", "changes"], True), (["bot", "queue", "--next"], True),
        ])

    async def test_a_busy_chat_leaves_the_changes_to_the_next_wake(self):
        with mock.patch.object(scheduler.heads_up, "changes_due", return_value=True):
            await self.wake(busy=True)
        self.assertEqual(self.ran, [])


class QueueProtocolTest(unittest.TestCase):
    """The `q:` buttons of a queued item (DESIGN_athlete_queue.md §6.2).

    They are their own namespace: no button token and no Stop nonce reads them, so a
    tap on an item neither retires nor answers the morning row.
    """

    def test_an_items_buttons_become_rows_carrying_its_id(self):
        """Each button of a queued item becomes a `q:<id>:<action>` tap.

        The item's id travels in the callback data rather than in anything the bot
        remembers, which is what lets it forget the item entirely
        (DESIGN_athlete_queue.md §6.2)."""
        req = {
            "id": 12,
            "text": "🙋 Quick question (1 left)\nWhat was it?",
            "buttons": [{"label": "Leg press", "action": "a2"},
                        {"label": "🕐 Not now", "action": "n"}],
        }
        self.assertEqual(keyboards.queue_button_rows(req), [[
            ("Leg press", "q:12:a2"),
            ("🕐 Not now", "q:12:n"),
        ]])

    def test_more_buttons_than_fit_are_chunked_into_rows(self):
        """The same width the morning row uses, so an item does not read as a wall."""
        req = {
            "id": 3,
            "buttons": [{"label": f"a{i}", "action": f"a{i}"}
                        for i in range(keyboards.UI_BUTTONS_PER_ROW + 1)],
        }
        rows = keyboards.queue_button_rows(req)
        self.assertEqual(len(rows), 2)
        self.assertEqual(len(rows[0]), keyboards.UI_BUTTONS_PER_ROW)
        self.assertEqual(len(rows[1]), 1)

    def test_callback_roundtrips_inside_telegrams_64_bytes(self):
        data = keyboards.queue_callback_data(123456, "a12")
        self.assertEqual(keyboards.decode_queue_callback(data), ("123456", "a12"))
        self.assertLessEqual(len(data.encode()), 64)

    def test_a_button_sent_before_the_line_still_works(self):
        """It carries a fourth part, the start of its round, which is read past. The part
        is empty on a button the old bot drew for an item the new code sent, between the
        day the code landed and the bot's restart (DESIGN_athlete_queue.md §13.7)."""
        for data in ("q:12:a2:1789538400", "q:12:a2:r1789538400", "q:12:a2:"):
            self.assertEqual(keyboards.decode_queue_callback(data), ("12", "a2"), data)

    def test_decode_rejects_anything_but_a_queue_tap(self):
        for data in ("ui:ab12:0", "q:12", "q:x:a2", "q:12:a-2", "q:12:",
                     "q:12:a2 --next:1", "q:12:a2:1:2"):
            self.assertIsNone(keyboards.decode_queue_callback(data), data)

    def test_a_queue_tap_leaves_the_live_button_row_alone(self):
        """The item's buttons are their own namespace: no SM-BUTTONS token reads them, so a
        tap neither retires nor answers the morning row (§6.2)."""
        data = keyboards.queue_callback_data(12, "a1")
        self.assertIsNone(keyboards.decode_ui_callback(data))

    def test_not_now_swaps_in_the_two_later_choices_from_the_tap(self):
        """"After the others" is the terminal's alone (DESIGN_athlete_queue.md §13.5)."""
        self.assertEqual(keyboards.queue_later_rows("12"), [[
            ("⏰ In 1 hour", "q:12:h"),
            ("⏰ Ask me tomorrow", "q:12:t"),
        ]])

    def test_the_echo_names_the_button_that_was_tapped(self):
        rows = [[("Belt squat", "q:1:a1"), ("Leg press", "q:1:a2")]]
        self.assertEqual(keyboards.tapped_label(rows, "q:1:a2"), "Leg press")
        self.assertIsNone(keyboards.tapped_label(rows, "q:1:a3"))


class TypedSessionSetCountTest(unittest.TestCase):
    """The chat's set-count check before the router (DESIGN_typed_strength_session.md §6)."""

    def test_three_or_more_set_counts_match(self):
        for text in (
            "belt squat 1x8 @ 80, 1x5 @ 120, 3x5 @ 140",
            "Squat 3 sets of 5, bench 4 × 7, row 4X6",
            "1 set of 8, 3x4-6, 2×45 s",
            "Thursday: 3x5 or 5x5 squats, 3x8 or 4x6 bench?",
            "3x5, 4x7 and 4x6 all felt easy",
        ):
            self.assertTrue(routing.looks_like_typed_session(text), text)

    def test_fewer_than_three_or_non_set_counts_do_not_match(self):
        for text in (
            "",
            "belt squat 3x5 @ 140, bench 4x7 @ 65",
            "three heavy sets of squats, then bench, then row",
            "0x10 0x20 0x30",
            "do 4x5min, 3x3min, 2x1min on the bike",
        ):
            self.assertFalse(routing.looks_like_typed_session(text), text)

    def test_help_card_mentions_writing_a_gym_session(self):
        self.assertIn("3x5", keyboards.SIMPLE_HELP)
        self.assertIn("gym session", keyboards.SIMPLE_HELP)


if __name__ == "__main__":
    unittest.main()
