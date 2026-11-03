"""The `settings` command and the registry behind it: how config.yaml, the stored row and
the built-in default combine (DESIGN_settings.md §3), and what the command surface does
with each knob (§4)."""
import importlib.util
import os
import unittest
from unittest.mock import patch

from tests.helpers import clear_all_tables, run_cli, rebind_test_db
from tests import test_db_path

TEST_DB_PATH = test_db_path("test_stamind_cli_settings.db")

from stamind import settings
from stamind.db import Database
import stamind_cli

test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)

_SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "scripts", "migrate_fast_model_key.py",
)
_spec = importlib.util.spec_from_file_location("migrate_fast_model_key", _SCRIPT)
migrate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(migrate)


class SettingsTestCase(unittest.TestCase):
    """Shared fixture: an isolated database and a known config menu."""

    MODELS = [
        "moonshotai/kimi-k3",
        "openai/gpt-5.5",
        "deepseek/deepseek-v4-pro",
        "z-ai/glm-5.2",
    ]
    CONFIG = {"llm": {"models": list(MODELS)}}

    @classmethod
    def setUpClass(cls):
        if os.path.exists(TEST_DB_PATH):
            os.remove(TEST_DB_PATH)
        global test_db
        test_db = Database(db_path=TEST_DB_PATH)
        rebind_test_db(test_db)

    @classmethod
    def tearDownClass(cls):
        if os.path.exists(TEST_DB_PATH):
            try:
                os.remove(TEST_DB_PATH)
            except OSError:
                pass

    def setUp(self):
        from stamind.config import config
        from stamind.openrouter import openrouter_client
        clear_all_tables(test_db)
        openrouter_client.reset_model()
        # The operator's config.yaml must not seed the push knobs these tests read.
        telegram = {k: v for k, v in (config.data.get("telegram") or {}).items() if k != "push"}
        patcher = patch.dict(config.data, {**self.CONFIG, "telegram": telegram})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(openrouter_client.reset_model)

    def run_cli(self, args, input_value="n"):
        return run_cli(args, input_value)

    def row(self, stdout, name):
        """The listing row for `name`, whether or not it carries the changed marker."""
        lines = [ln for ln in stdout.splitlines()
                 if ln.strip().lstrip("*").strip().startswith(name + " ")]
        self.assertEqual(len(lines), 1, f"expected one {name} row, got: {lines}")
        return lines[0]


class TestTheListing(SettingsTestCase):
    """A bare `settings`: every knob, its value, and where the value came from (§4.1)."""

    def test_bare_settings_lists_every_registered_knob(self):
        exit_code, stdout, _ = self.run_cli(["settings"])
        self.assertEqual(exit_code, 0)
        for name in settings.names():
            self.assertIn(name, stdout)

    def test_a_row_names_its_source(self):
        _, stdout, _ = self.run_cli(["settings"])
        # Nothing stored: the model comes from the config menu, the push times are built in.
        self.assertIn("config.yaml", self.row(stdout, settings.THINKING_MODEL))
        self.assertIn("default", self.row(stdout, settings.MORNING_TIME))

        self.run_cli(["settings", "set", settings.MORNING_TIME, "07:30"])
        _, stdout, _ = self.run_cli(["settings"])
        self.assertIn("set today", self.row(stdout, settings.MORNING_TIME))

    def test_an_unset_knob_says_what_unset_means(self):
        _, stdout, _ = self.run_cli(["settings"])
        self.assertIn("follows thinking-model", self.row(stdout, settings.FAST_MODEL))
        self.assertIn("this machine", self.row(stdout, settings.TIMEZONE))

    def test_a_config_value_this_setting_cannot_read_is_reported_not_obeyed(self):
        # What PyYAML makes of an unquoted 07:30 — a sexagesimal integer (§3).
        from stamind.config import config
        with patch.dict(config.data, {"telegram": {"push": {"morning_time": 450}}}):
            exit_code, stdout, _ = self.run_cli(["settings"])
            self.assertEqual(exit_code, 0)
            self.assertIn("Ignored in config.yaml", stdout)
            self.assertIn("08:00", self.row(stdout, settings.MORNING_TIME))
            self.assertEqual(settings.morning_time(), "08:00")


