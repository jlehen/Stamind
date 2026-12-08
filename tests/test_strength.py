"""Strength tracking, phase 1 (DESIGN_strength_tracking.md): reading and freezing a
session's sets, the two naming questions, the three `strength` commands, and the sets under
the activity line. The exercise table itself is checked in `test_exercise_table.py`."""
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from tests import test_db_path
from tests.helpers import clear_all_tables, rebind_test_db, run_cli, save_workout, started_from

TEST_DB_PATH = test_db_path("test_strength.db")

from stamind.db import Database
import stamind_cli  # noqa: F401 — the CLI binds its handles at import, before the rebind

from stamind import athlete_queue, runtime, settings
from stamind.cli.render.session_lines import simple_compare_lines
from stamind.config import config
from stamind.garmin import sync
from stamind.sentinels import QUEUE_SENTINEL
from stamind.strength import questions, sets, vocabulary

if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


def tearDownModule():
    try:
        os.remove(TEST_DB_PATH)
    except OSError:
        pass


# Wednesday 16 September, 08:00: the morning after Tuesday's gym session.
WEDNESDAY_8AM = datetime(2026, 9, 16, 8, 0).astimezone()
TUESDAY = "2026-09-15"


def lift(category, name=None, reps=10, kg=60.0):
    """One set as Garmin returns a person's pick: one candidate at 100%, the weight in grams."""
    return {
        "setType": "ACTIVE", "repetitionCount": reps, "duration": 30.0,
        "weight": None if kg is None else kg * 1000.0,
        "exercises": [{"category": category, "name": name, "probability": 100.0}],
    }


def guess(category, name=None, reps=10, kg=60.0, probability=64.0):
    """One set as the watch guessed it: ranked candidates below 100%."""
    entry = lift(category, name, reps, kg)
    entry["exercises"] = [
        {"category": category, "name": name, "probability": probability},
        {"category": "UNKNOWN", "name": None, "probability": 100.0 - probability},
    ]
    return entry


def unnamed(reps=10, kg=60.0):
    return guess("UNKNOWN", None, reps, kg, probability=99.6)


def garmin_sets(*entries):
    """A session's payload, with a rest entry after every set."""
    listed = []
    for entry in entries:
        listed.append(entry)
        listed.append({"setType": "REST", "duration": 90.0, "exercises": [],
                       "repetitionCount": None, "weight": None})
    return {"exerciseSets": listed}


def queue_lines(out):
    return [json.loads(line[len(QUEUE_SENTINEL):]) for line in out.split("\n")
            if line.startswith(QUEUE_SENTINEL)]


class FakeGarmin:
    """The sets endpoint, answering per activity; `down` makes every call fail."""

    def __init__(self):
        self.payloads = {}
        self.calls = []
        self.down = False

    def get_activity_exercise_sets(self, activity_id):
        self.calls.append(activity_id)
        if self.down:
            raise RuntimeError("garmin down")
        return self.payloads.get(activity_id, {"exerciseSets": []})


class _Prompt:
    """Picks what the script says, in order, and types `typed`."""

    def __init__(self, picks=(), typed=""):
        self.picks = list(picks)
        self.typed = typed
        self.shown = []

    def choose(self, message, choices, *, default=None):
        self.shown.append((message, [c.label for c in choices]))
        return self.picks.pop(0) if self.picks else default

    def ask_text(self, message, *, secret=False, default=None):
        return self.typed

    def confirm(self, message, *, default=False, danger=False):
        return default


class _StrengthCase(unittest.TestCase):
    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        self.now = WEDNESDAY_8AM
        moving_clock = patch("stamind.clock.now", side_effect=lambda: self.now)
        moving_clock.start()
        self.addCleanup(moving_clock.stop)
        settings.write(settings.STRENGTH_SETS_SINCE, "2026-09-01")
        self.garmin = FakeGarmin()
        connect = patch("stamind.garmin.connect", return_value=self.garmin)
        connect.start()
        self.addCleanup(connect.stop)
        self.addCleanup(runtime.reset, "prompt")

    def activity(self, activity_id, day=TUESDAY, start="18:10:00",
                 type_key="strength_training", payload=None):
        test_db.save_completed_activity(
            activity_id=activity_id, date=day, start_time=f"{day} {start}",
            activity_name="Strength", activity_type=type_key, duration_sec=3600.0,
            distance_km=0.0, elevation_gain_m=0.0, avg_hr=None, max_hr=None,
            rpe=6, tss=None,
        )
        if payload is not None:
            self.garmin.payloads[activity_id] = payload
        return test_db.get_completed_activity(activity_id)

    def row(self, activity_id):
        return test_db.get_completed_activity(activity_id)

    def read(self):
        return sets.read_new_activities(self.garmin)

    def answer_final(self, activity_id="tue"):
        """Reads the sessions and answers "yes, final" to the question about one of them."""
        self.read()
        [item] = [i for i in test_db.waiting_queue_items() if i["subject"] == activity_id]
        return athlete_queue.act(item, "a1")

    def names_asked(self):
        return [i for i in test_db.waiting_queue_items() if i["kind"] == sets.SET_NAMES]


class ParseSetsTest(unittest.TestCase):
    def test_a_set_is_stored_in_kilograms_beside_its_rest(self):
        rows, unknown = sets.parse_sets(garmin_sets(lift("SQUAT", "BELT_SQUAT", reps=5, kg=140)))
        self.assertEqual([(row["seq"], row["set_type"]) for row in rows],
                         [(1, "active"), (2, "rest")])
        self.assertEqual((rows[0]["exercise"], rows[0]["reps"], rows[0]["load_kg"]),
                         ("SQUAT/BELT_SQUAT", 5, 140.0))
        self.assertEqual(rows[0]["garmin_name"], "SQUAT/BELT_SQUAT")
        self.assertEqual(unknown, [])

    def test_no_weight_entered_is_no_load(self):
        """A dead bug comes back at -1 g, an ab twist with no weight at all."""
        minus_one = lift("HIP_STABILITY", "DEAD_BUG")
        minus_one["weight"] = -1.0
        rows, _ = sets.parse_sets(garmin_sets(minus_one, lift("BANDED_EXERCISES", "AB_TWIST",
                                                               kg=None)))
        self.assertEqual([row["load_kg"] for row in rows if row["set_type"] == "active"],
                         [None, None])

    def test_a_persons_pick_and_the_watchs_guess_are_told_apart(self):
        rows, _ = sets.parse_sets(garmin_sets(
            lift("PULL_UP", "LAT_PULLDOWN", kg=110), guess("DEADLIFT", "BARBELL_DEADLIFT", kg=80),
        ))
        self.assertEqual([row["named_by"] for row in rows if row["set_type"] == "active"],
                         [sets.GARMIN, sets.WATCH])

    def test_the_watch_guessing_a_bodyweight_exercise_at_a_heavy_load_names_nothing(self):
        rows, _ = sets.parse_sets(garmin_sets(guess("SIT_UP", kg=100)))
        self.assertEqual((rows[0]["exercise"], rows[0]["named_by"]), (None, None))
        self.assertEqual(rows[0]["garmin_name"], "SIT_UP")

    def test_a_person_picking_a_bodyweight_name_keeps_it_at_any_load(self):
        """The athlete files the pec deck under the suspension trainer's chest fly."""
        rows, _ = sets.parse_sets(garmin_sets(lift("SUSPENSION", "CHEST_FLY", kg=60)))
        self.assertEqual((rows[0]["exercise"], rows[0]["named_by"]),
                         ("SUSPENSION/CHEST_FLY", sets.GARMIN))

    def test_a_category_without_an_exercise_is_the_key_of_its_class(self):
        rows, _ = sets.parse_sets(garmin_sets(lift("ROW", None, kg=120)))
        self.assertEqual((rows[0]["exercise"], rows[0]["garmin_name"]), ("ROW/ROW", "ROW"))

    def test_a_weighted_twin_is_stored_under_the_key_of_its_class(self):
        """Weighted pull-ups and plain ones are one history; what Garmin said is kept
        (DESIGN_exercise_table.md §4)."""
        rows, unknown = sets.parse_sets(garmin_sets(
            lift("PULL_UP", "WEIGHTED_PULL_UP", kg=10), lift("PULL_UP", "PULL_UP", kg=None),
        ))
        active = [row for row in rows if row["set_type"] == "active"]
        self.assertEqual([row["exercise"] for row in active], ["PULL_UP/PULL_UP"] * 2)
        self.assertEqual([row["garmin_name"] for row in active],
                         ["PULL_UP/WEIGHTED_PULL_UP", "PULL_UP/PULL_UP"])
        self.assertEqual(unknown, [])

    def test_a_name_the_table_lacks_is_stored_as_its_own_key_and_reported(self):
        """DESIGN_exercise_table.md §6: the Garmin name itself, shown in words like any
        other."""
        rows, unknown = sets.parse_sets(garmin_sets(lift("SQUAT", "MOON_SQUAT")))
        self.assertEqual(rows[0]["exercise"], "SQUAT/MOON_SQUAT")
        self.assertEqual(unknown, ["SQUAT/MOON_SQUAT"])
        self.assertEqual(sets.named_line(sets.groups(rows)[0]), "squat: moon squat 1×10 @ 60")

    def test_unnamed_sets_at_one_load_are_one_block_whatever_the_reps(self):
        rows, _ = sets.parse_sets(garmin_sets(
            lift("SQUAT", "LEG_PRESS", kg=140), unnamed(10, 60), unnamed(10, 60), unnamed(8, 60),
            unnamed(12, 30), lift("SQUAT", "LEG_PRESS", kg=140), unnamed(12, 30),
        ))
        found = sets.unnamed_groups(rows)
        self.assertEqual([(b.first, b.last, b.load_kg) for b in found],
                         [(2, 4, 60.0), (5, 5, 30.0), (7, 7, 30.0)])
        self.assertEqual(found[0].reps, [10, 10, 8])


