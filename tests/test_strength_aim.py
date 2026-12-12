"""What the plan wants of strength in each mesocycle (DESIGN_strength_season.md): the check
where the plan is saved, the prompts' line, the preview, `plan show`,
`plan diff`, the plan page's snapshot and the strength planner's mesocycle line. The taper's
light mark is tested through the strength planner in `test_strength_planner.py`."""
import unittest
from datetime import datetime
from unittest.mock import patch

from tests import test_db_path
from tests.helpers import clear_all_tables, pin_clock, rebind_test_db, run_cli

from stamind import calendar_days, plan_versions
from stamind.cli.common import strength_line
from stamind.cli.render import plan_page
from stamind.coach.formatting import mesocycle_text
from stamind.coach.service import coach_service
from stamind.db import Database
from stamind.db.periodization import repair_mesocycle_contiguity
from stamind.strength.planner_prompt import _mesocycle_for

TEST_DB_PATH = test_db_path("test_strength_aim.db")
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)

ALPE = "Threshold / Alpe-Specific Durability"


def _meso(name, start, end, aim=None, deload=None):
    meso = {"name": name, "start_date": start, "end_date": end, "focus": "f"}
    if aim is not None:
        meso["strength_aim"] = aim
    if deload is not None:
        meso["deload_start"] = deload
    return meso


def _goal():
    return test_db.add_objective(title="Alpe du Zwift", target_date="2026-12-22",
                                 sport_type="cycling")


def _save(goal_id, *mesocycles):
    return test_db.save_macrocycle(
        objective_id=goal_id, strategy="s", goals_hash="g", constraints_hash="c",
        mesocycles=list(mesocycles),
    )


AIM_WORDS = (
    ("build", "builds"),
    ("hold", "holds"),
    ("hold_legs", "holds in the legs, builds elsewhere"),
    ("taper", "tapers"),
)


