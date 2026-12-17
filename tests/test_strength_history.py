"""The strength history and the rows behind it (DESIGN_strength_tracking.md §8, §9).

What the strength planner is shown of the athlete's lifting: one entry per exercise a
person named, what was prescribed beside what was done, the days the prescription was not
followed, and the recent days as whole sessions. It names every exercise by its key
(DESIGN_exercise_table.md §7). Plus the prescribed sets themselves, which ride on a revision
and follow the session across a rollback.
"""
import json
import os
import unittest
from datetime import datetime
from unittest.mock import patch

from tests import test_db_path
from tests.helpers import clear_all_tables, rebind_test_db

TEST_DB_PATH = test_db_path("test_strength_history.db")

from stamind.db import Database
import stamind_cli  # noqa: F401 — the CLI binds its handles at import, before the rebind

from stamind import settings
from stamind.config import config
from stamind.strength import history, prescription, sets

if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


def tearDownModule():
    try:
        os.remove(TEST_DB_PATH)
    except OSError:
        pass


TODAY = "2026-09-16"          # Wednesday
WEDNESDAY_8AM = datetime(2026, 9, 16, 8, 0).astimezone()


def lift(category, name=None, reps=10, kg=60.0):
    """One set as Garmin returns a person's pick: one candidate at 100%, weight in grams."""
    return {
        "setType": "ACTIVE", "repetitionCount": reps, "duration": 30.0,
        "weight": None if kg is None else kg * 1000.0,
        "exercises": [{"category": category, "name": name, "probability": 100.0}],
    }


def payload(*entries):
    listed = []
    for entry in entries:
        listed.append(entry)
        listed.append({"setType": "REST", "duration": 90.0, "exercises": [],
                       "repetitionCount": None, "weight": None})
    return {"exerciseSets": listed}


def row(exercise, count, low, high, load=None, light=False, optional=False):
    return {"exercise": exercise, "sets": count, "reps_low": low, "reps_high": high,
            "load_kg": load, "light": light, "optional": optional}


class FakeGarmin:
    def __init__(self):
        self.payloads = {}

    def get_activity_exercise_sets(self, activity_id):
        return self.payloads.get(activity_id, {"exerciseSets": []})


class _HistoryCase(unittest.TestCase):
    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        moving_clock = patch("stamind.clock.now", return_value=WEDNESDAY_8AM)
        moving_clock.start()
        self.addCleanup(moving_clock.stop)
        settings.write(settings.STRENGTH_SETS_SINCE, "2026-08-01")
        self.garmin = FakeGarmin()

    def lifted(self, day, *entries, activity_id=None, start="18:10:00", rpe=6, read=True):
        """One strength activity on `day`, its sets read and frozen."""
        activity_id = activity_id or f"{day}-{start[:2]}"
        test_db.save_completed_activity(
            activity_id=activity_id, date=day, start_time=f"{day} {start}",
            activity_name="Strength", activity_type="strength_training",
            duration_sec=3600.0, distance_km=0.0, elevation_gain_m=0.0,
            avg_hr=None, max_hr=None, rpe=rpe, tss=None,
        )
        if not read:
            return activity_id
        self.garmin.payloads[activity_id] = payload(*entries)
        sets.read_new_activities(self.garmin)
        return activity_id

    def planned(self, day, *rows, title="Full-Body Strength", brief="Heavy full-body.",
                duration=70):
        """One planned strength session with the strength planner's exercises on it."""
        description = prescription.render_description(
            f"[{title}]\n{brief}", rows, "2–3 min rests."
        )
        with test_db.workout_change(kind="generate") as change:
            change.append(
                date=day, sport_type="strength_training", title=title,
                description=description, duration_minutes=duration, rpe=7, tss=50,
                prescribed_sets=list(rows),
            )
        return test_db.get_workout(day, "strength_training")

    def text(self):
        return history.build(TODAY)

    def entries(self):
        """The history above the sessions as done: the entries and the not-done lines."""
        return self.text().split("\n\n## SESSIONS AS DONE")[0]

    def sessions(self):
        """The lines under the sessions as done's heading and its caveat."""
        heading = history.SESSIONS_HEADING.format(days=config.strength_recent_days)
        return self.text().split(heading + "\n")[1].splitlines()


