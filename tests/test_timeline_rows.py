"""The timeline payload `sm progress` builds from the database
(`timeline_rows.build_timeline_payload`), and the chart the bot sends drawn from it.
"""
import os
import unittest
from datetime import date, timedelta

from tests.helpers import clear_all_tables, rebind_test_db, save_workout


def _goal_ahead(days: int = 100) -> str:
    """A goal date comfortably in the future, on the app's clock.

    These goals are scaffolding — nothing asserts the date — but a plan is only active
    while its goal is ahead, so a literal expired the tests the day it passed.
    """
    from stamind.clock import today_date
    return (today_date() + timedelta(days=days)).isoformat()

from tests import test_db_path

TEST_DB_PATH = test_db_path("test_timeline_rows.db")

from stamind.db import Database
from stamind import timeline_rows
from stamind.analytics import timeline
from stamind.analytics.chart import render_timeline_png

test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


def _save_activity(db, activity_id, date, activity_type, duration_sec, tss):
    db.save_completed_activity(
        activity_id=activity_id,
        date=date,
        start_time=f"{date} 08:00:00",
        activity_name=f"{activity_type} session",
        activity_type=activity_type,
        duration_sec=duration_sec,
        distance_km=10.0,
        elevation_gain_m=0.0,
        avg_hr=140,
        max_hr=160,
        rpe=None,
        tss=tss,
    )


class TestTimelinePayload(unittest.TestCase):
    """The assembled payload behind the table and the chart, where the pixel output
    can't assert the numbers. Pixels stay untested; the chart is checked to draw."""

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

    def _payload(self):
        return timeline_rows.build_timeline_payload(test_db)

    def test_the_chart_draws_with_history_and_without(self):
        self.assertTrue(render_timeline_png(self._payload()).startswith(b"\x89PNG"))
        _save_activity(test_db, "a1", "2026-06-10", "running", 3600, 40.0)
        self.assertTrue(render_timeline_png(self._payload()).startswith(b"\x89PNG"))

    def test_no_activity_at_all_warns_and_empty_days(self):
        data = self._payload()
        self.assertEqual(data["days"], [])
        self.assertIsNone(data["plan_end"])
        self.assertIn("no_history", {w["code"] for w in data["warnings"]})

    def test_plan_end_is_last_non_removed_workout(self):
        # Ahead of today: a week that has ended reads its sessions as written, the removed
        # one included (DESIGN_week_as_written.md §4).
        last, removed = _goal_ahead(30), _goal_ahead(40)
        _save_activity(test_db, "a1", "2026-06-10", "running", 3600, 40.0)
        save_workout(test_db, date=last, sport_type="running", title="Run",
                     description="d", duration_minutes=60, tss=50)
        save_workout(test_db, date=removed, sport_type="running", title="Run late",
                     description="d", duration_minutes=60, tss=50)
        with test_db.workout_change(kind="tweak") as change:
            change.void(date=removed, sport_type="running", reason="cancelled")
        self.assertEqual(self._payload()["plan_end"], last)

    def test_meso_bands_layers_inferred_and_plan(self):
        oid = test_db.add_objective(title="Race", target_date=_goal_ahead(),
                                    sport_type="running")
        test_db.save_macrocycle(
            objective_id=oid, strategy="s", goals_hash="g", constraints_hash="l",
            mesocycles=[{"name": "Build", "start_date": "2026-07-01",
                         "end_date": "2026-07-31", "focus": "build"}],
        )
        test_db.save_analysis_cache(
            horizon="long", fingerprint="fp", window_start="2026-05-01",
            window_end="2026-06-30",
            reconstruction={"inferred_mesocycles": [{
                "name": "Base", "start_date": "2026-05-01", "end_date": "2026-05-31",
                "focus": "base"}]},
        )
        _save_activity(test_db, "a1", "2026-05-05", "running", 3600, 30.0)
        sources = [b["source"] for b in self._payload()["meso_bands"]]
        self.assertIn("inferred", sources)
        self.assertIn("plan", sources)

    def test_clip_payload_keeps_full_history_seeding(self):
        for i in range(60):
            d = (date(2026, 5, 1) + timedelta(days=i)).isoformat()
            _save_activity(test_db, f"a{i}", d, "running", 3600, 50.0)
        payload = self._payload()
        full = timeline.clip_payload(payload, "2026-05-01", "2026-06-29")
        narrow = timeline.clip_payload(payload, "2026-06-25", "2026-06-29")
        full_point = next(d for d in full["days"] if d["date"] == "2026-06-25")
        narrow_point = next(d for d in narrow["days"] if d["date"] == "2026-06-25")
        self.assertAlmostEqual(full_point["ctl"], narrow_point["ctl"])
        self.assertEqual(len(narrow["days"]), 5)


if __name__ == "__main__":
    unittest.main()
