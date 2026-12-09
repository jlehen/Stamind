"""A constraint about to end (DESIGN_constraint_ending.md): the question queued before a long
constraint ends (§3), the constraint written with no end date (§4), and `constraint rm`
ending a constraint under way (§6)."""
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from tests import test_db_path
from tests.helpers import clear_all_tables, rebind_test_db, run_cli

TEST_DB_PATH = test_db_path("test_stamind_constraint_ending.db")

from stamind.db import Database
import stamind_cli  # noqa: F401 — the CLI binds its handles at import, before the rebind

from stamind import athlete_queue, constraint_ending, runtime
from stamind.cli.candidates import confirm_new_constraints, queue_candidates
from stamind.config import config

if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


def tearDownModule():
    try:
        os.remove(TEST_DB_PATH)
    except OSError:
        pass


class _Case(unittest.TestCase):
    """A clean database, a clock the test moves, the key pinned at 14 and the expert
    voice."""

    START = datetime(2027, 2, 25, 8, 0)   # Thursday 25 February

    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        self.now = self.START.astimezone()
        moving = patch("stamind.clock.now", side_effect=lambda: self.now)
        moving.start()
        self.addCleanup(moving.stop)
        self.key(14)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("STAMIND_RENDER", None)
        runtime.reset("render")
        self.addCleanup(runtime.reset, "render")

    def key(self, days):
        pinned = patch.dict(config.data, {"coach": {"long_constraint_days": days}})
        pinned.start()
        self.addCleanup(pinned.stop)

    def companion(self):
        os.environ["STAMIND_RENDER"] = "simple"
        runtime.reset("render")

    def days_later(self, days):
        self.now = self.START.astimezone() + timedelta(days=days)

    def add(self, start, end, title="Tennis elbow: no HIIT", replan=0):
        return test_db.add_constraint(title, start, end, replan=replan)


class DateCheckTest(_Case):
    """§3.4: a constraint of 14 days or more, ending today or in the next 3 days."""

    def check(self):
        constraint_ending.date_check(test_db, "2027-02-25")
        return [(i["kind"], i["subject"]) for i in test_db.waiting_queue_items()]

    def test_a_fourteen_day_constraint_ending_in_three_days_is_asked_about(self):
        cid = self.add("2027-02-15", "2027-02-28")
        self.assertEqual(self.check(), [("constraint_ending", f"{cid}:2027-02-28")])

    def test_thirteen_days_is_not_long(self):
        self.add("2027-02-16", "2027-02-28")
        self.assertEqual(self.check(), [])

    def test_an_end_four_days_away_is_not_asked_yet(self):
        self.add("2027-02-01", "2027-03-01")
        self.assertEqual(self.check(), [])

    def test_an_end_today_is_asked(self):
        cid = self.add("2027-02-01", "2027-02-25")
        self.assertEqual(self.check(), [("constraint_ending", f"{cid}:2027-02-25")])

    def test_a_constraint_already_ended_is_never_asked(self):
        self.add("2027-02-01", "2027-02-24")
        self.assertEqual(self.check(), [])

    def test_the_key_sets_what_counts_as_long(self):
        self.key(21)
        self.add("2027-02-15", "2027-02-28")
        cid = self.add("2027-02-08", "2027-02-28", title="Bike at the shop")
        self.assertEqual(self.check(), [("constraint_ending", f"{cid}:2027-02-28")])

    def test_an_end_date_is_asked_about_once(self):
        self.add("2027-02-01", "2027-02-28")
        self.check()
        self.assertEqual(len(self.check()), 1)

    def test_an_answered_end_date_is_not_asked_about_the_next_morning(self):
        self.add("2027-02-01", "2027-02-28")
        self.check()
        [item] = test_db.waiting_queue_items()
        athlete_queue.act(item, "a1")
        constraint_ending.date_check(test_db, "2027-02-26")
        self.assertEqual(test_db.waiting_queue_items(), [])

    def test_a_failure_does_not_stop_the_command_that_runs_the_check(self):
        """A key that is no number: the morning message and `workout adapt` go on."""
        self.key("two weeks")
        self.add("2027-02-01", "2027-02-28")
        self.assertEqual(self.check(), [])


