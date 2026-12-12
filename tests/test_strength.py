"""Strength tracking, phase 1 (DESIGN_strength_tracking.md): reading and freezing a
session's sets, the two naming questions, the three `strength` commands, and the sets under
the activity line. The exercise table itself is checked in `test_exercise_table.py`."""
import json
import os
import unittest
from datetime import datetime
from unittest.mock import patch

from tests import test_db_path
from tests.helpers import clear_all_tables, rebind_test_db, run_cli, save_workout

TEST_DB_PATH = test_db_path("test_strength.db")

from stamind.db import Database
import stamind_cli  # noqa: F401 — the CLI binds its handles at import, before the rebind

from stamind import athlete_queue, runtime, settings
from stamind.cli.render.session_lines import simple_compare_lines
from stamind.garmin import sync
from stamind.sentinels import QUEUE_SENTINEL
from stamind.strength import prescription, questions, sets, vocabulary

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

    def test_workout_compare_and_the_day_sheet_show_the_sets(self):
        activity = self.activity("tue", payload=garmin_sets(lift("SQUAT", "LEG_PRESS", 10, 140)))
        self.read()
        os.environ.pop("STAMIND_RENDER", None)
        _, out, _ = run_cli(["workout", "compare", "-d", TUESDAY, "--no-pull", "--no-mark"])
        self.assertIn("squat: leg press 1×10 @ 140", out)
        lines = simple_compare_lines([], [self.row("tue")])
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

    # `strength log` is `progress strength --by movement -w all` now
    # (DESIGN_strength_progress.md §7); the view itself is tests/test_strength_progress.py.

    def test_the_rows_count_sessions_by_day_and_skip_unnamed_sets(self):
        """A split Monday is one session; the squats share their pattern's row."""
        _, out, _ = run_cli(["strength", "log"])
        lines = out.split("\n")
        self.assertEqual(lines[0], "`strength log` is now `progress strength --by movement`.")
        self.assertEqual(lines[2:4], ["🦵 Squat   2 sessions, 2 exercises · last Mon 14 Sep",
                                      "🦵 Hinge   1 session, 1 exercise · last Mon 14 Sep"])
        self.assertNotIn("unnamed", out)

    def test_a_lifts_days_read_newest_first_with_their_marks(self):
        _, out, _ = run_cli(["strength", "log", "belt squat"])
        lines = out.split("\n")
        self.assertEqual(lines[3:7], ["  Mon 14 Sep",
                                      "    squat: belt squat  1×5 @ 145   ▲ 5 kg ▼ 44% vol",
                                      "  Sun 13 Sep",
                                      "    squat: belt squat  1×5 @ 120, 1×5 @ 140   new"])

    def test_a_name_only_the_watch_guessed_is_marked(self):
        _, out, _ = run_cli(["strength", "log", "barbell deadlift"])
        self.assertIn("deadlift: barbell deadlift  1×4 @ 80 (watch)", out)

    def test_a_pattern_keeps_the_lifts_apart(self):
        _, out, _ = run_cli(["strength", "log", "--pattern", "squat"])
        self.assertIn("    squat: goblet squat  1×12 @ 16   new", out.split("\n"))
        self.assertNotIn("deadlift", out)

    def test_part_of_a_name_finds_the_lifts_it_is_part_of(self):
        _, out, _ = run_cli(["strength", "log", "SQUAT"])
        self.assertIn("belt squat", out)
        self.assertIn("goblet squat", out)
        self.assertNotIn("deadlift", out)

    def test_the_exact_words_find_that_lift_alone(self):
        """"squat: belt squat" is one lift; "squat" alone is every lift whose words hold it."""
        _, out, _ = run_cli(["strength", "log", "Squat: belt squat"])
        self.assertIn("squat: belt squat", out)
        self.assertNotIn("goblet squat", out)

    def test_a_key_the_table_lacks_is_under_other(self):
        """A Garmin name from a later firmware is stored as its own key, with no pattern and
        no muscle (DESIGN_exercise_table.md §6)."""
        self.activity("tue", payload=garmin_sets(lift("SQUAT", "FOO_BAR_SQUAT", 5, 20)))
        self.read()
        self.assertEqual(test_db.get_exercise_sets("tue")[0]["exercise"], "SQUAT/FOO_BAR_SQUAT")
        _, out, _ = run_cli(["strength", "log", "foo bar squat"])
        lines = out.split("\n")
        self.assertTrue(lines[2].startswith("   Other   1 session"), lines[2])
        self.assertIn("    squat: foo bar squat  1×5 @ 20   new", lines)

    def test_a_name_off_the_record_says_where_to_look(self):
        _, out, _ = run_cli(["strength", "log", "bicep curl"])
        self.assertIn("No lift on record is called 'bicep curl'", out)
        self.assertIn("strength exercises", out)

    def test_a_discarded_session_is_off_the_record(self):
        # Monday is two activities, so discard asks which; "all of them" takes the day.
        runtime.prompt = _Prompt(picks=["all"])
        run_cli(["strength", "discard", "2026-09-14"])
        _, out, _ = run_cli(["strength", "log", "belt squat"])
        self.assertIn("Sun 13 Sep", out)
        self.assertNotIn("14 Sep", out)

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