class CheckTest(unittest.TestCase):

    def test_an_aim_is_lower_cased_and_kept(self):
        for raw, expected in ((" Hold ", "hold"), (" Hold_Legs ", "hold_legs"),
                              ("build", "build"), ("taper", "taper")):
            with self.subTest(aim=raw):
                repaired, notes = repair_mesocycle_contiguity([
                    _meso(ALPE, "2026-11-30", "2026-12-22", aim=raw),
                ])
                self.assertEqual(repaired[0]["strength_aim"], expected)
                self.assertEqual(notes, [])
                self.assertEqual(repair_mesocycle_contiguity(repaired), (repaired, []))

    def test_another_value_is_dropped_and_named(self):
        for raw in ("maintain", 123):
            with self.subTest(aim=raw):
                repaired, notes = repair_mesocycle_contiguity([
                    _meso(ALPE, "2026-11-30", "2026-12-22", aim=raw),
                ])
                self.assertIsNone(repaired[0]["strength_aim"])
                self.assertEqual(
                    notes,
                    [f"{ALPE}: strength aim '{raw}' is not build, hold, hold_legs or taper; "
                     "left unstated"],
                )

    def test_missing_or_blank_aim_stays_none_without_a_note(self):
        for raw in (None, "", "   "):
            with self.subTest(aim=raw):
                meso = _meso(ALPE, "2026-11-30", "2026-12-22")
                if raw is not None:
                    meso["strength_aim"] = raw
                repaired, notes = repair_mesocycle_contiguity([meso])
                self.assertIsNone(repaired[0].get("strength_aim"))
                self.assertEqual(notes, [])

    def test_plan_apply_prints_the_note_as_a_plan_repair(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        with patch("stamind.coach.service.planning.notice") as notice:
            coach_service.plan_apply(_goal(), "s", [_meso(ALPE, "2026-11-30", "2026-12-22",
                                                          aim="maintain")])
        notice.assert_called_once()
        self.assertTrue(notice.call_args[0][0].startswith("Note: plan repaired — " + ALPE))


class PromptLineTest(unittest.TestCase):

    def test_the_line_ends_with_the_aim_after_the_deload(self):
        line = mesocycle_text(_meso(ALPE, "2026-11-30", "2026-12-22", aim="hold",
                                    deload="2026-12-16"))
        self.assertTrue(line.endswith("Deload 2026-12-16 to 2026-12-22. Strength holds."), line)

    def test_all_four_aims_print_their_words_and_missing_or_unknown_is_omitted(self):
        for aim, words in AIM_WORDS:
            with self.subTest(aim=aim):
                line = mesocycle_text(_meso(ALPE, "2026-11-30", "2026-12-22", aim=aim))
                self.assertTrue(line.endswith(f" Strength {words}."), line)
        for aim in (None, "maintain"):
            with self.subTest(aim=aim):
                line = mesocycle_text(_meso(ALPE, "2026-11-30", "2026-12-22", aim=aim))
                self.assertTrue(line.endswith(": f"), line)


class PlanDiffTest(unittest.TestCase):

    def test_a_changed_aim_is_a_change_of_its_mesocycle(self):
        old = _meso(ALPE, "2026-11-30", "2026-12-22", aim="build")
        new = _meso(ALPE, "2026-11-30", "2026-12-22", aim="hold_legs")
        entry = plan_versions.diff_mesocycles([old], [new])[0]
        self.assertEqual(entry["change"], "changed")
        self.assertEqual(entry["fields"], [
            {"field": "strength_aim", "from": "build", "to": "hold_legs"},
        ])


class TerminalTest(unittest.TestCase):

    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        pin_clock(self, "2026-11-29")
        self.goal_id = _goal()

    def test_strength_line_prints_each_aim_and_blanks_missing_or_unknown(self):
        for aim, words in AIM_WORDS:
            with self.subTest(aim=aim):
                self.assertEqual(
                    strength_line(_meso(ALPE, "2026-11-30", "2026-12-22", aim=aim)),
                    f"Strength: {words}",
                )
        for aim in (None, "maintain"):
            with self.subTest(aim=aim):
                self.assertEqual(
                    strength_line(_meso(ALPE, "2026-11-30", "2026-12-22", aim=aim)),
                    "",
                )

    def test_the_preview_prints_the_aim_and_says_when_there_is_none(self):
        goal = test_db.get_objective(self.goal_id)
        with patch("stamind.runtime.garmin"), patch("stamind.runtime.coach_service") as coach:
            coach.plan_generate.return_value = {
                "strategy": "s", "reused": False, "goal": goal,
                "mesocycles": [_meso("Build", "2026-11-29", "2026-12-03", aim="build"),
                               _meso("Hold", "2026-12-04", "2026-12-07", aim="hold"),
                               _meso("Legs", "2026-12-08", "2026-12-11", aim="hold_legs"),
                               _meso("Taper", "2026-12-12", "2026-12-15", aim="taper"),
                               _meso("Unsaid", "2026-12-16", "2026-12-18"),
                               _meso("Wrong", "2026-12-19", "2026-12-22", aim="maintain")],
            }
            coach.plan_apply.return_value = self.goal_id
            _, stdout, _ = run_cli(["plan", "generate", "--goal", str(self.goal_id)], "y")
        self.assertIn("Strength: builds", stdout)
        self.assertIn("Strength: holds\n", stdout)
        self.assertIn("Strength: holds in the legs, builds elsewhere", stdout)
        self.assertIn("Strength: tapers", stdout)
        self.assertEqual(stdout.count("Strength: not stated"), 2)

    def test_plan_show_prints_the_aim_of_a_mesocycle_that_has_one(self):
        _save(self.goal_id, _meso("Build", "2026-11-29", "2026-12-05"),
              _meso("Unknown", "2026-12-06", "2026-12-10", aim="build"),
              _meso(ALPE, "2026-12-11", "2026-12-22", aim="hold_legs"))
        with test_db._get_connection() as conn:
            conn.execute(
                "UPDATE mesocycles SET strength_aim = 'bogus' WHERE name = 'Unknown'"
            )
            conn.commit()
        _, stdout, _ = run_cli(["plan", "show"])
        self.assertIn("Strength: holds in the legs, builds elsewhere", stdout)
        self.assertEqual(stdout.count("Strength:"), 1)


class PlanViewTest(unittest.TestCase):

    def test_the_snapshot_carries_a_on_every_mesocycle(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        pin_clock(self, "2026-11-29")
        _save(_goal(), _meso("Build", "2026-11-02", "2026-11-29"),
              _meso("Hold", "2026-11-30", "2026-12-13", aim="hold"),
              _meso(ALPE, "2026-12-14", "2026-12-22", aim="hold_legs"))
        cal = calendar_days.gather(test_db, "2026-11-23", "2026-12-27", "2026-11-29")
        meso = plan_page.snapshot(cal, datetime(2026, 11, 29, 7, 0))["meso"]
        self.assertEqual([m["a"] for m in meso], ["build", "hold", "hold_legs"])


class StrengthPlannerTest(unittest.TestCase):

    def test_a_mesocycle_with_no_or_unknown_aim_adds_nothing_to_the_line(self):
        for aim in (None, "maintain"):
            with self.subTest(aim=aim):
                meso = _meso(ALPE, "2026-11-30", "2026-12-27", aim=aim)
                self.assertTrue(
                    _mesocycle_for("2026-12-07", {"2026-12-07": meso}).endswith("of 4")
                )

    def test_the_mesocycle_line_ends_with_each_of_the_four_aims(self):
        for aim, words in AIM_WORDS:
            with self.subTest(aim=aim):
                meso = _meso(ALPE, "2026-11-30", "2026-12-27", aim=aim)
                line = _mesocycle_for("2026-12-07", {"2026-12-07": meso})
                self.assertTrue(line.endswith(f", strength {words}"), line)


if __name__ == "__main__":
    unittest.main()
