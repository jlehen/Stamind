"""The lifts by date, by movement and by muscle (DESIGN_strength_progress.md): an exercise's
groups (§3, §8), the marks against its previous time (§5), the prescription a logged day stood
for (§5, D12), the record read from the database (§6), and `sm progress strength` with the
`strength log` that now runs it (§7)."""
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime

from tests import test_db_path
from tests.helpers import clear_all_tables, pin_clock, rebind_test_db, run_cli, save_workout

TEST_DB_PATH = test_db_path("test_strength_progress.db")

from stamind.db import Database
import stamind_cli  # noqa: F401 — the CLI binds its handles at import, before the rebind

from stamind import clock, settings
from stamind.cli.render import strength_page
from stamind.strength import history, progress, vocabulary

if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


def tearDownModule():
    try:
        os.remove(TEST_DB_PATH)
    except OSError:
        pass


BELT_SQUAT = "SQUAT/BELT_SQUAT"
BENCH = "BENCH_PRESS/BENCH_PRESS"
PULL_UP = "PULL_UP/PULL_UP"
PULLDOWN = "PULL_UP/LAT_PULLDOWN"
FLYE = "FLYE/ONE_ARM_CABLE_FLYE"
FACE_PULL = "BANDED_EXERCISES/FACE_PULL"
CURL = "CURL/DUMBBELL_BICEPS_CURL"
PLANK = "PLANK/PLANK"
CHAIN = "HIP_RAISE/KETTLEBELL_SWING>SHOULDER_STABILITY/KETTLEBELL_HALO"


def done(reps, kg, warmup=None, named_by="athlete"):
    return {"reps": reps, "load_kg": kg, "duration_sec": None, "named_by": named_by,
            "card": None, "warmup": warmup, "note": ""}


def lift(date, key, *sets):
    return progress.Lift(date, key, [dict(one, exercise=key) for one in sets])


def day(date, *lifts, light=False):
    return progress.Day(date, light, "", list(lifts))


def marks(days):
    """Every lift's marks in words, day by day, after marking them oldest first."""
    progress.mark(days)
    return [[[mark.text for mark in one.marks] for one in each.lifts] for each in days]


class GroupsTest(unittest.TestCase):
    """§3.2, §3.3, §8: one function gives an exercise's groups under each grouping."""

    def test_a_main_lift_is_under_its_pattern_and_its_main_muscles(self):
        self.assertEqual(vocabulary.groups(PULLDOWN),
                         {"movement": ["pull_vertical"], "muscle": ["LATS"]})

    def test_an_isolation_lift_is_under_its_main_muscles_by_movement_too(self):
        self.assertEqual(vocabulary.groups(FLYE), {"movement": ["CHEST"], "muscle": ["CHEST"]})

    def test_a_lift_with_two_main_muscles_is_under_both(self):
        self.assertEqual(vocabulary.groups(BELT_SQUAT)["muscle"], ["GLUTES", "QUADS"])

    def test_a_chain_is_under_each_of_its_movements_groups(self):
        """Choice 6: the swing is a hinge, the halo an isolation shoulder lift."""
        self.assertEqual(vocabulary.groups(CHAIN), {
            "movement": ["hinge", "SHOULDERS"], "muscle": ["GLUTES", "HIPS", "SHOULDERS"],
        })

    def test_a_lift_with_no_main_muscle_or_unknown_is_under_other(self):
        for key in (FACE_PULL, "SQUAT/MOON_SQUAT"):
            self.assertEqual(vocabulary.groups(key), {"movement": ["other"], "muscle": ["other"]})

    def test_the_fixed_order_is_upper_core_lower_patterns_first(self):
        order = vocabulary.group_order("movement")
        self.assertLess(order.index("pull_vertical"), order.index("CHEST"))
        self.assertLess(order.index("TRICEPS"), order.index("core_carry"))
        self.assertLess(order.index("LOWER_BACK"), order.index("squat"))
        self.assertEqual(order[-1], "other")
        self.assertNotIn("squat", vocabulary.group_order("muscle"))
        self.assertEqual((vocabulary.group_name("pull_vertical"), vocabulary.group_mark("LATS")),
                         ("Vertical pull", "💪"))
        self.assertEqual(vocabulary.group_name("LOWER_BACK"), "Lower back")

    def test_groups_come_most_recent_first_ties_in_the_fixed_order(self):
        """D22. On the same day the squat (lower) comes after the pulldown (upper)."""
        days = [day("2026-11-30", lift("2026-11-30", FLYE, done(5, 30))),
                day("2026-12-07", lift("2026-12-07", BELT_SQUAT, done(5, 140)),
                    lift("2026-12-07", PULLDOWN, done(6, 120)))]
        found = progress.grouped(days, "movement")
        self.assertEqual([group.id for group in found], ["pull_vertical", "squat", "CHEST"])
        by_muscle = progress.grouped(days, "muscle")
        self.assertEqual([group.id for group in by_muscle], ["LATS", "GLUTES", "QUADS", "CHEST"])
        self.assertEqual(by_muscle[1].days[0].lifts[0].key, BELT_SQUAT)