class EntriesTest(_HistoryCase):
    def test_one_entry_per_exercise_with_what_was_prescribed_beside_what_was_done(self):
        self.planned(
            "2026-09-14",
            row("SQUAT/BELT_SQUAT", 1, 5, 5, 120.0), row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
            row("PULL_UP/CHIN_UP", 3, 3, 5),
        )
        self.lifted(
            "2026-09-14",
            lift("SQUAT", "BELT_SQUAT", 5, 120), lift("SQUAT", "BELT_SQUAT", 6, 140),
            lift("SQUAT", "BELT_SQUAT", 6, 140), lift("SQUAT", "BELT_SQUAT", 6, 140),
            rpe=7,
        )
        self.assertEqual(self.text(), "\n".join([
            history.HEADING.format(days=8),
            "  SQUAT/BELT_SQUAT (squat; GLUTES, QUADS; Machine)",
            "    Mon Sep 14, prescribed 1×5 @ 120, 3×4–6 @ 140: 1×5 @ 120, 3×6 @ 140 | RPE 7",
            "",
            "NOT DONE",
            "  Mon Sep 14: PULL_UP/CHIN_UP 3×3–5",
            "",
            history.SESSIONS_HEADING.format(days=8),
            "  Mon Sep 14, 60 min, 4 sets, RPE 7",
            "    SQUAT/BELT_SQUAT 1×5 @ 120, 3×6 @ 140",
        ]))

    def test_a_day_the_watch_split_in_two_shows_each_activity_on_its_own_line(self):
        """Merged, the evening's light work reads as the morning's fading (§8)."""
        self.planned("2026-09-15", row("SQUAT/GOBLET_SQUAT", 3, 8, 10, 44.0))
        self.lifted("2026-09-15", lift("SQUAT", "GOBLET_SQUAT", 10, 44),
                    lift("SQUAT", "GOBLET_SQUAT", 10, 44),
                    lift("SQUAT", "GOBLET_SQUAT", 10, 44), start="09:00:00", rpe=6)
        self.lifted("2026-09-15", lift("SQUAT", "GOBLET_SQUAT", 12, 16),
                    lift("SQUAT", "GOBLET_SQUAT", 12, 16), start="20:10:00", rpe=2)
        self.assertIn("\n".join([
            "    Tue Sep 15, prescribed 3×8–10 @ 44:",
            "      09:00: 3×10 @ 44 | RPE 6",
            "      20:10: 2×12 @ 16 | RPE 2",
        ]), self.text())

    def test_a_name_only_the_watch_guessed_is_not_an_entry(self):
        guessed = lift("DEADLIFT", "BARBELL_DEADLIFT", 12, 16)
        guessed["exercises"][0]["probability"] = 64.0
        guessed["exercises"].append({"category": "UNKNOWN", "name": None,
                                     "probability": 36.0})
        self.lifted("2026-09-14", lift("SQUAT", "BELT_SQUAT", 5, 140), guessed)
        text = self.text()
        self.assertIn("SQUAT/BELT_SQUAT", text)
        self.assertNotIn("BARBELL_DEADLIFT", text)

    def test_a_discarded_activity_leaves_the_history(self):
        activity_id = self.lifted("2026-09-14", lift("SQUAT", "BELT_SQUAT", 5, 140))
        test_db.set_activity_discarded(activity_id, True)
        self.assertEqual(self.text(), "")

    def test_an_exercise_shows_three_days_and_the_light_ones_after_the_oldest(self):
        """A light week is not a step, so the day to resume from has to be on the page: an
        athlete who lifts three times a week would otherwise see only light days (§8)."""
        for day in ("2026-09-07", "2026-09-09", "2026-09-11"):
            self.planned(day, row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
            self.lifted(day, lift("SQUAT", "BELT_SQUAT", 5, 140))
        for day in ("2026-09-14", "2026-09-15"):
            self.planned(day, row("SQUAT/BELT_SQUAT", 2, 4, 6, 125.0, light=True))
            self.lifted(day, lift("SQUAT", "BELT_SQUAT", 6, 125))
        days = [line.strip().split(",")[0].split(":")[0]
                for line in self.entries().splitlines() if line.startswith("    ")]
        self.assertEqual(days, ["Tue Sep 15", "Mon Sep 14", "Fri Sep 11", "Wed Sep 9",
                                "Mon Sep 7"])
        self.assertIn("Tue Sep 15, prescribed 2×4–6 @ 125 (light)", self.text())

    def test_only_the_last_eight_strength_days_decide_which_exercises_appear(self):
        for offset, day in enumerate([
            "2026-09-15", "2026-09-14", "2026-09-13", "2026-09-12", "2026-09-11",
            "2026-09-10", "2026-09-09", "2026-09-08",
        ]):
            self.lifted(day, lift("SQUAT", "BELT_SQUAT", 5, 140 - offset))
        self.lifted("2026-09-07", lift("ROW", "SEATED_CABLE_ROW", 10, 60))
        text = self.text()
        self.assertIn("SQUAT/BELT_SQUAT", text)
        self.assertNotIn("SEATED_CABLE_ROW", text)


class LastLiftedTest(_HistoryCase):
    def test_the_heaviest_load_of_the_last_day_and_not_the_one_written(self):
        """16 was written on Tuesday and she pressed 8, then 6: 8 is what a new load is
        weighed against (§9, "Checking the output"). A bodyweight exercise has no entry."""
        self.lifted("2026-09-14", lift("SHOULDER_PRESS", "DUMBBELL_SHOULDER_PRESS", 12, 16))
        self.planned("2026-09-15", row("SHOULDER_PRESS/DUMBBELL_SHOULDER_PRESS", 2, 8, 12, 16.0))
        self.lifted("2026-09-15", lift("SHOULDER_PRESS", "DUMBBELL_SHOULDER_PRESS", 12, 8),
                    lift("SHOULDER_PRESS", "DUMBBELL_SHOULDER_PRESS", 12, 6),
                    lift("PUSH_UP", "PUSH_UP", 12, None))
        self.assertEqual(history.last_lifted(),
                         {"SHOULDER_PRESS/DUMBBELL_SHOULDER_PRESS": ("2026-09-15", 8.0)})


class SessionsAsDoneTest(_HistoryCase):
    """The recent strength days as whole sessions (§8): which exercises shared a session, in
    what order, which ones the athlete took turns on, and how much fits in the hour."""

    BELT = ("SQUAT", "BELT_SQUAT")
    PRESS = ("SHOULDER_PRESS", "BARBELL_PUSH_PRESS")
    PULLDOWN = ("PULL_UP", "LAT_PULLDOWN")
    LEG_PRESS = ("SQUAT", "LEG_PRESS")
    RDL = ("DEADLIFT", "ROMANIAN_DEADLIFT")
    SWING = ("HIP_SWING", "ONE_ARM_SWING")
    STEP_UP = ("SQUAT", "DUMBBELL_STEP_UP")
    BRIDGE = ("BANDED_EXERCISES", "GLUTE_BRIDGE")
    GOBLET = ("SQUAT", "GOBLET_SQUAT")

    def test_alternated_exercises_share_a_line_and_the_next_one_starts_a_new_one(self):
        """The belt squat runs from set 1 to set 3 and the push press from 2 to 4, so they
        share a line; the pulldown starts after both ended."""
        self.lifted("2026-09-14",
                    lift(*self.BELT, 5, 140), lift(*self.PRESS, 5, 75),
                    lift(*self.BELT, 5, 140), lift(*self.PRESS, 5, 75),
                    lift(*self.PULLDOWN, 6, 120), lift(*self.PULLDOWN, 6, 120), rpe=7)
        self.assertEqual(self.sessions(), [
            "  Mon Sep 14, 60 min, 6 sets, RPE 7",
            "    SQUAT/BELT_SQUAT 2×5 @ 140 + SHOULDER_PRESS/BARBELL_PUSH_PRESS 2×5 @ 75",
            "    PULL_UP/LAT_PULLDOWN 2×6 @ 120",
        ])

    def test_a_trio_and_a_circuit_each_come_out_as_one_line(self):
        trio = [self.BELT, self.PRESS, self.PULLDOWN]
        circuit = [self.LEG_PRESS, self.RDL, self.SWING, self.STEP_UP, self.BRIDGE]
        self.lifted("2026-09-14",
                    *[lift(*name, 5, 40) for name in trio + trio],
                    *[lift(*name, 10, 20) for name in circuit + circuit])
        self.assertEqual(self.sessions()[1:], [
            "    SQUAT/BELT_SQUAT 2×5 @ 40 + SHOULDER_PRESS/BARBELL_PUSH_PRESS 2×5 @ 40"
            " + PULL_UP/LAT_PULLDOWN 2×5 @ 40",
            "    SQUAT/LEG_PRESS 2×10 @ 20 + DEADLIFT/ROMANIAN_DEADLIFT 2×10 @ 20"
            " + HIP_SWING/ONE_ARM_SWING 2×10/side @ 20 + SQUAT/DUMBBELL_STEP_UP 2×10/side @ 20"
            " + BANDED_EXERCISES/GLUTE_BRIDGE 2×10 @ 20",
        ])

    def test_an_unnamed_set_counts_on_the_head_line_and_does_not_split_a_run(self):
        """The head line says how much this athlete fits in the time, so every set lifted
        counts, named or not; the lines under it show named sets only."""
        self.lifted("2026-09-14",
                    lift(*self.BELT, 5, 140), lift(*self.PRESS, 5, 75),
                    lift("UNKNOWN", None, 5, 75),
                    lift(*self.BELT, 5, 140), lift(*self.PRESS, 5, 75), rpe=7)
        self.assertEqual(self.sessions(), [
            "  Mon Sep 14, 60 min, 5 sets, RPE 7",
            "    SQUAT/BELT_SQUAT 2×5 @ 140 + SHOULDER_PRESS/BARBELL_PUSH_PRESS 2×5 @ 75",
        ])

    def test_an_exercise_the_days_session_did_not_hold_is_marked(self):
        """Tuesday prescribes step-ups and the athlete does the leg press in their place.
        The not-done line says one half and the mark the other (§8)."""
        self.planned("2026-09-15", row("SQUAT/DUMBBELL_STEP_UP", 3, 6, 8, 32.0),
                     row("DEADLIFT/ROMANIAN_DEADLIFT", 3, 8, 10, 60.0))
        self.lifted("2026-09-15", lift(*self.LEG_PRESS, 12, 70),
                    lift(*self.RDL, 10, 60))
        self.assertEqual(self.sessions()[1:], [
            "    SQUAT/LEG_PRESS 1×12 @ 70 (not prescribed)",
            "    DEADLIFT/ROMANIAN_DEADLIFT 1×10 @ 60",
        ])
        self.assertIn("  Tue Sep 15: SQUAT/DUMBBELL_STEP_UP 3×6–8/side @ 32", self.entries())

    def test_a_day_with_no_prescription_has_no_marks(self):
        """Everything in it was the athlete's own choice."""
        self.lifted("2026-09-15", lift(*self.LEG_PRESS, 12, 70))
        self.assertNotIn(history.NOT_PRESCRIBED, self.text())

    def test_what_the_athlete_said_comes_under_the_day(self):
        """Their words about the day's session, after its exercises
        (DESIGN_session_notes.md §4)."""
        session = self.planned("2026-09-15", row("SQUAT/LEG_PRESS", 3, 10, 12, 70.0))
        self.lifted("2026-09-15", lift(*self.LEG_PRESS, 12, 70))
        test_db.add_session_note(session["id"], "Leg press felt\nheavy today.")
        last = self.sessions()[-1]
        self.assertTrue(last.startswith("    The athlete said (2026-"), last)
        self.assertTrue(last.endswith('"Leg press felt heavy today."'), last)

    def test_what_the_athlete_typed_in_the_gym_log_comes_with_the_sets(self):
        """A note on an exercise sits on that exercise's day and inline in SESSIONS AS DONE;
        the note on the session sits under the session as done."""
        self.planned("2026-09-15", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        activity = self.lifted(
            "2026-09-15", lift(*self.LEG_PRESS, 12, 60), lift(*self.PRESS, 6, 40),
            lift(*self.LEG_PRESS, 12, 60),
        )
        test_db.save_gym_log(activity, None, json.dumps({
            "v": 2, "note": "still a bit sick",
            "x": [
                {"n": "SQUAT/LEG_PRESS", "sets": [[12, 60, 0], [12, 60, 180]],
                 "note": "lighter on\npurpose"},
                {"n": "SHOULDER_PRESS/BARBELL_PUSH_PRESS", "sets": [[6, 40, 90]]},
            ],
        }))
        self.assertIn(
            "    Tue Sep 15: 2×12 @ 60 | RPE 6 | athlete's note: \"lighter on purpose\"",
            self.entries(),
        )
        self.assertIn(
            "    SQUAT/LEG_PRESS 2×12 @ 60 (not prescribed) "
            "(athlete's note: \"lighter on purpose\") + "
            "SHOULDER_PRESS/BARBELL_PUSH_PRESS 1×6 @ 40 (not prescribed)",
            self.sessions(),
        )
        self.assertEqual(self.sessions()[-1], '    The athlete noted: "still a bit sick"')

    def test_note_ceilings_widen_only_for_gym_notes_and_leave_last_lifted_alone(self):
        """A card note or session note on the exercise's last day yields the heaviest load
        across its shown history; unnoted days and chat notes do not, and `last_lifted` still
        returns the last day's weight (§9)."""
        self.lifted("2026-09-01", lift(*self.BELT, 5, 150), lift(*self.PRESS, 6, 80))
        self.planned("2026-09-08", row("SQUAT/BELT_SQUAT", 2, 4, 6, 125.0, light=True))
        self.lifted("2026-09-08", lift(*self.BELT, 5, 125))
        session = self.planned("2026-09-15", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        activity = self.lifted("2026-09-15", lift(*self.BELT, 5, 90), lift(*self.PRESS, 6, 50))
        # Chat note alone does not create a ceiling.
        test_db.add_session_note(session["id"], "lighter on purpose")
        self.assertEqual(history.note_ceilings(TODAY), {})
        # A card note on belt squat widens belt squat only, not push press.
        test_db.save_gym_log(activity, None, json.dumps({
            "v": 2,
            "x": [
                {"n": "SQUAT/BELT_SQUAT", "sets": [[5, 90, 0]], "note": "easy return"},
                {"n": "SHOULDER_PRESS/BARBELL_PUSH_PRESS", "sets": [[6, 50, 90]]},
            ],
        }))
        self.assertEqual(history.note_ceilings(TODAY), {"SQUAT/BELT_SQUAT": 150.0})
        self.assertEqual(history.last_lifted()["SQUAT/BELT_SQUAT"], ("2026-09-15", 90.0))
        # A gym session note widens every exercise in that activity.
        test_db.save_gym_log(activity, None, json.dumps({
            "v": 2, "note": "recovering from illness",
            "x": [
                {"n": "SQUAT/BELT_SQUAT", "sets": [[5, 90, 0]]},
                {"n": "SHOULDER_PRESS/BARBELL_PUSH_PRESS", "sets": [[6, 50, 90]]},
            ],
        }))
        self.assertEqual(history.note_ceilings(TODAY), {
            "SQUAT/BELT_SQUAT": 150.0,
            "SHOULDER_PRESS/BARBELL_PUSH_PRESS": 80.0,
        })

    def test_on_a_split_day_the_activity_holding_most_of_the_session_gets_the_marks(self):
        """The morning is the gym session; the evening's kettlebell work at home is the
        athlete's own, not an attempt at it, so it stays bare (§8)."""
        self.planned("2026-09-15", row("SQUAT/GOBLET_SQUAT", 3, 8, 10, 44.0),
                     row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        self.lifted("2026-09-15", lift(*self.GOBLET, 10, 44), lift(*self.BELT, 5, 140),
                    lift(*self.LEG_PRESS, 12, 70), start="09:00:00", rpe=6)
        self.lifted("2026-09-15", lift(*self.GOBLET, 12, 16), lift(*self.SWING, 20, 16),
                    start="20:10:00", rpe=2)
        self.assertEqual(self.sessions(), [
            "  Tue Sep 15, 09:00, 60 min, 3 sets, RPE 6",
            "    SQUAT/GOBLET_SQUAT 1×10 @ 44",
            "    SQUAT/BELT_SQUAT 1×5 @ 140",
            "    SQUAT/LEG_PRESS 1×12 @ 70 (not prescribed)",
            "  Tue Sep 15, 20:10, 60 min, 2 sets, RPE 2",
            "    SQUAT/GOBLET_SQUAT 1×12 @ 16",
            "    HIP_SWING/ONE_ARM_SWING 1×20/side @ 16",
        ])

    def test_a_light_session_says_so_on_its_head_line(self):
        """So the strength planner does not copy a short session (DESIGN_strength_season.md
        §5)."""
        self.planned("2026-09-15", row("SQUAT/BELT_SQUAT", 2, 4, 6, 125.0, light=True))
        self.lifted("2026-09-15", lift(*self.BELT, 5, 125), start="09:00:00")
        self.assertEqual(self.sessions()[0], "  Tue Sep 15, 60 min, 1 set, RPE 6 (light)")

    def test_on_a_split_day_only_the_attempt_says_light(self):
        self.planned("2026-09-15", row("SQUAT/BELT_SQUAT", 2, 4, 6, 125.0, light=True))
        self.lifted("2026-09-15", lift(*self.BELT, 5, 125), start="09:00:00", rpe=6)
        self.lifted("2026-09-15", lift(*self.SWING, 20, 16), start="20:10:00", rpe=2)
        heads = [line for line in self.sessions() if not line.startswith("    ")]
        self.assertEqual(heads, ["  Tue Sep 15, 09:00, 60 min, 1 set, RPE 6 (light)",
                                 "  Tue Sep 15, 20:10, 60 min, 1 set, RPE 2"])

    def test_the_recent_days_key_decides_how_many_days_are_shown(self):
        for day in ("2026-09-11", "2026-09-14", "2026-09-15"):
            self.lifted(day, lift(*self.BELT, 5, 140))
        with patch.dict(config.data, {"strength": {"recent_days": 2}}):
            text = self.text()
            heads = [line for line in self.sessions() if not line.startswith("    ")]
        self.assertIn("in the last 2 strength days", text)
        self.assertEqual(heads, ["  Tue Sep 15, 60 min, 1 set, RPE 6",
                                 "  Mon Sep 14, 60 min, 1 set, RPE 6"])


class NotDoneTest(_HistoryCase):
    def test_a_day_with_no_strength_activity_lists_the_whole_session(self):
        self.planned("2026-09-14", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0),
                     row("HIP_RAISE/HIP_THRUST_MACHINE", 4, 4, 6, 130.0))
        self.lifted("2026-09-13", lift("SQUAT", "BELT_SQUAT", 5, 140))
        self.lifted("2026-09-15", lift("SQUAT", "BELT_SQUAT", 5, 140))
        self.assertIn(
            "  Mon Sep 14: no strength activity "
            "(SQUAT/BELT_SQUAT 3×4–6 @ 145, HIP_RAISE/HIP_THRUST_MACHINE 4×4–6 @ 130)",
            self.text(),
        )

    def test_today_is_never_on_the_list(self):
        """A session planned for today can still be done, whatever the hour (§8)."""
        self.planned(TODAY, row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0))
        self.lifted("2026-09-14", lift("SQUAT", "BELT_SQUAT", 5, 140))
        self.assertNotIn("Sep 16", self.text())

    def test_a_day_whose_sets_are_not_read_yet_says_so(self):
        self.planned("2026-09-15", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0))
        self.lifted("2026-09-13", lift("SQUAT", "BELT_SQUAT", 5, 140))
        # Added after the read, so Tuesday's sets are still to come.
        self.lifted("2026-09-15", read=False)
        self.assertIn(f"  Tue Sep 15: {sets.SETS_NOT_READ}", self.text())
        self.assertNotIn("Tue Sep 15: no strength activity", self.text())

    def test_a_day_where_everything_prescribed_was_done_gets_no_line(self):
        self.planned("2026-09-14", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        self.lifted("2026-09-14", lift("SQUAT", "BELT_SQUAT", 5, 140))
        self.assertNotIn(history.NOT_DONE_HEADING, self.text())

    def test_skipping_an_optional_exercise_leaves_it_out_of_not_done(self):
        self.planned(
            "2026-09-14",
            row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
            row("ROW/FACE_PULL", 2, 12, 15, 20.0, optional=True),
        )
        self.lifted("2026-09-14", lift("SQUAT", "BELT_SQUAT", 5, 140))
        self.assertNotIn(history.NOT_DONE_HEADING, self.text())
        self.assertNotIn("ROW/FACE_PULL", self.text())

    def test_lifting_an_optional_exercise_still_tracks_it_in_history(self):
        self.planned(
            "2026-09-14",
            row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
            row("ROW/FACE_PULL", 2, 12, 15, 20.0, optional=True),
        )
        self.lifted(
            "2026-09-14",
            lift("SQUAT", "BELT_SQUAT", 5, 140),
            lift("ROW", "FACE_PULL", 14, 20),
        )
        self.assertIn("ROW/FACE_PULL", self.entries())
        self.assertIn("    ROW/FACE_PULL 1×14 @ 20", self.sessions())


class PrescribedSetsTest(_HistoryCase):
    """The rows ride on a revision and follow the session (§9)."""

    def test_the_description_is_rendered_from_the_rows(self):
        workout = self.planned(
            "2026-09-14",
            row("SQUAT/BELT_SQUAT", 1, 5, 5, 120.0), row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
            row("PULL_UP/CHIN_UP", 3, 3, 5),
        )
        self.assertEqual(workout["description"], "\n".join([
            "[Full-Body Strength]",
            "Heavy full-body.",
            "",
            "🦵 Squat: belt squat 1×5 @ 120, 3×4–6 @ 140 kg",
            "💪 Pull up: chin up 3×3–5",
            "2–3 min rests.",
        ]))
        self.assertEqual(len(workout["prescribed_sets"]), 3)

    def test_a_revision_that_continues_the_session_keeps_its_rows(self):
        self.planned("2026-09-14", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        with test_db.workout_change(kind="adapt") as change:
            change.append(
                date="2026-09-14", sport_type="strength_training",
                title="Full-Body Strength", description="[Full-Body Strength]\nShorter.",
                duration_minutes=40,
            )
        workout = test_db.get_workout("2026-09-14", "strength_training")
        self.assertEqual(workout["duration_minutes"], 40)
        self.assertEqual([r["exercise"] for r in workout["prescribed_sets"]],
                         ["SQUAT/BELT_SQUAT"])

    def test_a_restore_brings_back_the_rows_of_the_revision_it_copies(self):
        self.planned("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        lineage = test_db.get_workout("2026-09-17", "strength_training")["id"]
        self.planned("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0))
        with test_db.workout_change(kind="rollback") as change:
            change.restore(test_db.get_lineage_revisions(lineage)[0])
        back = test_db.get_workout("2026-09-17", "strength_training")
        self.assertEqual([r["load_kg"] for r in back["prescribed_sets"]], [140.0])

    def test_a_void_has_no_rows(self):
        self.planned("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        with test_db.workout_change(kind="tweak") as change:
            change.void(date="2026-09-17", sport_type="strength_training", reason="Away")
        [voided] = test_db.get_workouts(
            start_date="2026-09-17", end_date="2026-09-17", include_removed=True
        )
        self.assertEqual(voided["prescribed_sets"], [])


class SeamTest(_HistoryCase):
    """The week planner is shown the brief and never a kilogram (§9)."""

    def test_the_week_planner_sees_the_title_and_the_brief_only(self):
        from stamind.coach.formatting import (
            format_planned_workouts_detailed, format_standing_workouts,
        )
        self.planned("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        workout = test_db.get_workout("2026-09-17", "strength_training")
        for text in (
            format_planned_workouts_detailed([workout]),
            format_standing_workouts([workout]),
        ):
            self.assertIn("Heavy full-body.", text)
            self.assertNotIn("140", text)

    def test_a_session_with_no_prescribed_sets_is_shown_whole(self):
        from stamind.coach.formatting import format_planned_workouts_detailed
        with test_db.workout_change(kind="generate") as change:
            change.append(
                date="2026-09-17", sport_type="running", title="Tempo",
                description="[Tempo]\n40 min.\n\n4×5 min at threshold.",
                duration_minutes=40,
            )
        workout = test_db.get_workout("2026-09-17", "running")
        self.assertIn("4×5 min at threshold.",
                      format_planned_workouts_detailed([workout]))


class StampTest(_HistoryCase):
    """The evidence a kept session's kilograms may change on (§9)."""

    def test_reading_sets_moves_the_stamp_and_a_pass_that_reads_nothing_does_not(self):
        self.lifted("2026-09-14", lift("SQUAT", "BELT_SQUAT", 5, 140))
        stamp = test_db.strength_history_stamp()
        self.assertTrue(stamp)
        sets.read_new_activities(self.garmin)
        self.assertEqual(test_db.strength_history_stamp(), stamp)

    def test_naming_and_discarding_move_it(self):
        activity_id = self.lifted("2026-09-14", lift("SQUAT", "BELT_SQUAT", 5, 140))
        stamp = test_db.strength_history_stamp()
        test_db.set_activity_discarded(activity_id, True)
        self.assertGreater(test_db.strength_history_stamp(), stamp)

    def test_the_reconcile_deleting_a_strength_activity_moves_it(self):
        self.lifted("2026-09-14", lift("SQUAT", "BELT_SQUAT", 5, 140))
        stamp = test_db.strength_history_stamp()
        test_db.prune_completed_activities("2026-09-14", "2026-09-14", [])
        self.assertGreater(test_db.strength_history_stamp(), stamp)


if __name__ == "__main__":
    unittest.main()
