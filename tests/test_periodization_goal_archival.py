"""Calling a goal off stands its future sessions down without destroying
anything, and reinstating it recovers what is still ahead.
"""
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from tests.helpers import clear_all_tables, clock_at, rebind_test_db, save_workout
from tests import test_db_path

TEST_DB_PATH = test_db_path("test_periodization_goal_archival.db")


def _days_out(n: int) -> str:
    return (datetime.now(timezone.utc).date() + timedelta(days=n)).isoformat()


# Fixtures ride on today rather than on fixed dates; test_periodization.py says why.

from stamind.db import Database

test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)

from stamind.coach.service import coach_service


class TestGoalArchivalStandsSessionsDown(unittest.TestCase):
    """Calling a goal off stands its future sessions down without destroying anything
    (DESIGN_backward_evaluation.md §14)."""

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

    def _goal_with_plan(self, title: str, target: str, start: str, end: str):
        """A goal plus a one-mesocycle plan, returned as (objective_id, macrocycle_id)."""
        oid = test_db.add_objective(title, target, "running")
        mid = test_db.save_macrocycle(
            oid, f"{title} strategy", "gh", "ch",
            [{"name": "Base", "start_date": start, "end_date": end, "focus": "aerobic"}],
        )
        return oid, mid

    @patch("stamind.runtime.calendar_syncer")
    def test_archiving_one_goal_spares_the_other_goals_sessions(self, _cal):
        """The sweep takes the days the goal's plan covers: A's last session and B's first
        sit in the same week, and only the called-off goal's is stood down."""
        a_oid, a_mid = self._goal_with_plan(
            "Race A", _days_out(60), _days_out(0), _days_out(30)
        )
        _b_oid, b_mid = self._goal_with_plan(
            "Race B", _days_out(120), _days_out(31), _days_out(90)
        )
        save_workout(test_db, _days_out(29), "running", "A session", "x",
                             macrocycle_id=a_mid)
        save_workout(test_db, _days_out(32), "cycling", "B session", "x",
                             macrocycle_id=b_mid)

        result = coach_service.goal_archive(a_oid)

        self.assertEqual(result["archived_workouts"], 1)
        self.assertEqual(
            [w["title"] for w in test_db.get_workouts(start_date=_days_out(0))],
            ["B session"],
        )

    @patch("stamind.runtime.calendar_syncer")
    def test_archiving_leaves_untagged_sessions_in_place_and_counts_them(self, _cal):
        """A session past every plan that carries no plan version belongs to no goal."""
        oid, mid = self._goal_with_plan(
            "Race A", _days_out(60), _days_out(0), _days_out(30)
        )
        save_workout(test_db, _days_out(3), "running", "Tagged", "x", macrocycle_id=mid)
        # Beyond every mesocycle, so save_workout finds no plan to tag it with.
        save_workout(test_db, _days_out(45), "running", "Untagged", "x")

        result = coach_service.goal_archive(oid)

        self.assertEqual(result["archived_workouts"], 1)
        self.assertEqual(result["untagged"], 1)
        self.assertEqual(
            [w["title"] for w in test_db.get_workouts(start_date=_days_out(0))],
            ["Untagged"],
        )

    @patch("stamind.runtime.calendar_syncer")
    def test_archiving_leaves_the_training_already_done(self, _cal):
        """A called-off race does not un-train the work behind the athlete."""
        oid, mid = self._goal_with_plan(
            "Race A", _days_out(60), _days_out(-30), _days_out(30)
        )
        save_workout(test_db, _days_out(-5), "running", "Done", "x", macrocycle_id=mid)
        save_workout(test_db, _days_out(5), "running", "Ahead", "x", macrocycle_id=mid)

        result = coach_service.goal_archive(oid)

        self.assertEqual(result["archived_workouts"], 1)
        self.assertEqual(
            [w["title"] for w in test_db.get_workouts(start_date=_days_out(-30))],
            ["Done"],
        )

    @patch("stamind.runtime.calendar_syncer")
    def test_archiving_keeps_the_plan_its_versions_and_its_feedback(self, _cal):
        """The whole point of archiving over deleting: the history survives."""
        oid, mid = self._goal_with_plan(
            "Race A", _days_out(60), _days_out(0), _days_out(30)
        )
        test_db.add_plan_feedback(mid, "too much volume in week 3")
        save_workout(test_db, _days_out(3), "running", "A session", "x",
                             macrocycle_id=mid)

        coach_service.goal_archive(oid)

        self.assertIsNotNone(test_db.get_macrocycle(mid))
        self.assertEqual(len(test_db.get_macrocycle_versions(oid)), 1)
        self.assertEqual(len(test_db.get_mesocycles_for_macrocycle(mid)), 1)
        self.assertEqual(len(test_db.list_plan_feedback(mid)), 1)

    @patch("stamind.runtime.calendar_syncer")
    def test_reinstating_brings_the_stood_down_sessions_back(self, _cal):
        """`goal_reinstate` is the exact mirror of `goal_archive`."""
        oid, mid = self._goal_with_plan(
            "Race A", _days_out(60), _days_out(0), _days_out(30)
        )
        save_workout(test_db, _days_out(3), "running", "A session", "x",
                             macrocycle_id=mid)
        coach_service.goal_archive(oid)
        self.assertEqual(test_db.get_workouts(start_date=_days_out(0)), [])

        result = coach_service.goal_reinstate(oid)

        self.assertEqual(result["restored_workouts"], 1)
        self.assertEqual(
            [w["title"] for w in test_db.get_workouts(start_date=_days_out(0))],
            ["A session"],
        )

    @patch("stamind.runtime.calendar_syncer")
    def test_reinstating_recovers_only_what_is_still_ahead(self, _cal):
        """A goal reinstated late gets back the sessions still in front of it, not the
        ones whose dates passed while it was called off (DESIGN_plan_rollback.md §9)."""
        oid, mid = self._goal_with_plan(
            "Race A", _days_out(60), _days_out(-30), _days_out(30)
        )
        save_workout(test_db, _days_out(2), "running", "Soon", "x", macrocycle_id=mid)
        save_workout(test_db, _days_out(9), "cycling", "Later", "x", macrocycle_id=mid)
        coach_service.goal_archive(oid)

        # The clock moves past the first session while the goal is archived.
        with clock_at(_days_out(5)):
            result = coach_service.goal_reinstate(oid)

        self.assertEqual(result["restored_workouts"], 1)
        self.assertEqual(
            [w["title"] for w in test_db.get_workouts(start_date=_days_out(-30))],
            ["Later"],
        )

    @staticmethod
    def _generate(mock_client, *sessions) -> None:
        """`workout generate` over days 1 to 20, the week planner answering with
        `sessions`, each (day, sport, title)."""
        mock_client.complete.return_value = {"reasoning": "Sessions.", "workouts": [
            {"date": _days_out(day), "sport_type": sport, "title": title,
             "description": "x"}
            for day, sport, title in sessions
        ]}
        coach_service.workout_generate_apply(
            coach_service.workout_generate(start_date=_days_out(1), end_date=_days_out(20))
        )

    @staticmethod
    def _call_off(goal: int) -> None:
        """What `goal rm` does: the status first, then the stand-down."""
        test_db.update_objective(goal, status="archived")
        coach_service.goal_archive(goal)

    @staticmethod
    def _reinstate(goal: int) -> None:
        """What `goal edit --status active` does once the athlete says yes."""
        test_db.update_objective(goal, status="active")
        coach_service.goal_reinstate(goal)

    @staticmethod
    def _runs() -> list:
        return [w["title"] for w in test_db.get_workouts(start_date=_days_out(0))
                if w["sport_type"] != "rest"]

    def _ten_k_then_marathon(self, mock_client):
        """A 10 km race in ten days is the only goal. `workout generate` writes days 1 to
        20: a tempo run on day 8, and a long run on day 14, past the end of the 10k's plan,
        so it carries the 10k's tag. Then the athlete adds a spring marathon, whose plan
        starts the day after the race. Returns (10k id, 10k plan id, marathon id)."""
        ten_k, ten_k_plan = self._goal_with_plan(
            "10k", _days_out(10), _days_out(-20), _days_out(10)
        )
        self._generate(
            mock_client, (8, "running", "10k tempo"), (14, "running", "Long run")
        )
        marathon, _ = self._goal_with_plan(
            "Marathon", _days_out(120), _days_out(11), _days_out(120)
        )
        return ten_k, ten_k_plan, marathon

    @patch("stamind.runtime.calendar_syncer")
    @patch("stamind.coach.engine.openrouter_client")
    def test_calling_off_a_goal_takes_the_sessions_on_its_plan_days(self, mock_client, _cal):
        """The marathon is called off. Day 14's long run sits in the marathon's plan, so it
        goes, though the 10k's `workout generate` wrote it; reinstating the marathon brings
        it back. The 10k's tempo run stays (DESIGN_backward_evaluation.md §14.3)."""
        _, ten_k_plan, marathon = self._ten_k_then_marathon(mock_client)
        long_run = [w for w in test_db.get_workouts(start_date=_days_out(14),
                                                    end_date=_days_out(14))
                    if w["sport_type"] == "running"]
        self.assertEqual(long_run[0]["macrocycle_id"], ten_k_plan)

        self._call_off(marathon)
        self.assertEqual(self._runs(), ["10k tempo"])

        self._reinstate(marathon)
        self.assertEqual(self._runs(), ["10k tempo", "Long run"])

    @patch("stamind.runtime.calendar_syncer")
    @patch("stamind.coach.engine.openrouter_client")
    def test_calling_off_a_goal_spares_the_next_goals_plan_days(self, mock_client, _cal):
        """The 10k is called off. Its tempo run goes; day 14's long run sits in the
        marathon's plan and stays, though it carries the 10k's tag."""
        ten_k, _, _ = self._ten_k_then_marathon(mock_client)

        self._call_off(ten_k)
        self.assertEqual(self._runs(), ["Long run"])

        self._reinstate(ten_k)
        self.assertEqual(self._runs(), ["10k tempo", "Long run"])

    @patch("stamind.runtime.calendar_syncer")
    @patch("stamind.coach.engine.openrouter_client")
    def test_both_goals_called_off_each_reinstate_brings_back_its_own(
        self, mock_client, _cal
    ):
        """The marathon is called off, then the 10k. Reinstating the 10k brings back its
        tempo run alone; reinstating the marathon then brings back the long run."""
        ten_k, _, marathon = self._ten_k_then_marathon(mock_client)

        self._call_off(marathon)
        self._call_off(ten_k)
        self.assertEqual(self._runs(), [])

        self._reinstate(ten_k)
        self.assertEqual(self._runs(), ["10k tempo"])
        self._reinstate(marathon)
        self.assertEqual(self._runs(), ["10k tempo", "Long run"])

    @patch("stamind.runtime.calendar_syncer")
    @patch("stamind.coach.engine.openrouter_client")
    def test_a_called_off_goals_plan_does_not_claim_its_days(self, mock_client, _cal):
        """The marathon, planned from 4 days ago to day 120, is called off. A 10 km race on
        day 15 is added; `workout generate` writes a run on day 8 and one on day 18, past
        the 10k's plan. The 10k is called off: both runs go, though the called-off
        marathon's plan still covers day 18."""
        marathon, _ = self._goal_with_plan(
            "Marathon", _days_out(120), _days_out(-4), _days_out(120)
        )
        self._call_off(marathon)
        ten_k, _ = self._goal_with_plan("10k", _days_out(15), _days_out(0), _days_out(15))
        self._generate(mock_client, (8, "running", "Tempo"), (18, "running", "Recovery"))

        self._call_off(ten_k)
        self.assertEqual(self._runs(), [])

    @patch("stamind.runtime.calendar_syncer")
    @patch("stamind.coach.engine.openrouter_client")
    def test_reinstating_a_goal_leaves_another_goals_stand_down_alone(
        self, mock_client, _cal
    ):
        """The 10k, the only goal, is called off with its runs on days 8 and 14. A
        marathon planned from today writes a ride on day 8 and a run on day 15, other slots,
        so the 10k's removals stay live. The marathon is called off and reinstated: its ride
        and run come back, and the 10k's runs stay off with the 10k."""
        ten_k, _ = self._goal_with_plan("10k", _days_out(10), _days_out(-20), _days_out(10))
        self._generate(
            mock_client, (8, "running", "10k tempo"), (14, "running", "Long run")
        )
        self._call_off(ten_k)
        marathon, _ = self._goal_with_plan(
            "Marathon", _days_out(120), _days_out(0), _days_out(120)
        )
        self._generate(mock_client, (8, "cycling", "Ride"), (15, "running", "Marathon run"))

        self._call_off(marathon)
        self.assertEqual(self._runs(), [])
        self._reinstate(marathon)
        self.assertEqual(self._runs(), ["Ride", "Marathon run"])


if __name__ == "__main__":
    unittest.main()