class MarksTest(unittest.TestCase):
    """§5: kg and volume against the same exercise's previous day that was not light."""

    def test_the_heaviest_load_and_the_volume_against_the_previous_time(self):
        """The belt squat of 7 Dec against 150 kg on 30 Nov."""
        days = [day("2026-11-30", lift("2026-11-30", BELT_SQUAT, done(6, 120), done(6, 150))),
                day("2026-12-07", lift("2026-12-07", BELT_SQUAT, done(5, 120), done(5, 140)))]
        self.assertEqual(marks(days), [[["new"]], [["▼ 10 kg", "▼ 20% vol"]]])
        self.assertEqual([one.way for one in days[1].lifts[0].marks], ["down", "down"])

    def test_more_sets_at_the_same_load_is_volume_alone(self):
        days = [day("2026-12-04", lift("2026-12-04", BENCH, done(6, 65), done(6, 65))),
                day("2026-12-07", lift("2026-12-07", BENCH, done(7, 65), done(7, 65), done(7, 65)))]
        self.assertEqual(marks(days)[1], [["▲ 75% vol"]])

    def test_equal_days_carry_nothing(self):
        days = [day(f"2026-12-0{n}", lift(f"2026-12-0{n}", BENCH, done(6, 65))) for n in (4, 7)]
        self.assertEqual(marks(days)[1], [[]])

    def test_a_light_day_has_no_arrows_and_is_skipped_as_a_previous_time(self):
        """The lat pulldown equals 13 Nov exactly when the light day between is skipped."""
        days = [day("2026-11-13", lift("2026-11-13", PULLDOWN, done(6, 120))),
                day("2026-11-16", lift("2026-11-16", PULLDOWN, done(6, 100)), light=True),
                day("2026-12-04", lift("2026-12-04", PULLDOWN, done(6, 120)))]
        self.assertEqual(marks(days), [[["new"]], [[]], [[]]])

    def test_a_bodyweight_lift_gaining_load_marks_kg_and_counts_reps(self):
        """D13: the added load is the kg mark's; volume is reps."""
        days = [day("2026-12-01", lift("2026-12-01", PULL_UP, done(8, None), done(8, None))),
                day("2026-12-04", lift("2026-12-04", PULL_UP, done(8, 10), done(8, 10))),
                day("2026-12-07", lift("2026-12-07", PULL_UP, done(9, 10), done(9, 10)))]
        self.assertEqual(marks(days), [[["new"]], [["▲ 10 kg"]], [["▲ 13% vol"]]])

    def test_a_day_counted_in_seconds_has_no_marks_and_is_never_a_previous_time(self):
        timed = dict(done(None, None), duration_sec=45.0)
        days = [day("2026-12-01", lift("2026-12-01", PLANK, done(60, None))),
                day("2026-12-04", lift("2026-12-04", PLANK, timed)),
                day("2026-12-07", lift("2026-12-07", PLANK, done(90, None)))]
        self.assertEqual(marks(days), [[["new"]], [[]], [["▲ 50% vol"]]])

    def test_a_day_with_a_load_not_entered_is_never_a_previous_time(self):
        days = [day("2026-12-01", lift("2026-12-01", BENCH, done(6, 60))),
                day("2026-12-04", lift("2026-12-04", BENCH, done(6, None))),
                day("2026-12-07", lift("2026-12-07", BENCH, done(6, 65)))]
        self.assertEqual(marks(days), [[["new"]], [[]], [["▲ 5 kg", "▲ 8% vol"]]])

    def test_a_lift_never_given_a_load_has_no_mark_after_its_first_day(self):
        days = [day(f"2026-12-0{n}", lift(f"2026-12-0{n}", CURL, done(10, None))) for n in (1, 4)]
        self.assertEqual(marks(days), [[["new"]], [[]]])

    def test_warm_ups_leave_the_volume_when_both_days_carry_the_tag(self):
        """§6: the second warm-up of 7 Dec is not main work."""
        before = lift("2026-12-04", BENCH, done(8, 40, True), done(7, 65, False))
        after = lift("2026-12-07", BENCH, done(8, 40, True), done(5, 55, True),
                     done(7, 65, False))
        self.assertEqual(marks([day("2026-12-04", before), day("2026-12-07", after)])[1], [[]])

    def test_a_day_without_tags_makes_both_days_count_every_set(self):
        before = lift("2026-12-04", BENCH, done(8, 40), done(7, 65))
        after = lift("2026-12-07", BENCH, done(8, 40, True), done(7, 65, False))
        self.assertEqual(marks([day("2026-12-04", before), day("2026-12-07", after)])[1], [[]])
        after = lift("2026-12-07", BENCH, done(8, 40, True), done(5, 55, True),
                     done(7, 65, False))
        self.assertEqual(marks([day("2026-12-04", before), day("2026-12-07", after)])[1],
                         [["▲ 35% vol"]])

    def test_a_name_only_the_watch_guessed_has_no_mark_and_is_never_a_previous_time(self):
        """D11. The first day the athlete named is the lift's first day."""
        days = [day("2026-12-01", lift("2026-12-01", BENCH, done(6, 40, named_by="watch"))),
                day("2026-12-04", lift("2026-12-04", BENCH, done(6, 60))),
                day("2026-12-07", lift("2026-12-07", BENCH, done(6, 80, named_by="watch")))]
        self.assertEqual(marks(days), [[[]], [["new"]], [[]]])
        self.assertEqual(days[2].lifts[0].done, "1×6 @ 80 (watch)")

    def test_a_chain_compares_with_the_same_chain_only(self):
        """Choice 6: a swing on its own is another exercise."""
        days = [day("2026-12-01", lift("2026-12-01", "HIP_RAISE/KETTLEBELL_SWING", done(10, 24))),
                day("2026-12-04", lift("2026-12-04", CHAIN, done(8, 16))),
                day("2026-12-07", lift("2026-12-07", CHAIN, done(8, 20)))]
        self.assertEqual(marks(days)[1:], [[["new"]], [["▲ 4 kg", "▲ 25% vol"]]])