class LlmExportTest(unittest.TestCase):
    """Scheduled strength session LLM export (DESIGN_gym_llm_export.md §4, §5.1)."""

    def _rows(self):
        return [
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 1, "reps_low": 5, "reps_high": 5,
             "load_kg": 120.0},
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
             "load_kg": 140.0, "cue": "2–3 RIR; bar speed slows"},
            {"exercise": "PULL_UP/PULL_UP", "sets": 3, "reps_low": 6, "reps_high": 8,
             "load_kg": None},
            {"exercise": "SQUAT/BODY_WEIGHT_WALL_SQUAT", "sets": 2, "reps_low": 30,
             "reps_high": 45, "load_kg": None, "unit": "s", "cue": "hard burn; ~90°"},
            {"exercise": "CARRY/SUITCASE_CARRY", "sets": 2, "reps_low": 30, "reps_high": 40,
             "load_kg": 36.0, "unit": "m"},
            {"exercise": "HIP_RAISE/KETTLEBELL_SWING>SQUAT/GOBLET_SQUAT", "sets": 3,
             "reps_low": 5, "reps_high": 6, "load_kg": 20.0},
            {"exercise": "ROW/FACE_PULL", "sets": 2, "reps_low": 12, "reps_high": 15,
             "load_kg": 20.0, "optional": 1},
        ]

    def test_notes_of_returns_untrimmed_notes_and_handles_missing_seams(self):
        rows = self._rows()[:2]
        long_note = "Pair belt squat with bench.\n" + ("Keep bar speed crisp. " * 50).strip()
        desc = prescription.render_description("[Lift]\nHeavy day.", rows, long_note)
        self.assertEqual(
            prescription.notes_of({"description": desc, "prescribed_sets": rows}),
            long_note,
        )
        self.assertEqual(prescription.notes_of({"description": None, "prescribed_sets": rows}), "")
        self.assertEqual(prescription.notes_of({"description": "", "prescribed_sets": rows}), "")
        self.assertEqual(
            prescription.notes_of({"description": "Only a brief.", "prescribed_sets": rows}), "",
        )
        # Fewer body lines than exercise lines returns "" without raising.
        short = {"description": "Brief\n\nOne line", "prescribed_sets": self._rows()}
        self.assertEqual(prescription.notes_of(short), "")

    def test_llm_export_formats_all_sections_and_omits_empty_ones(self):
        rows = self._rows()
        desc = prescription.render_description(
            "[Full Body A]\nMain lower-body build day before the weekend tour.",
            rows,
            "Pair the belt squat with pull-ups.\nRest 90 s between paired sets.",
        )
        workout = {
            "id": 420,
            "revision_id": 1160,
            "date": "2027-01-04",
            "sport_type": "strength_training",
            "title": "Full Body A",
            "duration_minutes": 60,
            "description": desc,
            "prescribed_sets": rows,
            "athlete_notes": [
                {"sent_at": "2027-01-03T19:00:00Z", "text": "  Left knee felt tight  "},
                {"sent_at": "2027-01-03T19:05:00Z", "text": "   "},
            ],
        }
        goal = {"title": "Winter Ski Camp", "target_date": "2027-01-20", "date_type": "horizon"}
        meso = {
            "name": "Pre-Winter Build",
            "start_date": "2027-01-04",
            "end_date": "2027-01-31",
            "strength_aim": "hold",
            "deload_start": "2027-01-04",
            "summary": "",
            "focus": "Maintain peak leg strength while skiing.",
        }
        constraints = [
            {"title": "Hotel gym", "description": "Dumbbells up to 24 kg only"},
            {"title": "Early flight", "description": ""},
        ]
        profile = {
            "chronic_injuries": ["right medial meniscus", None, "  ", "left ankle"],
            "preferences": "  No barbell back squats.  ",
        }
        text = prescription.llm_export(
            workout, goal=goal, mesocycle=meso, constraints=constraints, profile=profile,
        )
        self.assertTrue(text.startswith(prescription.LLM_PROMPT_HEADER))
        self.assertIn("## Session\n2027-01-04 (Mon) — Full Body A (60 min)", text)
        self.assertIn("### Brief\nMain lower-body build day before the weekend tour.", text)
        self.assertNotIn("[Full Body A]", text)
        self.assertIn(
            "- Squat: belt squat — 1×5 @ 120 kg (warm-up), 3×4–6 @ 140 kg — "
            "2–3 RIR; bar speed slows",
            text,
        )
        self.assertIn("- Pull up — 3×6–8 (bodyweight)", text)
        self.assertIn(
            "- Squat: body weight wall squat — 2×30–45s (bodyweight) — hard burn; ~90°",
            text,
        )
        self.assertIn("- Carry: suitcase carry — 2×30–40m/side @ 36 kg", text)
        self.assertIn("- Kettlebell swing → goblet squat — 3×5–6 @ 20 kg", text)
        self.assertIn("- Row: face pull — 2×12–15 @ 20 kg (optional)", text)
        self.assertIn(
            "### Session notes\nPair the belt squat with pull-ups.\n"
            "Rest 90 s between paired sets.\nAthlete note: Left knee felt tight",
            text,
        )
        self.assertIn("- Goal: Winter Ski Camp (2027-01-20), training horizon", text)
        self.assertIn(
            "- Mesocycle: Pre-Winter Build (2027-01-04 to 2027-01-31) — strength aim: hold",
            text,
        )
        self.assertIn("- Deload week: 2027-01-04 to 2027-01-31", text)
        self.assertIn("- Mesocycle focus: Maintain peak leg strength while skiing.", text)
        self.assertIn("- Constraint: Hotel gym — Dumbbells up to 24 kg only", text)
        self.assertIn("- Constraint: Early flight", text)
        self.assertIn("- Chronic injuries: right medial meniscus, left ankle", text)
        self.assertIn("- Preferences: No barbell back squats.", text)

        # Bare workout with no brief, notes, context, or profile omits optional sections.
        minimal = prescription.llm_export({
            "date": "2027-01-05", "title": "Quick lift", "description": "[Quick lift]",
            "prescribed_sets": [rows[2]],
        })
        self.assertIn("## Session\n2027-01-05 (Tue) — Quick lift\n", minimal)
        for heading in ("### Brief", "### Session notes", "## Training context",
                        "## Injuries & preferences"):
            self.assertNotIn(heading, minimal)

    def test_day_llm_export_uses_revision_id_and_resolves_goal_and_mesocycle(self):
        rows = self._rows()[:2]
        run = {"id": 1, "revision_id": 10, "date": "2027-01-04", "sport_type": "running",
               "title": "Easy run", "prescribed_sets": []}
        removed_gym = {"id": 2, "revision_id": 20, "date": "2027-01-04",
                       "sport_type": "strength_training", "title": "Old", "removed": True,
                       "prescribed_sets": rows}
        unwritten_gym = {"id": 3, "revision_id": 30, "date": "2027-01-04",
                         "sport_type": "strength_training", "title": "Brief only",
                         "prescribed_sets": []}
        live_gym = {"id": 420, "revision_id": 1160, "date": "2027-01-04",
                    "sport_type": "strength_training", "title": "Gym A",
                    "description": "[Gym A]\nBuild.", "prescribed_sets": rows}
        goals = [
            {"title": "Archived earlier", "target_date": "2027-01-06", "status": "archived"},
            {"title": "Later goal", "target_date": "2027-03-01", "status": "active"},
            {"title": "Next goal", "target_date": "2027-01-10", "status": "active"},
            {"title": "Past goal", "target_date": "2026-12-20", "status": "active"},
        ]
        mesos = [
            {"name": "Prep", "start_date": "2027-01-01", "end_date": "2027-01-31",
             "summary": "Short summary.", "focus": "Long focus."},
        ]
        self.assertIsNone(
            prescription.day_llm_export([run, removed_gym, unwritten_gym], "2027-01-04"),
        )
        result = prescription.day_llm_export(
            [run, removed_gym, unwritten_gym, live_gym], "2027-01-04",
            goals=goals, mesocycles=mesos,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result["r"], 1160)
        self.assertIn("- Goal: Next goal (2027-01-10)", result["text"])
        self.assertNotIn("Archived earlier", result["text"])
        self.assertIn("- Mesocycle: Prep (2027-01-01 to 2027-01-31) — strength aim: build",
                      result["text"])
        self.assertIn("- Mesocycle focus: Short summary.", result["text"])
        self.assertNotIn("Long focus.", result["text"])


if __name__ == "__main__":
    unittest.main()