class CallSiteTest(_Case):
    """§3.4: `workout adapt` runs the check with today's date. The morning message's two
    calls are tested beside its own, in `test_cli_bot.py`."""

    def test_workout_adapt_runs_it_with_today_whatever_its_date(self):
        from stamind.cli.workouts import adapt
        args = adapt.argparse.Namespace(auto=True, date="2027-03-20")
        with patch.object(constraint_ending, "date_check") as check, \
                patch.object(adapt, "_adapt"), patch.object(adapt, "replacing_unsent"), \
                patch.object(adapt, "_adapt_window"), \
                patch.object(runtime.coach_service, "retrospectives_step"):
            adapt.run_workout_adapt(args)
        check.assert_called_once_with(runtime.db, "2027-02-25")


class QuestionTest(_Case):
    """§3.1 to §3.5. It is Thursday 25 February; the elbow constraint ends on Sunday."""

    def setUp(self):
        super().setUp()
        self.cid = self.add("2027-01-01", "2027-02-28", replan=1)
        test_db.mark_honored(self.cid)
        constraint_ending.date_check(test_db, "2027-02-25")
        [self.item] = test_db.waiting_queue_items()

    def end(self):
        return test_db.get_constraint(self.cid)["end_date"]

    def test_each_voice_has_its_wording_and_the_answers_are_fixed(self):
        self.assertEqual(
            athlete_queue.wording(self.item),
            f"Constraint [{self.cid}] “Tennis elbow: no HIIT” ends on 2027-02-28 Sun. "
            "Is that still right?",
        )
        self.assertEqual(
            athlete_queue.wording(self.item, companion=True),
            "📌 “Tennis elbow: no HIIT” ends on Sunday. Is that still right?",
        )
        self.assertEqual(
            [a["label"] for a in athlete_queue.answers(self.item)],
            ["✅ That's right", "⏳ Two more weeks", "⏳ A month more"],
        )
        self.assertIsNone(athlete_queue.drop_label(self.item))

    def test_a_late_answer_reads_ended(self):
        self.days_later(4)
        self.assertEqual(
            athlete_queue.wording(self.item, companion=True),
            "📌 “Tennis elbow: no HIIT” ended on Sunday. Is that still right?",
        )

    def test_thats_right_writes_nothing(self):
        line = athlete_queue.act(self.item, "a1")
        self.assertEqual(line, f"Kept #{self.cid} ending on 2027-02-28.")
        self.assertEqual(self.end(), "2027-02-28")
        self.assertIsNotNone(test_db.get_constraint(self.cid)["honored_at"])
        self.assertEqual(test_db.get_queue_item(self.item["id"])["outcome"],
                         athlete_queue.ANSWERED)

    def test_thats_right_in_the_chat(self):
        self.companion()
        self.assertEqual(athlete_queue.act(self.item, "a1"), "Okay — it ends on Sunday.")

    def test_two_more_weeks_counts_from_the_old_end_and_keeps_replan(self):
        line = athlete_queue.act(self.item, "a2")
        self.assertEqual(line, f"Extended #{self.cid} through 2027-03-14.")
        constraint = test_db.get_constraint(self.cid)
        self.assertEqual(constraint["end_date"], "2027-03-14")
        self.assertIsNone(constraint["honored_at"])
        self.assertEqual(constraint["replan"], 1)

    def test_a_month_more_in_the_chat(self):
        self.companion()
        self.assertEqual(athlete_queue.act(self.item, "a3"),
                         "Okay — extended through Sun Mar 28.")
        self.assertEqual(self.end(), "2027-03-28")

    def test_a_late_tap_still_counts_from_the_old_end(self):
        self.days_later(4)
        athlete_queue.act(self.item, "a2")
        self.assertEqual(self.end(), "2027-03-14")

    def test_the_new_end_date_is_asked_about_again(self):
        athlete_queue.act(self.item, "a2")
        self.days_later(14)   # Thursday 11 March
        constraint_ending.date_check(test_db, "2027-03-11")
        [item] = test_db.waiting_queue_items()
        self.assertEqual(item["subject"], f"{self.cid}:2027-03-14")

    def test_it_closes_when_the_constraint_is_removed(self):
        test_db.delete_constraint(self.cid)
        self.assertTrue(athlete_queue.settle_if_stale(self.item))
        # `queue list --closed` still words it, from the title it was queued with.
        self.assertIn("“Tennis elbow: no HIIT”", athlete_queue.wording(self.item))

    def test_it_closes_when_the_end_date_was_edited(self):
        test_db.update_constraint(self.cid, end_date="2027-03-10")
        self.assertTrue(athlete_queue.settle_if_stale(self.item))

    def test_it_lives_until_seven_days_after_the_end(self):
        self.days_later(10)   # Sunday 7 March, seven days after the end
        self.assertFalse(athlete_queue.settle_if_stale(self.item))
        self.days_later(11)
        self.assertTrue(athlete_queue.settle_if_stale(self.item))
        self.assertEqual(test_db.get_queue_item(self.item["id"])["outcome"],
                         athlete_queue.STALE)


