"""The one-off migration that adds `workouts.short_name`, `mesocycles.summary`
(DESIGN_calendar_miniapp.md §3.6, §3.7), `workouts.summary` (DESIGN_short_messages.md §4),
`mesocycles.deload_start` (DESIGN_deload_weeks.md §4.1), `mesocycles.strength_aim`
(DESIGN_strength_season.md §4), `strength_checks.constraints_seen` and `prescribed_sets`
`unit`/`cue`/`optional` (DESIGN_strength_tracking.md §9).

The fixture is a database made by the current code with those columns dropped again and
the stamp put back to 20: the oldest shape a live database can have.
"""
import importlib.util
import os
import shutil
import sqlite3
import tempfile
import unittest

from stamind.db import Database

_SCRIPT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "scripts", "migrate_calendar_columns.py",
)
_spec = importlib.util.spec_from_file_location("migrate_calendar_columns", _SCRIPT)
migrate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(migrate)


def _columns(path: str, table: str):
    conn = sqlite3.connect(path)
    try:
        return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    finally:
        conn.close()


class AddColumnsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="stamind-calendar-columns-test-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, "athlete.db")
        db = Database(db_path=self.path)
        with db.workout_change(kind="generate", summary="before") as change:
            change.append(
                date="2026-07-02", sport_type="running", title="Hill repeats",
                description="6x90s", duration_minutes=60,
            )
            change.append(
                date="2026-07-03", sport_type="strength_training", title="Gym",
                description="Belt squat", duration_minutes=60,
                prescribed_sets=[{
                    "exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4,
                    "reps_high": 6, "load_kg": 140.0,
                }],
            )
        goal = db.add_objective(title="Autumn 10k", target_date="2026-10-18",
                                sport_type="running")
        db.save_macrocycle(
            objective_id=goal, strategy="s", goals_hash="g", constraints_hash="c",
            mesocycles=[{"name": "Build", "start_date": "2026-07-01",
                         "end_date": "2026-07-31", "focus": "f"}],
        )
        db.record_strength_check(1, "2026-07-01T00:00:00+00:00")
        conn = sqlite3.connect(self.path)
        conn.execute("ALTER TABLE workouts DROP COLUMN short_name")
        conn.execute("ALTER TABLE mesocycles DROP COLUMN summary")
        conn.execute("ALTER TABLE workouts DROP COLUMN summary")
        conn.execute("ALTER TABLE mesocycles DROP COLUMN deload_start")
        conn.execute("ALTER TABLE mesocycles DROP COLUMN strength_aim")
        conn.execute("ALTER TABLE strength_checks DROP COLUMN constraints_seen")
        conn.execute("ALTER TABLE prescribed_sets DROP COLUMN unit")
        conn.execute("ALTER TABLE prescribed_sets DROP COLUMN cue")
        conn.execute("ALTER TABLE prescribed_sets DROP COLUMN optional")
        conn.execute("ALTER TABLE objectives DROP COLUMN archived_on")
        conn.execute("DELETE FROM schema_version")
        conn.execute(
            "INSERT INTO schema_version (version, applied_at) VALUES (20, '2026-09-26')"
        )
        conn.commit()
        conn.close()

    def test_each_column_is_added_once(self):
        self.assertNotIn("short_name", _columns(self.path, "workouts"))
        self.assertNotIn("summary", _columns(self.path, "mesocycles"))
        self.assertNotIn("summary", _columns(self.path, "workouts"))
        self.assertNotIn("constraints_seen", _columns(self.path, "strength_checks"))
        for col in ("unit", "cue", "optional"):
            self.assertNotIn(col, _columns(self.path, "prescribed_sets"))
        self.assertNotIn("archived_on", _columns(self.path, "objectives"))

        self.assertEqual(migrate.add_columns(self.path),
                         ["workouts.short_name", "mesocycles.summary", "workouts.summary",
                          "mesocycles.deload_start", "mesocycles.strength_aim",
                          "strength_checks.constraints_seen", "prescribed_sets.unit",
                          "prescribed_sets.cue", "prescribed_sets.optional",
                          "objectives.archived_on"])
        self.assertEqual(migrate.add_columns(self.path), [])

        self.assertEqual(_columns(self.path, "workouts").count("short_name"), 1)
        self.assertEqual(_columns(self.path, "mesocycles").count("summary"), 1)
        self.assertEqual(_columns(self.path, "workouts").count("summary"), 1)
        self.assertEqual(_columns(self.path, "strength_checks").count("constraints_seen"), 1)
        for col in ("unit", "cue", "optional"):
            self.assertEqual(_columns(self.path, "prescribed_sets").count(col), 1)
        self.assertEqual(_columns(self.path, "objectives").count("archived_on"), 1)

    def test_the_migrated_database_takes_them(self):
        """The new code opens the migrated file, keeps the old rows, and writes and reads
        the migrated columns, carrying prescribed_sets metadata across revisions and rollbacks."""
        migrate.add_columns(self.path)
        db = Database(db_path=self.path)

        old = db.get_workout("2026-07-02", "running")
        self.assertEqual(old["title"], "Hill repeats")
        self.assertIsNone(old["short_name"])
        self.assertIsNone(old["summary"])

        old_gym = db.get_workout("2026-07-03", "strength_training")
        self.assertEqual(old_gym["prescribed_sets"][0]["unit"], None)
        self.assertEqual(old_gym["prescribed_sets"][0]["cue"], None)
        self.assertEqual(old_gym["prescribed_sets"][0]["optional"], 0)

        with db.workout_change(kind="adapt", summary="after") as change:
            change.append(
                date="2026-07-02", sport_type="running", title="Short hill repeats",
                description="4x90s", short_name="Hills",
                summary="Four hill repeats of 90 s, hard but even.",
            )
            change.append(
                date="2026-07-03", sport_type="strength_training", title="Gym",
                description="Wall squat + face pull",
                prescribed_sets=[
                    {"exercise": "SQUAT/BODY_WEIGHT_WALL_SQUAT", "sets": 2,
                     "reps_low": 30, "reps_high": 45, "load_kg": None,
                     "unit": "s", "cue": "hard burn"},
                    {"exercise": "ROW/FACE_PULL", "sets": 2,
                     "reps_low": 12, "reps_high": 15, "load_kg": 20.0,
                     "cue": "pull to forehead", "optional": True},
                ],
            )
        new = db.get_workout("2026-07-02", "running")
        self.assertEqual(new["short_name"], "Hills")
        self.assertEqual(new["summary"], "Four hill repeats of 90 s, hard but even.")

        # Continuing a revision without passing prescribed_sets carries unit/cue/optional.
        with db.workout_change(kind="adapt", summary="continue") as change:
            change.append(
                date="2026-07-03", sport_type="strength_training", title="Gym",
                description="Wall squat + face pull (shortened)", duration_minutes=45,
            )
        continued = db.get_workout("2026-07-03", "strength_training")["prescribed_sets"]
        self.assertEqual([(r["unit"], r["cue"], r["optional"]) for r in continued],
                         [("s", "hard burn", 0), (None, "pull to forehead", 1)])

        # Rolling back carries unit/cue/optional too.
        with db.workout_change(kind="tweak", summary="replace") as change:
            replace_id = change.id
            change.append(
                date="2026-07-03", sport_type="strength_training", title="Gym",
                description="Plain squat",
                prescribed_sets=[{
                    "exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
                }],
            )
        db.rollback_to_change(replace_id, "2026-07-03")
        restored = db.get_workout("2026-07-03", "strength_training")["prescribed_sets"]
        self.assertEqual([(r["unit"], r["cue"], r["optional"]) for r in restored],
                         [("s", "hard burn", 0), (None, "pull to forehead", 1)])

        goal = db.add_objective(title="Winter 10k", target_date="2026-12-13",
                                sport_type="running")
        db.save_macrocycle(
            objective_id=goal, strategy="s", goals_hash="g2", constraints_hash="c",
            mesocycles=[{"name": "Base", "start_date": "2026-10-19", "end_date": "2026-11-15",
                         "focus": "f", "summary": "Easy volume back", "strength_aim": "hold"}],
        )
        mesocycles, _ = db.get_governing_mesocycles("2026-07-01", "2026-12-13")
        self.assertIn("Easy volume back", [m["summary"] for m in mesocycles])
        self.assertIn("hold", [m["strength_aim"] for m in mesocycles])
        self.assertEqual(db.strength_constraints_for([1]), {1: ""})
        db.record_strength_check(1, "2026-07-02T00:00:00+00:00", "Tennis elbow")
        self.assertEqual(db.strength_constraints_for([1]), {1: "Tennis elbow"})

    def test_backfill_archived_on_from_called_off_retrospectives(self):
        """Backfills `objectives.archived_on` as `MAX(end_date) + 1 day` from `called_off`
        retrospectives, leaves unbacked archived goals NULL, and is idempotent
        (DESIGN_keep_past_plans.md §5.1)."""
        migrate.add_columns(self.path)
        db = Database(db_path=self.path)
        backed = db.add_objective(title="Alpe du Zwift", target_date="2026-12-22",
                                  sport_type="cycling")
        unbacked = db.add_objective(title="Old Cancelled", target_date="2026-11-15",
                                    sport_type="running")
        active = db.add_objective(title="Ski Goal", target_date="2027-04-09",
                                  sport_type="ski_touring")
        db.update_objective(backed, status="archived", archived_on=None)
        db.update_objective(unbacked, status="archived", archived_on=None)
        db.add_retrospective(backed, "mesocycle", "Peak", "2026-11-30", "2026-12-08",
                             "called_off", "Peak focus")
        db.add_retrospective(backed, "plan", "Alpe du Zwift", "2026-10-01", "2026-12-08",
                             "called_off", "Strategy")
        # A finished retrospective on an unbacked archived goal must not trigger backfill.
        db.add_retrospective(unbacked, "mesocycle", "Base", "2026-09-01", "2026-09-28",
                             "finished", "Base focus")

        self.assertEqual(migrate.backfill_archived_on(self.path), [(backed, "2026-12-09")])
        self.assertEqual(db.get_objective(backed)["archived_on"], "2026-12-09")
        self.assertIsNone(db.get_objective(unbacked)["archived_on"])
        self.assertIsNone(db.get_objective(active)["archived_on"])

        # Idempotent on a second run.
        self.assertEqual(migrate.backfill_archived_on(self.path), [])
        self.assertEqual(db.get_objective(backed)["archived_on"], "2026-12-09")


if __name__ == "__main__":
    unittest.main()
