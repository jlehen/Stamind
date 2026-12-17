"""The gym logger's Python side (DESIGN_gym_logger.md): the session encoded into the
button's address (§3), the log the page sends back (§4), `bot strength_ingest` (§5), and the
morning pull taking a day's sets from the log instead of from Garmin (§5)."""
import base64
import json
import os
import shutil
import tempfile
import unittest
import zlib
from datetime import datetime
from unittest.mock import patch

from tests import test_db_path
from tests.helpers import clear_all_tables, rebind_test_db, run_cli, save_workout

TEST_DB_PATH = test_db_path("test_strength_ingest.db")

from stamind.db import Database
import stamind_cli  # noqa: F401 — the CLI binds its handles at import, before the rebind

from stamind import settings
from stamind.strength import logger, sets

if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


def tearDownModule():
    try:
        os.remove(TEST_DB_PATH)
    except OSError:
        pass


# The gym day of the design's example, and the morning after it.
GYM_DAY = "2026-09-24"
NEXT_MORNING = datetime(2026, 9, 25, 8, 0).astimezone()

BELT_SQUAT = {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
              "load_kg": 140.0}
PULL_UP = {"exercise": "PULL_UP/PULL_UP", "sets": 3, "reps_low": 6, "reps_high": 8,
           "load_kg": None}

# DESIGN_gym_logger.md §4 at version 2: `n` holds a key (DESIGN_exercise_table.md §8).
EXAMPLE_LOG = {
    "v": 2, "r": 727, "d": GYM_DAY, "st": "18:02", "en": "19:05",
    "x": [
        {"n": "SQUAT/BELT_SQUAT", "p": 1,
         "sets": [[5, 120, 40], [6, 140, 210], [5, 140, 390]]},
        {"n": "SQUAT/LEG_PRESS", "p": 2, "sets": [[8, 200, 600]],
         "note": "swapped, squat rack busy"},
        {"n": "CURL/BARBELL_BICEPS_CURL", "sets": [[10, 30, 900], [10, 30, 990]]},
    ],
    "note": "left knee felt off on the squat",
}


def a_session(description="Heavy lower body.\n\nSquat: belt squat 3×4–6 @ 140 kg",
              prescribed=(BELT_SQUAT,), day=GYM_DAY):
    """One strength session written by the strength planner, read back hydrated."""
    save_workout(
        test_db, date=day, sport_type="strength_training", title="Gym: lower body strength",
        description=description, prescribed_sets=list(prescribed),
    )
    return test_db.get_workout(day, "strength_training")