class NoEndDateTest(_Case):
    """§4.2: "I have a tennis elbow, no HIIT for now", on Wednesday 9 December."""

    START = datetime(2026, 12, 9, 8, 0)

    CANDIDATE = {"title": "Tennis elbow: no HIIT", "start_date": "2026-12-09",
                 "end_date": None, "end_unknown": True, "can_train": True}

    def queued(self, **changes):
        [item] = queue_candidates([{**self.CANDIDATE, **changes}], [], "2026-12-09", "",
                                  offer=False)
        return item

    def test_the_end_is_the_start_plus_the_key_both_days_counted(self):
        item = self.queued()
        self.assertEqual(item["payload"]["candidate"]["end_date"], "2026-12-22")
        self.companion()
        self.assertEqual(
            athlete_queue.wording(item, companion=True),
            "Shall I remember this constraint? “Tennis elbow: no HIIT” — today to Tue Dec 22. "
            "You gave no end date, so I took 14 days. I'll ask you before it ends.",
        )

    def test_the_sentence_comes_before_can_you_train(self):
        self.companion()
        item = self.queued(can_train=None)
        self.assertEqual(
            athlete_queue.wording(item, companion=True),
            "Shall I remember this constraint? “Tennis elbow: no HIIT” — today to Tue Dec 22. "
            "You gave no end date, so I took 14 days. I'll ask you before it ends. Can you "
            "train during it?",
        )

    def test_the_sentence_is_built_from_the_key(self):
        self.key(21)
        self.companion()
        item = self.queued()
        self.assertEqual(item["payload"]["candidate"]["end_date"], "2026-12-29")
        self.assertIn("so I took 21 days", athlete_queue.wording(item, companion=True))

    def test_a_start_in_the_past_counts_the_days_from_the_note(self):
        """"My knee has hurt for three weeks": the constraint has not ended when stored."""
        self.companion()
        item = self.queued(start_date="2026-11-18")
        self.assertEqual(item["payload"]["candidate"]["end_date"], "2026-12-22")
        self.assertFalse(athlete_queue.settle_if_stale(item))
        self.assertIn(
            "Wed Nov 18 to Tue Dec 22. You gave no end date, so I took 14 days.",
            athlete_queue.wording(item, companion=True),
        )

    def test_a_start_ahead_counts_the_days_from_the_start(self):
        item = self.queued(start_date="2026-12-14")
        self.assertEqual(item["payload"]["candidate"]["end_date"], "2026-12-27")

    def test_an_end_date_the_model_also_returned_is_kept(self):
        self.companion()
        item = self.queued(end_date="2027-02-28")
        self.assertEqual(item["payload"]["candidate"]["end_date"], "2027-02-28")
        self.assertNotIn("no end date", athlete_queue.wording(item, companion=True))

    def test_yes_stores_an_ordinary_constraint_with_that_end(self):
        athlete_queue.act(self.queued(), "a1")
        [row] = test_db.get_constraints("2026-12-09", None)
        self.assertEqual((row["start_date"], row["end_date"]), ("2026-12-09", "2026-12-22"))

    def test_a_dated_constraint_asks_no_such_sentence(self):
        self.companion()
        item = self.queued(end_unknown=False, end_date="2026-12-11")
        self.assertNotIn("no end date", athlete_queue.wording(item, companion=True))

    def test_a_terminal_asks_and_stores_the_same_end(self):
        asked = []

        class _Prompt:
            def confirm(self, message, *, default=False, danger=False):
                asked.append(message)
                return True

        runtime.prompt = _Prompt()
        self.addCleanup(runtime.reset, "prompt")
        confirm_new_constraints([dict(self.CANDIDATE)], "2026-12-09")
        self.assertEqual(asked, [
            "Add constraint: Tennis elbow: no HIIT (2026-12-09..2026-12-22, no end date "
            "given: 14 days)?",
        ])
        [row] = test_db.get_constraints("2026-12-09", None)
        self.assertEqual(row["end_date"], "2026-12-22")


