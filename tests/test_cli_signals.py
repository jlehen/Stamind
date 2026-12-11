"""The `signal` command family: output and argument handling, with the service mocked."""
import os
import unittest
from unittest.mock import patch

from tests.helpers import (
    clear_all_tables, pin_clock, rebind_test_db, run_cli, started_from,
)
from stamind.clock import fmt_date
from stamind.text import strip_ansi
from tests import test_db_path

TEST_DB_PATH = test_db_path("test_stamind_cli_signals.db")

from stamind.db import Database
import stamind_cli

test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


class TestCliSignals(unittest.TestCase):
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
        clear_all_tables(test_db)

    def run_cli(self, args, input_value="n"):
        return run_cli(args, input_value)

    @patch("stamind.runtime.calendar_syncer")
    def test_signal_add_and_list(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        ids = iter(["evt-1", "evt-2", "evt-3"])
        mock_calendar.add_signal_event.side_effect = lambda *a, **k: next(ids)

        exit_code, stdout, _ = self.run_cli([
            "signal", "add", "heat", "severe", "heatwave",
            "--value", "38",
            "-d", "2026-06-25..2026-06-27",
        ])
        self.assertEqual(exit_code, 0)
        self.assertIn("3 days", stdout)
        # Each authored day is echoed in the exact 'signal list' rendering.
        for day in ("2026-06-25", "2026-06-26", "2026-06-27"):
            self.assertIn(
                f"| {fmt_date(day)} | heat = 38.0 — severe heatwave", stdout
            )
        # One tagged event authored per day, carrying the label as its optional note.
        self.assertEqual(mock_calendar.add_signal_event.call_count, 3)
        for call in mock_calendar.add_signal_event.call_args_list:
            self.assertEqual(call.args[3], "severe heatwave")
        rows = test_db.get_daily_signals("2026-06-25", "2026-06-27", metric="heat")
        self.assertEqual([r["date"] for r in rows],
                         ["2026-06-25", "2026-06-26", "2026-06-27"])
        self.assertTrue(all(r["value"] == 38.0 for r in rows))
        self.assertTrue(all(r["text"] == "severe heatwave" for r in rows))

        exit_code, stdout, _ = self.run_cli([
            "signal", "list", "-d", "2026-06-25..2026-06-27"
        ])
        self.assertEqual(exit_code, 0)
        self.assertIn("heat", stdout)
        self.assertIn("2026-06-26", stdout)

        exit_code, stdout, _ = self.run_cli(["signal", "lm"])
        self.assertEqual(exit_code, 0)
        self.assertIn("heat: 3 days", stdout)

    @patch("stamind.runtime.calendar_syncer")
    def test_signal_add_no_label_uses_metric_value_form(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        mock_calendar.add_signal_event.return_value = "evt-1"
        # No label + a value → "<emoji> Metric: value".
        self.run_cli(["signal", "add", "alcohol", "--value", "2",
                      "-d", "2026-06-25"], input_value="")
        rows = test_db.get_daily_signals("2026-06-25", "2026-06-25", metric="alcohol")
        self.assertEqual(rows[0]["text"], "🍷 Alcohol: 2.0")
        # No label passes note=None so Calendar gets the generated title and no description.
        self.assertIsNone(mock_calendar.add_signal_event.call_args.args[3])

    @patch("stamind.runtime.calendar_syncer")
    def test_signal_add_label_flag(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        mock_calendar.add_signal_event.return_value = "evt-1"
        # --label wins over (and is cleaner than) the positional text.
        exit_code, _, _ = self.run_cli([
            "signal", "add", "heat",
            "--label", "severe heatwave, poor sleep", "-d", "2026-06-25",
        ])
        self.assertEqual(exit_code, 0)
        rows = test_db.get_daily_signals("2026-06-25", "2026-06-25", metric="heat")
        self.assertEqual(rows[0]["text"], "severe heatwave, poor sleep")

    @patch("stamind.runtime.calendar_syncer")
    def test_signal_add_idempotent_by_date_metric(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        mock_calendar.add_signal_event.return_value = "evt-1"

        self.run_cli(["signal", "add", "heat", "first", "-d", "2026-06-25"])
        self.run_cli(["signal", "add", "heat", "second", "-d", "2026-06-25"])

        # Re-adding the same (date, metric) updates the existing event in place.
        last_call = mock_calendar.add_signal_event.call_args
        self.assertEqual(last_call.args[-1], "evt-1")  # existing_event_id passed
        rows = test_db.get_daily_signals("2026-06-25", "2026-06-25", metric="heat")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["text"], "second")

    @patch("stamind.runtime.calendar_syncer")
    def test_signal_rm_deletes_calendar_event(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        test_db.upsert_daily_signal_by_event("evt-9", "2026-06-25", "heat", None, "hot")
        row = test_db.get_daily_signals("2026-06-25", "2026-06-25")[0]

        exit_code, stdout, _ = self.run_cli(["signal", "rm", str(row["id"])])
        self.assertEqual(exit_code, 0)
        mock_calendar.delete_event.assert_called_once_with("evt-9")
        self.assertEqual(test_db.get_daily_signals("2026-06-25", "2026-06-25"), [])

    @patch("stamind.runtime.calendar_syncer")
    def test_signal_rm_refuses_unscoped(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        test_db.upsert_daily_signal_by_event("evt-9", "2026-06-25", "heat", None, "hot")
        exit_code, stdout, _ = self.run_cli(["signal", "rm"])
        self.assertEqual(exit_code, 1)
        mock_calendar.delete_event.assert_not_called()
        self.assertEqual(len(test_db.get_daily_signals()), 1)


class TestCliSignalsCompanion(unittest.TestCase):
    """Companion-mode rendering for `signal add` and `signal rm`
    (DESIGN_calendar_signals.md §5.4)."""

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
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        pin_clock(self, "2026-12-11")
        started_from(self, "chat")
        patcher = patch.dict(os.environ, {"STAMIND_RENDER": "simple"})
        patcher.start()
        self.addCleanup(patcher.stop)

    @patch("stamind.runtime.calendar_syncer")
    def test_add_single_day_value_and_note(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        mock_calendar.add_signal_event.return_value = "evt-1"
        code, stdout, _ = run_cli([
            "signal", "add", "alcohol", "-d", "2026-12-10",
            "--value=2", "--label=dinner",
        ])
        self.assertEqual(code, 0)
        self.assertEqual(
            strip_ansi(stdout).strip(),
            "Logged 🍷 alcohol (2) for Thu Dec 10 — dinner 👍",
        )

    @patch("stamind.runtime.calendar_syncer")
    def test_add_multi_day_and_zero_value(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        ids = iter(["evt-1", "evt-2", "evt-3", "evt-4"])
        mock_calendar.add_signal_event.side_effect = lambda *a, **k: next(ids)
        code, stdout, _ = run_cli([
            "signal", "add", "illness", "-d", "2026-12-09..2026-12-11",
        ])
        self.assertEqual(code, 0)
        self.assertEqual(
            strip_ansi(stdout).strip(),
            "Logged 🤒 illness for Wed Dec 09 to today 👍",
        )
        code, stdout, _ = run_cli([
            "signal", "add", "alcohol", "-d", "2026-12-10", "--value=0",
        ])
        self.assertEqual(code, 0)
        self.assertEqual(
            strip_ansi(stdout).strip(),
            "Logged 🍷 alcohol (0) for Thu Dec 10 👍",
        )

    @patch("stamind.runtime.calendar_syncer")
    def test_add_unknown_category_nudge_is_silent_in_chat(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        mock_calendar.add_signal_event.return_value = "evt-1"
        code, stdout, _ = run_cli([
            "signal", "add", "sauna_session", "-d", "2026-12-10",
        ])
        self.assertEqual(code, 0)
        text = strip_ansi(stdout).strip()
        self.assertEqual(text, "Logged 📌 sauna session for Thu Dec 10 👍")
        self.assertNotIn("new signal category", text)

    @patch("stamind.runtime.calendar_syncer")
    def test_add_write_failures_render_in_companion_voice(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        mock_calendar.add_signal_event.return_value = None
        code, stdout, _ = run_cli([
            "signal", "add", "alcohol", "-d", "2026-12-10",
        ])
        self.assertEqual(code, 0)
        self.assertIn("didn't save", strip_ansi(stdout))

        # Partial write failure: one day saved, one failed.
        results = iter(["evt-1", None])
        mock_calendar.add_signal_event.side_effect = lambda *a, **k: next(results)
        code, stdout, _ = run_cli([
            "signal", "add", "illness", "-d", "2026-12-10..2026-12-11",
        ])
        self.assertEqual(code, 0)
        text = strip_ansi(stdout)
        self.assertIn("Logged 🤒 illness for Thu Dec 10 to today 👍", text)
        self.assertIn("1 day", text)
        self.assertNotIn("2026-12-", text)

    @patch("stamind.runtime.calendar_syncer")
    def test_rm_matched_and_unmatched(self, mock_calendar):
        mock_calendar.calendar_id = "cal-1"
        test_db.upsert_daily_signal_by_event("evt-9", "2026-12-10", "alcohol", 2.0, "dinner")
        code, stdout, _ = run_cli([
            "signal", "rm", "--metric=alcohol", "-d", "2026-12-10", "-y",
        ])
        self.assertEqual(code, 0)
        self.assertEqual(
            strip_ansi(stdout).strip(),
            "Removed 🍷 alcohol from Thu Dec 10 👍",
        )
        # Removing again reports already gone.
        code, stdout, _ = run_cli([
            "signal", "rm", "--metric=alcohol", "-d", "2026-12-10", "-y",
        ])
        self.assertEqual(code, 0)
        self.assertEqual(
            strip_ansi(stdout).strip(),
            "Nothing to remove — that signal is already gone.",
        )