class ReadingTest(_StrengthCase):
    def test_nothing_is_read_before_a_first_day_is_set(self):
        settings.clear(settings.STRENGTH_SETS_SINCE)
        self.activity("tue")
        self.assertEqual(self.read(), sets.SetsRead(None, []))
        self.assertEqual(self.garmin.calls, [])

    def test_only_strength_sessions_from_the_first_day_and_before_today_are_read(self):
        self.activity("tue")
        self.activity("today", day="2026-09-16")
        self.activity("august", day="2026-08-31")
        self.activity("warm-up", type_key="indoor_cardio")
        self.read()
        self.assertEqual(self.garmin.calls, ["tue"])

    def test_a_session_whose_sets_all_have_names_is_final_at_once(self):
        self.activity("tue", payload=garmin_sets(lift("SQUAT", "BELT_SQUAT"),
                                                 lift("PULL_UP", "LAT_PULLDOWN")))
        self.read()
        self.assertTrue(self.row("tue")["sets_read_at"])
        self.assertTrue(self.row("tue")["sets_final_at"])
        self.assertEqual(len(test_db.get_exercise_sets("tue")), 4)
        self.assertEqual(test_db.waiting_queue_items(), [])

    def test_a_recent_session_with_unnamed_sets_asks_whether_they_are_final(self):
        self.activity("tue", payload=garmin_sets(
            lift("SQUAT", "BELT_SQUAT"), unnamed(10, 60), unnamed(10, 60), unnamed(12, 30),
        ))
        self.read()
        self.assertTrue(self.row("tue")["sets_read_at"])
        self.assertIsNone(self.row("tue")["sets_final_at"])
        [item] = test_db.waiting_queue_items()
        self.assertEqual((item["kind"], item["subject"]), (sets.SETS_FINAL, "tue"))
        self.assertEqual(
            athlete_queue.wording(item),
            "Tue Sep 15 18:10 gym session: the watch couldn't name 2 groups "
            "(sets 2–3, 4). Are the sets in Garmin final?",
        )
        self.assertEqual(
            athlete_queue.wording(item, companion=True),
            "Tuesday's 18:10 gym session has 2 groups of sets the watch couldn't name. "
            "Are the sets in Garmin final?",
        )

    def test_a_recent_activity_the_watch_guessed_is_not_final_on_its_own(self):
        """September 3, 20:45: two guesses stand in an evening where nothing weighed more
        than 16 kg, so the activity waits for the athlete rather than freezing (§6)."""
        self.activity("tue", payload=garmin_sets(
            lift("SQUAT", "BELT_SQUAT"),
            guess("DEADLIFT", "BARBELL_DEADLIFT", 12, 16),
            guess("LATERAL_RAISE", "LATERAL_RAISE", 12, 16),
        ))
        self.read()
        self.assertIsNone(self.row("tue")["sets_final_at"])
        [item] = test_db.waiting_queue_items()
        self.assertEqual(
            athlete_queue.wording(item),
            "Tue Sep 15 18:10 gym session: the watch guessed 2 exercises "
            "(deadlift: barbell deadlift, lateral raise). Are the sets in Garmin final?",
        )
        self.assertEqual(
            athlete_queue.wording(item, companion=True),
            "Tuesday's 18:10 gym session has 2 exercises the watch only guessed. "
            "Are the sets in Garmin final?",
        )
        self.assertEqual(athlete_queue.drop_label(item),
                         "no, leave it — the watch's names won't count")

    def test_both_halves_of_the_question_when_the_watch_guessed_and_gave_up(self):
        self.activity("tue", payload=garmin_sets(
            guess("DEADLIFT", "BARBELL_DEADLIFT", 12, 16), unnamed(10, 60),
        ))
        self.read()
        [item] = test_db.waiting_queue_items()
        self.assertEqual(
            athlete_queue.wording(item),
            "Tue Sep 15 18:10 gym session: the watch guessed 1 exercise "
            "(deadlift: barbell deadlift) and couldn't name 1 group (set 2). "
            "Are the sets in Garmin final?",
        )
        self.assertEqual(
            athlete_queue.wording(item, companion=True),
            "Tuesday's 18:10 gym session has 1 exercise the watch only guessed and "
            "1 group of sets it couldn't name. Are the sets in Garmin final?",
        )

    def test_a_guess_counts_for_nothing_until_the_athlete_looks_at_it(self):
        self.activity("tue", payload=garmin_sets(guess("SQUAT", "BELT_SQUAT", 5, 140)))
        self.read()
        self.assertEqual(sets.recent_exercises(), [])

    def test_yes_final_makes_the_guesses_still_standing_the_athletes(self):
        self.activity("tue", payload=garmin_sets(
            guess("DEADLIFT", "BARBELL_DEADLIFT", 12, 16), unnamed(10, 60),
        ))
        self.answer_final()
        named = [(row["exercise"], row["named_by"])
                 for row in test_db.get_exercise_sets("tue") if row["set_type"] == "active"]
        self.assertEqual(named, [("DEADLIFT/BARBELL_DEADLIFT", "athlete"), (None, None)])
        self.assertEqual(sets.recent_exercises(), ["DEADLIFT/BARBELL_DEADLIFT"])

    def test_the_drop_leaves_the_guesses_guesses(self):
        self.activity("tue", payload=garmin_sets(guess("SQUAT", "BELT_SQUAT", 5, 140)))
        self.read()
        [item] = test_db.waiting_queue_items()
        athlete_queue.act(item, athlete_queue.DROP)
        self.assertEqual([row["named_by"] for row in test_db.get_exercise_sets("tue")
                          if row["set_type"] == "active"], ["watch"])
        self.assertEqual(sets.recent_exercises(), [])
        self.assertTrue(self.row("tue")["sets_final_at"])

    def test_an_old_session_is_frozen_as_read_and_asks_nothing(self):
        self.activity("old", day="2026-09-02", payload=garmin_sets(unnamed()))
        self.read()
        self.assertTrue(self.row("old")["sets_final_at"])
        self.assertEqual(test_db.waiting_queue_items(), [])

    def test_an_activity_that_returns_no_sets_is_not_a_session(self):
        self.activity("tue")
        self.read()
        self.assertEqual(test_db.get_exercise_sets("tue"), [])
        self.assertTrue(self.row("tue")["sets_final_at"])
        self.assertEqual(sets.activity_lines(self.row("tue")), [])

    def test_sets_are_read_once(self):
        self.activity("tue", payload=garmin_sets(unnamed()))
        self.read()
        self.read()
        self.assertEqual(self.garmin.calls, ["tue"])

    def test_a_later_pull_of_the_summary_leaves_the_read_alone(self):
        self.activity("tue", payload=garmin_sets(lift("SQUAT", "BELT_SQUAT")))
        self.read()
        read_at = self.row("tue")["sets_read_at"]
        self.activity("tue")
        self.assertEqual(self.row("tue")["sets_read_at"], read_at)
        self.assertEqual(len(test_db.get_exercise_sets("tue")), 2)

    def test_garmin_failing_stops_the_pass_and_leaves_the_session_unread(self):
        self.activity("tue")
        self.garmin.down = True
        result = self.read()
        self.assertIn("garmin down", result.failure)
        self.assertIsNone(self.row("tue")["sets_read_at"])

    def test_the_sets_go_with_their_activity(self):
        self.activity("tue", payload=garmin_sets(lift("SQUAT", "BELT_SQUAT")))
        self.read()
        test_db.prune_completed_activities(TUESDAY, TUESDAY, [])
        with test_db._get_connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM exercise_sets").fetchone()[0], 0)

    def test_a_pull_reads_the_sets_of_the_sessions_it_brought_in(self):
        class PullClient(FakeGarmin):
            def get_activities(self, start, end):
                return [{"activityId": "tue", "startTimeLocal": f"{TUESDAY} 18:10:00",
                         "activityType": {"typeKey": "strength_training"}, "duration": 3600.0,
                         "averageHR": None}]

            def get_activity_rpe(self, activity_id):
                return 6.0

        client = PullClient()
        client.payloads["tue"] = garmin_sets(lift("SQUAT", "BELT_SQUAT"))
        with patch.object(sync, "connect", return_value=client), patch("builtins.print"):
            sync.pull(TUESDAY, TUESDAY, metrics=False, advance_watermark=False)
        self.assertEqual(client.calls, ["tue"])
        self.assertTrue(self.row("tue")["sets_final_at"])