class RemoveTest(_Case):
    """§6.2: `constraint rm` ends a constraint under way and deletes one not started. It is
    Wednesday 13 January."""

    START = datetime(2027, 1, 13, 8, 0)

    def rm(self, cid, *flags):
        code, out, _ = run_cli(["constraint", "rm", str(cid), *flags])
        self.assertEqual(code, 0)
        return " ".join(out.split())

    def row(self, cid):
        return test_db.get_constraint(cid)

    def test_a_constraint_under_way_ends_yesterday(self):
        cid = self.add("2026-12-09", "2027-01-19")
        out = self.rm(cid)
        self.assertEqual(self.row(cid)["end_date"], "2027-01-12")
        self.assertIn(
            f"Constraint [{cid}] ended on 2027-01-12 (was 2027-01-19). Add --purge to "
            "delete it.", out,
        )

    def test_one_ending_today_ends_yesterday_too(self):
        cid = self.add("2026-12-09", "2027-01-13")
        self.rm(cid)
        self.assertEqual(self.row(cid)["end_date"], "2027-01-12")

    def test_the_chat_says_it_ended(self):
        cid = self.add("2026-12-09", "2027-01-19")
        with patch.dict(os.environ, {"STAMIND_RENDER": "simple"}):
            out = self.rm(cid)
        self.assertIn(
            "Done — “Tennis elbow: no HIIT” ended yesterday, and I'll stop working around "
            "it 👍", out,
        )

    def test_one_starting_today_or_later_is_deleted(self):
        today = self.add("2027-01-13", "2027-01-20")
        later = self.add("2027-01-20", "2027-01-25")
        self.rm(today)
        self.rm(later)
        self.assertIsNone(self.row(today))
        self.assertIsNone(self.row(later))

    def test_one_already_ended_is_left_and_names_purge(self):
        cid = self.add("2026-12-01", "2027-01-05")
        out = self.rm(cid)
        self.assertEqual(self.row(cid)["end_date"], "2027-01-05")
        self.assertIn("--purge", out)

    def test_the_chat_gets_no_id_date_or_flag_for_one_already_ended(self):
        cid = self.add("2026-12-01", "2027-01-05")
        with patch.dict(os.environ, {"STAMIND_RENDER": "simple"}):
            out = self.rm(cid)
        self.assertEqual(out, "That one has already ended.")

    def test_purge_always_deletes(self):
        under_way = self.add("2026-12-09", "2027-01-19")
        ended = self.add("2026-12-01", "2027-01-05")
        self.rm(under_way, "--purge")
        self.rm(ended, "--purge")
        self.assertIsNone(self.row(under_way))
        self.assertIsNone(self.row(ended))

    def test_the_waiting_question_closes_and_none_is_queued(self):
        """§6.4: ended before its end date, the question about that end goes stale."""
        cid = self.add("2026-12-09", "2027-01-15")
        constraint_ending.date_check(test_db, "2027-01-13")
        [item] = test_db.waiting_queue_items()
        self.rm(cid)
        self.assertTrue(athlete_queue.settle_if_stale(item))
        constraint_ending.date_check(test_db, "2027-01-13")
        self.assertEqual(test_db.waiting_queue_items(), [])


if __name__ == "__main__":
    unittest.main()