class _RecordCase(unittest.TestCase):
    """The database: logs ingested from the page, and sets read from Garmin."""

    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        pin_clock(self, "2026-12-09")
        settings.write(settings.STRENGTH_SETS_SINCE, "2026-09-01")
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, True)
        os.environ.pop("STAMIND_FRONTEND", None)

    def ingest(self, date, entries, revision=None, note=None):
        log = {"v": 2, "r": revision, "d": date, "st": "18:00", "en": "19:00", "x": entries}
        if note:
            log["note"] = note
        path = os.path.join(self.directory, f"{date}.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(log, handle)
        code, _, err = run_cli(["bot", "strength_ingest", path])
        self.assertEqual(code, 0, err)

    def garmin(self, activity_id, date, rows, start="09:00:00"):
        test_db.save_completed_activity(
            activity_id=activity_id, date=date, start_time=f"{date} {start}",
            activity_name="Strength", activity_type="strength_training", duration_sec=3600.0,
            distance_km=0.0, elevation_gain_m=0.0, avg_hr=None, max_hr=None, rpe=None, tss=None,
        )
        now = datetime(2026, 12, 9, 8, 0).astimezone()
        test_db.store_exercise_sets(activity_id, [
            {"seq": seq, "set_type": "active", "exercise": key, "reps": reps, "load_kg": kg,
             "named_by": named_by}
            for seq, (key, reps, kg, named_by) in enumerate(rows, 1)
        ], now, now)

    def planned(self, date, light):
        save_workout(test_db, date=date, sport_type="strength_training", title="Gym",
                     prescribed_sets=[{"exercise": BENCH, "sets": 3, "reps_low": 6,
                                       "reps_high": 6, "load_kg": 65.0, "light": light}])
        return test_db.get_workout(date, "strength_training")["revision_id"]


class RecordTest(_RecordCase):

    def test_a_logged_day_carries_its_notes_and_its_warm_ups(self):
        self.ingest("2026-12-07", [
            {"n": BENCH, "p": 1, "sets": [[8, 40, 60]], "w": [0], "note": "slow"},
            {"n": BENCH, "p": 2, "sets": [[7, 65, 300], [7, 65, 400]], "w": [],
             "note": "elbow sore; stop at 65"},
        ], note="tired")
        [only] = progress.record()
        self.assertEqual(only.note, "tired")
        [bench] = only.lifts
        # A note holding "; " shows once, however many sets carry it.
        self.assertEqual(bench.note, "slow; elbow sore; stop at 65")
        self.assertEqual([one["warmup"] for one in bench.sets], [True, False, False])
        self.assertEqual(bench.done, "1×8 @ 40, 2×7 @ 65")

    def test_the_lifts_file_holds_what_the_pages_read(self):
        """§8: the keys `strength_lines.js` reads, from a real lift."""
        self.ingest("2026-12-07", [{"n": BENCH, "p": 1, "sets": [[7, 65, 300]], "w": [],
                                    "note": "easy"}], note="tired")
        content = strength_page.strength_file("2026-12-09", clock.now())
        self.assertEqual(content["lifts"], [{
            "date": "2026-12-07", "key": BENCH, "words": "bench press", "icon": "💪",
            "groups": {"movement": ["push_horizontal"], "muscle": ["CHEST"]},
            "sets": "1×7 @ 65", "watch": False, "marks": [["new", ""]], "note": "easy",
        }])
        self.assertEqual(content["days"], [{"date": "2026-12-07", "day": "Mon 7 Dec",
                                            "light": False, "note": "tired"}])
        self.assertEqual(content["groups"]["movement"][4], {
            "id": "BICEPS", "name": "Biceps", "icon": "💪", "isolation": True})

    def test_two_activities_of_a_day_are_one_day_and_unnamed_sets_are_left_out(self):
        self.garmin("am", "2026-12-07", [(BENCH, 6, 60.0, "garmin"), (None, 8, 20.0, None)])
        self.garmin("pm", "2026-12-07", [(BENCH, 6, 65.0, "garmin")], start="18:00:00")
        [only] = progress.record()
        self.assertEqual([(one.key, one.done) for one in only.lifts],
                         [(BENCH, "1×6 @ 60, 1×6 @ 65")])

    def test_a_discarded_activity_is_off_the_record(self):
        self.garmin("am", "2026-12-07", [(BENCH, 6, 60.0, "garmin")])
        test_db.set_activity_discarded("am", True)
        self.assertEqual(progress.record(), [])

    def test_a_light_session_logged_a_day_early_is_still_light(self):
        """D12: Wednesday's log names Thursday's light session; Thursday has no log."""
        thursday = self.planned("2026-12-03", light=True)
        self.planned("2026-12-02", light=False)
        self.ingest("2026-12-02", [{"n": BENCH, "p": 1, "sets": [[6, 55, 60]], "w": []}],
                    revision=thursday)
        asked = history.prescriptions("2026-12-01", "2026-12-09")
        self.assertTrue(asked["2026-12-02"].light)
        self.assertTrue(asked["2026-12-03"].light)
        [wednesday] = progress.record()
        self.assertTrue(wednesday.light)
        # The strength history reads the same function: Wednesday's line says light.
        self.assertIn("Wed Dec 2, prescribed 3×6 @ 65 (light): 1×6 @ 55",
                      history.build("2026-12-09"))


class CommandTest(_RecordCase):
    """§7: `sm progress strength` and the `strength log` that runs it."""

    def setUp(self):
        super().setUp()
        self.ingest("2026-11-30", [
            {"n": BELT_SQUAT, "sets": [[6, 150, 60]], "w": []},
            {"n": PULLDOWN, "sets": [[6, 120, 200]], "w": [], "note": "elbow fine"},
        ], note="tired")
        self.ingest("2026-12-07", [{"n": BELT_SQUAT, "sets": [[6, 140, 60]], "w": []}])
        self.ingest("2026-09-07", [{"n": FLYE, "sets": [[5, 30, 60]], "w": []}])

    def test_bare_it_is_by_date_over_four_weeks_newest_first(self):
        _, out, _ = run_cli(["progress", "strength"])
        lines = out.split("\n")
        self.assertEqual(lines[0], "YOUR LIFTS — last 4 weeks, by date")
        self.assertEqual(lines[1], "Mon 7 Dec")
        self.assertIn("  squat: belt squat      1×6 @ 140   ▼ 10 kg ▼ 7% vol", lines)
        self.assertEqual(lines[lines.index("Mon 30 Nov") + 1], "  tired")
        self.assertIn("      elbow fine", lines)
        self.assertNotIn("flye", out)

    def test_by_movement_and_by_muscle_print_one_row_per_group(self):
        _, out, _ = run_cli(["progress", "strength", "--by", "movement"])
        self.assertIn("🦵 Squat           2 sessions, 1 exercise · last Mon 7 Dec", out)
        self.assertIn("💪 Vertical pull   1 session, 1 exercise · last Mon 30 Nov", out)
        self.assertNotIn("\nMon 7 Dec", out)
        _, out, _ = run_cli(["progress", "strength", "--by", "muscle", "-w", "all"])
        self.assertIn("💪 Chest", out)
        self.assertIn("🦵 Glutes   2 sessions, 1 exercise · last Mon 7 Dec", out)

    def test_an_isolation_group_says_so_by_movement(self):
        _, out, _ = run_cli(["progress", "strength", "--by", "movement", "-w", "all"])
        self.assertIn("💪 Chest           isolation · 1 session", out)

    def test_an_exercise_prints_its_days_under_its_groups(self):
        _, out, _ = run_cli(["progress", "strength", "belt squat", "--by", "muscle"])
        lines = out.split("\n")
        self.assertTrue(lines[1].startswith("🦵 Glutes"))
        self.assertEqual(lines[2], "  Mon 7 Dec")
        self.assertIn("    squat: belt squat  1×6 @ 140   ▼ 10 kg ▼ 7% vol", lines)
        self.assertNotIn("pulldown", out)
        self.assertNotIn("tired", out)

    def test_a_name_off_the_record_says_where_to_look(self):
        _, out, _ = run_cli(["progress", "strength", "bicep curl"])
        self.assertIn("No lift on record is called 'bicep curl'", out)

    def test_an_empty_record_says_how_it_fills(self):
        clear_all_tables(test_db)
        settings.write(settings.STRENGTH_SETS_SINCE, "2026-09-01")
        _, out, _ = run_cli(["progress", "strength"])
        self.assertIn("No named sets on record since 2026-09-01", out)

    def test_strength_log_says_where_it_went_and_prints_the_group_rows(self):
        """D9: the whole record by movement."""
        _, out, _ = run_cli(["strength", "log"])
        lines = out.split("\n")
        self.assertEqual(lines[0], "`strength log` is now `progress strength --by movement`.")
        self.assertEqual(lines[1], "YOUR LIFTS — whole record, by movement")
        self.assertIn("💪 Chest", out)
        _, out, _ = run_cli(["strength", "log", "-p", "squat"])
        self.assertIn("    squat: belt squat  1×6 @ 150   new", out.split("\n"))