class SetsFinalTest(_StrengthCase):
    def setUp(self):
        super().setUp()
        self.activity("tue", payload=garmin_sets(
            lift("SQUAT", "BELT_SQUAT"), unnamed(10, 60), unnamed(10, 60), unnamed(12, 30),
        ))
        self.read()
        [self.item] = test_db.waiting_queue_items()

    def test_yes_final_reads_again_freezes_and_asks_the_names_still_missing(self):
        """She named the 30 kg group in Connect after the first read: the answer brings it in."""
        self.garmin.payloads["tue"] = garmin_sets(
            lift("SQUAT", "BELT_SQUAT"), unnamed(10, 60), unnamed(10, 60),
            lift("ROW", "SEATED_CABLE_ROW", 12, 30),
        )
        line = athlete_queue.act(self.item, "a1")
        self.assertEqual(line, "Sets read again and frozen. 1 group still without a name: "
                               "I'll ask about it next time.")
        self.assertEqual(test_db.get_queue_item(self.item["id"])["outcome"],
                         athlete_queue.ANSWERED)
        final_at = self.row("tue")["sets_final_at"]
        self.assertTrue(final_at)
        [names] = self.names_asked()
        self.assertEqual(names["subject"], f"tue:{final_at}:2-3")
        self.assertEqual(athlete_queue.wording(names),
                         "Tue Sep 15 18:10 gym session, sets 2–3: 10, 10 reps @ 60 kg. "
                         "What was it?")

    def test_garmin_out_of_reach_leaves_the_question_waiting(self):
        self.garmin.down = True
        line = athlete_queue.act(self.item, "a1")
        self.assertIn("nothing changed", line)
        self.assertIsNone(test_db.get_queue_item(self.item["id"])["closed_at"])
        self.assertIsNone(self.row("tue")["sets_final_at"])

    def test_leave_it_unnamed_asks_no_names(self):
        athlete_queue.act(self.item, athlete_queue.DROP)
        self.assertEqual(test_db.waiting_queue_items(), [])
        self.assertEqual(self.garmin.calls, ["tue"])

    def test_a_discard_settles_it(self):
        run_cli(["strength", "discard", TUESDAY])
        self.assertEqual(athlete_queue.line(), [])
        self.assertEqual(test_db.get_queue_item(self.item["id"])["outcome"], athlete_queue.STALE)

    def test_the_activity_going_settles_it(self):
        test_db.prune_completed_activities(TUESDAY, TUESDAY, [])
        self.assertEqual(athlete_queue.line(), [])


class SetNamesTest(_StrengthCase):
    def setUp(self):
        super().setUp()
        self.activity("sat", day="2026-09-12", payload=garmin_sets(
            lift("ROW", "SEATED_CABLE_ROW")))
        self.activity("sun", day="2026-09-13", payload=garmin_sets(
            lift("ROW", "SEATED_CABLE_ROW")))
        self.activity("mon", day="2026-09-14", payload=garmin_sets(
            lift("SQUAT", "LEG_PRESS"), lift("ROW", "SEATED_CABLE_ROW")))
        self.activity("tue", payload=garmin_sets(
            unnamed(10, 60), unnamed(8, 60), lift("SQUAT", "LEG_PRESS", kg=140), unnamed(12, 0),
            unnamed(15, None),
        ))
        self.answer_final()
        self.group, self.warm_up, self.no_weight = self.names_asked()

    def test_the_question_shows_the_whole_block(self):
        self.assertEqual(athlete_queue.wording(self.group),
                         "Tue Sep 15 18:10 gym session, sets 1–2: 10, 8 reps @ 60 kg. "
                         "What was it?")
        self.assertEqual(athlete_queue.wording(self.group, companion=True),
                         "Tuesday's 18:10 gym session, sets 1–2: 10, 8 reps at 60 kg. "
                         "What was it?")
        self.assertIn("set 4: 12 reps @ 0 kg", athlete_queue.wording(self.warm_up))
        self.assertIn("set 5: 15 reps, no weight entered", athlete_queue.wording(self.no_weight))

    def test_the_answers_are_the_recent_exercises_done_most_often_first(self):
        self.assertEqual([a["label"] for a in athlete_queue.answers(self.group)],
                         ["row: seated cable row", "squat: leg press", "something else…"])

    def test_an_answer_shows_the_words_and_carries_the_key_to_store(self):
        """DESIGN_exercise_table.md §8."""
        self.assertEqual([a.get("exercise") for a in athlete_queue.answers(self.group)],
                         ["ROW/SEATED_CABLE_ROW", "SQUAT/LEG_PRESS", None])

    def test_an_answer_names_every_set_of_the_block(self):
        line = athlete_queue.act(self.group, "a2")
        self.assertEqual(line, "Named sets 1–2: squat: leg press.")
        named = [(row["exercise"], row["named_by"]) for row in test_db.get_exercise_sets("tue")
                 if row["seq"] in self.group["payload"]["seqs"]]
        self.assertEqual(named, [("SQUAT/LEG_PRESS", "athlete")] * 2)

    def test_something_else_names_the_block_with_the_proposal_she_picks(self):
        runtime.prompt = _Prompt(picks=["FLYE/PEC_DECK"])
        with patch.object(questions, "propose",
                          return_value=["FLYE/PEC_DECK", "SUSPENSION/CHEST_FLY"]):
            line = athlete_queue.act(self.group, "a3", text="butterfly machine")
        self.assertEqual(line, "Named sets 1–2: flye: pec deck.")
        self.assertEqual(runtime.prompt.shown[0][1],
                         ["flye: pec deck", "suspension: chest fly", "none of these"])
        self.assertEqual(test_db.get_exercise_sets("tue")[0]["exercise"], "FLYE/PEC_DECK")

    def test_none_of_the_proposals_leaves_the_question_waiting(self):
        runtime.prompt = _Prompt(picks=[questions.NONE_OF_THESE])
        with patch.object(questions, "propose", return_value=["FLYE/PEC_DECK"]):
            athlete_queue.act(self.group, "a3", text="butterfly machine")
        with patch.object(questions, "propose", return_value=[]):
            line = athlete_queue.act(self.group, "a3", text="zzz")
        self.assertIn("Nothing named", line)
        self.assertIsNone(test_db.get_queue_item(self.group["id"])["closed_at"])
        self.assertIsNone(test_db.get_exercise_sets("tue")[0]["exercise"])

    def test_a_proposal_is_only_ever_a_key_of_the_table(self):
        """The model is shown keys and answers keys. A name the table lacks is left out, and
        a weighted twin is taken as the key of its class (DESIGN_exercise_table.md §7)."""
        with patch("stamind.openrouter.openrouter_client.complete",
                   return_value={"names": ["flye/pec_deck", "LEG_CURL/NORDIC_CURL", 7,
                                           "FLYE/PEC_DECK", "PULL_UP/WEIGHTED_PULL_UP",
                                           "SQUAT/LEG_PRESS", "SUSPENSION/CHEST_FLY"]}
                   ) as complete:
            self.assertEqual(questions.propose("butterfly machine"),
                             ["FLYE/PEC_DECK", "PULL_UP/PULL_UP", "SQUAT/LEG_PRESS"])
        listed = complete.call_args[0][0].split("## EXERCISE NAMES\n")[1].split("\n\n")[0]
        self.assertEqual(listed.split("\n"), vocabulary.keys())

    def test_a_name_given_another_way_settles_the_question(self):
        test_db.name_exercise_sets("tue", self.group["payload"]["seqs"][:1], "SQUAT/LEG_PRESS")
        self.assertNotIn(self.group["id"], [i["id"] for i in athlete_queue.line()])