class PayloadTest(unittest.TestCase):
    """What the bot puts in the button's address (§3)."""

    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)

    def test_the_payload_carries_the_prescribed_sets_in_position_order(self):
        workout = a_session(
            description=("Heavy lower body.\n\nSquat: belt squat 3×4–6 @ 140 kg\n"
                         "Pull up 3×6–8\nAlternate the squat and the pull-ups."),
            prescribed=(BELT_SQUAT, PULL_UP),
        )
        payload = logger.session_payload(workout)
        self.assertEqual(payload["v"], 2)
        self.assertEqual(payload["r"], workout["revision_id"])
        self.assertEqual((payload["d"], payload["t"]),
                         (GYM_DAY, "Gym: lower body strength"))
        self.assertEqual(payload["x"], [
            {"n": "SQUAT/BELT_SQUAT", "s": 3, "lo": 4, "hi": 6, "kg": 140.0},
            {"n": "PULL_UP/PULL_UP", "s": 3, "lo": 6, "hi": 8, "kg": None},
        ])

    def test_the_payload_includes_unit_only_for_seconds_and_metres(self):
        wall_sit = {"exercise": "SQUAT/BODY_WEIGHT_WALL_SQUAT", "sets": 2, "reps_low": 30,
                    "reps_high": 45, "load_kg": None, "unit": "s"}
        carry = {"exercise": "CARRY/SUITCASE_CARRY", "sets": 2, "reps_low": 30, "reps_high": 40,
                 "load_kg": 36.0, "unit": "m"}
        workout = a_session(
            description=("Lower.\n\nSquat: belt squat 3×4–6 @ 140 kg\n"
                         "Squat: body weight wall squat 2×30–45s\n"
                         "Carry: suitcase carry 2×30–40m/side @ 36 kg"),
            prescribed=(BELT_SQUAT, wall_sit, carry),
        )
        payload = logger.session_payload(workout)
        self.assertNotIn("u", payload["x"][0])
        self.assertEqual(payload["x"][1]["u"], "s")
        self.assertEqual(payload["x"][2]["u"], "m")

    def test_the_notes_are_what_sits_under_the_exercise_lines(self):
        """The brief above the seam is left out, and so are the exercise lines (§3)."""
        workout = a_session(
            description=("Heavy lower body.\n\nSquat: belt squat 3×4–6 @ 140 kg\n"
                         "Alternate the squat and the pull-ups."),
        )
        self.assertEqual(logger.session_payload(workout)["notes"],
                         "Alternate the squat and the pull-ups.")

    def test_the_notes_are_found_by_counting_the_exercise_lines(self):
        """A session written before the names became keys keeps its old exercise lines in
        its description. As many lines are dropped as the session has exercises, so they are
        not shown as notes (DESIGN_exercise_table.md §8)."""
        workout = a_session(
            description=("Heavy lower body.\n\nBelt squat 3×4–6 @ 140 kg\n"
                         "Pull up 3×6–8\nAlternate the squat and the pull-ups."),
            prescribed=(BELT_SQUAT, PULL_UP),
        )
        self.assertEqual(logger.session_payload(workout)["notes"],
                         "Alternate the squat and the pull-ups.")

    def test_a_warm_up_ramp_and_its_working_sets_count_as_one_line(self):
        ramp = {**BELT_SQUAT, "sets": 1, "reps_low": 5, "reps_high": 5, "load_kg": 120.0}
        workout = a_session(
            description=("Heavy lower body.\n\nSquat: belt squat 1×5 @ 120, 3×4–6 @ 140 kg\n"
                         "Rest three minutes."),
            prescribed=(ramp, BELT_SQUAT),
        )
        self.assertEqual(logger.session_payload(workout)["notes"], "Rest three minutes.")

    def test_a_session_with_nothing_under_its_exercises_has_no_notes(self):
        self.assertEqual(logger.session_payload(a_session())["notes"], "")

    def test_long_notes_are_cut_to_eight_hundred_characters(self):
        workout = a_session(
            description="Heavy lower body.\n\nSquat: belt squat 3×4–6 @ 140 kg\n" + "x" * 900,
        )
        self.assertEqual(len(logger.session_payload(workout)["notes"]), 800)

    def test_the_url_carries_the_compressed_payload_in_its_hash_fragment(self):
        workout = a_session()
        url = logger.session_url(workout)
        head, _, packed = url.partition("#z=")
        self.assertEqual(head, logger.PAGE_URL)
        self.assertNotIn("=", packed)
        padded = packed + "=" * (-len(packed) % 4)
        decoded = json.loads(zlib.decompress(base64.urlsafe_b64decode(padded)).decode("utf-8"))
        self.assertEqual(decoded, logger.session_payload(workout))

    def test_the_payload_includes_cue_when_present_and_slices_notes_cleanly(self):
        ramp = {**BELT_SQUAT, "sets": 1, "reps_low": 5, "reps_high": 5, "load_kg": 120.0}
        work = {**BELT_SQUAT, "cue": "2–3 RIR; bar speed slows"}
        workout = a_session(
            description=("Heavy lower body.\n\n"
                         "🦵 Squat: belt squat 1×5 @ 120, 3×4–6 @ 140 kg "
                         "— 2–3 RIR; bar speed slows\n"
                         "Rest three minutes."),
            prescribed=(ramp, work),
        )
        payload = logger.session_payload(workout)
        self.assertNotIn("cue", payload["x"][0])
        self.assertEqual(payload["x"][1]["cue"], "2–3 RIR; bar speed slows")
        self.assertEqual(payload["notes"], "Rest three minutes.")

    def test_the_payload_includes_opt_only_for_optional_exercises(self):
        face_pull = {"exercise": "ROW/FACE_PULL", "sets": 2, "reps_low": 12, "reps_high": 15,
                     "load_kg": 20.0, "optional": True}
        workout = a_session(
            description=("Upper.\n\nSquat: belt squat 3×4–6 @ 140 kg\n"
                         "Row: face pull 2×12–15 @ 20 kg (optional)"),
            prescribed=(BELT_SQUAT, face_pull),
        )
        payload = logger.session_payload(workout)
        self.assertNotIn("opt", payload["x"][0])
        self.assertIs(payload["x"][1]["opt"], True)

    def test_the_bucket_values_follow_the_session(self):
        """DESIGN_strength_progress.md §8: the old page reads the session up to the first &."""
        workout = a_session()
        url = logger.session_url(workout, "&k=KEY&b=bucket&f=123")
        self.assertEqual(url, logger.session_url(workout) + "&k=KEY&b=bucket&f=123")