class TestTheDetailView(SettingsTestCase):
    """`settings list <name>`: one knob, with the menu or the clock it needs (§4.2)."""

    def test_the_thinking_model_detail_is_the_numbered_menu(self):
        exit_code, stdout, _ = self.run_cli(["settings", "list", "thinking-model"])
        self.assertEqual(exit_code, 0)
        for model in self.MODELS:
            self.assertIn(model, stdout)
        self.assertIn("llm.models (first entry)", stdout)

    def test_the_fast_model_detail_is_the_same_menu(self):
        exit_code, stdout, _ = self.run_cli(["settings", "list", "fast-model"])
        self.assertEqual(exit_code, 0)
        for model in self.MODELS:
            self.assertIn(model, stdout)

    def test_the_detail_names_the_config_key_behind_the_setting(self):
        _, stdout, _ = self.run_cli(["settings", "list", "morning-time"])
        self.assertIn("telegram.push.morning_time", stdout)
        self.assertIn("Default:  08:00", stdout)

    def test_an_unknown_name_fails_and_says_so(self):
        exit_code, stdout, _ = self.run_cli(["settings", "list", "wingspan"])
        self.assertEqual(exit_code, 1)
        self.assertIn("not a setting", stdout)

    def test_an_ambiguous_prefix_lists_the_candidates(self):
        exit_code, stdout, _ = self.run_cli(["settings", "set", "morning", "07:00"])
        self.assertEqual(exit_code, 1)
        self.assertIn("morning-time", stdout)
        self.assertIn("morning-deadline", stdout)

    def test_an_unambiguous_prefix_addresses_the_setting(self):
        exit_code, _, _ = self.run_cli(["settings", "set", "morning-d", "12:00"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(settings.morning_deadline(), "12:00")


class TestThinkingModel(SettingsTestCase):
    """The thinking model: the config list, the stored choice and the per-invocation
    override (DESIGN_model_selection.md §3)."""

    def _stored(self):
        return test_db.get_setting("llm_model")

    def test_set_by_number_stores_the_identifier(self):
        exit_code, stdout, _ = self.run_cli(["settings", "set", "thinking-model", "3"])
        self.assertEqual(exit_code, 0)
        self.assertIn(self.MODELS[2], stdout)
        # The identifier is stored, not the number — reordering config must not repoint it.
        self.assertEqual(self._stored(), self.MODELS[2])

    def test_set_by_identifier(self):
        exit_code, _, _ = self.run_cli(["settings", "set", "thinking-model", self.MODELS[1]])
        self.assertEqual(exit_code, 0)
        self.assertEqual(self._stored(), self.MODELS[1])

    def test_set_rejects_anything_off_the_menu(self):
        for token in ("0", "99", "garbage", "openai/not-on-the-menu"):
            with self.subTest(token=token):
                exit_code, _, _ = self.run_cli(["settings", "set", "thinking-model", token])
                self.assertEqual(exit_code, 1)
                self.assertIsNone(self._stored())

    def test_reset_falls_back_to_the_config_default(self):
        self.run_cli(["settings", "set", "thinking-model", "4"])
        self.assertEqual(self._stored(), self.MODELS[3])

        exit_code, stdout, _ = self.run_cli(["settings", "reset", "thinking-model"])
        self.assertEqual(exit_code, 0)
        self.assertIn(self.MODELS[0], stdout)
        self.assertIsNone(self._stored())

    def test_a_stored_model_dropped_from_config_stays_active(self):
        test_db.set_setting("llm_model", "anthropic/claude-opus-4.8")
        _, stdout, _ = self.run_cli(["settings", "list", "thinking-model"])
        self.assertIn("not in config list", stdout)
        # Still the model that would be queried — nothing is auto-corrected.
        from stamind.llm_models import active_model
        self.assertEqual(active_model(), "anthropic/claude-opus-4.8")

    def test_the_invocation_override_wins_and_stores_nothing(self):
        from stamind.openrouter import openrouter_client
        self.run_cli(["settings", "set", "thinking-model", "2"])
        exit_code, _, _ = self.run_cli(
            ["--llm-model", "google/gemini-2.5-pro", "goal", "list"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(openrouter_client.model, "google/gemini-2.5-pro")
        self.assertEqual(self._stored(), self.MODELS[1])

    def test_the_client_resolves_the_stored_model(self):
        from stamind.openrouter import openrouter_client
        self.run_cli(["settings", "set", "thinking-model", "3"])
        self.assertEqual(openrouter_client.model, self.MODELS[2])


class TestFastModel(SettingsTestCase):
    """The fast model: one allowlist with the thinking model, and 'unset' means 'follow
    it' (DESIGN_bot_simple_frontend.md §5.4)."""

    def test_unset_follows_the_thinking_model(self):
        self.assertIsNone(settings.fast_model())

    def test_set_picks_from_the_same_menu_by_number(self):
        exit_code, _, _ = self.run_cli(["settings", "set", "fast-model", "2"])
        self.assertEqual(exit_code, 0)
        self.assertEqual(settings.fast_model(), self.MODELS[1])

    def test_an_off_menu_identifier_is_refused(self):
        exit_code, stdout, _ = self.run_cli(
            ["settings", "set", "fast-model", "cheap/not-on-the-menu"])
        self.assertEqual(exit_code, 1)
        self.assertIn("not in the config list", stdout)
        self.assertIsNone(settings.fast_model())

    def test_config_seeds_it_and_the_stored_row_overrides(self):
        from stamind.config import config
        seeded = dict(self.CONFIG["llm"], fast_model=self.MODELS[3])
        with patch.dict(config.data, {"llm": seeded}):
            self.assertEqual(settings.fast_model(), self.MODELS[3])
            self.run_cli(["settings", "set", "fast-model", "1"])
            self.assertEqual(settings.fast_model(), self.MODELS[0])
            self.run_cli(["settings", "reset", "fast-model"])
            self.assertEqual(settings.fast_model(), self.MODELS[3])

    def test_a_config_key_emptied_out_reads_as_unset(self):
        from stamind.config import config
        seeded = dict(self.CONFIG["llm"], fast_model="   ")
        with patch.dict(config.data, {"llm": seeded}):
            self.assertIsNone(settings.fast_model())
            _, stdout, _ = self.run_cli(["settings"])
            self.assertNotIn("Ignored in config.yaml", stdout)

    def test_the_router_command_uses_it(self):
        self.run_cli(["settings", "set", "fast-model", "2"])
        from stamind.openrouter import openrouter_client
        seen = []

        def complete(*args, **kwargs):
            seen.append(openrouter_client.model)
            return {"intent": "show_today"}

        with patch.object(openrouter_client, "complete", side_effect=complete):
            exit_code, stdout, _ = self.run_cli(["bot", "route", "what's today?"])
        self.assertEqual(exit_code, 0)
        # The model the call was made on; the client does not stay on it afterwards.
        self.assertEqual(seen, [self.MODELS[1]])
        self.assertIn("show_today", stdout)

    def test_a_choice_under_the_old_row_key_is_read_once_migrated(self):
        test_db.set_setting(migrate.OLD_KEY, self.MODELS[1])
        self.assertIsNone(settings.fast_model())
        self.assertTrue(migrate.rename_key(TEST_DB_PATH))
        self.assertEqual(settings.fast_model(), self.MODELS[1])
        self.assertFalse(migrate.rename_key(TEST_DB_PATH))

    def test_the_migration_keeps_a_choice_already_under_the_new_row_key(self):
        test_db.set_setting(migrate.OLD_KEY, self.MODELS[1])
        self.run_cli(["settings", "set", "fast-model", "3"])
        self.assertFalse(migrate.rename_key(TEST_DB_PATH))
        self.assertEqual(settings.fast_model(), self.MODELS[2])


class TestMorningPushKnobs(SettingsTestCase):
    """The push window and its switches: config seeds them, the database overrides, and
    the bot reads the result (DESIGN_bot_simple_frontend.md §4.3)."""

    def test_the_built_in_defaults_apply_with_nothing_configured(self):
        self.assertTrue(settings.push_enabled())
        self.assertEqual(settings.morning_time(), "08:00")
        self.assertEqual(settings.morning_deadline(), "15:00")
        self.assertFalse(settings.adapt_first())

    def test_config_seeds_them(self):
        from stamind.config import config
        telegram = {"push": {"enabled": False, "morning_time": "07:30",
                          "morning_deadline": "12:00", "adapt_first": True}}
        with patch.dict(config.data, {"telegram": telegram}):
            self.assertFalse(settings.push_enabled())
            self.assertEqual(settings.morning_time(), "07:30")
            self.assertEqual(settings.morning_deadline(), "12:00")
            self.assertTrue(settings.adapt_first())

    def test_a_stored_row_overrides_config_and_reset_gives_it_back(self):
        from stamind.config import config
        with patch.dict(config.data, {"telegram": {"push": {"morning_time": "07:30"}}}):
            self.run_cli(["settings", "set", "morning-time", "06:15"])
            self.assertEqual(settings.morning_time(), "06:15")
            self.run_cli(["settings", "reset", "morning-time"])
            self.assertEqual(settings.morning_time(), "07:30")

    def test_a_time_is_normalised_and_a_non_time_refused(self):
        self.run_cli(["settings", "set", "morning-time", "7:05"])
        self.assertEqual(settings.morning_time(), "07:05")
        for token in ("25:00", "07:99", "half past seven", "730"):
            with self.subTest(token=token):
                exit_code, _, _ = self.run_cli(["settings", "set", "morning-time", token])
                self.assertEqual(exit_code, 1)
                self.assertEqual(settings.morning_time(), "07:05")

    def test_a_switch_takes_the_usual_words(self):
        for token, expected in (("off", False), ("on", True), ("false", False),
                                ("yes", True), ("0", False)):
            with self.subTest(token=token):
                exit_code, _, _ = self.run_cli(["settings", "set", "push", token])
                self.assertEqual(exit_code, 0)
                self.assertIs(settings.push_enabled(), expected)

    def test_a_non_switch_is_refused(self):
        exit_code, stdout, _ = self.run_cli(["settings", "set", "adapt-first", "maybe"])
        self.assertEqual(exit_code, 1)
        self.assertIn("on or off", stdout)
        self.assertFalse(settings.adapt_first())

    def test_the_push_window_is_computed_from_the_stored_times(self):
        import datetime
        from stamind.chat import scheduler
        self.run_cli(["settings", "set", "morning-time", "06:00"])
        self.run_cli(["settings", "set", "morning-deadline", "09:00"])
        now = datetime.datetime(2026, 6, 10, 5, 0)
        self.assertEqual(
            scheduler.next_push_delay(
                now, settings.morning_time(), settings.morning_deadline()),
            3600.0)

    def test_earliest_morning_is_off_until_set_and_reads_a_bare_off_in_config(self):
        """YAML reads an unquoted `off` as false."""
        from stamind.config import config
        from stamind.cli.bot.setting import ROUTABLE_SETTINGS
        self.assertIsNone(settings.earliest_morning())
        for raw, expected in ((False, None), ("off", None), ("5:00", "05:00")):
            with self.subTest(raw=raw), \
                    patch.dict(config.data, {"telegram": {"push": {"earliest_morning": raw}}}):
                self.assertEqual(settings.earliest_morning(), expected)
        self.run_cli(["settings", "set", "earliest-morning", "05:00"])
        self.assertEqual(settings.earliest_morning(), "05:00")
        self.run_cli(["settings", "set", "earliest-morning", "off"])
        self.assertIsNone(settings.earliest_morning())
        # Set from the terminal only (DESIGN_morning_waits_for_night.md §7 choice 8).
        self.assertNotIn(settings.EARLIEST_MORNING, ROUTABLE_SETTINGS)

    def test_the_window_opens_at_earliest_morning_only_while_the_message_waits(self):
        """With adapt-first off the message does not wait, and a time at or after
        morning-time changes nothing (DESIGN_morning_waits_for_night.md §5)."""
        from stamind import morning_message
        self.run_cli(["settings", "set", "earliest-morning", "05:00"])
        self.assertEqual(morning_message.window(), ("08:00", "15:00"))
        self.run_cli(["settings", "set", "adapt-first", "on"])
        self.assertEqual(morning_message.window(), ("05:00", "15:00"))
        self.run_cli(["settings", "set", "earliest-morning", "09:00"])
        self.assertEqual(morning_message.window(), ("08:00", "15:00"))
        self.run_cli(["settings", "set", "morning-deadline", "09:00"])
        self.assertEqual(morning_message.window(), ("08:00", "10:10"))

    def test_the_morning_command_adapts_only_when_the_switch_is_on(self):
        with patch("stamind.cli.bot.morning._morning_adaptation",
                   return_value=("adapted", None)) as note:
            self.run_cli(["bot", "morning", "--force"])
            self.assertFalse(note.called)
            self.run_cli(["settings", "set", "adapt-first", "on"])
            self.run_cli(["bot", "morning", "--force"])
            self.assertTrue(note.called)


class TestRegistryShape(SettingsTestCase):
    """Rules every registered setting obeys, checked over the registry itself so a
    setting added later is covered without editing this file (AGENTS.md)."""

    def test_names_and_keys_are_unique_and_addressable(self):
        names = settings.names()
        self.assertEqual(len(names), len(set(names)))
        keys = [setting.key for setting in settings.SETTINGS]
        self.assertEqual(len(keys), len(set(keys)))
        for name in names:
            self.assertEqual(settings.get(name).name, name)
            self.assertRegex(name, r"^[a-z][a-z0-9-]*$")

    def test_every_setting_resolves_with_an_empty_database_and_config(self):
        from stamind.config import config
        with patch.dict(config.data, {}, clear=True):
            for name in settings.names():
                with self.subTest(name=name):
                    resolved = settings.resolve(name)
                    self.assertIn(resolved.source, ("db", "config", "default"))
                    settings.value(name)

    def test_every_setting_refuses_a_value_it_cannot_read(self):
        for name in settings.names():
            with self.subTest(name=name):
                exit_code, _, _ = self.run_cli(
                    ["settings", "set", name, "!!not a valid value!!"])
                self.assertEqual(exit_code, 1)
                self.assertIsNone(settings.stored(name))

    def test_every_setting_round_trips_through_set_and_reset(self):
        samples = {
            settings.THINKING_MODEL: "2",
            settings.FAST_MODEL: "3",
            settings.TIMEZONE: "UTC",
            settings.PUSH: "off",
            settings.MORNING_TIME: "06:45",
            settings.MORNING_DEADLINE: "11:15",
            settings.EVENING_TIME: "20:30",
            settings.EARLIEST_MORNING: "05:00",
            settings.ADAPT_FIRST: "on",
            settings.COMMITMENT_DAYS: "10",
            settings.CHANGE_DELAY: "5",
            settings.CONFIRMATION_DAYS: "5",
            settings.STRENGTH_SETS_SINCE: "2026-09-03",
            settings.LEARNING_QUESTIONS: "off",
            settings.STRENGTH_LOGGER: "off",
            settings.ROUTER_INTENT: "on",
        }
        self.assertEqual(sorted(samples), sorted(settings.names()),
                         "a new setting needs a sample value here")
        for name, token in samples.items():
            with self.subTest(name=name):
                exit_code, _, _ = self.run_cli(["settings", "set", name, token])
                self.assertEqual(exit_code, 0)
                self.assertIsNotNone(settings.stored(name))
                exit_code, _, _ = self.run_cli(["settings", "reset", name])
                self.assertEqual(exit_code, 0)
                self.assertIsNone(settings.stored(name))

    def test_router_intent_defaults_off_and_is_operator_only(self):
        from stamind.cli.bot.setting import ROUTABLE_SETTINGS
        self.assertFalse(settings.router_intent())
        self.assertNotIn(settings.ROUTER_INTENT, ROUTABLE_SETTINGS)
        self.run_cli(["settings", "set", settings.ROUTER_INTENT, "on"])
        self.assertTrue(settings.router_intent())
        self.run_cli(["settings", "reset", settings.ROUTER_INTENT])
        self.assertFalse(settings.router_intent())


if __name__ == "__main__":
    unittest.main()