class CommandsTest(_StrengthCase):
    def setUp(self):
        super().setUp()
        os.environ.pop("STAMIND_FRONTEND", None)
        self.activity("mon", day="2026-09-14", payload=garmin_sets(lift("SQUAT", "LEG_PRESS")))

    def test_name_splits_a_line_and_shows_the_rest_again(self):
        self.activity("tue", payload=garmin_sets(*[unnamed(10, 60)] * 4))
        self.read()
        runtime.prompt = _Prompt(picks=["1", "a1", "2"])
        code, out, _ = run_cli(["strength", "name", TUESDAY])
        self.assertEqual(code, 0)
        self.assertIn("Named sets 1–2: squat: leg press.", out)
        self.assertEqual([row["exercise"] for row in test_db.get_exercise_sets("tue")
                          if row["set_type"] == "active"],
                         ["SQUAT/LEG_PRESS", "SQUAT/LEG_PRESS", None, None])
        # The recent exercises are offered in words, and the split asks in words.
        self.assertIn("squat: leg press", runtime.prompt.shown[1][1])
        self.assertEqual(runtime.prompt.shown[2][0],
                         "squat: leg press: all 4 sets, or how many?")
        # The layout comes back with the new name and what is left of the line.
        self.assertEqual(runtime.prompt.shown[-1][1], [
            "sets 1–2: squat: leg press 2×10 @ 60",
            "sets 3–4: 10, 10 reps @ 60 kg, unnamed",
            "none, I am done",
        ])
        # Naming by hand declares the sets final, so "are they final?" is settled.
        self.assertTrue(self.row("tue")["sets_final_at"])
        self.assertEqual(athlete_queue.line(), [])

    def test_name_reaches_an_exercise_that_alternates_with_another_in_one_pick(self):
        self.activity("tue", payload=garmin_sets(
            *[lift("BENCH_PRESS"), lift("OLYMPIC_LIFT", "CLEAN_AND_PRESS")] * 3))
        self.read()
        runtime.prompt = _Prompt(picks=["2", "a2"])
        _, out, _ = run_cli(["strength", "name", TUESDAY])
        self.assertEqual(runtime.prompt.shown[0][1][1],
                         "sets 2, 4, 6: olympic lift: clean and press 3×10 @ 60")
        strict_press = "olympic lift: dumbbell power clean and strict press"
        self.assertIn(f"Named sets 2, 4, 6: {strict_press}.", out)
        self.assertEqual(
            [row["exercise"] for row in test_db.get_exercise_sets("tue")
             if row["set_type"] == "active"],
            ["BENCH_PRESS/BENCH_PRESS", "OLYMPIC_LIFT/DUMBBELL_POWER_CLEAN_AND_STRICT_PRESS"] * 3)

    def test_a_named_line_is_offered_the_exercises_like_it_and_not_the_recent_ones(self):
        self.activity("sun", day="2026-09-13", payload=garmin_sets(lift("CARRY", "FARMERS_CARRY")))
        self.activity("tue", payload=garmin_sets(lift("CARRY", "FARMERS_CARRY_ON_TOES")))
        self.read()
        runtime.prompt = _Prompt(picks=["1"])
        run_cli(["strength", "name", TUESDAY])
        offered = runtime.prompt.shown[1][1]
        # Her own carry comes first, then the name nearest to "farmers carry on toes".
        self.assertEqual(offered[:2], ["carry: farmers carry", "carry: farmers carry walk lunge"])
        # Monday's leg press is recent, and nothing like a carry.
        self.assertNotIn("squat: leg press", offered)

    def test_looking_at_the_layout_in_name_changes_nothing(self):
        self.activity("tue", payload=garmin_sets(guess("SQUAT", "BELT_SQUAT", 5, 140)))
        self.read()
        runtime.prompt = _Prompt()
        run_cli(["strength", "name", TUESDAY])
        self.assertIsNone(self.row("tue")["sets_final_at"])
        self.assertEqual([row["named_by"] for row in test_db.get_exercise_sets("tue")
                          if row["set_type"] == "active"], ["watch"])

    def test_keeping_a_guess_in_name_confirms_it(self):
        self.activity("tue", payload=garmin_sets(guess("SQUAT", "BELT_SQUAT", 5, 140)))
        self.read()
        runtime.prompt = _Prompt(picks=["1", "keep"])
        _, out, _ = run_cli(["strength", "name", TUESDAY])
        self.assertIn("Set 1 confirmed: squat: belt squat.", out)
        self.assertEqual([row["named_by"] for row in test_db.get_exercise_sets("tue")
                          if row["set_type"] == "active"], ["athlete"])

    def test_reset_makes_the_guesses_still_standing_the_athletes(self):
        self.activity("tue", payload=garmin_sets(guess("SQUAT", "BELT_SQUAT", 5, 140)))
        self.read()
        code, _, _ = run_cli(["strength", "reset", TUESDAY])
        self.assertEqual(code, 0)
        self.assertEqual([row["named_by"] for row in test_db.get_exercise_sets("tue")
                          if row["set_type"] == "active"], ["athlete"])

    def test_reset_reads_again_and_asks_anew(self):
        self.activity("tue", payload=garmin_sets(unnamed(10, 60), unnamed(12, 30)))
        self.answer_final()
        first, _ = self.names_asked()
        athlete_queue.act(first, "a1")
        self.now = WEDNESDAY_8AM.replace(hour=9)
        code, out, _ = run_cli(["strength", "reset", TUESDAY])
        self.assertEqual(code, 0)
        self.assertIn("2 groups without a name", " ".join(out.split()))
        self.assertEqual([row["exercise"] for row in test_db.get_exercise_sets("tue")
                          if row["set_type"] == "active"], [None, None])
        subjects = [item["subject"] for item in athlete_queue.line()]
        final_at = self.row("tue")["sets_final_at"]
        self.assertEqual(subjects, [f"tue:{final_at}:1-1", f"tue:{final_at}:2-2"])

    def test_reset_refuses_a_day_before_the_first_day(self):
        self.activity("aug", day="2026-08-20")
        code, out, _ = run_cli(["strength", "reset", "2026-08-20"])
        self.assertIn("before strength-sets-since", out)
        self.assertEqual(self.garmin.calls, [])

    def test_discard_and_undo(self):
        self.read()
        run_cli(["strength", "discard", "2026-09-14"])
        self.assertEqual(self.row("mon")["discarded"], 1)
        self.assertEqual(sets.recent_exercises(), [])
        code, out, _ = run_cli(["strength", "discard", "2026-09-14", "--undo"])
        self.assertIn("back in the strength history", out)
        self.assertEqual(sets.recent_exercises(), ["SQUAT/LEG_PRESS"])

    def test_reset_on_a_day_with_two_sessions_reads_the_one_picked(self):
        self.activity("am", start="09:00:00", payload=garmin_sets(lift("SQUAT", "LEG_PRESS")))
        self.activity("pm", start="20:10:00", payload=garmin_sets(lift("ROW", "SEATED_CABLE_ROW")))
        self.read()
        self.garmin.calls = []
        runtime.prompt = _Prompt(picks=["pm"])
        code, _, _ = run_cli(["strength", "reset", TUESDAY])
        self.assertEqual(code, 0)
        self.assertEqual(runtime.prompt.shown, [(
            "2026-09-15 Tue has 2 strength activities. Which one?",
            ["Tue Sep 15 09:00 gym session", "Tue Sep 15 20:10 gym session", "all of them",
             "none"],
        )])
        self.assertEqual(self.garmin.calls, ["pm"])

    def test_discard_on_a_day_with_two_sessions_leaves_the_other_alone(self):
        self.activity("am", start="09:00:00", payload=garmin_sets(lift("SQUAT", "LEG_PRESS")))
        self.activity("pm", start="20:10:00", payload=garmin_sets(lift("ROW", "SEATED_CABLE_ROW")))
        self.read()
        runtime.prompt = _Prompt(picks=["pm"])
        _, out, _ = run_cli(["strength", "discard", TUESDAY])
        self.assertIn("Discarded the Tue Sep 15 20:10 gym session.", out)
        self.assertIn("still counts as training", out)
        self.assertEqual((self.row("am")["discarded"], self.row("pm")["discarded"]), (0, 1))
        # Enter picks "none": nothing is brought back.
        runtime.prompt = _Prompt()
        _, out, _ = run_cli(["strength", "discard", TUESDAY, "--undo"])
        self.assertIn("Nothing changed.", out)
        self.assertEqual(self.row("pm")["discarded"], 1)