class ParseLogTest(unittest.TestCase):
    """The message the page sends when the athlete taps "Finish" (§4)."""

    def test_the_design_example_reads_back_whole(self):
        log = logger.parse_log(json.dumps(EXAMPLE_LOG))
        self.assertEqual((log.revision_id, log.date, log.start, log.end),
                         (727, GYM_DAY, "18:02", "19:05"))
        self.assertEqual(log.note, "left knee felt off on the squat")
        self.assertEqual([entry.name for entry in log.exercises],
                         ["SQUAT/BELT_SQUAT", "SQUAT/LEG_PRESS", "CURL/BARBELL_BICEPS_CURL"])
        self.assertEqual([entry.position for entry in log.exercises], [1, 2, None])
        self.assertEqual(log.exercises[0].sets[1], logger.LoggedSet(6, 140.0, 210.0))
        self.assertEqual(log.exercises[1].note, "swapped, squat rack busy")

    def test_a_bodyweight_set_has_no_load(self):
        log = logger.parse_log(json.dumps(
            {**EXAMPLE_LOG, "x": [{"n": "PULL_UP/PULL_UP", "sets": [[8, None, 60]]}]}
        ))
        self.assertIsNone(log.exercises[0].sets[0].load_kg)

    def test_a_chain_passes_when_every_movement_is_known(self):
        """DESIGN_strength_combos.md §6: the joined key is the entry's name, a set is rounds."""
        chain = "HIP_RAISE/KETTLEBELL_SWING>SHOULDER_STABILITY/KETTLEBELL_HALO"
        log = logger.parse_log(json.dumps(
            {**EXAMPLE_LOG, "x": [{"n": chain, "sets": [[8, 8, 60]]}]}
        ))
        self.assertEqual(log.exercises[0].name, chain)
        with self.assertRaises(logger.LogError) as refused:
            logger.parse_log(json.dumps(
                {**EXAMPLE_LOG, "x": [{"n": "HIP_RAISE/KETTLEBELL_SWING>SQUAT/MOON_SQUAT",
                                       "sets": [[8, 8, 60]]}]}
            ))
        self.assertIn("kettlebell swing → moon squat", str(refused.exception))

    def test_an_exercise_the_table_does_not_know_is_refused_by_name(self):
        payload = {**EXAMPLE_LOG, "x": [
            {"n": "SQUAT/BELT_SQUAT", "sets": [[5, 120, 40]]},
            {"n": "moon press", "sets": [[5, 20, 90]]},
            {"n": "space row", "sets": [[5, 20, 180]]},
        ]}
        with self.assertRaises(logger.LogError) as refused:
            logger.parse_log(json.dumps(payload))
        self.assertIn("moon press", str(refused.exception))
        self.assertIn("space row", str(refused.exception))
        self.assertNotIn("belt squat", str(refused.exception))

    def test_a_name_of_the_table_that_is_not_a_key_is_refused(self):
        """The page sends keys only: a weighted twin is its class with a load."""
        payload = {**EXAMPLE_LOG, "x": [{"n": "PULL_UP/WEIGHTED_PULL_UP",
                                         "sets": [[5, 10, 40]]}]}
        with self.assertRaises(logger.LogError) as refused:
            logger.parse_log(json.dumps(payload))
        self.assertIn("pull up: weighted pull up", str(refused.exception))

    def test_a_log_from_a_page_still_on_version_1_is_refused(self):
        """DESIGN_exercise_table.md §8: its `n` holds the old names."""
        old = {**EXAMPLE_LOG, "v": 1, "x": [{"n": "belt squat", "sets": [[5, 120, 40]]}]}
        for payload in (old, {**EXAMPLE_LOG, "v": 3}):
            with self.assertRaises(logger.LogError) as refused:
                logger.parse_log(json.dumps(payload))
            self.assertIn("this is version 2", str(refused.exception))

    def test_an_error_names_the_exercise_in_words(self):
        payload = {**EXAMPLE_LOG, "x": [{"n": "SQUAT/BELT_SQUAT", "sets": []}]}
        with self.assertRaises(logger.LogError) as refused:
            logger.parse_log(json.dumps(payload))
        self.assertEqual(str(refused.exception), "'squat: belt squat' has no sets.")

    def test_an_entrys_warm_ups_are_positions_of_its_sets(self):
        """DESIGN_strength_progress.md §6: `w` lists warm-up positions, `[]` for none, and is
        absent on a log sent before the page wrote it."""
        entry = {"n": "SQUAT/BELT_SQUAT", "sets": [[5, 120, 40], [6, 140, 210]]}
        for w in ([0], [], None):
            written = dict(entry) if w is None else dict(entry, w=w)
            logger.parse_log(json.dumps({**EXAMPLE_LOG, "x": [written]}))
        for w in ([2], [-1], ["0"], 0, [True]):
            with self.assertRaises(logger.LogError, msg=w) as refused:
                logger.parse_log(json.dumps({**EXAMPLE_LOG, "x": [dict(entry, w=w)]}))
            self.assertIn("warm-ups of 'squat: belt squat'", str(refused.exception))

    def test_a_broken_shape_is_refused(self):
        for payload in (
            "{not json",
            json.dumps([1, 2]),
            json.dumps({**EXAMPLE_LOG, "x": []}),
            json.dumps({**EXAMPLE_LOG, "d": "the 24th"}),
            json.dumps({**EXAMPLE_LOG, "st": "6pm"}),
            json.dumps({**EXAMPLE_LOG, "x": [{"n": "SQUAT/BELT_SQUAT", "sets": []}]}),
            json.dumps({**EXAMPLE_LOG, "x": [{"n": "SQUAT/BELT_SQUAT", "sets": [[5, 120]]}]}),
            json.dumps({**EXAMPLE_LOG, "x": [{"sets": [[5, 120, 40]]}]}),
        ):
            with self.assertRaises(logger.LogError, msg=payload):
                logger.parse_log(payload)


