"""The `plan` command family, with the service mocked, and the retrospective views
(DESIGN_cycle_retrospective.md §8, §9): `plan show` with and without `-v`, `plan retro redo`
with `--words` and `--clear-words`, a failed redo, and `plan rm` deleting the records."""
import itertools
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from tests.helpers import (
    clear_all_tables, pin_clock, rebind_test_db, run_cli, save_workout,
)
from stamind import cycle_records
from stamind.coach.proposals import GenerateProposal
from tests import test_db_path

TEST_DB_PATH = test_db_path("test_stamind_cli_plans.db")

from stamind.db import Database
import stamind_cli

test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


class TestCliPlans(unittest.TestCase):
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
        # The goal dates below are written as literals and asserted as literals, so
        # the clock is frozen just behind them rather than left to walk past.
        pin_clock(self, "2026-09-01")

    def run_cli(self, args, input_value="n"):
        return run_cli(args, input_value)

    @patch("stamind.runtime.garmin")
    @patch("stamind.runtime.coach_service")
    def test_plan_generate_applies_to_the_goal_the_service_planned_for(
        self, mock_coach, mock_garmin
    ):
        far_id = test_db.add_objective(
            title="Ski Mountaineering", target_date="2027-04-30",
            sport_type="ski_touring",
        )
        mock_coach.plan_generate.return_value = {
            "strategy": "Long build strategy",
            "mesocycles": [{"name": "Base", "start_date": "2026-08-01",
                            "end_date": "2027-04-30", "focus": "Aerobic durability"}],
            "reused": False,
            "goal": test_db.get_objective(far_id),
        }
        mock_coach.plan_apply.return_value = far_id

        exit_code, stdout, stderr = self.run_cli(
            ["plan", "generate", "--goal", str(far_id)], input_value="y"
        )
        self.assertEqual(exit_code, 0)
        args, kwargs = mock_coach.plan_apply.call_args
        self.assertEqual(args[0], far_id)

    @patch("stamind.runtime.garmin")
    @patch("stamind.runtime.coach_service")
    def test_plan_generate_g_takes_the_shared_range_grammar(self, mock_coach, _garmin):
        """One goal named plans that goal, bounded to its OWN span; a range plans every
        goal it covers, in date order, one strategy call each
        (DESIGN_cli_selectors.md §9)."""
        # The app's clock, not the machine's: the two must agree or the expected spans
        # are computed against a different day than the command reads.
        from stamind.clock import today_date
        today = today_date()

        def out(n):
            return (today + timedelta(days=n)).strftime("%Y-%m-%d")

        first = test_db.add_objective(
            title="Autumn 10k", target_date=out(30), sport_type="running",
        )
        second = test_db.add_objective(
            title="Winter Marathon", target_date=out(120), sport_type="running",
        )
        mock_coach.plan_generate.return_value = {
            "strategy": "s", "mesocycles": [], "reused": False, "goal": None,
        }

        def _planned(argv):
            mock_coach.plan_generate.reset_mock()
            _, stdout, _ = self.run_cli(argv)
            calls = [c.kwargs for c in mock_coach.plan_generate.call_args_list]
            return calls, " ".join(stdout.split())

        # One ID: that goal alone, opening the day after the goal before it.
        calls, _ = _planned(["plan", "generate", "-g", str(second)])
        self.assertEqual([c["objective_id"] for c in calls], [second])
        self.assertEqual(calls[0]["start_date"], out(31))

        # The earliest goal's own span starts today.
        calls, _ = _planned(["plan", "generate", "-g", str(first)])
        self.assertEqual([c["objective_id"] for c in calls], [first])
        self.assertEqual(calls[0]["start_date"], out(0))

        # `..2` is every goal through goal 2 — both are planned, in date order, each
        # bounded to its own span.
        calls, said = _planned(["plan", "generate", "-g", f"..{second}"])
        self.assertEqual([c["objective_id"] for c in calls], [first, second])
        self.assertEqual([c["start_date"] for c in calls], [out(0), out(31)])
        self.assertIn("Planning 2 goals in date order", said)
        self.assertIn("PLANNING 1/2", said)
        self.assertIn("PLANNING 2/2", said)

        # A closed range names the same set.
        calls, _ = _planned(["plan", "generate", "-g", f"{first}..{second}"])
        self.assertEqual([c["objective_id"] for c in calls], [first, second])

        # An open end reaches forward instead.
        calls, _ = _planned(["plan", "generate", "-g", f"{second}.."])
        self.assertEqual([c["objective_id"] for c in calls], [second])

        # Bare -g is the active goal, the same shorthand every other command gives it,
        # and stays a single goal.
        calls, _ = _planned(["plan", "generate", "-g"])
        self.assertEqual([c["objective_id"] for c in calls], [first])

    @patch("stamind.runtime.garmin")
    @patch("stamind.runtime.coach_service")
    def test_the_preview_is_drawn_by_the_cli_not_the_service(self, mock_coach, _garmin):
        """`plan generate` shows the strategy before asking to apply it, and the review
        behind it when the athlete passed the flag.

        The service used to print both itself, which left this command — the one whose
        whole output is a preview — with no persona seam."""
        mock_coach.plan_generate.return_value = {
            "strategy": "Build the aerobic base, then sharpen.",
            "mesocycles": [
                {"name": "Base 1", "start_date": "2026-01-01",
                 "end_date": "2026-01-28", "focus": "aerobic volume"},
            ],
            "reused": False,
            "goal": None,
            "prior_training_review": "PLANNED vs ACTUAL\n  week 1  320 / 280",
            "has_prior_training": True,
        }
        _exit, stdout, _err = self.run_cli(["plan", "generate", "--show-llm-context"])
        self.assertIn("NEW PERIODIZATION STRATEGY", stdout)
        self.assertIn("Build the aerobic base", stdout)
        self.assertIn("Base 1", stdout)
        self.assertIn("PRIOR TRAINING REVIEW", stdout)
        self.assertIn("PLANNED vs ACTUAL", stdout)
        # Pointing at a flag the athlete just used is noise.
        self.assertNotIn("--show-llm-context", stdout)

    @patch("stamind.runtime.garmin")
    @patch("stamind.runtime.coach_service")
    def test_with_no_goal_the_reason_is_said_not_framed_as_a_strategy(
        self, mock_coach, _garmin
    ):
        """A fresh install types `plan generate` before adding a goal.

        The service answers `goal: None`, and puts the reason where a strategy would go.
        Drawing that under the NEW PERIODIZATION STRATEGY banner would read as though the
        coach had written one, which is what happened for a moment when the printing moved
        out of the service."""
        mock_coach.plan_generate.return_value = {
            "strategy": "No active goals found. Stamind needs at least one objective.",
            "mesocycles": [], "reused": False, "goal": None,
            "prior_training_review": None, "has_prior_training": False,
        }
        _exit, stdout, _err = self.run_cli(["plan", "generate"])
        self.assertIn("No active goals found", stdout)
        self.assertNotIn("NEW PERIODIZATION STRATEGY", stdout)
        self.assertNotIn("Mesocycles:", stdout)
        # And it never gets as far as asking whether to apply it.
        self.assertNotIn("Apply this new periodization strategy?", stdout)

    @patch("stamind.runtime.garmin")
    @patch("stamind.runtime.coach_service")
    def test_without_the_flag_the_review_is_named_not_printed(self, mock_coach, _garmin):
        mock_coach.plan_generate.return_value = {
            "strategy": "s",
            "mesocycles": [{"name": "Base", "start_date": "2026-01-01",
                            "end_date": "2026-01-28", "focus": "aerobic"}],
            "reused": False, "goal": {"id": 1, "title": "Race"},
            "prior_training_review": None, "has_prior_training": True,
        }
        _exit, stdout, _err = self.run_cli(["plan", "generate"])
        self.assertNotIn("PRIOR TRAINING REVIEW", stdout)
        self.assertIn("--show-llm-context", stdout)

    @patch("stamind.runtime.garmin")
    @patch("stamind.runtime.coach_service")
    def test_plan_commands(self, mock_coach, mock_garmin):
        mock_coach.plan_generate.return_value = {
            "strategy": "Mock Strategy",
            "mesocycles": [
                {"name": "Meso 1", "start_date": "2026-01-01",
                 "end_date": "2026-01-28", "focus": "Base"}
            ],
            "reused": False,
            "goal": None,
        }
        mock_coach.workout_generate.return_value = GenerateProposal(
            reasoning="Test workout reasoning",
            workouts=({
                "date": "2026-01-02", "sport_type": "running",
                "title": "Test Workout", "description": "easy",
            },),
        )

        exit_code, stdout, stderr = self.run_cli(["plan", "generate"])
        self.assertEqual(exit_code, 0)
        self.assertIn("Plan discarded", stdout)
        mock_coach.plan_generate.assert_called_once_with(
            force=False, fresh=False, show_context=False, auto_apply=False
        )

        mock_coach.plan_generate.reset_mock()
        exit_code, stdout, stderr = self.run_cli(["plan", "generate", "-f"])
        self.assertEqual(exit_code, 0)
        mock_coach.plan_generate.assert_called_once_with(
            force=True, fresh=False, show_context=False, auto_apply=False
        )

        mock_coach.plan_generate.reset_mock()
        exit_code, stdout, stderr = self.run_cli(["plan", "generate", "--force"])
        self.assertEqual(exit_code, 0)
        mock_coach.plan_generate.assert_called_once_with(
            force=True, fresh=False, show_context=False, auto_apply=False
        )

        # --fresh forces regeneration on its own, so the staleness prompt never runs.
        mock_coach.plan_generate.reset_mock()
        exit_code, stdout, stderr = self.run_cli(["plan", "generate", "--fresh"])
        self.assertEqual(exit_code, 0)
        mock_coach.plan_generate.assert_called_once_with(
            force=True, fresh=True, show_context=False, auto_apply=False
        )

        # The prompt context is off unless asked for (DESIGN_output_verbosity.md §7).
        mock_coach.plan_generate.reset_mock()
        exit_code, stdout, stderr = self.run_cli(
            ["plan", "generate", "--show-llm-context"]
        )
        self.assertEqual(exit_code, 0)
        mock_coach.plan_generate.assert_called_once_with(
            force=False, fresh=False, show_context=True, auto_apply=False
        )

        exit_code, stdout, stderr = self.run_cli(["workout", "generate"])
        self.assertEqual(exit_code, 0)
        self.assertIn("=== WORKOUTS PROPOSED BY COACH ===", stdout)
        self.assertIn("Test workout reasoning", stdout)
        mock_coach.workout_generate.assert_called_once()

        exit_code, stdout, stderr = self.run_cli(["plan", "show"])
        self.assertEqual(exit_code, 0)
        self.assertIn("No active goals found", stdout)

        obj_id = test_db.add_objective(
            title="London Marathon",
            target_date="2026-09-20",
            sport_type="running",
        )

        exit_code, stdout, stderr = self.run_cli(["plan", "show"])
        self.assertEqual(exit_code, 0)
        self.assertIn("No active macrocycle strategy found", stdout)

        test_db.save_macrocycle(
            objective_id=obj_id,
            strategy="Build base then taper",
            summary="Base, then taper.",
            goals_hash="ghash",
            constraints_hash="chash",
            mesocycles=[{
                "name": "Base Building",
                "start_date": "2026-06-01",
                "end_date": "2026-06-28",
                "focus": "Aerobic threshold volume",
                "summary": "Build the aerobic base.",
            }],
        )

        # By default the plan and each mesocycle show their summary; -v shows the strategy,
        # the focus and the inputs instead.
        exit_code, stdout, stderr = self.run_cli(["plan", "show"])
        self.assertEqual(exit_code, 0)
        self.assertIn("=== ACTIVE MACROCYCLE STRATEGY [Macrocycle ID:", stdout)
        self.assertIn("Base Building", stdout)
        self.assertIn("Base, then taper.", stdout)
        self.assertIn("Build the aerobic base.", stdout)
        self.assertNotIn("Build base then taper", stdout)
        self.assertNotIn("Aerobic threshold volume", stdout)
        self.assertNotIn("Goals considered", stdout)

        exit_code, stdout, stderr = self.run_cli(["plan", "show", "-v"])
        self.assertEqual(exit_code, 0)
        self.assertIn("Build base then taper", stdout)
        self.assertIn("Aerobic threshold volume", stdout)
        self.assertIn("Goals considered", stdout)
        self.assertNotIn("Base, then taper.", stdout)
        self.assertNotIn("Build the aerobic base.", stdout)

        mock_coach.plan_rm.reset_mock()
        obj_to_rm = test_db.add_objective(
            title="Goal to remove plan for",
            target_date="2026-09-22",
            sport_type="running",
        )
        test_db.save_macrocycle(
            objective_id=obj_to_rm,
            strategy="Plan to delete",
            goals_hash="ghash",
            constraints_hash="lhash",
            mesocycles=[],
        )
        exit_code, stdout, stderr = self.run_cli(["plan", "rm", str(obj_to_rm), "-y"])
        self.assertEqual(exit_code, 0)
        self.assertIn("removed successfully", stdout)
        mock_coach.plan_rm.assert_called_once_with(obj_to_rm)

    @patch("stamind.runtime.calendar_syncer")
    @patch("stamind.runtime.coach_service")
    def test_plan_rm_inventories_the_cascade_before_deleting(self, mock_coach, _cal):
        """`plan rm` deletes every version a goal owns, superseded ones included, so it
        names the cascade and asks first (DESIGN_cli_noargs.md §b1)."""
        def days_out(n):
            return (
                datetime.now(timezone.utc).date() + timedelta(days=n)
            ).strftime("%Y-%m-%d")

        oid = test_db.add_objective(
            title="Spring Race", target_date=days_out(60), sport_type="running"
        )
        mid = test_db.save_macrocycle(
            objective_id=oid,
            strategy="strategy",
            goals_hash="gh",
            constraints_hash="ch",
            mesocycles=[{
                "name": "Base", "start_date": days_out(0), "end_date": days_out(30),
                "focus": "aerobic",
            }],
        )
        test_db.add_plan_feedback(mid, "too much volume in week 3")
        save_workout(
            test_db, days_out(3), "running", "Long run", "x", macrocycle_id=mid
        )

        # `run_cli` answers "n" by default: the inventory is shown and nothing is deleted.
        exit_code, stdout, _stderr = self.run_cli(["plan", "rm", str(oid)])
        self.assertEqual(exit_code, 0)
        self.assertIn("1 periodization plan version(s)", stdout)
        self.assertIn("1 mesocycle(s)", stdout)
        self.assertIn("1 plan feedback note(s)", stdout)
        self.assertIn("leaves 1 upcoming session(s)", stdout)
        self.assertIn("Removal cancelled", stdout)
        mock_coach.plan_rm.assert_not_called()

        exit_code, stdout, _stderr = self.run_cli(["plan", "rm", str(oid)], input_value="y")
        self.assertEqual(exit_code, 0)
        self.assertIn("removed successfully", stdout)
        mock_coach.plan_rm.assert_called_once_with(oid)

    @patch("stamind.runtime.garmin")
    def test_plan_show_never_pulls(self, mock_garmin):
        # `plan show` is a pure read: it must never prompt or trigger a Garmin pull,
        # whether or not metrics exist (auto-ensure lives on the generating/adapting
        # commands, not on read-only views).
        test_db.save_metric_cache(
            date="2026-06-03", rhr=50, hrv=75, sleep_score=80, stress=20
        )
        with patch("builtins.input") as mock_input:
            exit_code, stdout, stderr = self.run_cli(["plan", "show"])
            self.assertEqual(exit_code, 0)
            mock_input.assert_not_called()
            mock_garmin.pull.assert_not_called()
            mock_garmin.ensure_data.assert_not_called()

        with test_db._get_connection() as conn:
            conn.execute("DELETE FROM athlete_metrics_cache")
            conn.commit()

        exit_code, stdout, stderr = self.run_cli(["plan", "show"])
        self.assertEqual(exit_code, 0)
        mock_garmin.pull.assert_not_called()

    def test_plan_versions_and_show_version(self):
        """`plan versions` lists active + superseded versions; `plan show --version`
        renders a specific superseded version (see DESIGN_plan_rollback.md)."""
        oid = test_db.add_objective(
            title="Versioned Goal", target_date="2026-12-15",
            sport_type="running",
        )
        meso = [{
            "name": "Base", "start_date": "2026-06-01",
            "end_date": "2026-06-28", "focus": "Base",
        }]
        v1 = test_db.save_macrocycle(
            objective_id=oid, strategy="First strategy alpha",
            goals_hash="g", constraints_hash="l", mesocycles=meso,
        )
        v2 = test_db.save_macrocycle(
            objective_id=oid, strategy="Second strategy beta",
            goals_hash="g", constraints_hash="l", mesocycles=meso,
        )

        exit_code, stdout, _ = self.run_cli(["plan", "versions"])
        self.assertEqual(exit_code, 0)
        self.assertIn(f"Macrocycle {v1}", stdout)
        self.assertIn(f"Macrocycle {v2}", stdout)
        self.assertIn("active", stdout)
        self.assertIn("superseded", stdout)

        # Showing the superseded version renders its strategy under a superseded header.
        exit_code, stdout, _ = self.run_cli(["plan", "show", "--macrocycle", str(v1), "-v"])
        self.assertEqual(exit_code, 0)
        self.assertIn("SUPERSEDED", stdout)
        self.assertIn("First strategy alpha", stdout)

        # A version id from another goal is rejected.
        other = test_db.add_objective(
            title="Other Goal", target_date="2027-01-15",
            sport_type="running",
        )
        exit_code, stdout, _ = self.run_cli(
            ["plan", "show", "--goal", str(other), "--macrocycle", str(v1)]
        )
        self.assertIn("does not belong", stdout)

        # Alone, --macrocycle shows its own goal's plan, though another goal comes first.
        later = test_db.save_macrocycle(
            objective_id=other, strategy="Later goal gamma",
            goals_hash="g", constraints_hash="l", mesocycles=meso,
        )
        exit_code, stdout, _ = self.run_cli(["plan", "show", "--macrocycle", str(later)])
        self.assertEqual(exit_code, 0)
        self.assertIn("Other Goal", stdout)

    def _seed_two_versions(self) -> tuple:
        """A goal with two plan versions differing in strategy, mesocycle dates and inputs."""
        oid = test_db.add_objective(
            title="Diffable Goal", target_date="2026-12-15",
            sport_type="running",
        )
        v1 = test_db.save_macrocycle(
            objective_id=oid, strategy="Build a wide aerobic base. Then sharpen.",
            goals_hash="g", constraints_hash="c",
            mesocycles=[
                {"name": "Base", "start_date": "2026-06-01",
                 "end_date": "2026-06-28", "focus": "Aerobic volume."},
                {"name": "Dropped Mesocycle", "start_date": "2026-06-29",
                 "end_date": "2026-07-12", "focus": "Filler."},
            ],
            goals_snapshot=json.dumps(
                [{"id": oid, "title": "Diffable Goal", "target_date": "2026-08-01"}]
            ),
            constraints_snapshot=json.dumps([{"id": 7, "title": "Holiday", "rest": True}]),
            config_snapshot=json.dumps({"ftp": 200.0, "max_hr": 185.0}),
        )
        v2 = test_db.save_macrocycle(
            objective_id=oid, strategy="Build a wide aerobic base. Then sharpen.",
            goals_hash="g", constraints_hash="c",
            mesocycles=[
                {"name": "Base", "start_date": "2026-06-01",
                 "end_date": "2026-07-05", "focus": "Aerobic volume."},
            ],
            goals_snapshot=json.dumps(
                [{"id": oid, "title": "Diffable Goal", "target_date": "2026-08-15"}]
            ),
            constraints_snapshot=json.dumps([]),
            config_snapshot=json.dumps({"ftp": 220.0, "max_hr": 185.0}),
        )
        return oid, v1, v2

    def test_plan_diff(self):
        """`plan diff` reports what changed between two versions: mesocycle dates, dropped
        mesocycles, and the snapshotted goals/constraints/thresholds."""
        oid, v1, v2 = self._seed_two_versions()

        # No version given: previous vs active.
        exit_code, stdout, _ = self.run_cli(["plan", "diff", "--goal", str(oid)])
        self.assertEqual(exit_code, 0)
        self.assertIn(f"Macrocycle {v1}", stdout)
        self.assertIn(f"Macrocycle {v2}", stdout)
        # Identical strategy text is reported as such, not re-printed.
        self.assertIn("unchanged", stdout)
        # Mesocycle end date moved; the second mesocycle disappeared.
        self.assertIn("2026-06-28", stdout)
        self.assertIn("2026-07-05", stdout)
        self.assertIn("Dropped Mesocycle", stdout)
        # Inputs: the constraint went away, the goal's date moved, ftp moved.
        self.assertIn("Holiday", stdout)
        self.assertIn("target_date", stdout)
        self.assertIn("200  =>  220", stdout)
        self.assertIn("+10.0%", stdout)

        # Explicit versions in either order, and a version from another goal.
        exit_code, stdout, _ = self.run_cli(
            ["plan", "diff", str(v2), str(v1), "--goal", str(oid)]
        )
        self.assertEqual(exit_code, 0)
        self.assertIn("220  =>  200", stdout)

        exit_code, stdout, _ = self.run_cli(
            ["plan", "diff", str(v1), str(v1), "--goal", str(oid)]
        )
        self.assertIn("cannot be compared against itself", stdout)

        other = test_db.add_objective(
            title="Unrelated", target_date="2027-03-01", sport_type="running",
        )
        test_db.save_macrocycle(
            objective_id=other, strategy="s", goals_hash="g",
            constraints_hash="c", mesocycles=[],
        )
        exit_code, stdout, _ = self.run_cli(
            ["plan", "diff", str(v1), "--goal", str(other)]
        )
        self.assertIn("does not belong", stdout)

    def test_plan_diff_single_version(self):
        """A goal with only one plan version has nothing to compare against."""
        oid = test_db.add_objective(
            title="Lonely Goal", target_date="2026-12-15", sport_type="running",
        )
        test_db.save_macrocycle(
            objective_id=oid, strategy="Only strategy", goals_hash="g",
            constraints_hash="c", mesocycles=[],
        )
        exit_code, stdout, _ = self.run_cli(["plan", "diff", "--goal", str(oid)])
        self.assertEqual(exit_code, 0)
        self.assertIn("only one plan version", stdout)

    def test_plan_show_all_and_workouts(self):
        """`plan show --all` renders every planned goal; `--workouts` expands each
        mesocycle's sessions, which are otherwise summarised."""
        first = test_db.add_objective(
            title="First Goal", target_date="2026-08-01", sport_type="running",
        )
        second = test_db.add_objective(
            title="Second Goal", target_date="2026-11-01", sport_type="running",
        )
        unplanned = test_db.add_objective(
            title="Unplanned Goal", target_date="2026-09-01", sport_type="running",
        )
        macro = test_db.save_macrocycle(
            objective_id=first, strategy="First plan", goals_hash="g",
            constraints_hash="c",
            mesocycles=[{"name": "Base", "start_date": "2026-06-01",
                         "end_date": "2026-06-28", "focus": "Aerobic volume."}],
        )
        test_db.save_macrocycle(
            objective_id=second, strategy="Second plan", goals_hash="g",
            constraints_hash="c", mesocycles=[],
        )
        save_workout(test_db,
            date="2026-06-02", sport_type="running", title="Easy Run",
            description="Zone 2", duration_minutes=60, rpe=3, tss=45,
            macrocycle_id=macro,
        )

        exit_code, stdout, _ = self.run_cli(["plan", "show", "--all"])
        self.assertEqual(exit_code, 0)
        self.assertIn("First Goal", stdout)
        self.assertIn("Second Goal", stdout)
        self.assertNotIn("Unplanned Goal", stdout)
        # Summarised by default, expanded with --workouts.
        self.assertIn("1 workout · 1h00 · load 45", stdout)
        self.assertNotIn("Easy Run", stdout)

        exit_code, stdout, _ = self.run_cli(
            ["plan", "show", "--goal", str(first), "--workouts"]
        )
        self.assertEqual(exit_code, 0)
        self.assertIn("Easy Run", stdout)

        exit_code, stdout, _ = self.run_cli(["plan", "show", "--all", "--goal", str(first)])
        self.assertIn("cannot be combined", stdout)

    def test_plan_show_counts_each_session_once_and_no_removal(self):
        """A 60-minute ride eased to 45 by an adapt, and a 40-minute run the same adapt
        replaced with a rest day: the mesocycle holds one session of 45 minutes, not four
        revisions, and neither rest day counts."""
        oid = test_db.add_objective(
            title="Counted Goal", target_date="2026-08-01", sport_type="cycling",
        )
        macro = self._plan(oid, "Ride")
        save_workout(test_db, date="2026-06-03", sport_type="rest", title="Rest Day",
                     duration_minutes=0, tss=0, macrocycle_id=macro)
        save_workout(test_db, date="2026-06-04", sport_type="cycling", title="Long ride",
                     duration_minutes=60, tss=60, macrocycle_id=macro)
        save_workout(test_db, date="2026-06-05", sport_type="running", title="Easy run",
                     duration_minutes=40, tss=40, macrocycle_id=macro)
        with test_db.workout_change(kind="adapt", summary="Tired legs.") as change:
            change.append(date="2026-06-04", sport_type="cycling", title="Long ride",
                          duration_minutes=45, tss=45)
            change.void(date="2026-06-05", sport_type="running", reason="Rest instead.")
            change.append(date="2026-06-05", sport_type="rest", title="Rest Day",
                          duration_minutes=0, tss=0)

        exit_code, stdout, _ = self.run_cli(["plan", "show", "--goal", str(oid), "-w"])
        self.assertEqual(exit_code, 0)
        self.assertIn("1 workout · 45min · load 45", stdout)
        self.assertIn("Long ride (45min · load 45)", stdout)
        self.assertNotIn("60min", stdout)
        self.assertNotIn("Easy run", stdout)
        self.assertNotIn("Rest Day", stdout)

    def _plan(self, oid: int, strategy: str, start="2026-06-01", end="2026-06-28") -> int:
        """A plan version of one mesocycle."""
        return test_db.save_macrocycle(
            objective_id=oid, strategy=strategy, goals_hash="g", constraints_hash="c",
            mesocycles=[{"name": "Base", "start_date": start, "end_date": end,
                         "focus": "Aerobic volume."}],
        )

    def _ticking_clock(self) -> None:
        """The pinned day's clock, a second later at each read: a plan version's supersede
        time and a change's time come off it, and two writes in one command must not tie."""
        start = datetime(2026, 9, 1, 12).astimezone()
        ticks = itertools.count()
        patcher = patch(
            "stamind.clock.now", side_effect=lambda: start + timedelta(seconds=next(ticks)),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _two_versions(self) -> tuple:
        """Version A writes a Thursday ride of 60', a Friday run of 40' and a Saturday ride of
        30'. Then `plan generate` makes version B, whose `workout generate` writes its own
        Thursday ride of 90', drops the Friday run and keeps the Saturday ride."""
        self._ticking_clock()
        oid = test_db.add_objective(
            title="Replanned Goal", target_date="2026-08-01", sport_type="cycling",
        )
        first = self._plan(oid, "A")
        with test_db.workout_change(kind="generate") as change:
            for day, sport, title, minutes in (
                ("2026-06-04", "cycling", "Long ride", 60),
                ("2026-06-05", "running", "Easy run", 40),
                ("2026-06-06", "cycling", "Short ride", 30),
            ):
                change.append(date=day, sport_type=sport, title=title,
                              duration_minutes=minutes, tss=minutes, macrocycle_id=first)
        second = self._plan(oid, "B")
        with test_db.workout_change(kind="generate") as change:
            change.void(date="2026-06-05", sport_type="running", reason="Dropped.")
            change.append(date="2026-06-04", sport_type="cycling", title="Tempo ride",
                          duration_minutes=90, tss=90, macrocycle_id=second)
        return oid, first, second

    def test_the_active_plan_counts_the_sessions_it_kept(self):
        """B kept A's Saturday ride, which still carries A's tag: B counts it, and counts
        it as an adapt later left it."""
        oid, _, _ = self._two_versions()

        exit_code, stdout, _ = self.run_cli(["plan", "show", "--goal", str(oid), "-w"])
        self.assertEqual(exit_code, 0)
        self.assertIn("2 workouts · 2h00 · load 120", stdout)
        self.assertIn("Tempo ride (90min · load 90)", stdout)
        self.assertIn("Short ride (30min · load 30)", stdout)

        with test_db.workout_change(kind="adapt", summary="Short on time.") as change:
            change.append(date="2026-06-06", sport_type="cycling", title="Short ride",
                          duration_minutes=20, tss=20)
        exit_code, stdout, _ = self.run_cli(["plan", "show", "--goal", str(oid)])
        self.assertIn("2 workouts · 1h50 · load 110", stdout)

    def test_a_superseded_plan_shows_its_schedule_as_it_stood_when_superseded(self):
        """`plan show -M A` shows A's three sessions: what B replaced, what B dropped and
        what B kept alike."""
        _, first, _ = self._two_versions()

        exit_code, stdout, _ = self.run_cli(
            ["plan", "show", "--macrocycle", str(first), "-w"]
        )
        self.assertEqual(exit_code, 0)
        self.assertIn("SUPERSEDED", stdout)
        self.assertIn("3 workouts · 2h10 · load 130", stdout)
        self.assertIn("Long ride (60min · load 60)", stdout)
        self.assertIn("Easy run (40min · load 40)", stdout)
        self.assertIn("Short ride (30min · load 30)", stdout)
        self.assertNotIn("Tempo ride", stdout)

    def test_a_plan_rolled_away_from_still_shows_its_own_sessions(self):
        """`plan rollback` to A stamps B superseded before it writes the change that brings
        A's ride back, so `plan show -M B` still lists B's own ride. The sessions lie ahead
        of today, as the rollback restores nothing earlier."""
        self._ticking_clock()
        oid = test_db.add_objective(
            title="Rolled Goal", target_date="2026-12-15", sport_type="cycling",
        )
        first = self._plan(oid, "A", "2026-09-07", "2026-10-04")
        with test_db.workout_change(kind="generate") as change:
            change.append(date="2026-09-10", sport_type="cycling", title="Long ride",
                          duration_minutes=60, tss=60, macrocycle_id=first)
        second = self._plan(oid, "B", "2026-09-07", "2026-10-04")
        with test_db.workout_change(kind="generate") as change:
            change.append(date="2026-09-10", sport_type="cycling", title="Tempo ride",
                          duration_minutes=90, tss=90, macrocycle_id=second)

        exit_code, _, _ = self.run_cli(
            ["plan", "rollback", "--goal", str(oid), "--macrocycle", str(first), "-y"]
        )
        self.assertEqual(exit_code, 0)
        self.assertEqual(test_db.get_workout("2026-09-10", "cycling")["title"], "Long ride")

        exit_code, stdout, _ = self.run_cli(
            ["plan", "show", "--macrocycle", str(second), "-w"]
        )
        self.assertEqual(exit_code, 0)
        self.assertIn("SUPERSEDED", stdout)
        self.assertIn("1 workout · 1h30 · load 90", stdout)
        self.assertIn("Tempo ride (90min · load 90)", stdout)
        self.assertNotIn("Long ride", stdout)

    def test_plan_show_thresholds_snapshot(self):
        """The threshold anchors a plan was generated against are shown among its inputs."""
        oid = test_db.add_objective(
            title="Threshold Goal", target_date="2026-12-15", sport_type="cycling",
        )
        test_db.save_macrocycle(
            objective_id=oid, strategy="Ride", goals_hash="g", constraints_hash="c",
            mesocycles=[], config_snapshot=json.dumps({"ftp": 220.0, "max_hr": 185.0}),
        )
        exit_code, stdout, _ = self.run_cli(["plan", "show", "--goal", str(oid), "-v"])
        self.assertEqual(exit_code, 0)
        self.assertIn("Thresholds considered:", stdout)
        self.assertIn("ftp: 220", stdout)
        self.assertIn("max_hr: 185", stdout)

    def test_plan_show_surfaces_tactical_constraints(self):
        """A tactical (replan=0) constraint reached the LLM prompt even though it never
        fingerprints the plan, so `plan show` must not render it as if nothing was active:
        the plan-shaping list is legitimately empty, but the tactical one still shows."""
        oid = test_db.add_objective(
            title="Tactical Goal", target_date="2026-12-15", sport_type="running",
        )
        test_db.save_macrocycle(
            objective_id=oid, strategy="Run", goals_hash="g", constraints_hash="c",
            mesocycles=[],
            constraints_snapshot=json.dumps([]),
            all_constraints_snapshot=json.dumps([{
                "id": 9, "title": "no run Thursday", "start_date": "2026-06-05",
                "end_date": "2026-06-05", "rest": 0, "description": None, "replan": 0,
            }]),
        )
        exit_code, stdout, _ = self.run_cli(["plan", "show", "--goal", str(oid), "-v"])
        self.assertEqual(exit_code, 0)
        self.assertIn("Constraints considered (plan-shaping):", stdout)
        self.assertIn("Also active (tactical", stdout)
        self.assertIn("no run Thursday", stdout)

    @patch("stamind.runtime.garmin")
    @patch("stamind.runtime.coach_service")
    def test_accepting_a_plan_with_no_goal_reports_instead_of_crashing(
        self, mock_coach, mock_garmin
    ):
        """Accepting a proposal that names no goal, with nothing upcoming to fall back on,
        used to raise NameError — swallowed by the handler's blanket except and surfaced
        only as an error string."""
        mock_coach.plan_generate.return_value = {
            "strategy": "Unattached strategy",
            "mesocycles": [{"name": "Base", "start_date": "2026-08-01",
                            "end_date": "2026-08-28", "focus": "Aerobic"}],
            "reused": False,
            "goal": None,
        }
        mock_coach.plan_apply.return_value = None

        exit_code, stdout, _ = self.run_cli(["plan", "generate"], input_value="y")

        self.assertEqual(exit_code, 0)
        self.assertNotIn("next_goal", stdout)
        self.assertNotIn("Error during plan generation", stdout)
        self.assertIn("No goal to attach", stdout)
        mock_coach.plan_apply.assert_called_once()
        self.assertIsNone(mock_coach.plan_apply.call_args[0][0])


class TestCliPlanRetrospectives(unittest.TestCase):
    """`plan show -vv` and `plan retrospective` show the retrospective records, `plan
    retro redo` has one written again, and deleting a plan deletes them
    (DESIGN_cycle_retrospective.md §6, §8, §9).
    It is Monday 2 November: two mesocycles are finished and a third is under way."""

    NUMBERS = {
        "sessions_done": 5, "sessions_planned": 6, "duration_sec": 36000.0,
        "load_planned": 400.0, "load_done": 380.0, "fitness_start": 50.0,
        "fitness_end": 53.0, "benchmarks": [],
    }
    WRITTEN = {
        "record": "For: build easy volume.\nHappened: on target.\nCame out: fitness rose.",
        "athlete_line": "You kept your training steady.",
    }

    @classmethod
    def setUpClass(cls):
        global test_db
        test_db = Database(db_path=TEST_DB_PATH)
        rebind_test_db(test_db)

    def setUp(self):
        clear_all_tables(test_db)
        pin_clock(self, "2026-11-02")
        self.goal = test_db.add_objective("Alpe du Zwift", "2026-12-22", "cycling")
        test_db.save_macrocycle(self.goal, "strategy", "gh", "ch", [
            {"name": name, "start_date": start, "end_date": end, "focus": "easy volume"}
            for name, start, end in (
                ("Base 1", "2026-09-14", "2026-10-04"),
                ("Base 2", "2026-10-05", "2026-10-25"),
                ("Build", "2026-10-26", "2026-11-15"),
            )
        ])
        cycle_records.date_check(test_db, "2026-11-02")
        self.base1, self.base2 = [r["id"] for r in test_db.get_retrospectives(self.goal)]
        test_db.write_retrospective(self.base1, self.NUMBERS, "For: the old lines.", "Old.")
        test_db.set_retrospective_words(self.base1, "felt fresh")
        for target in ("stamind.runtime.garmin", "stamind.runtime.calendar_syncer"):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        client = patch("stamind.coach.engine.openrouter_client")
        self.client = client.start()
        self.addCleanup(client.stop)
        self.client.complete.return_value = dict(self.WRITTEN)

    def _after(self, out, in_order):
        """Checks that `out` holds every text of `in_order`, in that order, and returns
        what follows the last one."""
        at = 0
        for text in in_order:
            self.assertIn(text, out[at:], f"{text!r} is missing or out of place")
            at = out.index(text, at) + len(text)
        return out[at:]

    def _record_the_plan(self):
        """Moves the clock to Monday 16 November: the last mesocycle ended yesterday, so
        the date check records the plan. Writes that record and returns it."""
        pin_clock(self, "2026-11-16")
        cycle_records.date_check(test_db, "2026-11-16")
        plan = test_db.get_retrospectives(self.goal, "plan")[0]
        test_db.write_retrospective(plan["id"], self.NUMBERS, "For: the whole plan.", "Done.")
        return plan

    def test_plan_show_leaves_the_records_out_below_vv(self):
        for flags in ([], ["-v"]):
            code, out, _ = run_cli(["plan", "show"] + flags)
            self.assertEqual(code, 0)
            self.assertNotIn("Retrospective", out)
            self.assertNotIn("For: the old lines.", out)

    def test_plan_show_vv_puts_each_record_under_its_focus(self):
        """Base 1 is written, Base 2 is not written yet, and Build is under way."""
        code, out, _ = run_cli(["plan", "show", "-vv"])
        self.assertEqual(code, 0)
        after_build = self._after(out, [
            "Base 1", "[Mesocycle ID: ", "easy volume", "Retrospective (finished):",
            "Sessions 5 of 6 · load 380 of 400 TSS · 10h00", "For: the old lines.",
            'Athlete: "felt fresh"', 'Said to the athlete: "Old."',
            "Base 2", "easy volume", "Retrospective (finished):", "not written yet",
            "Build", "easy volume",
        ])
        self.assertNotIn("Retrospective", after_build)
        self.assertNotIn("Retrospective ID", out)
        # An empty line parts the focus from the record.
        self.assertRegex(out, r"easy volume\n\n +Retrospective \(finished\):")

    def test_plan_show_vv_prints_the_record_of_the_plan_under_the_strategy(self):
        self._record_the_plan()
        code, out, _ = run_cli(["plan", "show", "-v", "-v"])
        self.assertEqual(code, 0)
        self._after(out, [
            "Macrocycle Strategy", "strategy\n\nPlan Retrospective (finished):",
            "For: the whole plan.", "Mesocycle Timeline",
        ])

    def test_plan_retrospective_puts_each_record_under_its_mesocycle(self):
        """Base 1 is written, Base 2 is not written yet, and Build is under way."""
        code, out, _ = run_cli(["plan", "retrospective"])
        self.assertEqual(code, 0)
        self._after(out, [
            "Plan Retrospective", "no retrospective yet", "Mesocycle Timeline",
            "Base 1", "[Mesocycle ID: ",
            f"Retrospective (finished) [Retrospective ID: {self.base1}]:",
            "Sessions 5 of 6 · load 380 of 400 TSS · 10h00", "For: the old lines.",
            'Athlete: "felt fresh"', 'Said to the athlete: "Old."',
            "Base 2", "[Mesocycle ID: ",
            f"Retrospective (finished) [Retrospective ID: {self.base2}]:", "not written yet",
            "Build", "[Mesocycle ID: ", "Day 8/21", "no retrospective yet",
        ])
        # The plan's own descriptions stay out.
        self.assertNotIn("easy volume", out)

    def test_plan_retrospective_keeps_a_mesocycle_the_plan_no_longer_holds(self):
        """`plan generate` wrote a new version that starts with Build: the two finished
        mesocycles are not in it, and their records still open the timeline."""
        test_db.save_macrocycle(self.goal, "strategy", "gh", "ch", [{
            "name": "Build", "start_date": "2026-10-26", "end_date": "2026-11-15",
            "focus": "easy volume",
        }])
        code, out, _ = run_cli(["plan", "retrospective"])
        self.assertEqual(code, 0)
        self._after(out, [
            "Base 1", "not in this plan version", "For: the old lines.",
            "Base 2", "not in this plan version", "Build", "[Mesocycle ID: ",
        ])

    def test_plan_retrospective_prints_the_record_of_the_plan_first(self):
        """The plan's record stands where `plan show` prints the strategy."""
        plan = self._record_the_plan()
        code, out, _ = run_cli(["plan", "retrospective", "--goal", str(self.goal)])
        self.assertEqual(code, 0)
        self._after(out, [
            f"Plan Retrospective (finished) [Retrospective ID: {plan['id']}]:",
            "For: the whole plan.", "Mesocycle Timeline",
        ])

    def test_redo_writes_the_record_again_and_keeps_the_words(self):
        code, out, _ = run_cli(["plan", "retro", "redo", str(self.base1)])
        self.assertEqual(code, 0)
        record = test_db.get_retrospective(self.base1)
        self.assertEqual(record["body"], self.WRITTEN["record"])
        self.assertEqual(record["athlete_line"], self.WRITTEN["athlete_line"])
        self.assertEqual(record["athlete_words"], "felt fresh")
        self.assertEqual(record["numbers"]["sessions_planned"], 0)
        self.assertIn(f"Retrospective {self.base1} written again.", out)
        self.assertIn("For: build easy volume.", out)
        self.assertEqual(test_db.waiting_queue_items(), [])

    def test_redo_with_words_replaces_them_first(self):
        code, _, _ = run_cli(
            ["plan", "retro", "redo", str(self.base1), "--words", "I was ill in week 2"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            test_db.get_retrospective(self.base1)["athlete_words"], "I was ill in week 2"
        )
        self.assertIn("I was ill in week 2", self.client.complete.call_args[0][1])

    def test_redo_with_clear_words_removes_them(self):
        code, _, _ = run_cli(["plan", "retro", "redo", str(self.base1), "--clear-words"])
        self.assertEqual(code, 0)
        self.assertIsNone(test_db.get_retrospective(self.base1)["athlete_words"])
        self.assertNotIn("THE ATHLETE'S WORDS", self.client.complete.call_args[0][1])

    def test_a_failed_redo_keeps_what_the_record_held(self):
        self.client.complete.side_effect = ValueError("no answer")
        code, out, _ = run_cli(["plan", "retro", "redo", str(self.base1)])
        self.assertEqual(code, 1)
        self.assertIn("keeps what it held", out)
        self.assertEqual(test_db.get_retrospective(self.base1)["body"], "For: the old lines.")

    def test_redo_refuses_an_id_that_is_not_a_record(self):
        code, out, _ = run_cli(["plan", "retro", "redo", "999"])
        self.assertEqual(code, 1)
        self.assertIn("not found", out)
        self.client.complete.assert_not_called()

    def test_plan_rm_names_the_records_and_deletes_them(self):
        code, out, _ = run_cli(["plan", "rm", str(self.goal)], input_value="y")
        self.assertEqual(code, 0)
        self.assertIn("2 retrospective record(s)", out)
        self.assertEqual(test_db.get_retrospectives(), [])


class TestPlanMarkdown(unittest.TestCase):
    """Plan Markdown CLI rendering, summary excerpts, and line-aware diff
    (DESIGN_plan_markdown.md §9)."""

    @classmethod
    def setUpClass(cls):
        global test_db
        test_db = Database(db_path=TEST_DB_PATH)
        rebind_test_db(test_db)

    def setUp(self):
        clear_all_tables(test_db)
        pin_clock(self, "2026-09-01")

    def test_plan_show_verbose_renders_markdown_and_preserves_newlines(self):
        oid = test_db.add_objective(
            title="Winter Tour", target_date="2027-04-01", sport_type="ski_touring",
        )
        test_db.save_macrocycle(
            objective_id=oid,
            strategy="### Season Arc\n\nBuild **aerobic** depth.\n\n- Keep Z2 easy\n- Lift twice",
            summary="Build aerobic depth through winter.",
            goals_hash="g", constraints_hash="c",
            mesocycles=[{
                "name": "Base", "start_date": "2026-09-01", "end_date": "2026-10-01",
                "focus": "### Key Targets\n\n- 8h/week\n- Two strength days",
                "summary": "Aerobic base and strength.",
            }],
        )
        code, out, _ = run_cli(["plan", "show", "-v"])
        self.assertEqual(code, 0)
        self.assertIn("  Season Arc\n\n  Build aerobic depth.\n\n  • Keep Z2 easy\n  • Lift twice",
                      out)
        # Mesocycle focus keeps headings and bullets on separate lines (no collapsed paragraph).
        self.assertIn("Key Targets\n\n", out)
        self.assertIn("• 8h/week\n", out)
        self.assertIn("• Two strength days", out)
        self.assertNotIn("### Key Targets", out)

    @patch("stamind.runtime.garmin")
    @patch("stamind.runtime.coach_service")
    def test_plan_generate_preview_renders_markdown_with_blank_line_between_mesos(
        self, mock_coach, _garmin
    ):
        mock_coach.plan_generate.return_value = {
            "strategy": "### Philosophy\n\nStay **consistent**.",
            "mesocycles": [
                {"name": "Base", "start_date": "2026-09-01", "end_date": "2026-09-28",
                 "focus": "### Focus\n\n- Easy volume"},
                {"name": "Build", "start_date": "2026-09-29", "end_date": "2026-10-26",
                 "focus": "### Focus\n\n- Tempo climbs"},
            ],
            "reused": False, "goal": None,
        }
        code, out, _ = run_cli(["plan", "generate"])
        self.assertEqual(code, 0)
        self.assertIn("  Philosophy\n\n  Stay consistent.", out)
        self.assertIn("  • Easy volume\n\n- Build (2026-09-29 to 2026-10-26)", out)

    def test_plan_versions_prefers_plain_summary_over_markdown_strategy(self):
        oid = test_db.add_objective(
            title="Spring Trail", target_date="2027-04-01", sport_type="running",
        )
        meso = [{"name": "Base", "start_date": "2026-09-01", "end_date": "2026-10-01",
                 "focus": "Base"}]
        test_db.save_macrocycle(
            objective_id=oid, strategy="### Old Heading\n\nOld markdown body.",
            summary="   ", goals_hash="g", constraints_hash="c", mesocycles=meso,
        )
        test_db.save_macrocycle(
            objective_id=oid, strategy="### New Heading\n\nNew markdown body.",
            summary="Clean two-sentence plain summary.",
            goals_hash="g", constraints_hash="c", mesocycles=meso,
        )
        code, out, _ = run_cli(["plan", "versions"])
        self.assertEqual(code, 0)
        self.assertIn("Clean two-sentence plain summary.", out)
        self.assertNotIn("New Heading", out)
        self.assertIn("### Old Heading Old markdown body.", out)

    def test_plan_diff_splits_markdown_headings_bullets_and_tables_by_line(self):
        from stamind.plan_versions import diff_prose, split_sentences

        self.assertEqual(
            split_sentences("Build base. Then sharpen."),
            ["Build base.", "Then sharpen."],
        )
        old_md = (
            "### Weekly Template\n\n"
            "Keep easy days easy. Stay patient.\n\n"
            "- Mon: Rest\n"
            "- Tue: Tempo\n\n"
            "| Day | Load |\n"
            "| --- | --- |\n"
            "| Mon | 0 |"
        )
        new_md = old_md.replace("- Tue: Tempo", "- Tue: Threshold")
        self.assertEqual(
            split_sentences(old_md),
            [
                "### Weekly Template",
                "Keep easy days easy.",
                "Stay patient.",
                "- Mon: Rest",
                "- Tue: Tempo",
                "| Day | Load |",
                "| --- | --- |",
                "| Mon | 0 |",
            ],
        )
        diff = diff_prose(old_md, new_md)
        self.assertTrue(diff["changed"])
        self.assertFalse(diff["rewritten"])
        self.assertEqual(diff["groups"], [{"removed": ["- Tue: Tempo"],
                                           "added": ["- Tue: Threshold"]}])

    @patch("stamind.cli.status.ensure_recent_data")
    def test_status_renders_markdown_cycle_focus_and_omits_blank_focus(self, _ens):
        oid = test_db.add_objective(
            title="Winter Tour", target_date="2027-04-01", sport_type="ski_touring",
        )
        test_db.save_macrocycle(
            objective_id=oid, strategy="Strategy", goals_hash="g", constraints_hash="c",
            mesocycles=[{
                "name": "Base", "start_date": "2026-08-25", "end_date": "2026-09-25",
                "focus": "### Focus\n\n- Keep **easy** days easy",
            }],
        )
        code, out, _ = run_cli(["status"])
        self.assertEqual(code, 0)
        self.assertIn("Cycle Focus:\n  Focus\n\n  • Keep easy days easy", out)

        test_db.save_macrocycle(
            objective_id=oid, strategy="Strategy", goals_hash="g", constraints_hash="c",
            mesocycles=[{
                "name": "Base", "start_date": "2026-08-25", "end_date": "2026-09-25",
                "focus": "   \n  ",
            }],
        )
        code, out, _ = run_cli(["status"])
        self.assertEqual(code, 0)
        self.assertNotIn("Cycle Focus:", out)