class ShownTest(_StrengthCase):
    def test_each_exercise_is_one_line_even_when_two_alternate(self):
        self.activity("sun", day="2026-09-13", payload=garmin_sets(
            lift("SQUAT", "BELT_SQUAT", 5, 120),
            lift("SHOULDER_PRESS", "BARBELL_PUSH_PRESS", 5, 60),
            lift("SQUAT", "BELT_SQUAT", 5, 140),
            lift("SHOULDER_PRESS", "BARBELL_PUSH_PRESS", 4, 70),
            unnamed(10, 20), guess("DEADLIFT", "BARBELL_DEADLIFT", 4, 80),
            guess("DEADLIFT", "BARBELL_DEADLIFT", 4, 80),
        ))
        self.read()
        self.assertEqual(sets.activity_lines(self.row("sun")), [
            "squat: belt squat 1×5 @ 120, 1×5 @ 140",
            "shoulder press: barbell push press 1×5 @ 60, 1×4 @ 70",
            "deadlift: barbell deadlift 2×4 @ 80 (watch)",
            "set 5 unnamed",
        ])

    def test_a_session_not_read_yet_says_so_and_one_before_the_first_day_says_nothing(self):
        self.assertEqual(sets.activity_lines(self.activity("tue")), [sets.SETS_NOT_READ])
        self.assertEqual(sets.activity_lines(self.activity("aug", day="2026-08-20")), [])

    def test_a_discarded_session_says_so(self):
        self.activity("sun", day="2026-09-13", payload=garmin_sets(lift("SQUAT", "LEG_PRESS")))
        self.read()
        test_db.set_activity_discarded("sun", True)
        self.assertEqual(sets.activity_lines(self.row("sun"))[-1],
                         "discarded: counts as training, not for planning weights")

    def test_workout_compare_and_done_lately_show_the_sets(self):
        activity = self.activity("tue", payload=garmin_sets(lift("SQUAT", "LEG_PRESS", 10, 140)))
        self.read()
        os.environ.pop("STAMIND_RENDER", None)
        _, out, _ = run_cli(["workout", "compare", "-d", TUESDAY, "--no-pull", "--no-mark"])
        self.assertIn("squat: leg press 1×10 @ 140", out)
        lines = simple_compare_lines([(TUESDAY, [], [self.row("tue")])], TUESDAY, TUESDAY,
                                     "2026-09-16")
        self.assertIn("      squat: leg press 1×10 @ 140", lines)
        self.assertTrue(activity)


class LogTest(_StrengthCase):
    """`strength log` reads the record back, `strength exercises` the table behind it
    (§7). Both show and match an exercise's words (DESIGN_exercise_table.md §7)."""

    def setUp(self):
        super().setUp()
        os.environ.pop("STAMIND_FRONTEND", None)
        self.activity("sun", day="2026-09-13", payload=garmin_sets(
            lift("SQUAT", "BELT_SQUAT", 5, 120),
            lift("SQUAT", "BELT_SQUAT", 5, 140),
            lift("SQUAT", "GOBLET_SQUAT", 12, 16),
            unnamed(10, 55),
        ))
        # Monday at the gym twice: a split session is one session (§3).
        self.activity("mon-am", day="2026-09-14", start="08:00:00", payload=garmin_sets(
            lift("SQUAT", "BELT_SQUAT", 5, 145),
        ))
        self.activity("mon-pm", day="2026-09-14", start="18:00:00", payload=garmin_sets(
            guess("DEADLIFT", "BARBELL_DEADLIFT", 4, 80),
        ))
        self.read()

    def test_a_lifts_sessions_read_oldest_first(self):
        _, out, _ = run_cli(["strength", "log", "belt squat"])
        self.assertIn("SQUAT: BELT SQUAT — squat · Machine\n", out)
        self.assertIn("2026-09-13 Sun   1×5 @ 120, 1×5 @ 140", out)
        self.assertIn("2026-09-14 Mon   1×5 @ 145", out)
        self.assertLess(out.index("2026-09-13"), out.index("2026-09-14"))

    def test_a_name_only_the_watch_guessed_is_marked(self):
        _, out, _ = run_cli(["strength", "log", "barbell deadlift"])
        self.assertIn("2026-09-14 Mon   1×4 @ 80 (watch)", out)

    def test_the_index_counts_sessions_by_day_and_skips_unnamed_sets(self):
        _, out, _ = run_cli(["strength", "log"])
        self.assertIn("YOUR LIFTS — 3 exercises over 2 sessions", out)
        self.assertIn("belt squat", out)
        self.assertNotIn("unnamed", out)
        # Grouped by movement pattern, the two squats under one heading and the pull under
        # its own.
        self.assertLess(out.index("squat\n"), out.index("hinge\n"))
        self.assertIn("2 sessions, last 2026-09-14 Mon", out)

    def test_a_pattern_groups_the_lifts_and_never_merges_them(self):
        _, out, _ = run_cli(["strength", "log", "--pattern", "squat"])
        self.assertIn("SQUAT: BELT SQUAT — squat · Machine\n", out)
        self.assertIn("SQUAT: GOBLET SQUAT — squat · Dumbbells\n", out)
        self.assertNotIn("DEADLIFT", out)
        # One 140 kg belt squat and one 16 kg goblet squat, never one squat series.
        self.assertIn("1×12 @ 16", out)
        self.assertNotIn("1×5 @ 140, 1×12 @ 16", out)

    def test_part_of_a_name_finds_the_lifts_it_is_part_of(self):
        _, out, _ = run_cli(["strength", "log", "SQUAT"])
        self.assertIn("BELT SQUAT", out)
        self.assertIn("GOBLET SQUAT", out)
        self.assertNotIn("DEADLIFT", out)

    def test_the_exact_words_find_that_lift_alone(self):
        """"squat: belt squat" is one lift; "squat" alone is every lift whose words hold it."""
        _, out, _ = run_cli(["strength", "log", "Squat: belt squat"])
        self.assertIn("SQUAT: BELT SQUAT", out)
        self.assertNotIn("GOBLET SQUAT", out)

    def test_a_lift_with_no_pattern_has_its_own_group(self):
        """Squat jacks are a cardio drill: no pattern in the table (§3.4 there)."""
        self.activity("tue", payload=garmin_sets(lift("CARDIO", "SQUAT_JACKS", 20, None)))
        self.read()
        _, out, _ = run_cli(["strength", "log"])
        self.assertLess(out.index("hinge\n"), out.index("no pattern\n"))
        self.assertIn("cardio: squat jacks", out)
        # Its heading has no pattern to show, so its gear stands alone.
        _, out, _ = run_cli(["strength", "log", "squat jacks"])
        self.assertIn("CARDIO: SQUAT JACKS — Nothing\n", out)

    def test_a_heading_with_several_pieces_of_gear_lists_them_all(self):
        self.activity("tue", payload=garmin_sets(lift("SQUAT", "BARBELL_BACK_SQUAT", 5, 70)))
        self.read()
        _, out, _ = run_cli(["strength", "log", "barbell back squat"])
        self.assertIn("SQUAT: BARBELL BACK SQUAT — squat · Barbell, Squat Rack\n", out)

    def test_the_heading_of_a_key_the_table_lacks_is_its_words_alone(self):
        """A Garmin name from a later firmware is stored as its own key. The table has no
        pattern and no gear for it, so nothing follows the words (DESIGN_exercise_table.md
        §6)."""
        self.activity("tue", payload=garmin_sets(lift("SQUAT", "FOO_BAR_SQUAT", 5, 20)))
        self.read()
        self.assertEqual(test_db.get_exercise_sets("tue")[0]["exercise"], "SQUAT/FOO_BAR_SQUAT")
        _, out, _ = run_cli(["strength", "log", "foo bar squat"])
        lines = out.split("\n")
        self.assertIn("SQUAT: FOO BAR SQUAT", lines)
        self.assertEqual(lines[lines.index("SQUAT: FOO BAR SQUAT") + 1],
                         "  2026-09-15 Tue   1×5 @ 20")

    def test_a_name_off_the_record_says_where_to_look(self):
        _, out, _ = run_cli(["strength", "log", "bicep curl"])
        self.assertIn("No lift on record is called 'bicep curl'", out)
        self.assertIn("strength exercises", out)

    def test_a_discarded_session_is_off_the_record(self):
        # Monday is two activities, so discard asks which; "all of them" takes the day.
        runtime.prompt = _Prompt(picks=["all"])
        run_cli(["strength", "discard", "2026-09-14"])
        _, out, _ = run_cli(["strength", "log", "belt squat"])
        self.assertIn("2026-09-13 Sun", out)
        self.assertNotIn("2026-09-14", out)
        _, out, _ = run_cli(["strength", "log"])
        self.assertIn("YOUR LIFTS — 2 exercises over 1 session", out)

    def test_an_empty_record_says_how_it_fills(self):
        clear_all_tables(test_db)
        settings.write(settings.STRENGTH_SETS_SINCE, "2026-09-01")
        _, out, _ = run_cli(["strength", "log"])
        self.assertIn("No named sets on record since 2026-09-01", out)

    def test_the_patterns_list_the_vocabulary_and_what_is_on_the_record(self):
        _, out, _ = run_cli(["strength", "exercises"])
        for pattern in vocabulary.PATTERNS + ("no pattern",):
            self.assertIn(pattern, out)
        self.assertIn(f"{len(vocabulary.all_exercises())} exercises Stamind can name", out)
        self.assertIn("2 on your record", out)  # belt squat and goblet squat

    def test_one_pattern_lists_its_exercises_and_marks_the_athletes_own(self):
        _, out, _ = run_cli(["strength", "exercises", "--pattern", "squat"])
        lines = [line for line in out.split("\n") if "goblet squat" in line]
        self.assertTrue(any(line.strip().startswith("•") for line in lines))
        self.assertIn("squat: barbell back squat", out)
        self.assertNotIn("barbell deadlift", out)

    def test_the_listing_shows_each_exercises_main_muscles_and_gear(self):
        """DESIGN_exercise_table.md §7: under the words, the main muscles and the gear."""
        _, out, _ = run_cli(["strength", "exercises", "--pattern", "squat"])
        lines = out.split("\n")
        at = lines.index("    squat: barbell back squat")
        self.assertEqual(lines[at + 1], "      quads, glutes · Barbell, Squat Rack")
        at = lines.index("  • squat: belt squat")
        self.assertEqual(lines[at + 1], "      glutes, quads · Machine")

    def test_the_listing_of_an_exercise_with_no_muscles_shows_its_gear_alone(self):
        _, out, _ = run_cli(["strength", "exercises", "pose: wheel"])
        self.assertEqual(out.split("\n")[1:3], ["    pose: wheel", "      Nothing"])

    def test_a_search_shows_the_pattern_beside_the_words_and_the_gear_under_them(self):
        _, out, _ = run_cli(["strength", "exercises", "leg press"])
        self.assertEqual(out.split("\n")[1:5], [
            "    squat: leg press             squat",
            "      quads · Machine",
            "    squat: single leg leg press  single_leg",
            "      quads, glutes · Machine",
        ])

    def test_a_search_finds_an_exercise_by_the_name_people_use(self):
        """DESIGN_exercise_table.md §3.2: Garmin's cable core press is the Pallof press."""
        _, out, _ = run_cli(["strength", "exercises", "pallof"])
        self.assertEqual(out.split("\n")[1:3], [
            "    core: cable core press  core_carry",
            "      also pallof press · abs · Cable Machine, Cable Attachment",
        ])

    def test_a_search_crosses_the_patterns(self):
        _, out, _ = run_cli(["strength", "exercises", "deadlift"])
        self.assertIn("deadlift: barbell deadlift", out)
        self.assertIn("hinge", out)
        self.assertNotIn("belt squat", out)