class _IngestCase(unittest.TestCase):
    """A log on disk, the way the bot writes one before running the command (§6)."""

    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        self.now = NEXT_MORNING
        moving_clock = patch("stamind.clock.now", side_effect=lambda: self.now)
        moving_clock.start()
        self.addCleanup(moving_clock.stop)
        settings.write(settings.STRENGTH_SETS_SINCE, "2026-09-01")
        self.directory = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.directory, True)

    def ingest(self, payload):
        path = os.path.join(self.directory, "log.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
        code, out, err = run_cli(["bot", "strength_ingest", path])
        self.assertEqual(code, 0, err)
        return out

    def example_for(self, workout, **changes):
        """The design's log, pointed at a session this test wrote."""
        return {**EXAMPLE_LOG, "r": workout["revision_id"], **changes}


class IngestTest(_IngestCase):
    """`bot strength_ingest FILE` (§5)."""

    def test_it_is_hidden_under_bot_and_gone_from_strength(self):
        _, strength_help, _ = run_cli(["strength", "--help"])
        self.assertNotIn("ingest", strength_help)
        _, bot_help, _ = run_cli(["bot", "--help"])
        self.assertIn("strength_ingest", bot_help)
        _, root_help, _ = run_cli(["help"])
        self.assertNotIn("strength_ingest", root_help)

    def test_it_writes_the_placeholder_activity(self):
        self.ingest(self.example_for(a_session()))
        activity = test_db.get_completed_activity("log:" + GYM_DAY)
        self.assertEqual(activity["activity_type"], "strength_training")
        self.assertEqual(activity["activity_name"], "Logged gym session")
        self.assertEqual(activity["date"], GYM_DAY)
        self.assertEqual(activity["start_time"], f"{GYM_DAY} 18:02:00")
        self.assertEqual(activity["duration_sec"], 63 * 60)
        self.assertEqual(activity["discarded"], 0)
        self.assertTrue(activity["sets_read_at"])

    def test_every_logged_set_is_an_active_row_the_athlete_named(self):
        self.ingest(self.example_for(a_session()))
        rows = test_db.get_exercise_sets("log:" + GYM_DAY)
        active = [row for row in rows if row["set_type"] == "active"]
        self.assertEqual([row["seq"] for row in rows], list(range(1, len(rows) + 1)))
        self.assertEqual(
            [(row["exercise"], row["reps"], row["load_kg"]) for row in active],
            [("SQUAT/BELT_SQUAT", 5, 120.0), ("SQUAT/BELT_SQUAT", 6, 140.0),
             ("SQUAT/BELT_SQUAT", 5, 140.0), ("SQUAT/LEG_PRESS", 8, 200.0),
             ("CURL/BARBELL_BICEPS_CURL", 10, 30.0), ("CURL/BARBELL_BICEPS_CURL", 10, 30.0)],
        )
        self.assertEqual({row["named_by"] for row in active}, {"athlete"})
        self.assertEqual({row["garmin_name"] for row in active}, {None})

    def test_a_rest_row_holds_the_gap_between_two_sets(self):
        self.ingest(self.example_for(a_session()))
        rows = test_db.get_exercise_sets("log:" + GYM_DAY)
        rest = [row for row in rows if row["set_type"] == "rest"]
        self.assertEqual([row["duration_sec"] for row in rest],
                         [170.0, 180.0, 210.0, 300.0, 90.0])
        self.assertEqual({row["named_by"] for row in rest}, {None})

    def test_a_set_with_no_time_gets_no_rest_row_around_it(self):
        workout = a_session()
        self.ingest(self.example_for(workout, x=[
            {"n": "SQUAT/BELT_SQUAT", "sets": [[5, 120, None], [5, 120, 300]]},
        ]))
        rows = test_db.get_exercise_sets("log:" + GYM_DAY)
        self.assertEqual([row["set_type"] for row in rows], ["active", "active"])

    def test_the_raw_log_is_kept_beside_the_sets(self):
        workout = a_session()
        self.ingest(self.example_for(workout))
        with test_db._get_connection() as conn:
            row = dict(conn.execute("SELECT * FROM gym_logs").fetchone())
        self.assertEqual(row["activity_id"], "log:" + GYM_DAY)
        self.assertEqual(row["revision_id"], workout["revision_id"])
        self.assertTrue(row["received_at"])
        self.assertEqual(json.loads(row["payload"])["note"],
                         "left knee felt off on the squat")

    def test_the_summary_is_the_comparison_done_lately_shows(self):
        """The companion lines of DESIGN_strength_planned_vs_done.md §2, under the head
        line (§7). The set at 120 kg is not near 140, so the squat reads lighter."""
        workout = a_session(
            description=("Heavy lower body.\n\nSquat: belt squat 3×4–6 @ 140 kg\nPull up 3×6–8"),
            prescribed=(BELT_SQUAT, PULL_UP),
        )
        # The words make the squat's line longer than the 80 columns prose wraps at.
        with patch.dict(os.environ, {"STAMIND_WRAP_WIDTH": "100"}):
            out = self.ingest(self.example_for(workout))
        lines = [line for line in out.splitlines() if line.strip()]
        self.assertEqual(lines, [
            "Logged 2026-09-24 Thu, 18:02–19:05: 3 exercises, 6 sets.",
            "3 of 6 planned sets · 2 of 2 exercises",
            "❌ Squat: belt squat, lighter: 1×5 @ 120, 1×6 @ 140, 1×5 @ 140 (planned 3×4–6 "
            "@ 140)",
            "❌ Squat: leg press instead of pull up, 1 of 3 sets",
            "➕ Curl: barbell biceps curl 2×10 @ 30",
            "📝 Squat: leg press — swapped, squat rack busy",
            "📝 Session — left knee felt off on the squat",
        ])

    def test_a_log_without_notes_prints_no_note_lines(self):
        workout = a_session()
        out = self.ingest(self.example_for(workout, note="", x=[
            {"n": "SQUAT/BELT_SQUAT", "p": 1, "sets": [[5, 140, 60]]},
        ]))
        self.assertNotIn("📝", out)

    def test_a_prescribed_exercise_nothing_stood_for_reads_not_done(self):
        workout = a_session(
            description=("Heavy lower body.\n\nSquat: belt squat 3×4–6 @ 140 kg\nPull up 3×6–8"),
            prescribed=(BELT_SQUAT, PULL_UP),
        )
        out = self.ingest(self.example_for(workout, x=[
            {"n": "SQUAT/BELT_SQUAT", "p": 1, "sets": [[5, 140, 60]]},
        ]))
        self.assertIn("❌ Pull up, not done", out)

    def test_a_log_whose_session_is_gone_is_still_ingested(self):
        out = self.ingest({**EXAMPLE_LOG, "r": 9999})
        self.assertIn("cannot", out)
        self.assertIn("Squat: belt squat 5 @ 120, 6 @ 140, 5 @ 140", out)
        self.assertNotIn("not written", out)
        self.assertEqual(len(test_db.get_exercise_sets("log:" + GYM_DAY)), 11)

    def test_a_file_that_is_not_there_is_reported(self):
        missing = os.path.join(self.directory, "missing.json")
        code, out, err = run_cli(["bot", "strength_ingest", missing])
        self.assertEqual(code, 0)
        self.assertIn("Could not read", out + err)

    def test_an_unknown_exercise_stores_nothing(self):
        path = os.path.join(self.directory, "bad.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({**EXAMPLE_LOG, "x": [{"n": "moon press", "sets": [[5, 20, 60]]}]},
                      handle)
        code, out, err = run_cli(["bot", "strength_ingest", path])
        self.assertIn("moon press", out + err)
        self.assertIsNone(test_db.get_completed_activity("log:" + GYM_DAY))

    def test_ingesting_the_same_day_twice_replaces_the_first_log(self):
        workout = a_session()
        first = self.ingest(self.example_for(workout))
        self.assertIn("Logged 2026-09-24 Thu", first)
        second = self.ingest(self.example_for(workout, st="19:00", en="19:30", x=[
            {"n": "SQUAT/BELT_SQUAT", "p": 1, "sets": [[5, 150, 60], [5, 150, 300]]},
        ]))
        self.assertIn("Updated the log of 2026-09-24 Thu, 19:00–19:30: 1 exercise, 2 sets.",
                      second)
        activity = test_db.get_completed_activity("log:" + GYM_DAY)
        self.assertEqual(activity["start_time"], f"{GYM_DAY} 19:00:00")
        self.assertEqual(activity["duration_sec"], 30 * 60)
        rows = test_db.get_exercise_sets("log:" + GYM_DAY)
        self.assertEqual([(row["set_type"], row["load_kg"]) for row in rows],
                         [("active", 150.0), ("rest", None), ("active", 150.0)])
        with test_db._get_connection() as conn:
            logs = conn.execute("SELECT payload FROM gym_logs").fetchall()
        self.assertEqual(len(logs), 1)
        self.assertEqual(len(json.loads(logs[0]["payload"])["x"]), 1)


class FakeGarmin:
    """The sets endpoint, answering per activity."""

    def __init__(self):
        self.payloads = {}
        self.calls = []

    def get_activity_exercise_sets(self, activity_id):
        self.calls.append(activity_id)
        return self.payloads.get(activity_id, {"exerciseSets": []})


class TakeoverTest(_IngestCase):
    """The morning pull hands the logged sets to Garmin's own activity (§5)."""

    def setUp(self):
        super().setUp()
        self.garmin = FakeGarmin()

    def activity(self, activity_id, duration_sec=3600.0, start="18:05:00", day=GYM_DAY):
        test_db.save_completed_activity(
            activity_id=activity_id, date=day, start_time=f"{day} {start}",
            activity_name="Strength", activity_type="strength_training",
            duration_sec=duration_sec, distance_km=0.0, elevation_gain_m=0.0,
            avg_hr=None, max_hr=None, rpe=6, tss=None,
        )

    def test_the_logged_sets_move_onto_the_garmin_activity(self):
        self.ingest(self.example_for(a_session()))
        self.activity("gym1")
        sets.read_new_activities(self.garmin)
        self.assertEqual(self.garmin.calls, [])
        self.assertIsNone(test_db.get_completed_activity("log:" + GYM_DAY))
        rows = test_db.get_exercise_sets("gym1")
        self.assertEqual(len([r for r in rows if r["set_type"] == "active"]), 6)
        self.assertEqual({r["named_by"] for r in rows if r["set_type"] == "active"},
                         {"athlete"})
        activity = test_db.get_completed_activity("gym1")
        self.assertTrue(activity["sets_read_at"])
        with test_db._get_connection() as conn:
            row = dict(conn.execute("SELECT * FROM gym_logs").fetchone())
        self.assertEqual(row["activity_id"], "gym1")

    def test_a_log_sent_again_after_the_takeover_replaces_it_on_the_garmin_activity(self):
        """Thursday's log is on Garmin's activity by Friday. On Saturday the athlete opens
        it from the calendar, fixes a weight and sends it again (§8)."""
        workout = a_session()
        self.ingest(self.example_for(workout))
        self.activity("gym1")
        sets.read_new_activities(self.garmin)
        again = self.ingest(self.example_for(workout, x=[
            {"n": "SQUAT/BELT_SQUAT", "p": 1, "sets": [[5, 150, 60], [5, 150, 300]]},
        ]))
        self.assertIn("Updated the log of 2026-09-24 Thu", again)
        self.assertIsNone(test_db.get_completed_activity("log:" + GYM_DAY))
        rows = test_db.get_exercise_sets("gym1")
        self.assertEqual([row["load_kg"] for row in rows if row["set_type"] == "active"],
                         [150.0, 150.0])
        # Garmin's own start and length stay: the log replaces the sets, nothing else.
        activity = test_db.get_completed_activity("gym1")
        self.assertEqual(activity["start_time"], f"{GYM_DAY} 18:05:00")
        self.assertEqual(activity["duration_sec"], 3600.0)
        with test_db._get_connection() as conn:
            logs = [dict(row) for row in conn.execute("SELECT * FROM gym_logs")]
        self.assertEqual([log["activity_id"] for log in logs], ["gym1"])
        self.assertEqual(len(json.loads(logs[0]["payload"])["x"]), 1)

    def test_a_day_split_in_two_gives_the_log_to_the_longer_activity(self):
        self.ingest(self.example_for(a_session()))
        self.activity("gym_long", duration_sec=3600.0)
        self.activity("gym_short", duration_sec=900.0, start="20:00:00")
        sets.read_new_activities(self.garmin)
        self.assertEqual(self.garmin.calls, ["gym_short"])
        self.assertEqual(len(test_db.get_exercise_sets("gym_long")), 11)
        self.assertEqual(test_db.get_exercise_sets("gym_short"), [])

    def test_the_pull_reconcile_leaves_the_placeholder_standing(self):
        """Garmin never returns `log:<date>`, so the deletion reconcile would take the
        log away the same evening it was written."""
        self.ingest(self.example_for(a_session()))
        self.activity("gym1")
        self.assertEqual(test_db.prune_completed_activities(GYM_DAY, GYM_DAY, ["gym1"]), 0)
        self.assertIsNotNone(test_db.get_completed_activity("log:" + GYM_DAY))
        self.assertEqual(len(test_db.get_exercise_sets("log:" + GYM_DAY)), 11)

    def test_a_day_with_no_log_is_read_from_garmin_as_before(self):
        self.activity("gym1")
        sets.read_new_activities(self.garmin)
        self.assertEqual(self.garmin.calls, ["gym1"])

    def test_a_pull_covered_by_logs_never_logs_into_garmin(self):
        self.ingest(self.example_for(a_session()))
        self.activity("gym1")
        with patch("stamind.garmin.connect", side_effect=AssertionError("logged in")):
            sets.read_new_activities()


if __name__ == "__main__":
    unittest.main()