class MorningPushTest(_StrengthCase):
    """The push reads new sets before its walk, so the question comes with it (§11)."""

    def setUp(self):
        super().setUp()
        ensure = patch("stamind.garmin.ensure_data")
        ensure.start()
        self.addCleanup(ensure.stop)
        env = patch.dict(os.environ, {"STAMIND_FRONTEND": "json",
                                      "STAMIND_RENDER": "simple"})
        env.start()
        self.addCleanup(env.stop)
        test_db.set_setting("push_adapt_first", "off")

    def test_the_question_about_yesterdays_sets_follows_the_briefing(self):
        save_workout(test_db, "2026-09-16", "running", "Easy run", description="40 min.",
                     duration_minutes=40)
        self.activity("tue", payload=garmin_sets(lift("SQUAT", "BELT_SQUAT"), unnamed()))
        code, out, _ = run_cli(["bot", "morning"])
        self.assertEqual(code, 0)
        [item] = queue_lines(out)
        self.assertIn("Tuesday's 18:10 gym session has 1 group of sets the watch couldn't "
                      "name.", item["text"])
        self.assertEqual([b["label"] for b in item["buttons"]],
                         ["Yes, final", "No, leave it unnamed", "🕐 Not now"])


class StrengthWriteTest(unittest.TestCase):
    """`strength write` and the `typed_session` queue kind (DESIGN_typed_strength_session.md)."""

    MONDAY = "2026-12-07"
    THURSDAY = "2026-12-10"
    LAST_MON = "2026-11-30"
    MONDAY_8AM = datetime(2026, 12, 7, 8, 0).astimezone()

    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        self.now = self.MONDAY_8AM
        clk = patch("stamind.clock.now", side_effect=lambda: self.now)
        clk.start()
        self.addCleanup(clk.stop)
        settings.write(settings.STRENGTH_SETS_SINCE, "2026-08-01")
        cfg = patch.dict(config.data, {
            "llm": {"models": ["think/model", "fast/model"], "fast_model": "fast/model"},
            "user_profile": {"equipment": ["full gym"]},
        })
        cfg.start()
        self.addCleanup(cfg.stop)
        from stamind.openrouter import openrouter_client
        openrouter_client.reset_model()
        self.addCleanup(openrouter_client.reset_model)
        self.addCleanup(runtime.reset, "prompt", "render")

    def _gym(self, day=MONDAY, title="Full-Body Strength (Heavy, Non-Failure)", short_name="Gym",
             duration=70, rpe=7, tss=55, light=False, exercises=()):
        from stamind.strength import prescription
        rows = [
            {"exercise": ex, "sets": 3, "reps_low": 5, "reps_high": 5,
             "load_kg": 100.0, "light": light}
            for ex in (exercises or ("SQUAT/BELT_SQUAT", "BENCH_PRESS/BENCH_PRESS"))
        ]
        desc = prescription.render_description("[Full-Body Strength]\nHeavy day.", rows, "Rest 3m.")
        with test_db.workout_change(kind="generate") as change:
            change.append(
                date=day, sport_type="strength_training", title=title, short_name=short_name,
                summary="Heavy full-body session.", description=desc, duration_minutes=duration,
                rpe=rpe, tss=tss, prescribed_sets=rows,
            )
        return test_db.get_workout(day, "strength_training")

    def _save_activity(self, act_id, day, start="18:00:00", duration_sec=3600.0):
        test_db.save_completed_activity(
            activity_id=act_id, date=day, start_time=f"{day} {start}",
            activity_name="Gym", activity_type="strength_training",
            duration_sec=duration_sec, distance_km=0.0, elevation_gain_m=0.0,
            avg_hr=None, max_hr=None, rpe=7, tss=None,
        )

    def _lifted(self, day, exercise, *loads):
        act_id = f"act-{day}-{exercise}"
        self._save_activity(act_id, day)
        rows = [
            {"seq": i, "set_type": "active", "exercise": exercise, "garmin_name": exercise,
             "reps": 6, "load_kg": kg, "duration_sec": None, "named_by": "athlete"}
            for i, kg in enumerate(loads, 1)
        ]
        test_db.store_exercise_sets(act_id, rows, self.now, self.now)

    def _run_write(self, reply, text="belt squat 3x5 @ 140. bench 4x7 @ 65. row 4x6.",
                   extra_args=()):
        with patch("stamind.cli.strength_write.capture_call", return_value=reply) as called:
            code, out, err = run_cli(["strength", "write", *extra_args, "--", text])
        self.assertEqual(code, 0, err)
        return out, called

    def test_chat_read_back_fills_history_skips_bodyweight_and_partial_and_offers_fill(self):
        started_from(self, "chat")
        self._gym(exercises=("SQUAT/BELT_SQUAT", "BENCH_PRESS/BENCH_PRESS",
                             "ROW/SINGLE_ARM_CABLE_ROW"))
        self._lifted(self.LAST_MON, "ROW/SINGLE_ARM_CABLE_ROW", 55.0, 65.0)
        self._lifted(self.LAST_MON, "CORE/KNEELING_AB_WHEEL", 10.0)
        self._lifted(self.LAST_MON, "SQUAT/BELT_SQUAT", 150.0)
        reply = {
            "date": None,
            "exercises": [
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 1, "reps_low": 8, "reps_high": 8,
                 "load_kg": None},
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
                 "load_kg": 140},
                {"exercise": "BENCH_PRESS/BENCH_PRESS", "sets": 4, "reps_low": 7, "reps_high": 7,
                 "load_kg": 65},
                {"exercise": "ROW/SINGLE_ARM_CABLE_ROW", "sets": 4, "reps_low": 6, "reps_high": 6,
                 "load_kg": None},
                {"exercise": "CORE/KNEELING_AB_WHEEL", "sets": 3, "reps_low": 10, "reps_high": 10,
                 "load_kg": None},
                {"exercise": "SQUAT/WALL_BALL", "sets": 2, "reps_low": 45, "reps_high": 45,
                 "load_kg": None},
            ],
            "unknown": ["the hamstring thing by the window"],
            "incomplete": ["rows"],
            "notes": "Superset the row and the split squats.",
        }
        out, _ = self._run_write(reply)
        [item] = queue_lines(out)
        text = item["text"]
        self.assertIn("Monday's gym session, as you wrote it:", text)
        # Belt squat had a typed load on one line, so the warm-up line stays unloaded.
        self.assertIn("🦵 Squat: belt squat 1×8, 3×4–6 @ 140 kg", text)
        self.assertIn("💪 Bench press 4×7 @ 65 kg", text)
        self.assertIn(
            "💪 Row: single arm cable row 4×6/side @ 65 kg (your last sets, Mon 30 Nov)", text
        )
        # Bodyweight exercise stays unloaded even with weighted sets on record.
        self.assertIn("🪵 Core: kneeling ab wheel 3×10\n", text)
        self.assertIn("🦵 Squat: wall ball 2×45\n", text)
        self.assertIn("“Superset the row and the split squats.”", text)
        self.assertIn(
            "Not written: “the hamstring thing by the window”, no exercise I know by that name.",
            text,
        )
        self.assertIn("Not written: “rows”: say how many sets and reps.", text)
        self.assertIn("No load for wall ball: I have none on record.", text)
        self.assertNotIn("No load for belt squat", text)
        self.assertNotIn("No load for kneeling ab wheel", text)
        self.assertIn(
            "This replaces “Full-Body Strength (Heavy, Non-Failure)” (3 exercises).", text
        )
        self.assertIn("Shall I make this Monday's session?", text)
        self.assertEqual(
            [b["label"] for b in item["buttons"]],
            ["✅ Yes", "✖️ No", "Yes, and let the coach pick the missing loads"],
        )

    def test_unreadable_exercise_and_invalid_chain_named_in_read_back(self):
        started_from(self, "chat")
        self._gym()
        reply = {
            "date": self.MONDAY,
            "exercises": [
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
                 "load_kg": 140},
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 0, "reps_low": 5, "reps_high": 5,
                 "load_kg": 100},
                {"exercise": "BENCH_PRESS/BENCH_PRESS>ROW/SINGLE_ARM_CABLE_ROW",
                 "sets": 3, "reps_low": 5, "reps_high": 5, "load_kg": 40},
                {"exercise": "PUSH_UP/PUSH_UP>PLANK/PLANK",
                 "sets": 2, "reps_low": 10, "reps_high": 10, "load_kg": None},
            ],
            "unknown": [], "incomplete": [], "notes": None,
        }
        out, _ = self._run_write(reply)
        [item] = queue_lines(out)
        self.assertIn("Not written: “SQUAT/BELT_SQUAT”: I could not read it.", item["text"])
        self.assertIn(
            "Not written: “BENCH_PRESS/BENCH_PRESS>ROW/SINGLE_ARM_CABLE_ROW”: I could not read it.",
            item["text"],
        )
        # Bodyweight chain gets no "No load for" line and only two answers.
        self.assertEqual([b["label"] for b in item["buttons"]], ["✅ Yes", "✖️ No"])

    def test_fast_model_used_and_reset_and_overridden_by_flag(self):
        started_from(self, "chat")
        self._gym()
        from stamind.openrouter import openrouter_client
        seen = []

        def fake_complete(system, user, label=None, wait_notice=None):
            seen.append((openrouter_client.model, label, system))
            return {
                "date": self.MONDAY,
                "exercises": [{"exercise": "SQUAT/BELT_SQUAT", "sets": 3,
                               "reps_low": 5, "reps_high": 5, "load_kg": 140}],
                "unknown": [], "incomplete": [], "notes": None,
            }

        with patch.object(openrouter_client, "complete", side_effect=fake_complete):
            run_cli(["strength", "write", "belt squat 3x5 @ 140"])
            self.assertEqual(openrouter_client.model, "think/model")
            run_cli(["--llm-model", "custom/model", "strength", "write", "belt squat 3x5 @ 140"])
        self.assertEqual(seen[0][0], "fast/model")
        self.assertEqual(seen[0][1], "strength_write")
        self.assertIn("## EXERCISES STAMIND KNOWS", seen[0][2])
        self.assertIn("SQUAT/BELT_SQUAT", seen[0][2])
        self.assertEqual(seen[1][0], "custom/model")

    def test_nothing_written_queues_pass_to_coach_in_chat_and_prints_on_terminal(self):
        self._gym()
        cases = [
            ("call failed", None, "could not read"),
            ("bad date", {"date": "someday", "exercises": []}, "could not read the day"),
            ("no lines", {"date": None, "exercises": [], "unknown": ["mystery"],
                          "incomplete": [], "notes": None}, "Not written: “mystery”"),
            ("past day", {"date": "2026-12-06", "exercises": [
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
                 "load_kg": 140},
            ]}, "before today"),
            ("no gym session", {"date": self.THURSDAY, "exercises": [
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
                 "load_kg": 140},
            ]}, "Thursday has no gym session"),
        ]
        raw_text = "original athlete words 3x5 4x6 3x8"
        for label, reply, expected in cases:
            with self.subTest(label=label, where="chat"):
                clear_all_tables(test_db)
                self._gym()
                started_from(self, "chat")
                out, _ = self._run_write(reply, text=raw_text)
                [item] = queue_lines(out)
                self.assertIn(expected, item["text"])
                self.assertIn("Shall I pass it to your coach?", item["text"])
                stored = test_db.get_queue_item(item["id"])
                self.assertEqual(stored["kind"], "pass_to_coach")
                self.assertEqual(stored["payload"]["message"], raw_text)
            with self.subTest(label=label, where="terminal"):
                clear_all_tables(test_db)
                self._gym()
                started_from(self, "terminal")
                out, _ = self._run_write(reply, text=raw_text)
                self.assertIn(expected, out)
                self.assertEqual(test_db.waiting_queue_items(), [])

    def test_already_done_session_is_refused(self):
        started_from(self, "chat")
        self._gym()
        self._save_activity("done-mon", self.MONDAY, start="07:00:00")
        reply = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
             "load_kg": 140},
        ]}
        out, _ = self._run_write(reply)
        [item] = queue_lines(out)
        self.assertIn("Monday's gym session is already done, so I left it as written.",
                      item["text"])
        self.assertEqual(test_db.get_queue_item(item["id"])["kind"], "pass_to_coach")

    def test_chat_yes_writes_tweak_preserving_fields_and_light_and_rollback_undoes(self):
        started_from(self, "chat")
        original = self._gym(light=True, short_name="Heavy", duration=65, rpe=8, tss=60)
        reply = {
            "date": self.MONDAY,
            "exercises": [
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 1, "reps_low": 8, "reps_high": 8,
                 "load_kg": 80},
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
                 "load_kg": 140},
                {"exercise": "BENCH_PRESS/BENCH_PRESS", "sets": 4, "reps_low": 7, "reps_high": 7,
                 "load_kg": 65},
            ],
            "notes": "Alternate bench and pulls.",
        }
        out, _ = self._run_write(reply)
        [queued] = queue_lines(out)
        code, tap_out, err = run_cli(["bot", "queue", str(queued["id"]), "a1"])
        self.assertEqual(code, 0, err)
        self.assertIn("Done. Monday's gym session is the one you wrote.", tap_out)

        updated = test_db.get_workout(self.MONDAY, "strength_training")
        self.assertEqual(updated["title"], original["title"])
        self.assertEqual(updated["short_name"], "Heavy")
        self.assertEqual(updated["duration_minutes"], 65)
        self.assertEqual(updated["rpe"], 8)
        self.assertEqual(updated["tss"], 60)
        self.assertEqual(updated["summary"], "Your own session: belt squat, bench press.")
        self.assertEqual(updated["modification_reason"],
                         "On request: the athlete wrote this session.")
        self.assertEqual(updated["change_kind"], "tweak")
        self.assertTrue(updated["description"].startswith(
            "Written by the athlete: belt squat, bench press. "
            "The coach keeps it as written unless the metrics call for a change.\n\n"
        ))
        self.assertTrue(updated["description"].endswith("Alternate bench and pulls."))
        self.assertEqual(len(updated["prescribed_sets"]), 3)
        self.assertTrue(all(r["light"] for r in updated["prescribed_sets"]))
        change = test_db.get_change(
            test_db.get_workout_changes(from_date=self.MONDAY)[0]["id"]
        )
        self.assertEqual(change["kind"], "tweak")
        self.assertEqual(change["note"], "Monday's gym session is now: belt squat, bench press.")
        self.assertIsNotNone(change["told_at"])

        runtime.coach_service.workout_rollback()
        restored = test_db.get_workout(self.MONDAY, "strength_training")
        self.assertEqual(len(restored["prescribed_sets"]), 2)

    def test_chat_no_leaves_session_and_gives_hint(self):
        started_from(self, "chat")
        original = self._gym()
        reply = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
             "load_kg": 140},
        ]}
        out, _ = self._run_write(reply)
        [queued] = queue_lines(out)
        code, tap_out, _ = run_cli(["bot", "queue", str(queued["id"]), "a2"])
        self.assertEqual(code, 0)
        self.assertIn("Okay, I left Monday's session as it is.", tap_out)
        self.assertIn("send it again without the “3x5” numbers.", tap_out)
        self.assertEqual(
            test_db.get_workout(self.MONDAY, "strength_training")["revision_id"],
            original["revision_id"],
        )

    def test_second_message_for_same_day_replaces_waiting_read_back(self):
        started_from(self, "chat")
        self._gym(self.MONDAY)
        self._gym(self.THURSDAY)
        reply_mon = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
             "load_kg": 140},
        ]}
        reply_thu = {"date": self.THURSDAY, "exercises": [
            {"exercise": "BENCH_PRESS/BENCH_PRESS", "sets": 4, "reps_low": 6, "reps_high": 6,
             "load_kg": 70},
        ]}
        [first] = queue_lines(self._run_write(reply_mon)[0])
        self.now += timedelta(seconds=5)
        [thu] = queue_lines(self._run_write(reply_thu)[0])
        self.now += timedelta(seconds=5)
        [second] = queue_lines(self._run_write(reply_mon)[0])
        self.assertEqual(test_db.get_queue_item(first["id"])["outcome"], athlete_queue.STALE)
        self.assertIsNone(test_db.get_queue_item(thu["id"])["closed_at"])
        self.assertIsNone(test_db.get_queue_item(second["id"])["closed_at"])

    def test_stale_on_newer_revision_void_day_over_or_completed(self):
        from stamind.cli.strength_write import CLOSED_LINE
        reply = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
             "load_kg": 140},
        ]}
        for reason in ("revised", "voided", "day_over", "done"):
            with self.subTest(reason=reason):
                clear_all_tables(test_db)
                self.now = self.MONDAY_8AM
                started_from(self, "chat")
                self._gym()
                [queued] = queue_lines(self._run_write(reply)[0])
                if reason == "revised":
                    with test_db.workout_change(kind="adapt") as ch:
                        ch.append(date=self.MONDAY, sport_type="strength_training",
                                  title="Lighter", description="New brief.")
                elif reason == "voided":
                    with test_db.workout_change(kind="adapt") as ch:
                        ch.void(date=self.MONDAY, sport_type="strength_training")
                elif reason == "day_over":
                    self.now = self.MONDAY_8AM + timedelta(days=1)
                else:
                    self._save_activity("a1", self.MONDAY, start="09:00:00", duration_sec=3000.0)
                _, tap_out, _ = run_cli(["bot", "queue", str(queued["id"]), "a1"])
                self.assertIn(CLOSED_LINE, " ".join(tap_out.split()))
                self.assertEqual(
                    test_db.get_queue_item(queued["id"])["outcome"], athlete_queue.STALE
                )

    def test_third_answer_fills_missing_loads_as_second_tweak_and_handles_missing(self):
        from stamind.chat.callbacks import tap_long_run
        from stamind.chat.routing import COACH_RUN
        started_from(self, "chat")
        self._gym(light=True)
        reply = {
            "date": self.MONDAY,
            "exercises": [
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 1, "reps_low": 8, "reps_high": 8,
                 "load_kg": None},
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
                 "load_kg": 140},
                {"exercise": "CORE/KNEELING_AB_WHEEL", "sets": 3, "reps_low": 10, "reps_high": 10,
                 "load_kg": None},
                {"exercise": "SQUAT/WALL_BALL", "sets": 2, "reps_low": 45, "reps_high": 45,
                 "load_kg": None},
                {"exercise": "ROW/SINGLE_ARM_CABLE_ROW", "sets": 3, "reps_low": 8, "reps_high": 8,
                 "load_kg": None},
            ],
            "notes": "",
        }
        [queued] = queue_lines(self._run_write(reply)[0])
        self.assertIsNone(tap_long_run(str(queued["id"]), "a1"))
        self.assertIsNone(tap_long_run(str(queued["id"]), "a2"))
        self.assertEqual(tap_long_run(str(queued["id"]), "a3"), COACH_RUN)

        fake_loads = {
            "SQUAT/WALL_BALL": 9.0,
            "SQUAT/BELT_SQUAT": 160.0,       # already had a typed load -> ignored
            "CORE/KNEELING_AB_WHEEL": 15.0,  # bodyweight -> ignored
            "BENCH_PRESS/BENCH_PRESS": 80.0, # not in session -> ignored
        }
        with patch("stamind.strength.planner.fill_loads", return_value=fake_loads):
            code, tap_out, err = run_cli(["bot", "queue", str(queued["id"]), "a3"])
        self.assertEqual(code, 0, err)
        self.assertIn("Done. Monday's gym session is the one you wrote.", tap_out)
        self.assertIn("Picked loads for Monday's gym session: wall ball 9 kg.", tap_out)
        self.assertIn(
            "I could not get a load for single arm cable row. Its kg box is empty.", tap_out
        )
        updated = test_db.get_workout(self.MONDAY, "strength_training")
        by_pos = [(r["exercise"], r["load_kg"], bool(r["light"]))
                  for r in updated["prescribed_sets"]]
        self.assertEqual(by_pos, [
            ("SQUAT/BELT_SQUAT", None, True),
            ("SQUAT/BELT_SQUAT", 140.0, True),
            ("CORE/KNEELING_AB_WHEEL", None, True),
            ("SQUAT/WALL_BALL", 9.0, True),
            ("ROW/SINGLE_ARM_CABLE_ROW", None, True),
        ])
        tweaks = [c for c in test_db.get_workout_changes(from_date=self.MONDAY)
                  if c["kind"] == "tweak"]
        self.assertEqual(len(tweaks), 2)
        self.assertEqual(test_db.strength_checks_for([updated["id"]]), {})

    def test_third_answer_failure_keeps_first_tweak_and_reports_empty_box(self):
        started_from(self, "chat")
        self._gym()
        reply = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/WALL_BALL", "sets": 2, "reps_low": 45, "reps_high": 45,
             "load_kg": None},
        ]}
        [queued] = queue_lines(self._run_write(reply)[0])
        with patch("stamind.strength.planner.fill_loads", return_value={}):
            _, tap_out, _ = run_cli(["bot", "queue", str(queued["id"]), "a3"])
        self.assertIn("I could not get a load for wall ball. Its kg box is empty.", tap_out)
        tweaks = [c for c in test_db.get_workout_changes(from_date=self.MONDAY)
                  if c["kind"] == "tweak"]
        self.assertEqual(len(tweaks), 1)
        updated = test_db.get_workout(self.MONDAY, "strength_training")
        self.assertIsNone(updated["prescribed_sets"][0]["load_kg"])

    def test_third_answer_losing_week_lock_race_does_not_call_fill_loads(self):
        from stamind.cli import strength_write
        started_from(self, "chat")
        self._gym()
        reply = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/WALL_BALL", "sets": 2, "reps_low": 45, "reps_high": 45,
             "load_kg": None},
        ]}
        [queued] = queue_lines(self._run_write(reply)[0])
        with patch.object(strength_write, "_write_if_standing", return_value=None), \
                patch("stamind.strength.planner.fill_loads") as fill:
            _, tap_out, _ = run_cli(["bot", "queue", str(queued["id"]), "a3"])
        self.assertIn(strength_write.CLOSED_LINE, " ".join(tap_out.split()))
        fill.assert_not_called()
        self.assertEqual(test_db.get_queue_item(queued["id"])["outcome"], athlete_queue.STALE)

    def test_terminal_yes_flag_no_prompt_and_untold_change_and_no_hint_on_no(self):
        started_from(self, "terminal")
        self._gym()
        reply = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
             "load_kg": 140},
        ]}
        fake_prompt = MagicMock()
        fake_prompt.confirm.return_value = False
        with patch.object(runtime, "prompt", fake_prompt):
            out, _ = self._run_write(reply)
        self.assertIn("Okay, I left Monday's session as it is.", out)
        self.assertNotIn("3x5", out)

        out, _ = self._run_write(reply, extra_args=("-y",))
        self.assertIn("Done. Monday's gym session is the one you wrote.", out)
        change = test_db.get_change(
            test_db.get_workout_changes(from_date=self.MONDAY)[0]["id"]
        )
        self.assertIsNone(change["told_at"])

    def test_day_a_week_out_uses_short_date_and_bullet_paste_parses(self):
        started_from(self, "chat")
        next_mon = "2026-12-14"
        self._gym(day=next_mon)
        reply = {"date": next_mon, "exercises": [
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
             "load_kg": 140},
        ]}
        out, _ = self._run_write(reply, text="-y belt squat 3x5 @ 140\n- bench 4x7\n- row 4x6")
        [queued] = queue_lines(out)
        self.assertIn("Mon 14 Dec's gym session, as you wrote it:", queued["text"])

    def test_terminal_choose_fill_runs_fill_loads_on_thinking_model(self):
        from stamind.openrouter import openrouter_client
        started_from(self, "terminal")
        self._gym()
        reply = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/WALL_BALL", "sets": 2, "reps_low": 45, "reps_high": 45,
             "load_kg": None},
        ]}
        seen_models = []

        def fake_fill(workout, rows, today, profile, constraints):
            seen_models.append(openrouter_client.model)
            return {"SQUAT/WALL_BALL": 9.0}

        fake_prompt = MagicMock()
        fake_prompt.choose.return_value = "fill"
        with patch.object(runtime, "prompt", fake_prompt), \
                patch("stamind.strength.planner.fill_loads", side_effect=fake_fill):
            out, _ = self._run_write(reply)
        self.assertEqual(seen_models, ["think/model"])
        self.assertIn("Picked loads for Monday's gym session: wall ball 9 kg.", out)
        updated = test_db.get_workout(self.MONDAY, "strength_training")
        self.assertEqual(updated["prescribed_sets"][0]["load_kg"], 9.0)


if __name__ == "__main__":
    unittest.main()
