"""The strength planner (DESIGN_strength_tracking.md §9): the call that writes a strength
session's kilograms, and its place in `workout generate` and `workout adapt`.

The week below is the design's own. `workout generate` wrote the mesocycle on Sunday
September 13, the athlete lifts at the gym on Monday the 14th, Thursday the 17th holds both
the intervals and the next gym day, and `workout adapt` runs every morning.
"""
import os
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_db_path
from tests.helpers import clear_all_tables, rebind_test_db, save_workout

TEST_DB_PATH = test_db_path("test_strength_planner.db")

from stamind.db import Database
import stamind_cli  # noqa: F401 — the CLI binds its handles at import, before the rebind

from stamind import runtime, settings
from stamind.config import config
from stamind.coach.service import coach_service
from stamind.strength import (
    logger, planner, planner_checks, planner_prompt, planner_sessions, prescription, sets,
    vocabulary,
)

if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


def tearDownModule():
    try:
        os.remove(TEST_DB_PATH)
    except OSError:
        pass


TODAY = "2026-09-15"          # Tuesday
MESO_END = "2026-10-11"
TUESDAY_8AM = datetime(2026, 9, 15, 8, 0).astimezone()

BRIEF = "[Full-Body Strength]\nHeavy full-body strength, second week of the build."


def row(exercise, count, low, high, load=None, light=False, unit=None, cue=None,
        optional=False):
    return {"exercise": exercise, "sets": count, "reps_low": low, "reps_high": high,
            "load_kg": load, "light": light, "unit": unit, "cue": cue,
            "optional": optional}


def answer(day, *exercises, keep=False, reason="", notes="2–3 min rests.", light=False,
           summary="", change=""):
    body = {"date": day, "keep": keep, "light": light, "notes": notes,
            "exercises": [
                {k: v for k, v in {
                    "exercise": e["exercise"], "sets": e["sets"], "reps_low": e["reps_low"],
                    "reps_high": e["reps_high"], "load_kg": e["load_kg"],
                    "unit": e.get("unit"), "cue": e.get("cue"),
                    "optional": True if e.get("optional") else None,
                }.items() if k not in ("unit", "cue", "optional") or v is not None}
                for e in exercises
            ]}
    if reason:
        body["reason"] = reason
    if summary:
        body["summary"] = summary
    if change:
        body["change"] = change
    return body


def taper_mesocycle():
    """A plan whose one mesocycle, from TODAY to MESO_END, tapers."""
    goal = test_db.add_objective(title="Race", target_date=MESO_END, sport_type="running")
    test_db.save_macrocycle(
        objective_id=goal, strategy="s", goals_hash="g", constraints_hash="c",
        mesocycles=[{"name": "Taper", "start_date": TODAY, "end_date": MESO_END,
                     "focus": "f", "strength_aim": "taper"}],
    )


class _PlannerCase(unittest.TestCase):
    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        moving_clock = patch("stamind.clock.now", return_value=TUESDAY_8AM)
        moving_clock.start()
        self.addCleanup(moving_clock.stop)
        settings.write(settings.STRENGTH_SETS_SINCE, "2026-08-01")
        profile = patch.dict(config.data, {"user_profile": {"equipment": ["full gym"]}})
        profile.start()
        self.addCleanup(profile.stop)
        self.replies = []
        self.asked = []
        call = patch.object(planner, "_complete", side_effect=self._complete)
        call.start()
        self.addCleanup(call.stop)

    def _complete(self, system, user, notice):
        self.asked.append((system, user))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def gym(self, day, *rows, title="Full-Body Strength", brief=BRIEF, duration=70,
            short_name=None, summary=None):
        """A planned strength session with the strength planner's exercises on it."""
        description = (
            prescription.render_description(brief, rows, "2–3 min rests.") if rows
            else brief
        )
        with test_db.workout_change(kind="generate") as change:
            change.append(
                date=day, sport_type="strength_training", title=title,
                description=description, duration_minutes=duration, rpe=7, tss=50,
                prescribed_sets=list(rows) or None, short_name=short_name,
                summary=summary,
            )
        saved = test_db.get_workout(day, "strength_training")
        self.gym_lineage = saved["id"]
        return saved

    def strength_pass(self, entries, **kwargs):
        live = test_db.get_workouts(start_date=TODAY, end_date=MESO_END)
        return planner.run(
            entries, live, TODAY, MESO_END, TODAY, kwargs.pop("profile", None),
            kwargs.pop("constraints", []), reason_key="modification_reason",
            write_again=kwargs.pop("write_again", False),
            short_list=kwargs.pop("short_list", False),
        )


class WhenItRunsTest(_PlannerCase):
    def test_a_week_with_no_lifting_costs_no_call(self):
        save_workout(test_db, "2026-09-17", "running", "Intervals", duration_minutes=60)
        self.assertIsNone(self.strength_pass([]))
        self.assertEqual(self.asked, [])

    def test_a_session_with_no_prescribed_sets_is_written(self):
        """A session written before phase 2 keeps its title line and loses the prose under
        it, which named sets and reps the exercise lines now replace (§9)."""
        self.gym("2026-09-17", brief="[Gym]\nSquat 4x4, RDL 4x4 at 8RM load. Press 3x5.")
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0)),
        ]}]
        result = self.strength_pass([])
        self.assertEqual(len(result.added), 1)
        self.assertEqual(result.added[0]["description"], "\n".join([
            "[Gym]", "", "🦵 Squat: belt squat 3×4–6 @ 140 kg", "2–3 min rests.",
        ]))
        self.assertNotIn("8RM", result.added[0]["description"])

    def test_a_kept_session_is_not_asked_again_without_new_evidence(self):
        """Tuesday weighs Thursday and keeps it; Wednesday, with the stamp where it was,
        does not ask, so the randomness gets no second draw (§9)."""
        session = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        self.replies = [{"sessions": [answer("2026-09-17", keep=True)]}]
        first = self.strength_pass([])
        self.assertEqual(first.checked, [("2026-09-17", "strength_training")])
        test_db.record_strength_check(session["id"], first.stamp)
        self.assertIsNone(self.strength_pass([]))
        self.assertEqual(len(self.asked), 1)

    def test_a_session_it_writes_carries_its_short_line(self):
        """DESIGN_short_messages.md §7: only the strength planner knows the exercises and the
        kilograms, so it writes a gym day's short line."""
        self.gym("2026-09-17")
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
                   summary="One heavy lift, two reps short of failure."),
        ]}]
        result = self.strength_pass([])
        self.assertEqual(result.added[0]["summary"],
                         "One heavy lift, two reps short of failure.")
        self.assertIn('"summary"', self.asked[0][0] + self.asked[0][1])

    def test_a_rebriefed_session_whose_sets_stand_keeps_its_short_line(self):
        """It is Monday. `workout adapt` rewrites Thursday's brief for a light week, and the
        strength planner answers that Thursday's sets stand. The sets are copied under the
        new brief, and the short line with them (DESIGN_short_messages.md §7)."""
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
                 summary="One heavy lift, two reps short of failure.")
        test_db.bump_strength_history()
        entry = {"date": "2026-09-17", "sport_type": "strength_training",
                 "title": "Full-Body Strength",
                 "description": "[Full-Body Strength]\nA lighter week: same sets, slower.",
                 "duration_minutes": 70, "rpe": 6, "tss": 40, "summary": None}
        self.replies = [{"sessions": [answer("2026-09-17", keep=True)]}]
        self.strength_pass([entry])
        self.assertEqual([r["load_kg"] for r in entry["prescribed_sets"]], [140.0])
        self.assertEqual(entry["summary"], "One heavy lift, two reps short of failure.")

    def test_a_checked_session_written_again_carries_its_change_line(self):
        """DESIGN_short_messages.md §7: the strength planner says what changes on a session it
        was asked to check, beside its reason; a line the week planner wrote stands."""
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0), reason="Add 5.",
                   change="belt squat 140 → 145 kg"),
        ]}]
        result = self.strength_pass([])
        self.assertEqual(result.added[0]["change"], "belt squat 140 → 145 kg")

        self.gym("2026-09-18", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        entry = {"date": "2026-09-18", "sport_type": "strength_training",
                 "title": "Full-Body Strength",
                 "description": "[Full-Body Strength]\nA light week.", "duration_minutes": 70,
                 "change": "a light week"}
        self.replies = [{"sessions": [
            answer("2026-09-18", row("SQUAT/BELT_SQUAT", 2, 4, 6, 125.0), reason="Light.",
                   change="belt squat down to 125 kg"),
            answer("2026-09-17", keep=True),
        ]}]
        self.strength_pass([entry])
        self.assertEqual(entry["change"], "a light week")

    def test_a_session_the_proposal_is_removing_is_left_alone(self):
        """The week planner moves Thursday's gym to Friday for the rain: it returns Thursday
        as rest and Friday as a gym day. Writing kilograms for Thursday would put the
        session the athlete was told had moved back on the calendar (§9)."""
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        thursday_rest = {"date": "2026-09-17", "sport_type": "rest", "title": "Rest Day",
                         "description": "[Rest Day]\nGym moved to Friday — rain."}
        friday = {"date": "2026-09-18", "sport_type": "strength_training", "title": "Gym",
                  "description": "[Gym]\nHeavy full-body, moved from Thursday.",
                  "duration_minutes": 70}
        self.replies = [{"sessions": [
            answer("2026-09-18", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0)),
        ]}]
        result = self.strength_pass([thursday_rest, friday])
        self.assertEqual(result.added, [])
        self.assertEqual(result.checked, [("2026-09-18", "strength_training")])
        self.assertIn("Squat: belt squat 3×4–6 @ 140 kg", friday["description"])

    def test_a_session_that_says_where_it_came_from_keeps_its_kilograms(self):
        """The sets follow the lineage (§9). `workout adapt` now names the slot a moved
        session came from, so Friday opens with Thursday's kilograms rather than being
        written from scratch at the same numbers."""
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        thursday_rest = {"date": "2026-09-17", "sport_type": "rest", "title": "Rest Day",
                         "description": "[Rest Day]\nGym moved to Friday — rain."}
        friday = {"date": "2026-09-18", "sport_type": "strength_training", "title": "Gym",
                  "description": "[Gym]\nHeavy full-body, moved from Thursday.",
                  "duration_minutes": 70,
                  "replaces_slot": ("2026-09-17", "strength_training"),
                  "replaces_lineage": self.gym_lineage}
        self.replies = [{"sessions": [answer("2026-09-18", keep=True)]}]
        result = self.strength_pass([thursday_rest, friday])
        self.assertEqual(result.checked, [("2026-09-18", "strength_training")])
        self.assertIn("Squat: belt squat 3×4–6 @ 140 kg", friday["description"])
        self.assertEqual([r["load_kg"] for r in friday["prescribed_sets"]], [140.0])

    def test_a_session_held_on_a_mentioned_date_is_still_checked(self):
        """The other half of the same rule: the week planner changed the run and kept the
        gym, so the gym stands and its kilograms are still weighed (§9)."""
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        run_entry = {"date": "2026-09-17", "sport_type": "running", "title": "Easy hour",
                     "description": "[Easy hour]\n60 min easy."}
        self.replies = [{"sessions": [answer("2026-09-17", keep=True)]}]
        result = planner.run(
            [run_entry], test_db.get_workouts(start_date=TODAY, end_date=MESO_END),
            TODAY, MESO_END, TODAY, None, [], reason_key="modification_reason",
            held=[("2026-09-17", "strength_training")],
        )
        self.assertEqual(result.checked, [("2026-09-17", "strength_training")])

    def test_a_hiit_session_never_reaches_the_strength_planner(self):
        """A follow-along conditioning circuit is sport hiit, not a strength session: no
        call is made for it and it stays as the week planner wrote it (§12)."""
        friday = {"date": "2026-09-18", "sport_type": "hiit", "title": "Kettlebell HIIT",
                  "description": "[Kettlebell HIIT]\n30 min, a Daniel PT video.",
                  "duration_minutes": 30, "rpe": 8, "tss": 40}
        result = self.strength_pass([friday])
        self.assertEqual(self.asked, [])
        self.assertIsNone(result)
        self.assertNotIn("prescribed_sets", friday)


class CheckingTest(_PlannerCase):
    def setUp(self):
        super().setUp()
        self.session = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()

    def test_new_sets_move_the_load_and_the_reason_reaches_the_athlete(self):
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0),
                   reason="Monday's sets all reached 6 at 140; add 5."),
        ]}]
        result = self.strength_pass([])
        self.assertEqual(result.reasons, ["Monday's sets all reached 6 at 140; add 5."])
        [added] = result.added
        self.assertIn("Squat: belt squat 3×4–6 @ 145 kg", added["description"])
        self.assertEqual(added["modification_reason"],
                         "Monday's sets all reached 6 at 140; add 5.")
        self.assertEqual(result.held_dates, ["2026-09-17"])

    def test_the_same_sets_back_are_a_keep_whatever_the_words_say(self):
        """Code decides whether an answer changes a session, from the sets and not from the
        words (§9)."""
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
                   reason="Holding at 140.", notes="Different wording entirely."),
        ]}]
        result = self.strength_pass([])
        self.assertEqual(result.added, [])
        self.assertEqual(result.checked, [("2026-09-17", "strength_training")])

    def test_in_a_taper_a_kept_session_stands_unmarked(self):
        """A "keep" carries no rows for code to mark (DESIGN_strength_season.md §5)."""
        taper_mesocycle()
        self.replies = [{"sessions": [answer("2026-09-17", keep=True)]}]
        result = self.strength_pass([])
        self.assertEqual(result.added, [])
        self.assertEqual(result.checked, [("2026-09-17", "strength_training")])

    def test_in_a_taper_the_same_sets_back_are_marked_light_and_written(self):
        """Code marks the answer's rows, so they no longer match the stored ones
        (DESIGN_strength_season.md §8)."""
        taper_mesocycle()
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0), reason="Taper."),
        ]}]
        [added] = self.strength_pass([]).added
        self.assertEqual([r["light"] for r in added["prescribed_sets"]], [True])

    def test_a_shorter_session_is_rewritten_even_with_the_brief_unchanged(self):
        """The duration counts, with the brief, as what a session's sets were written
        under: Thursday cut from 70 to 40 minutes gets four exercises, not seven (§9)."""
        test_db.record_strength_check(self.session["id"],
                                      test_db.strength_history_stamp())
        entry = {"date": "2026-09-17", "sport_type": "strength_training",
                 "title": "Full-Body Strength", "description": BRIEF,
                 "duration_minutes": 40, "rpe": 7, "tss": 30}
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
                   row("PULL_UP/CHIN_UP", 3, 3, 5), reason="Forty minutes: the two main lifts."),
        ]}]
        result = self.strength_pass([entry])
        # The strength planner is told, or it answers "keep" to a change code would apply.
        self.assertIn(planner_prompt.MOVED_ON, self.asked[0][1])
        self.assertEqual(result.added, [])
        self.assertIn("Pull up: chin up 3×3–5", entry["description"])
        self.assertEqual([r["exercise"] for r in entry["prescribed_sets"]],
                         ["SQUAT/BELT_SQUAT", "PULL_UP/CHIN_UP"])
        # The session as it stands is shown to the strength planner by its keys
        # (DESIGN_exercise_table.md §7).
        self.assertIn("  Written now as:\n      SQUAT/BELT_SQUAT 3×4–6 @ 140 kg",
                      self.asked[0][1])

    def test_a_revision_with_the_brief_and_duration_standing_keeps_its_sets(self):
        test_db.record_strength_check(self.session["id"],
                                      test_db.strength_history_stamp())
        entry = {"date": "2026-09-17", "sport_type": "strength_training",
                 "title": "Full-Body Strength",
                 "description": "[Full-Body Strength]\nHeavy full-body strength, second "
                                "week of the build.",
                 "duration_minutes": 70, "rpe": 7, "tss": 50}
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 150.0), reason="Jump."),
        ]}]
        result = self.strength_pass([entry])
        self.assertNotIn(planner_prompt.MOVED_ON, self.asked[0][1])
        self.assertEqual(result.added, [])
        self.assertIn("Squat: belt squat 3×4–6 @ 140 kg", entry["description"])
        self.assertEqual([r["load_kg"] for r in entry["prescribed_sets"]], [140.0])


class WriteAgainTest(_PlannerCase):
    """`workout generate --strength-only`: the athlete asks for Thursday to be written again
    though nothing was lifted since it was weighed (§9)."""

    def setUp(self):
        super().setUp()
        self.session = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.record_strength_check(self.session["id"],
                                      test_db.strength_history_stamp())

    def test_without_it_a_weighed_session_costs_no_call(self):
        self.assertIsNone(self.strength_pass([]))
        self.assertEqual(self.asked, [])

    def test_it_is_asked_and_its_answer_is_written_with_the_reason(self):
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
                   row("SHOULDER_PRESS/BARBELL_PUSH_PRESS", 3, 5, 7, 50.0),
                   reason="Your gym days alternate the belt squat and the push press."),
        ]}]
        result = self.strength_pass([], write_again=True)
        self.assertIn(planner_prompt.ASKED_AGAIN, self.asked[0][1])
        [added] = result.added
        self.assertEqual([r["exercise"] for r in added["prescribed_sets"]],
                         ["SQUAT/BELT_SQUAT", "SHOULDER_PRESS/BARBELL_PUSH_PRESS"])
        self.assertEqual(added["modification_reason"],
                         "Your gym days alternate the belt squat and the push press.")

    def test_the_same_sets_back_change_nothing(self):
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0), reason="Same."),
        ]}]
        result = self.strength_pass([], write_again=True)
        self.assertEqual(result.added, [])
        self.assertEqual(result.checked, [("2026-09-17", "strength_training")])


class OutputChecksTest(_PlannerCase):
    def test_an_unknown_name_drops_that_exercise_not_the_session(self):
        self.gym("2026-09-17")
        self.replies = [{"sessions": [{
            "date": "2026-09-17", "notes": "Rests 2 min.",
            "exercises": [
                {"exercise": "Nordic curl", "sets": 3, "reps_low": 6, "reps_high": 8,
                 "load_kg": None},
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
                 "load_kg": 140},
            ],
        }]}]
        result = self.strength_pass([])
        self.assertEqual(result.dropped, [
            "2026-09-17: 'Nordic curl' is not an exercise Stamind knows or a chain it accepts, "
            "or its unit is not one Stamind reads, left out"
        ])
        self.assertIn("Squat: belt squat 3×4–6 @ 140 kg", result.added[0]["description"])

    def test_a_taper_session_is_marked_light_whatever_the_answer_says(self):
        """The mesocycle tapers; the answer does not say light, and code marks every row
        (DESIGN_strength_season.md §5)."""
        taper_mesocycle()
        self.gym("2026-09-17")
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 2, 4, 6, 140.0)),
        ]}]
        result = self.strength_pass([])
        self.assertIn(f"Mesocycle: Taper ({TODAY} to {MESO_END}), week 1 of 4, strength tapers\n",
                      self.asked[0][1])
        self.assertEqual([r["light"] for r in result.added[0]["prescribed_sets"]], [True])

    def test_a_garmin_name_that_is_not_a_key_is_taken_as_the_key_of_its_class(self):
        """The strength planner answers the weighted twin of the pull-up: the row is the
        pull-up's, and its load says the rest (DESIGN_exercise_table.md §7)."""
        self.gym("2026-09-17")
        self.replies = [{"sessions": [{
            "date": "2026-09-17", "notes": "Rests 2 min.",
            "exercises": [
                {"exercise": "PULL_UP/WEIGHTED_PULL_UP", "sets": 3, "reps_low": 5,
                 "reps_high": 5, "load_kg": 10},
                {"exercise": "belt squat", "sets": 3, "reps_low": 4, "reps_high": 6,
                 "load_kg": 140},
            ],
        }]}]
        result = self.strength_pass([])
        self.assertEqual([r["exercise"] for r in result.added[0]["prescribed_sets"]],
                         ["PULL_UP/PULL_UP"])
        self.assertIn("Pull up 3×5 @ 10 kg", result.added[0]["description"])
        # A made-up name of the old table is a name the table lacks, like any other.
        self.assertEqual(result.dropped, [
            "2026-09-17: 'belt squat' is not an exercise Stamind knows or a chain it accepts, "
            "or its unit is not one Stamind reads, left out"
        ])

    def test_nonsense_numbers_drop_the_entry(self):
        for bad in (
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 0, "reps_low": 4, "reps_high": 6},
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 6, "reps_high": 4},
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": None},
            {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
             "load_kg": -5},
        ):
            self.assertIsNone(planner_checks.clean_exercise(bad), bad)

    def test_a_chain_of_known_movements_sharing_an_implement_is_one_row(self):
        """DESIGN_strength_combos.md §2: a one-arm kettlebell swing, a one-arm dumbbell clean
        and a goblet squat, with one 8 kg bell. Kettlebells and dumbbells read as one, and a
        Garmin name that is not a key is taken as its class's key, inside a chain too."""
        self.gym("2026-09-17")
        said = "HIP_SWING/ONE_ARM_SWING > OLYMPIC_LIFT/SINGLE_ARM_DUMBBELL_CLEAN>SQUAT/GOBLET_SQUAT"
        self.replies = [{"sessions": [
            answer("2026-09-17", row(said, 3, 5, 8, 8.0),
                   row("PUSH_UP/PUSH_UP>PLANK/PLANK", 2, 6, 6)),
        ]}]
        result = self.strength_pass([])
        self.assertEqual(result.dropped, [])
        self.assertEqual(
            [r["exercise"] for r in result.added[0]["prescribed_sets"]],
            ["HIP_SWING/ONE_ARM_SWING>OLYMPIC_LIFT/SINGLE_ARM_DUMBBELL_CLEAN>SQUAT/GOBLET_SQUAT",
             "PUSH_UP/PUSH_UP>PLANK/PLANK"])
        self.assertIn("One arm swing → single arm dumbbell clean → goblet squat 3×5–8/side @ 8 kg",
                      result.added[0]["description"])
        self.assertEqual(
            planner_checks.clean_exercise(
                row("PULL_UP/PULL_UP>PULL_UP/WEIGHTED_PULL_UP", 3, 5, 5))["exercise"],
            "PULL_UP/PULL_UP>PULL_UP/PULL_UP")

    def test_a_chain_of_two_implements_is_dropped_unless_the_athlete_did_it(self):
        """A barbell clean into a kettlebell swing needs two implements. What the athlete did
        is the proof, so the same chain on her record passes (D10)."""
        chain = "OLYMPIC_LIFT/BARBELL_POWER_CLEAN>HIP_RAISE/KETTLEBELL_SWING"
        self.assertIsNone(planner_checks.clean_exercise(row(chain, 3, 5, 5, 40.0)))
        self.assertIsNone(planner_checks.clean_exercise(
            row("HIP_RAISE/KETTLEBELL_SWING>SQUAT/MOON_SQUAT", 3, 5, 5, 8.0)))
        with patch.object(sets, "own_exercises", return_value={chain}):
            self.assertEqual(planner_checks.clean_exercise(row(chain, 3, 5, 5, 40.0))["exercise"],
                             chain)
        self.gym("2026-09-17")
        self.replies = [{"sessions": [answer("2026-09-17", row(chain, 3, 5, 5, 40.0),
                                             row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))]}]
        result = self.strength_pass([])
        self.assertEqual(result.dropped, [
            f"2026-09-17: '{chain}' is not an exercise Stamind knows or a chain it accepts, "
            "or its unit is not one Stamind reads, left out"
        ])

    def test_a_light_session_marks_every_row(self):
        self.gym("2026-09-17")
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 2, 4, 6, 125.0), light=True),
        ]}]
        result = self.strength_pass([])
        self.assertTrue(all(r["light"] for r in result.added[0]["prescribed_sets"]))

    def test_unit_reads_its_spellings_and_renders_before_side(self):
        """`clean_exercise` reads the spellings of `s` and `m`, takes no unit or "reps" as
        reps, fails any other unit, `same_rows` sees a unit change, and `spec` prints `s`/`m`
        before `/side`."""
        self.assertEqual(
            planner_checks.clean_exercise(
                {"exercise": "SQUAT/BODY_WEIGHT_WALL_SQUAT", "sets": 2, "reps_low": 30,
                 "reps_high": 45, "unit": " S "}
            )["unit"],
            "s",
        )
        self.assertEqual(
            planner_checks.clean_exercise(
                {"exercise": "CARRY/FARMERS_WALK", "sets": 2, "reps_low": 30,
                 "reps_high": 40, "load_kg": 36, "unit": "m"}
            )["unit"],
            "m",
        )
        spelled = {None: None, "": None, "reps": None, "Sec": "s", "seconds": "s",
                   "metres": "m", "meter": "m"}
        for said, unit in spelled.items():
            cleaned = planner_checks.clean_exercise(
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
                 "unit": said}
            )
            self.assertIsNotNone(cleaned, said)
            self.assertEqual(cleaned["unit"], unit, said)
        for unread in ("kg", "minutes"):
            self.assertIsNone(planner_checks.clean_exercise(
                {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,
                 "unit": unread}
            ), unread)

        reps_row = row("SQUAT/BODY_WEIGHT_WALL_SQUAT", 2, 30, 45)
        sec_row = row("SQUAT/BODY_WEIGHT_WALL_SQUAT", 2, 30, 45, unit="s")
        self.assertFalse(planner_checks.same_rows([sec_row], [reps_row]))
        self.assertEqual(prescription.spec([sec_row]), "2×30–45s")
        self.assertEqual(
            prescription.spec([row("PLANK/COPENHAGEN_PLANK", 2, 15, 25, unit="s")]),
            "2×15–25s/side",
        )
        self.assertEqual(
            prescription.spec([row("CARRY/FARMERS_WALK", 2, 40, 40, 72.0, unit="m")]),
            "2×40m @ 72",
        )
        self.assertEqual(
            prescription.spec([row("CARRY/SUITCASE_CARRY", 2, 30, 40, 36.0, unit="m")]),
            "2×30–40m/side @ 36",
        )

    def test_cue_collapses_whitespace_renders_deduped_and_only_rewrites_on_ground(self):
        """`clean_exercise` collapses newlines in `cue`; `exercise_lines` joins unique cues;
        an ordinary check ignores cue-only drift while any rewrite ground writes a new cue."""
        cleaned = planner_checks.clean_exercise({
            "exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
            "load_kg": 140, "cue": "  2–3 RIR;\n  bar speed slows  ",
        })
        self.assertEqual(cleaned["cue"], "2–3 RIR; bar speed slows")
        long_cue = planner_checks.clean_exercise({
            "exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
            "cue": "x" * 119 + " and more words",
        })
        self.assertEqual(long_cue["cue"], "x" * 119)
        blank = planner_checks.clean_exercise({
            "exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
            "cue": " \n\t ",
        })
        self.assertIsNone(blank["cue"])

        ramp = row("SQUAT/BELT_SQUAT", 1, 5, 5, 120.0, cue="bar speed slows")
        work = row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0, cue="2–3 RIR")
        dup = row("SQUAT/BELT_SQUAT", 1, 4, 6, 140.0, cue="2–3 RIR")
        self.assertEqual(
            prescription.exercise_lines([ramp, work, dup]),
            ["🦵 Squat: belt squat 1×5 @ 120, 3×4–6 @ 140, 1×4–6 @ 140 kg "
             "— bar speed slows; 2–3 RIR"],
        )
        self.assertEqual(
            prescription.exercise_lines([ramp, work], keys=True),
            ["SQUAT/BELT_SQUAT 1×5 @ 120, 3×4–6 @ 140 kg — bar speed slows; 2–3 RIR"],
        )
        self.assertNotIn("RIR", prescription.spec([work]))

        # Ordinary check: new lifting, no rewrite ground -> cue-only change is kept unchanged.
        session = self.gym(
            "2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0, cue="2–3 RIR; 3 s down"),
        )
        test_db.bump_strength_history()
        self.replies = [{"sessions": [
            answer("2026-09-17",
                   row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0, cue="2 RIR; smooth tempo"),
                   reason="Reworded cue."),
        ]}]
        ordinary = self.strength_pass([])
        self.assertEqual(ordinary.added, [])
        self.assertIn("— 2–3 RIR; 3 s down", self.asked[0][1])

        # A rewrite ground (e.g. constraints changed) writes a cue-only change.
        test_db.add_constraint("Left knee sore", "2026-09-15", "2026-09-20")
        self.replies = [{"sessions": [
            answer("2026-09-17",
                   row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0, cue="stop at 90°"),
                   reason="Protect left knee."),
        ]}]
        con_res = self.strength_pass([], constraints=test_db.get_constraints(TODAY, MESO_END))
        self.assertEqual(con_res.added[0]["prescribed_sets"][0]["cue"], "stop at 90°")

    def test_optional_flag_renders_before_cue_and_requires_every_row_of_run(self):
        cleaned = planner_checks.clean_exercise({
            "exercise": "ROW/FACE_PULL", "sets": 2, "reps_low": 12, "reps_high": 15,
            "load_kg": 20, "cue": "1–2 RIR; pull to forehead", "optional": True,
        })
        self.assertTrue(cleaned["optional"])
        for bad_opt, bad_cue in (("false", False), ("yes", []), (1, 42)):
            rejected = planner_checks.clean_exercise({
                "exercise": "ROW/FACE_PULL", "sets": 2, "reps_low": 12, "reps_high": 15,
                "load_kg": 20, "cue": bad_cue, "optional": bad_opt,
            })
            self.assertFalse(rejected["optional"])
            self.assertIsNone(rejected["cue"])
        req = row("ROW/FACE_PULL", 2, 12, 15, 20.0)
        opt = row("ROW/FACE_PULL", 2, 12, 15, 20.0, cue="1–2 RIR; pull to forehead",
                  optional=True)
        self.assertFalse(planner_checks.same_rows([opt], [req]))
        self.assertEqual(
            prescription.exercise_lines([opt]),
            ["💪 Row: face pull 2×12–15 @ 20 kg (optional) — 1–2 RIR; pull to forehead"],
        )
        self.assertEqual(
            prescription.exercise_lines([opt], keys=True),
            ["ROW/FACE_PULL 2×12–15 @ 20 kg (optional) — 1–2 RIR; pull to forehead"],
        )
        # Warm-up required + working optional -> not optional as a whole.
        ramp = row("ROW/FACE_PULL", 1, 10, 10, 10.0, optional=False)
        self.assertNotIn("(optional)", prescription.exercise_lines([ramp, opt])[0])
        # The working entry's mark alone is no change from a ramp marked on neither entry.
        self.assertTrue(planner_checks.same_rows([ramp, opt], [ramp, req]))

    def test_optional_holds_over_every_row_of_the_exercise_in_the_session(self):
        """One face pull optional, another later in the session not: neither line says
        "(optional)" and the button's payload marks neither; both optional: both do."""
        squat = row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0)
        req = row("ROW/FACE_PULL", 2, 12, 15, 20.0)
        opt = row("ROW/FACE_PULL", 2, 12, 15, 20.0, optional=True)
        workout = {"date": "2026-09-17", "title": "Gym", "revision_id": 1,
                   "description": "Brief", "prescribed_sets": [opt, squat, req]}
        self.assertNotIn("(optional)", "\n".join(prescription.exercise_lines([opt, squat, req])))
        self.assertFalse(any("opt" in x for x in logger.session_payload(workout)["x"]))
        workout["prescribed_sets"] = [opt, squat, opt]
        lines = prescription.exercise_lines([opt, squat, opt])
        self.assertTrue(lines[0].endswith("(optional)") and lines[2].endswith("(optional)"))
        self.assertEqual([x.get("opt") for x in logger.session_payload(workout)["x"]],
                         [True, None, True])

    def test_cues_compare_as_their_line_prints_them(self):
        """A ramp holding one cue on both rows is the same as an answer with the cue on the
        working row only; a changed cue is a change only when cues are compared."""
        stored = [row("SQUAT/BELT_SQUAT", 1, 5, 5, 120.0, cue="2–3 RIR"),
                  row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0, cue="2–3 RIR")]
        written = [row("SQUAT/BELT_SQUAT", 1, 5, 5, 120.0),
                   row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0, cue="2–3 RIR")]
        self.assertTrue(planner_checks.same_rows(written, stored, compare_cue=True))
        reworded = [written[0], dict(written[1], cue="2 RIR")]
        self.assertFalse(planner_checks.same_rows(reworded, stored, compare_cue=True))
        self.assertTrue(planner_checks.same_rows(reworded, stored))


class FailureTest(_PlannerCase):
    def test_a_session_to_write_failing_twice_fails_the_proposal(self):
        self.gym("2026-09-17")
        self.replies = [RuntimeError("timeout"), RuntimeError("timeout")]
        with self.assertRaises(planner.StrengthPlannerFailed):
            self.strength_pass([])

    def test_the_call_is_tried_once_more(self):
        self.gym("2026-09-17")
        self.replies = [
            RuntimeError("timeout"),
            {"sessions": [answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))]},
        ]
        result = self.strength_pass([])
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(len(result.added), 1)

    def test_only_sessions_to_check_keep_their_sets_and_tell_the_athlete(self):
        """Tuesday's easing reaches the athlete; nothing about Thursday's belt squat needed
        deciding before Thursday (§9)."""
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        self.replies = [RuntimeError("timeout"), RuntimeError("timeout")]
        result = self.strength_pass([])
        self.assertEqual(result.added, [])
        self.assertEqual(result.checked, [])
        self.assertEqual(
            result.notice,
            "I could not recheck Thursday's kilograms this morning. They stand as "
            "written, and I will look again tomorrow.",
        )

    def test_a_session_to_write_whose_every_exercise_fails_is_a_failed_call(self):
        self.gym("2026-09-17")
        unusable = {"sessions": [{
            "date": "2026-09-17",
            "exercises": [{"exercise": "Nordic curl", "sets": 3, "reps_low": 6,
                           "reps_high": 8}],
        }]}
        self.replies = [unusable, unusable]
        with self.assertRaises(planner.StrengthPlannerFailed):
            self.strength_pass([])


class LoadJumpTest(_PlannerCase):
    """It is Wednesday. On Sunday the athlete pressed one 8 kg kettlebell for 3×12 where 16
    was written. Saturday's press must start from her 8 kg (§9, "Checking the output")."""
    PRESS = "SHOULDER_PRESS/DUMBBELL_SHOULDER_PRESS"

    def setUp(self):
        super().setUp()
        self.gym("2026-09-19")
        lifted = patch.object(planner.history, "last_lifted",
                              return_value={self.PRESS: ("2026-09-13", 8.0)})
        lifted.start()
        self.addCleanup(lifted.stop)

    def test_a_jump_is_refused_and_asked_again_with_the_reason(self):
        self.replies = [
            {"sessions": [answer("2026-09-19", row(self.PRESS, 3, 8, 12, 20.0))]},
            {"sessions": [answer("2026-09-19", row(self.PRESS, 3, 8, 12, 10.0))]},
        ]
        result = self.strength_pass([])
        self.assertEqual(len(self.asked), 2)
        self.assertNotIn("## LOADS REFUSED", self.asked[0][1])
        self.assertIn("## LOADS REFUSED\n", self.asked[1][1])
        self.assertIn(f"- 2026-09-19: {self.PRESS} at 20 kg; lifted 8 kg on 2026-09-13",
                      self.asked[1][1])
        self.assertEqual([r["load_kg"] for r in result.added[0]["prescribed_sets"]], [10.0])
        self.assertEqual(result.dropped, [])

    def test_a_jump_standing_after_the_last_try_is_held_at_the_load_lifted(self):
        jump = {"sessions": [answer("2026-09-19", row(self.PRESS, 3, 8, 12, 20.0))]}
        self.replies = [jump, RuntimeError("timeout")]
        result = self.strength_pass([])
        self.assertEqual([r["load_kg"] for r in result.added[0]["prescribed_sets"]], [8.0])
        self.assertIn("Shoulder press: dumbbell shoulder press 3×8–12 @ 8 kg",
                      result.added[0]["description"])
        self.assertEqual(result.dropped, [
            f"2026-09-19: '{self.PRESS}' at 20 kg is more than half again the 8 kg lifted on "
            "2026-09-13, held at 8 kg"
        ])

    def test_one_step_is_not_a_jump(self):
        """8 to 12 is the next fixed kettlebell, 140 to 145 a plate on each side, 2 to 4 the
        next pair of light dumbbells. An exercise with no load on record is not weighed."""
        raise_ = "SHOULDER_PRESS/DUMBBELL_FRONT_RAISE"
        with patch.object(planner.history, "last_lifted", return_value={
            self.PRESS: ("2026-09-13", 8.0), "SQUAT/BELT_SQUAT": ("2026-09-13", 140.0),
            raise_: ("2026-09-13", 2.0),
        }):
            self.replies = [{"sessions": [answer(
                "2026-09-19", row(self.PRESS, 3, 8, 12, 12.0),
                row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0), row(raise_, 3, 10, 15, 4.0),
                row("PULL_UP/CHIN_UP", 3, 3, 5, 20.0),
            )]}]
            result = self.strength_pass([])
        self.assertEqual(len(self.asked), 1)
        self.assertEqual([r["load_kg"] for r in result.added[0]["prescribed_sets"]],
                         [12.0, 145.0, 4.0, 20.0])

    def test_going_back_to_the_load_she_chose_not_to_lift_is_a_jump(self):
        """The pullover was written at 8 and she did it at 4: 8 again is refused."""
        pullover = "PULL_UP/KETTLEBELL_FLOOR_PULLOVER"
        with patch.object(planner.history, "last_lifted",
                          return_value={pullover: ("2026-09-13", 4.0)}):
            self.replies = [
                {"sessions": [answer("2026-09-19", row(pullover, 3, 8, 12, 8.0))]},
                {"sessions": [answer("2026-09-19", row(pullover, 3, 8, 12, 4.0))]},
            ]
            result = self.strength_pass([])
        self.assertEqual(len(self.asked), 2)
        self.assertEqual([r["load_kg"] for r in result.added[0]["prescribed_sets"]], [4.0])

    def test_a_noted_light_day_accepts_up_to_recent_max_and_still_holds_above_it(self):
        """150 kg last week, then 90 kg with a gym note: 150 passes with no 1.5x margin on
        top, while 155 or 180 is refused and held at 90 (§9, "Checking the output")."""
        belt = "SQUAT/BELT_SQUAT"
        with (patch.object(planner.history, "last_lifted",
                           return_value={belt: ("2026-09-13", 90.0)}),
              patch.object(planner.history, "note_ceilings",
                           return_value={belt: 150.0})):
            self.replies = [{"sessions": [answer("2026-09-19", row(belt, 3, 4, 6, 150.0))]}]
            passed = self.strength_pass([])
            self.assertEqual(len(self.asked), 1)
            self.assertEqual([r["load_kg"] for r in passed.added[0]["prescribed_sets"]], [150.0])

            self.asked.clear()
            too_high = {"sessions": [answer("2026-09-19", row(belt, 3, 4, 6, 180.0))]}
            self.replies = [too_high, too_high]
            held = self.strength_pass([])
            self.assertEqual(len(self.asked), 2)
            self.assertEqual([r["load_kg"] for r in held.added[0]["prescribed_sets"]], [90.0])
            self.assertEqual(held.dropped, [
                f"2026-09-19: '{belt}' at 180 kg is more than half again the 90 kg lifted on "
                "2026-09-13, held at 90 kg"
            ])


class ProfileEditTest(_PlannerCase):
    """It is Tuesday. Thursday's gym was weighed this morning, and nothing was lifted since.
    The athlete adds a pair of dumbbells to their equipment: Thursday is weighed again (§9,
    "An edit to the profile")."""

    def setUp(self):
        super().setUp()
        self.session = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        test_db.record_strength_check(self.session["id"], test_db.strength_history_stamp())
        # The first fingerprint ever is only stored: there is nothing to weigh.
        self.assertFalse(self.has_work())

    def has_work(self):
        live = test_db.get_workouts(start_date=TODAY, end_date=MESO_END)
        return planner_sessions.has_work(live, TODAY, MESO_END)

    def edit(self):
        config.data["user_profile"] = {"equipment": ["full gym", "a pair of dumbbells"]}

    def test_an_edit_lets_a_weighed_session_be_written_again(self):
        self.edit()
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0), reason="Step."),
        ]}]
        result = self.strength_pass([])
        self.assertIn(planner_prompt.PROFILE_EDITED, self.asked[0][1])
        self.assertEqual([r["load_kg"] for r in result.added[0]["prescribed_sets"]], [145.0])

    def test_a_session_weighed_after_the_edit_is_left_alone(self):
        self.edit()
        self.assertTrue(self.has_work())
        test_db.record_strength_check(self.session["id"], test_db.strength_history_stamp())
        self.assertFalse(self.has_work())
        self.assertIsNone(self.strength_pass([]))
        self.assertEqual(self.asked, [])

    def test_editing_chronic_injuries_reweighs_a_checked_session(self):
        config.data["user_profile"] = {
            "equipment": ["full gym"],
            "chronic_injuries": ["right elbow tendinopathy"],
        }
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0), reason="Protect elbow."),
        ]}]
        self.strength_pass([], profile=config.user_profile)
        self.assertIn(planner_prompt.PROFILE_EDITED, self.asked[0][1])
        self.assertIn("right elbow tendinopathy", self.asked[0][1])


class ConstraintChangeTest(_PlannerCase):
    """It is Tuesday. Thursday's gym was weighed this morning, and nothing was lifted since.
    The athlete adds, edits, extends or removes a constraint touching Thursday: Thursday is
    weighed again even when the week planner leaves its brief alone (§9)."""

    def setUp(self):
        super().setUp()
        self.session = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        test_db.record_strength_check(self.session["id"], test_db.strength_history_stamp())
        self.assertFalse(self.has_work())

    def has_work(self):
        live = test_db.get_workouts(start_date=TODAY, end_date=MESO_END)
        return planner_sessions.has_work(live, TODAY, MESO_END)

    def test_adding_a_constraint_on_a_gym_day_triggers_recheck(self):
        test_db.add_constraint("Tennis elbow", "2026-09-15", "2026-09-25",
                               description="avoid heavy gripping")
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 4, 4, 6, 140.0),
                   reason="Protect elbow."),
        ]}]
        constraints = test_db.get_constraints(TODAY, MESO_END)
        result = self.strength_pass([], constraints=constraints)
        self.assertIn(planner_prompt.CONSTRAINTS_CHANGED, self.asked[0][1])
        self.assertIn("Tennis elbow — avoid heavy gripping", self.asked[0][1])
        self.assertEqual([r["sets"] for r in result.added[0]["prescribed_sets"]], [4])

    def test_a_constraint_on_a_non_gym_day_leaves_gym_sessions_alone(self):
        test_db.add_constraint("Dinner out", "2026-09-16", "2026-09-16")
        self.assertFalse(self.has_work())
        constraints = test_db.get_constraints(TODAY, MESO_END)
        self.assertIsNone(self.strength_pass([], constraints=constraints))
        self.assertEqual(self.asked, [])

    def test_a_constraint_on_one_gym_day_only_flags_that_day(self):
        monday = self.gym("2026-09-21", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.record_strength_check(monday["id"], test_db.strength_history_stamp())
        test_db.add_constraint("Hotel gym", "2026-09-21", "2026-09-21",
                               description="dumbbells only")
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [
            answer("2026-09-17", keep=True),
            answer("2026-09-21", row("SQUAT/GOBLET_SQUAT", 3, 8, 10, 24.0),
                   reason="Hotel dumbbells."),
        ]}]
        self.strength_pass([], constraints=test_db.get_constraints(TODAY, MESO_END))
        user = self.asked[0][1]
        thursday_block, monday_block = user.split("- 2026-09-21 Mon")
        self.assertNotIn(planner_prompt.CONSTRAINTS_CHANGED, thursday_block)
        self.assertIn(planner_prompt.CONSTRAINTS_CHANGED, monday_block)

    def test_recording_the_check_quiets_future_runs_until_the_constraint_ends(self):
        """Also holds when the athlete has no strength history yet (stamp == '')."""
        clear_all_tables(test_db)
        session = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        cid = test_db.add_constraint("Tennis elbow", "2026-09-15", "2026-09-25")
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [answer("2026-09-17", keep=True)]}]
        result = self.strength_pass([], constraints=test_db.get_constraints(TODAY, MESO_END))

        planner.record_checks(test_db, SimpleNamespace(**planner.proposal_fields(result)))
        self.assertFalse(self.has_work())

        # Shortening the constraint past Thursday triggers a fresh re-check to restore lifts.
        test_db.update_constraint(cid, end_date="2026-09-16")
        self.assertTrue(self.has_work())
        self.assertEqual(test_db.strength_constraints_for([session["id"]]),
                         {session["id"]: "Tennis elbow"})

    def test_an_unrelated_constraint_asks_to_check_and_can_be_kept(self):
        """A constraint that does not touch the session ("Parents visiting") asks the
        strength planner to check, not rewrite unconditionally; keeping it stamps the
        constraint so later mornings stay quiet (§9)."""
        test_db.add_constraint("Parents visiting", "2026-09-17", "2026-09-20")
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [answer("2026-09-17", keep=True)]}]
        result = self.strength_pass([], constraints=test_db.get_constraints(TODAY, MESO_END))
        system, user = self.asked[0]
        self.assertIn(planner_prompt.CONSTRAINTS_CHANGED, user)
        self.assertIn("keep it if they do not affect it", user)
        self.assertIn(
            "Keep it if they do not affect it; otherwise write it again.",
            " ".join(system.split()),
        )
        self.assertEqual(result.added, [])
        planner.record_checks(test_db, SimpleNamespace(**planner.proposal_fields(result)))
        self.assertFalse(self.has_work())
        self.assertEqual(test_db.strength_constraints_for([self.session["id"]]),
                         {self.session["id"]: "Parents visiting"})

    def test_removing_a_constraint_with_delete_constraint_triggers_recheck(self):
        cid = test_db.add_constraint("Tennis elbow", "2026-09-15", "2026-09-25")
        test_db.record_strength_check(
            self.session["id"], test_db.strength_history_stamp(), "Tennis elbow",
        )
        self.assertFalse(self.has_work())

        test_db.delete_constraint(cid)
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0),
                   reason="Elbow cleared; restore barbell work."),
        ]}]
        result = self.strength_pass([], constraints=test_db.get_constraints(TODAY, MESO_END))
        self.assertIn(planner_prompt.CONSTRAINTS_CHANGED, self.asked[0][1])
        self.assertNotIn("Constraints that day:", self.asked[0][1])
        self.assertEqual([r["load_kg"] for r in result.added[0]["prescribed_sets"]], [145.0])
        planner.record_checks(test_db, SimpleNamespace(**planner.proposal_fields(result)))
        self.assertFalse(self.has_work())
        self.assertEqual(test_db.strength_constraints_for([self.session["id"]]),
                         {self.session["id"]: ""})

    def test_editing_a_constraints_description_triggers_recheck(self):
        cid = test_db.add_constraint("Hotel gym", "2026-09-15", "2026-09-25",
                                     description="dumbbells up to 20 kg")
        test_db.record_strength_check(
            self.session["id"], test_db.strength_history_stamp(),
            "Hotel gym — dumbbells up to 20 kg",
        )
        self.assertFalse(self.has_work())

        test_db.update_constraint(cid, description="bodyweight only")
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [
            answer("2026-09-17", row("PUSH_UP/PUSH_UP", 3, 12, 15),
                   reason="No dumbbells available."),
        ]}]
        result = self.strength_pass([], constraints=test_db.get_constraints(TODAY, MESO_END))
        self.assertIn(planner_prompt.CONSTRAINTS_CHANGED, self.asked[0][1])
        self.assertIn("Hotel gym — bodyweight only", self.asked[0][1])
        self.assertEqual([r["exercise"] for r in result.added[0]["prescribed_sets"]],
                         ["PUSH_UP/PUSH_UP"])

    def test_moving_a_gym_session_onto_a_constrained_day_stamps_destination_constraints(self):
        objective_id = test_db.add_objective(
            title="Race", target_date="2026-12-01", sport_type="cycling",
        )
        test_db.save_macrocycle(
            objective_id=objective_id, strategy="Build.", goals_hash="g",
            constraints_hash="c",
            mesocycles=[{"name": "Build", "start_date": "2026-09-01",
                         "end_date": MESO_END, "focus": "Build"}],
        )
        test_db.add_constraint("Hotel gym", "2026-09-18", "2026-09-18",
                               description="dumbbells only")
        self.assertFalse(self.has_work())
        self.replies = [{"sessions": [
            answer("2026-09-18", row("SQUAT/GOBLET_SQUAT", 3, 8, 10, 24.0),
                   reason="Hotel dumbbells on Friday."),
        ]}]
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": True, "reason": "Move gym to Friday.",
                "adapted_workouts": [{
                    "date": "2026-09-18", "sport_type": "strength_training",
                    "title": "Full-Body Strength", "description": BRIEF,
                    "duration_minutes": 70, "rpe": 7, "tss": 50,
                    "replaces": {"date": "2026-09-17", "sport_type": "strength_training"},
                }],
            }
            proposal = coach_service.workout_adapt(TODAY)
        self.assertIn(planner_prompt.CONSTRAINTS_CHANGED, self.asked[0][1])
        self.assertIn("Hotel gym — dumbbells only", self.asked[0][1])
        self.assertEqual(proposal.strength_constraints,
                         (("2026-09-18", "Hotel gym — dumbbells only"),))
        coach_service.workout_revision_apply(proposal)
        moved = test_db.get_workout("2026-09-18", "strength_training")
        self.assertEqual(moved["id"], self.session["id"])
        self.assertEqual([r["exercise"] for r in moved["prescribed_sets"]],
                         ["SQUAT/GOBLET_SQUAT"])
        self.assertEqual(test_db.strength_constraints_for([moved["id"]]),
                         {moved["id"]: "Hotel gym — dumbbells only"})
        self.assertFalse(self.has_work())

    def test_has_work_with_null_constraints_seen_on_a_constrained_day(self):
        """A pre-deploy row has NULL `constraints_seen`, read as "": quiet on an
        unconstrained day, and triggers one check when a constraint is active (§9)."""
        with test_db._get_connection() as conn:
            conn.execute(
                "UPDATE strength_checks SET constraints_seen = NULL WHERE lineage_id = ?",
                (self.session["id"],),
            )
            conn.commit()
        self.assertFalse(self.has_work())

        test_db.add_constraint("Knee", "2026-09-01", "2026-10-31")
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [answer("2026-09-17", keep=True)]}]
        result = self.strength_pass([], constraints=test_db.get_constraints(TODAY, MESO_END))
        planner.record_checks(test_db, SimpleNamespace(**planner.proposal_fields(result)))
        self.assertFalse(self.has_work())
        self.assertEqual(test_db.strength_constraints_for([self.session["id"]]),
                         {self.session["id"]: "Knee"})

    def test_extending_a_constraint_rewrites_gym_in_adapt_when_week_planner_holds(self):
        objective_id = test_db.add_objective(
            title="Race", target_date="2026-12-01", sport_type="cycling",
        )
        test_db.save_macrocycle(
            objective_id=objective_id, strategy="Build.", goals_hash="g",
            constraints_hash="c",
            mesocycles=[{"name": "Build", "start_date": "2026-09-01",
                         "end_date": MESO_END, "focus": "Build"}],
        )
        cid = test_db.add_constraint("Tennis elbow", "2026-09-10", "2026-09-16")
        self.assertFalse(self.has_work())
        # Extending the constraint onto Thursday wakes adapt's strength pass.
        test_db.update_constraint(cid, end_date="2026-09-25")
        self.assertTrue(self.has_work())
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 4, 4, 6, 140.0),
                   reason="Protect elbow."),
        ]}]
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": False, "reason": "No adaptation needed.",
                "adapted_workouts": [],
            }
            proposal = coach_service.workout_adapt(TODAY)
        self.assertEqual(len(proposal.workouts), 1)
        coach_service.workout_revision_apply(proposal)
        self.assertFalse(self.has_work())

    def test_a_saved_proposal_stamps_the_constraints_it_actually_saw(self):
        from stamind.coach.proposals import revision_from_json, revision_to_json

        objective_id = test_db.add_objective(
            title="Race", target_date="2026-12-01", sport_type="cycling",
        )
        test_db.save_macrocycle(
            objective_id=objective_id, strategy="Build.", goals_hash="g",
            constraints_hash="c",
            mesocycles=[{"name": "Build", "start_date": "2026-09-01",
                         "end_date": MESO_END, "focus": "Build"}],
        )
        test_db.bump_strength_history()
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0),
                   reason="Step up."),
        ]}]
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": False, "reason": "No adaptation needed.",
                "adapted_workouts": [],
            }
            proposal = coach_service.workout_adapt(TODAY)
        saved = revision_from_json(revision_to_json(proposal))
        # Constraint arrives while the proposal sits waiting.
        test_db.add_constraint("Tennis elbow", "2026-09-15", "2026-09-25")
        coach_service.workout_revision_apply(saved)
        self.assertTrue(self.has_work())


class InAdaptTest(_PlannerCase):
    """Where the pass sits inside `workout adapt` (§9)."""

    def test_a_kilogram_change_holds_the_days_other_sessions(self):
        """Thursday is a two-session day. Raising the belt squat names Thursday, and adapt
        reads a named date as holding only what is proposed for it — so the intervals would
        be voided over a kilogram (§9)."""
        save_workout(test_db, "2026-09-17", "running", "Intervals", duration_minutes=60)
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        held = coach_service._hold_around(
            ["2026-09-17"], test_db.get_workouts(start_date=TODAY, end_date=MESO_END)
        )
        self.assertEqual(held, [("2026-09-17", "running")])


class ThroughAdaptTest(_PlannerCase):
    """The whole path: the week planner holds everything, the strength planner raises
    Thursday, and the proposal the athlete meets says so (§9)."""

    def setUp(self):
        super().setUp()
        objective_id = test_db.add_objective(
            title="Race", target_date="2026-12-01", sport_type="cycling",
        )
        test_db.save_macrocycle(
            objective_id=objective_id, strategy="Build.", goals_hash="g",
            constraints_hash="c",
            mesocycles=[{"name": "Build", "start_date": "2026-09-01",
                         "end_date": MESO_END, "focus": "Build"}],
        )

    def test_only_the_strength_planner_changing_something_still_makes_a_proposal(self):
        save_workout(test_db, "2026-09-17", "running", "Intervals", duration_minutes=60)
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0),
                   reason="Monday's sets all reached 6 at 140; add 5."),
        ]}]
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": False, "reason": "No adaptation needed.",
                "adapted_workouts": [],
            }
            proposal = coach_service.workout_adapt(TODAY)

        self.assertIn(planner_prompt.SHORT_LIST_NOTE, self.asked[0][0])
        self.assertEqual(len(proposal.workouts), 1)
        self.assertEqual(proposal.reason, "Monday's sets all reached 6 at 140; add 5.")
        # Thursday's intervals are held, so applying the kilogram change does not void them.
        self.assertIn(("2026-09-17", "running"), proposal.held)

        coach_service.workout_revision_apply(proposal)
        gym = test_db.get_workout("2026-09-17", "strength_training")
        self.assertEqual([r["load_kg"] for r in gym["prescribed_sets"]], [145.0])
        self.assertIn("Squat: belt squat 3×4–6 @ 145 kg", gym["description"])
        self.assertIsNotNone(test_db.get_workout("2026-09-17", "running"))
        self.assertEqual(
            test_db.strength_checks_for([gym["id"]]), {gym["id"]: proposal.strength_stamp}
        )

    def test_the_day_a_gym_session_moved_away_from_is_not_sent(self):
        """Thursday holds intervals and the gym. The week planner moves the gym to Friday
        and leaves Thursday's intervals unnamed, so no entry names Thursday. Only Friday is
        sent, and after apply one gym session stands (§9, "The sets follow the lineage")."""
        save_workout(test_db, "2026-09-17", "running", "Intervals", duration_minutes=60)
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        friday = {"date": "2026-09-18", "sport_type": "strength_training",
                  "title": "Full-Body Strength", "description": BRIEF,
                  "duration_minutes": 70, "rpe": 7, "tss": 50,
                  "replaces": {"date": "2026-09-17", "sport_type": "strength_training"},
                  "modification_reason": "Moved to Friday."}
        self.replies = [{"sessions": [
            answer(day, row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0), reason="Add 5.")
            for day in ("2026-09-18", "2026-09-17")
        ]}]
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": True, "reason": "Gym to Friday.",
                "adapted_workouts": [friday],
            }
            proposal = coach_service.workout_adapt(TODAY)
        self.assertNotIn("2026-09-17 Thu", self.asked[0][1])
        with patch("stamind.runtime.calendar_syncer"):
            coach_service.workout_revision_apply(proposal)
        gyms = [w for w in test_db.get_workouts(start_date="2026-09-17", end_date="2026-09-18")
                if w["sport_type"] == "strength_training" and not w.get("removed")]
        self.assertEqual([w["date"] for w in gyms], ["2026-09-18"])

    def test_a_new_session_on_the_day_another_moved_away_from_is_written(self):
        """The week planner moves Thursday's gym to Friday and writes a new gym session on
        Thursday with no `replaces`. Thursday is a session to write, with no sets and no
        lineage from the moved one; Friday carries the sets (§9)."""
        moved = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        thursday = {"date": "2026-09-17", "sport_type": "strength_training", "title": "Core",
                    "description": "[Core]\nShort core session.", "duration_minutes": 30}
        friday = {"date": "2026-09-18", "sport_type": "strength_training",
                  "title": "Full-Body Strength", "description": BRIEF, "duration_minutes": 70,
                  "replaces_slot": ("2026-09-17", "strength_training")}
        live = test_db.get_workouts(start_date=TODAY, end_date=MESO_END)
        to_write, to_check = planner_sessions.collect(
            [thursday, friday], live, TODAY, MESO_END)
        [new] = to_write
        self.assertEqual((new.date, new.rows, new.live), ("2026-09-17", [], None))
        self.assertEqual([(s.date, s.lineage_id) for s in to_check],
                         [("2026-09-18", moved["id"])])

    def test_a_new_session_and_a_move_from_its_day_through_apply(self):
        save_workout(test_db, "2026-09-17", "running", "Intervals", duration_minutes=60)
        moved = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        thursday = {"date": "2026-09-17", "sport_type": "strength_training", "title": "Core",
                    "description": "[Core]\nShort core session.", "duration_minutes": 30,
                    "rpe": 5, "tss": 20, "modification_reason": "Core on Thursday."}
        friday = {"date": "2026-09-18", "sport_type": "strength_training",
                  "title": "Full-Body Strength", "description": BRIEF,
                  "duration_minutes": 70, "rpe": 7, "tss": 50,
                  "replaces": {"date": "2026-09-17", "sport_type": "strength_training"},
                  "modification_reason": "Moved to Friday."}
        self.replies = [{"sessions": [
            answer("2026-09-17", row("PLANK/PLANK", 3, 30, 30)),
            answer("2026-09-18", keep=True),
        ]}]
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": True, "reason": "Gym to Friday, core on Thursday.",
                "adapted_workouts": [thursday, friday],
            }
            proposal = coach_service.workout_adapt(TODAY)
        with patch("stamind.runtime.calendar_syncer"):
            coach_service.workout_revision_apply(proposal)
        gyms = {w["date"]: w for w in test_db.get_workouts(
            start_date="2026-09-17", end_date="2026-09-18")
            if w["sport_type"] == "strength_training" and not w.get("removed")}
        self.assertEqual(gyms["2026-09-18"]["id"], moved["id"])
        self.assertEqual([r["exercise"] for r in gyms["2026-09-17"]["prescribed_sets"]],
                         ["PLANK/PLANK"])

    def test_a_kilogram_change_does_not_bring_back_a_session_the_week_planner_swapped(self):
        """Thursday holds a swim and the gym. On Tuesday the week planner swaps the swim for
        a ride and keeps the gym, and the strength planner raises the belt squat. Thursday
        ends with the ride and the gym: the hold is for a day the week planner left alone,
        and it already said what Thursday keeps (DESIGN_workout_revisions.md §9.1)."""
        thursday = "2026-09-17"
        save_workout(test_db, thursday, "swimming", "Easy swim", duration_minutes=45)
        self.gym(thursday, row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        self.replies = [{"sessions": [
            answer(thursday, row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0), reason="Add 5."),
        ]}]
        ride = {"date": thursday, "sport_type": "cycling", "title": "Easy ride",
                "description": "[Easy ride]\n45 min easy.", "duration_minutes": 45,
                "rpe": 3, "tss": 30, "change_reason": "The pool is closed."}
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": True, "reason": "The pool is closed on Thursday.",
                "adapted_workouts": [
                    ride, {"date": thursday, "sport_type": "strength_training", "keep": True},
                ],
            }
            proposal = coach_service.workout_adapt(TODAY)
        coach_service.workout_revision_apply(proposal)

        sports = {w["sport_type"] for w in test_db.get_workouts(thursday, thursday)}
        self.assertEqual(sports, {"cycling", "strength_training"})
        gym = test_db.get_workout(thursday, "strength_training")
        self.assertEqual([r["load_kg"] for r in gym["prescribed_sets"]], [145.0])

    def test_a_date_with_keep_markers_only_still_holds_its_other_sessions(self):
        """Thursday holds a swim and the gym. The week planner writes Wednesday's run and
        only keeps Thursday's gym, and the strength planner raises the belt squat. A keep
        marker writes nothing, so Thursday still gets the hold and the swim stands (§9)."""
        thursday = "2026-09-17"
        save_workout(test_db, thursday, "swimming", "Easy swim", duration_minutes=45)
        self.gym(thursday, row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        self.replies = [{"sessions": [
            answer(thursday, row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0), reason="Add 5."),
        ]}]
        run = {"date": "2026-09-16", "sport_type": "running", "title": "Easy run",
               "description": "[Easy run]\n30 min easy.", "duration_minutes": 30,
               "rpe": 3, "tss": 25}
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": True, "reason": "An easy run on Wednesday.",
                "adapted_workouts": [
                    run, {"date": thursday, "sport_type": "strength_training", "keep": True},
                ],
            }
            proposal = coach_service.workout_adapt(TODAY)
        coach_service.workout_revision_apply(proposal)

        sports = {w["sport_type"] for w in test_db.get_workouts(thursday, thursday)}
        self.assertEqual(sports, {"swimming", "strength_training"})
        gym = test_db.get_workout(thursday, "strength_training")
        self.assertEqual([r["load_kg"] for r in gym["prescribed_sets"]], [145.0])

    def test_a_gym_the_strength_planner_writes_again_keeps_its_short_name(self):
        """The week planner holds Thursday, so the strength planner builds the new row
        from the live session, short name included (DESIGN_calendar_miniapp.md §3.6)."""
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0), short_name="Gym")
        test_db.bump_strength_history()
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0), reason="Add 5."),
        ]}]
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": False, "reason": "No adaptation needed.",
                "adapted_workouts": [],
            }
            proposal = coach_service.workout_adapt(TODAY)
        self.assertEqual(proposal.workouts[0]["short_name"], "Gym")

        coach_service.workout_revision_apply(proposal)
        gym = test_db.get_workout("2026-09-17", "strength_training")
        self.assertEqual([r["load_kg"] for r in gym["prescribed_sets"]], [145.0])
        self.assertEqual(gym["short_name"], "Gym")

    def test_a_gym_already_completed_today_is_not_rewritten_by_adapt(self):
        """Today's gym is already done at 07:00. A constraint touching today or a fresh
        strength stamp must not rewrite completed history in `workout adapt` (§9)."""
        today_gym = self.gym(TODAY, row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0), duration=60)
        thursday = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        stamp = test_db.strength_history_stamp()
        test_db.record_strength_check(today_gym["id"], stamp, "")
        test_db.record_strength_check(thursday["id"], stamp, "")
        test_db.save_completed_activity(
            "act_today_gym", TODAY, f"{TODAY} 07:00:00", "Gym", "strength_training",
            3600.0, 0.0, None, 115, 140, 7, 50.0,
        )
        cid = test_db.add_constraint("Tennis elbow", TODAY, TODAY)
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": False, "reason": "No adaptation needed.",
                "adapted_workouts": [],
            }
            proposal = coach_service.workout_adapt(TODAY)
        self.assertEqual(self.asked, [])
        self.assertEqual(proposal.workouts, [])

        # Extending the constraint onto Thursday checks Thursday alone, never today's gym.
        test_db.update_constraint(cid, end_date="2026-09-18")
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 4, 4, 6, 140.0),
                   reason="Protect elbow."),
        ]}]
        with patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {
                "change_needed": False, "reason": "No adaptation needed.",
                "adapted_workouts": [],
            }
            proposal = coach_service.workout_adapt(TODAY)
        self.assertEqual(proposal.strength_checks, (("2026-09-17", "strength_training"),))
        self.assertEqual([w["date"] for w in proposal.workouts], ["2026-09-17"])
        self.assertNotIn(f"- {TODAY}", self.asked[0][1])

    def test_the_preview_prints_the_kilograms(self):
        from stamind.cli.workouts.generate import print_generate_preview
        from stamind.coach.proposals import GenerateProposal
        session = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        proposal = GenerateProposal(
            reasoning="Second week of the build.", workouts=(session,),
            strength_dropped=("2026-09-21: 'Nordic curl' is not an exercise Stamind "
                              "knows, left out",),
        )
        with patch("builtins.print") as printed:
            print_generate_preview(proposal)
        shown = "\n".join(str(call.args[0]) if call.args else "" for call in printed.mock_calls)
        self.assertIn("Squat: belt squat 3×4–6 @ 140 kg", shown)
        self.assertIn("Nordic curl", shown)


class ThroughGenerateTest(_PlannerCase):
    """`workout generate --strength-only` on Tuesday: Thursday holds the intervals and the
    gym, inside the commitment window. The strength planner writes the gym again, and no
    other session changes (§9)."""

    def setUp(self):
        super().setUp()
        objective_id = test_db.add_objective(
            title="Race", target_date="2026-12-01", sport_type="cycling",
        )
        test_db.save_macrocycle(
            objective_id=objective_id, strategy="Build.", goals_hash="g",
            constraints_hash="c",
            mesocycles=[{"name": "Build", "start_date": "2026-09-01",
                         "end_date": MESO_END, "focus": "Build"}],
        )
        save_workout(test_db, "2026-09-17", "running", "Intervals", duration_minutes=60)
        gym = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.record_strength_check(gym["id"], test_db.strength_history_stamp())

    def strength_only(self):
        with patch("stamind.runtime.calendar_syncer"), \
                patch("stamind.coach.engine.openrouter_client") as week_planner:
            proposal = coach_service.workout_generate_strength(TODAY, MESO_END)
            if proposal.workouts:
                coach_service.workout_revision_apply(proposal)
        self.assertFalse(week_planner.complete.called)
        return proposal

    def test_the_gym_is_written_again_and_the_intervals_stand(self):
        reason = "Your gym days alternate the belt squat and the push press."
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
                   row("SHOULDER_PRESS/BARBELL_PUSH_PRESS", 3, 5, 7, 50.0), reason=reason),
        ]}]
        proposal = self.strength_only()
        self.assertIn(planner_prompt.ASKED_AGAIN, self.asked[0][1])
        self.assertEqual(self.asked[0][0], planner_prompt.system_prompt())
        self.assertEqual(proposal.kind, "generate")
        self.assertEqual([w["sport_type"] for w in proposal.workouts], ["strength_training"])
        self.assertIn(("2026-09-17", "running"), proposal.held)
        gym = test_db.get_workout("2026-09-17", "strength_training")
        self.assertEqual([r["exercise"] for r in gym["prescribed_sets"]],
                         ["SQUAT/BELT_SQUAT", "SHOULDER_PRESS/BARBELL_PUSH_PRESS"])
        self.assertEqual(gym["modification_reason"], reason)
        self.assertEqual(test_db.get_workout("2026-09-17", "running")["title"], "Intervals")

    def test_the_same_sets_back_write_nothing(self):
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0), reason="Same."),
        ]}]
        proposal = self.strength_only()
        self.assertEqual(proposal.workouts, [])
        self.assertIn("stand as written", proposal.reason)

    def test_a_plain_workout_generate_keeps_the_committed_gym_unasked(self):
        with patch("stamind.runtime.calendar_syncer"), \
                patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {"reasoning": "Build.", "workouts": []}
            proposal = coach_service.workout_generate()
        self.assertEqual(self.asked, [])
        line = next(l for l in proposal.standing if l.date == "2026-09-17"
                    and l.sport_type == "strength_training")
        self.assertEqual(line.outcome, "kept")

    def test_fresh_writes_the_strength_sessions_again(self):
        """The week planner writes Thursday again with the brief it had, so only `--fresh`
        makes the strength planner write it again."""
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/GOBLET_SQUAT", 3, 8, 10, 32.0), reason="New."),
        ]}]
        thursday = {"date": "2026-09-17", "sport_type": "strength_training",
                    "title": "Full-Body Strength", "description": BRIEF,
                    "duration_minutes": 70, "rpe": 7, "tss": 50}
        with patch("stamind.runtime.calendar_syncer"), \
                patch("stamind.coach.engine.openrouter_client") as week_planner:
            week_planner.complete.return_value = {"reasoning": "Build.",
                                                  "workouts": [thursday]}
            coach_service.workout_generate(fresh=True)
        self.assertIn(planner_prompt.ASKED_AGAIN, self.asked[0][1])
        self.assertEqual(self.asked[0][0], planner_prompt.system_prompt())

    def test_a_run_done_this_morning_leaves_tonights_gym_to_write(self):
        """Today holds a run and a gym. The run is done at 07:00, the gym is tonight, and
        it was written before phase 2, so it has no prescribed sets (§9)."""
        save_workout(test_db, TODAY, "running", "Easy Run", duration_minutes=40)
        self.gym(TODAY, title="Evening Circuit", duration=15,
                 brief="[Evening Circuit]\nGoblet squat, row, dead-bug. 4 rounds.")
        test_db.save_completed_activity(
            "act_run", TODAY, f"{TODAY} 07:00:00", "Morning Run", "running",
            2400.0, 6.0, None, 140, 155, 3, 28.0,
        )
        self.replies = [{"sessions": [
            answer(TODAY, row("SQUAT/GOBLET_SQUAT", 4, 8, 12, 12.0)),
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0), reason="Same."),
        ]}]
        proposal = self.strength_only()
        self.assertEqual(proposal.range_start, TODAY)
        self.assertIn((TODAY, "running"), proposal.held)
        gym = test_db.get_workout(TODAY, "strength_training")
        self.assertEqual([r["exercise"] for r in gym["prescribed_sets"]],
                         ["SQUAT/GOBLET_SQUAT"])

    def test_a_gym_done_this_morning_is_left_as_history(self):
        self.gym(TODAY, row("SQUAT/GOBLET_SQUAT", 4, 8, 12, 12.0), title="Morning Circuit",
                 duration=15)
        test_db.save_completed_activity(
            "act_gym", TODAY, f"{TODAY} 07:00:00", "Strength", "strength_training",
            900.0, 0.0, None, 110, 130, 5, 11.0,
        )
        self.replies = [{"sessions": [
            answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0), reason="Same."),
        ]}]
        proposal = self.strength_only()
        self.assertEqual(proposal.range_start, "2026-09-16")


class RecordingTest(_PlannerCase):
    def test_the_check_row_holds_the_stamp_the_history_was_built_from(self):
        session = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        self.replies = [{"sessions": [answer("2026-09-17", keep=True)]}]
        result = self.strength_pass([])

        # A read landing between building the history and applying is not weighed.
        test_db.bump_strength_history()
        planner.record_checks(test_db, SimpleNamespace(**planner.proposal_fields(result)))
        checked = test_db.strength_checks_for([session["id"]])[session["id"]]
        self.assertEqual(checked, result.stamp)
        self.assertLess(checked, test_db.strength_history_stamp())

    def test_a_declined_proposal_leaves_no_row(self):
        session = self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))
        test_db.bump_strength_history()
        self.replies = [{"sessions": [answer("2026-09-17", keep=True)]}]
        self.strength_pass([])
        self.assertEqual(test_db.strength_checks_for([session["id"]]), {})


class PromptTest(_PlannerCase):
    def test_the_call_is_shown_the_history_the_science_and_the_days_equipment(self):
        entry = {"date": "2026-09-16", "sport_type": "strength_training", "title": "Gym",
                 "description": "[Gym]\n\nModerate full-body at home, 45 min.",
                 "duration_minutes": 45}
        self.replies = [{"sessions": [
            answer("2026-09-16", row("SQUAT/GOBLET_SQUAT", 3, 8, 10, 48.0)),
        ]}]
        profile = {"equipment": ["kettlebells up to 24 kg"],
                   "weekly_schedule": {"Wednesday": {"equipment": ["pull-up bar"]}}}
        constraints = [{"start_date": "2026-09-14", "end_date": "2026-09-20",
                        "title": "Hotel gym", "description": "dumbbells only"}]
        self.strength_pass([entry], profile=profile, constraints=constraints)
        system, user = self.asked[0]
        self.assertIn("START OF HOW TO PROGRESS", system)
        self.assertIn("Every exercise is written as a rep range at one load", system)
        self.assertIn("## EXERCISES STAMIND KNOWS", system)
        self.assertIn("SQUAT/BELT_SQUAT (squat; GLUTES, QUADS; Machine)", system)
        self.assertIn("## STRENGTH HISTORY", user)
        self.assertIn("Equipment that day: pull-up bar, kettlebells up to 24 kg", user)
        self.assertIn("Constraints that day: Hotel gym — dumbbells only", user)
        # The brief is stored with its blank lines collapsed, so the first blank line of
        # the description is the seam whatever paragraphing the week planner gave it (§9).
        self.assertIn("      [Gym]\n      Moderate full-body at home, 45 min.", user)
        self.assertEqual(
            entry["description"].split("\n\n")[0],
            "[Gym]\nModerate full-body at home, 45 min.",
        )

    def test_the_athletes_preferences_reach_the_call(self):
        """The profile's `preferences` are where a wish about a strength session is written,
        and the TASK ranks them with the athlete's own guidelines (§9)."""
        def user(profile):
            return planner_prompt.user_content([], [], "", TODAY, profile, [], {})

        wish = "The kettlebell deadlift is never written under 16 kg."
        self.assertIn(
            "## ATHLETE'S PREFERENCES\n"
            "The athlete's own words, about every sport they do. Act on what concerns a "
            "strength session.\n" + wish,
            user({"preferences": wish + "\n"}),
        )
        self.assertIn("\nNo jumps, No barbell\n", user({"preferences": ["No jumps", "No barbell"]}))
        for without in (None, {}, {"preferences": ""}, {"equipment": ["kettlebells"]}):
            self.assertNotIn("ATHLETE'S PREFERENCES", user(without))

        system = " ".join(planner_prompt.system_prompt().split())
        task = system.split("## TASK")[1].split("### WRITING THE LOADS")[0]
        self.assertIn(
            "It counts as part of the athlete's own guidelines: wherever those win, over HOW "
            "TO PROGRESS or over a habit, the preferences win too.",
            task,
        )

    def test_the_athletes_chronic_injuries_reach_the_call(self):
        """The profile's `chronic_injuries` reach the strength planner under their own
        heading, and the TASK tells it to protect them (§9)."""
        def user(profile):
            return planner_prompt.user_content([], [], "", TODAY, profile, [], {})

        note = "Left knee meniscus tear: avoid deep loaded flexion."
        self.assertIn(
            "## CHRONIC INJURIES\n"
            "Long-standing injuries or physical limits from the athlete's profile. Protect them "
            "when picking exercises and loads.\n" + note,
            user({"chronic_injuries": note + "\n"}),
        )
        self.assertIn(
            "\nBad left knee, Sensitive right shoulder\n",
            user({"chronic_injuries": ["Bad left knee", "Sensitive right shoulder"]}),
        )
        for without in (None, {}, {"chronic_injuries": ""}, {"chronic_injuries": "   "},
                        {"chronic_injuries": []}, {"equipment": ["kettlebells"]}):
            self.assertNotIn("CHRONIC INJURIES", user(without))

        system = " ".join(planner_prompt.system_prompt().split())
        task = system.split("## TASK")[1].split("### WRITING THE LOADS")[0]
        self.assertIn(
            "When the user message holds CHRONIC INJURIES, protect those areas when picking "
            "exercises and loads",
            task,
        )

    def test_the_list_holds_every_class_of_the_table_one_per_line(self):
        """The athlete chose to be offered everything (DESIGN_exercise_table.md §7): nobody
        on this instance has lifted anything, and no line is left out for it."""
        listed = planner_prompt._exercise_list().split("\n")
        self.assertEqual(len(listed), len(vocabulary.all_exercises()))
        self.assertEqual([line.split(" (")[0] for line in listed], vocabulary.keys())
        # An accessory nobody did, and a class with no pattern.
        self.assertIn("CURL/BARBELL_BICEPS_CURL (accessory; BICEPS; Barbell)", listed)
        self.assertIn("POSE/WHEEL (Nothing)", listed)
        self.assertIn("CARDIO/SQUAT_JACKS (QUADS, GLUTES, CALVES; Nothing)", listed)
        # One line per class: a weighted twin has none of its own.
        self.assertIn("PULL_UP/PULL_UP (pull_vertical; LATS, TRAPS; Pull-up Bar)", listed)
        self.assertFalse([line for line in listed if line.startswith("PULL_UP/WEIGHTED_PULL_UP")])

    def test_the_whole_list_is_in_the_system_prompt(self):
        system = planner_prompt.system_prompt()
        shown = system.split("## EXERCISES STAMIND KNOWS\n")[1].split("\n\n## ")[0]
        self.assertEqual(shown, planner_prompt._exercise_list())

    def test_the_prompt_says_dumbbells_and_kettlebells_stand_in_for_each_other(self):
        """No kettlebell line is added for a dumbbell exercise: the exercise keeps its key
        and its history (DESIGN_exercise_table.md §7)."""
        system = " ".join(planner_prompt.system_prompt().split())
        self.assertIn(
            "An exercise whose gear holds Dumbbells can be done with kettlebells of the same "
            "weight, and an exercise whose gear holds Kettlebells can be done with dumbbells "
            "of the same weight. It is the same exercise either way: write it under its own "
            "key, and it keeps its history.",
            system,
        )
        choosing = system.split("### CHOOSING THE EXERCISES")[1].split("### THE NOTES")[0]
        self.assertIn("can be done with kettlebells", choosing)


def listed(system):
    """What the system prompt shows under EXERCISES STAMIND KNOWS."""
    return system.split("## EXERCISES STAMIND KNOWS\n")[1].split("\n\n## ")[0]


class ShortListTest(_PlannerCase):
    """`workout adapt` and `workout tweak` show the strength planner only the exercises their
    message names; the rest keep the full list (DESIGN_exercise_table.md §7). Thursday's gym
    holds a chain and the dumbbell squat clean, and new sets are on record."""
    CHAIN = "SQUAT/GOBLET_SQUAT>HIP_RAISE/KETTLEBELL_SWING"
    NEW = {"sessions": [answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0),
                               reason="Add 5.")]}

    def setUp(self):
        super().setUp()
        self.gym("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0),
                 row("SQUAT/DUMBBELL_SQUAT_CLEAN", 3, 8, 8, 20.0), row(self.CHAIN, 3, 5, 5, 16.0))
        test_db.bump_strength_history()
        said = patch.object(planner, "step")
        self.step = said.start()
        self.addCleanup(said.stop)

    def said(self):
        return [call.args[0] for call in self.step.call_args_list]

    def test_the_list_holds_the_keys_of_the_message_in_table_order_then_the_note(self):
        self.replies = [self.NEW]
        self.strength_pass([], short_list=True)
        named = {"SQUAT/BELT_SQUAT", "SQUAT/DUMBBELL_SQUAT_CLEAN", "SQUAT/GOBLET_SQUAT",
                 "HIP_RAISE/KETTLEBELL_SWING"}
        lines = [vocabulary.model_line(key) for key in vocabulary.keys() if key in named]
        self.assertEqual(listed(self.asked[0][0]),
                         "\n".join(lines) + "\n\n" + planner_prompt.SHORT_LIST_NOTE)

    def test_a_key_inside_another_key_is_not_pulled_in(self):
        self.assertEqual(planner_prompt.keys_in("SQUAT/DUMBBELL_SQUAT_CLEAN>FLYE 3×8"),
                         ["SQUAT/DUMBBELL_SQUAT_CLEAN", "FLYE"])

    def test_without_the_short_list_the_prompt_is_the_full_one(self):
        self.replies = [self.NEW]
        self.strength_pass([])
        self.assertEqual(self.asked[0][0], planner_prompt.system_prompt())
        self.assertNotIn(planner_prompt.SHORT_LIST_NOTE, self.asked[0][0])

    def test_a_message_naming_no_key_sends_the_full_list(self):
        clear_all_tables(test_db)
        settings.write(settings.STRENGTH_SETS_SINCE, "2026-08-01")
        self.gym("2026-09-17")
        self.replies = [self.NEW]
        self.strength_pass([], short_list=True)
        self.assertEqual(self.asked[0][0], planner_prompt.system_prompt())

    def test_asking_for_the_full_list_is_not_a_failed_attempt(self):
        """The full list keeps its own two attempts: a timeout after the ask still leaves
        one, and its sessions are the ones written."""
        self.replies = [{"need_full_list": True, "why": "The brief asks for a sled push."},
                        RuntimeError("timeout"), self.NEW]
        result = self.strength_pass([], short_list=True)
        self.assertEqual(len(self.asked), 3)
        self.assertEqual(self.asked[1][0], planner_prompt.system_prompt())
        self.assertEqual(self.asked[2][0], planner_prompt.system_prompt())
        self.assertIsNone(result.notice)
        self.assertEqual(result.added[0]["prescribed_sets"][0]["load_kg"], 145.0)
        self.assertIn("The strength planner asked for the full exercise list: The brief asks "
                      "for a sled push.", [" ".join(line.split()) for line in self.said()])

    def test_asking_for_the_full_list_while_holding_it_is_a_failed_attempt(self):
        self.replies = [{"need_full_list": True, "why": "?"}] * 2
        result = self.strength_pass([])
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(result.checked, [])
        self.assertTrue(result.notice)

    def test_an_unknown_exercise_asks_again_with_the_full_list(self):
        self.replies = [
            {"sessions": [answer("2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0),
                                 row("NORDIC/CURL", 3, 6, 8), reason="Add 5.")]},
            self.NEW,
        ]
        result = self.strength_pass([], short_list=True)
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(self.asked[1][0], planner_prompt.system_prompt())
        self.assertEqual(result.dropped, [])
        self.assertTrue(any("NORDIC/CURL" in line for line in self.said()))

    def test_a_known_exercise_off_the_short_list_stands(self):
        self.replies = [{"sessions": [answer(
            "2026-09-17", row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0),
            row("LUNGE/REVERSE_LUNGE", 3, 8, 8, 10.0), reason="Add 5.",
        )]}]
        result = self.strength_pass([], short_list=True)
        self.assertEqual(len(self.asked), 1)
        self.assertEqual([r["exercise"] for r in result.added[0]["prescribed_sets"]],
                         ["SQUAT/BELT_SQUAT", "LUNGE/REVERSE_LUNGE"])


class MesocycleLineTest(_PlannerCase):
    """The plan's mesocycle reaches the call as its own line, read from the mesocycles
    table rather than from the brief's prose (§9)."""

    @staticmethod
    def _plan(name, start, end):
        objective = test_db.add_objective(
            title="Ski mountaineering", target_date="2027-04-15", sport_type="cycling",
        )
        test_db.save_macrocycle(
            objective_id=objective, strategy="Build.", goals_hash="h", constraints_hash="h",
            mesocycles=[{"name": name, "start_date": start, "end_date": end,
                         "focus": "Strength"}],
        )

    def _ask_about(self, day):
        self.gym(day)
        self.replies = [{"sessions": [answer(day, row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))]}]
        self.strength_pass([])
        return self.asked[0][1]

    def test_the_block_names_the_mesocycle_its_span_and_the_week(self):
        """October 1 is the 18th day of a mesocycle that opened on September 14, so it is
        the third of its four weeks."""
        self._plan("Base 2", "2026-09-14", "2026-10-11")
        self.assertIn(
            "Mesocycle: Base 2 (2026-09-14 to 2026-10-11), week 3 of 4",
            self._ask_about("2026-10-01"),
        )

    def test_the_first_session_of_a_mesocycle_reads_week_1(self):
        self._plan("Base 2", "2026-09-14", "2026-10-11")
        self.assertIn("week 1 of 4", self._ask_about("2026-09-17"))

    def test_a_day_no_mesocycle_covers_gets_no_line(self):
        self.assertNotIn("Mesocycle:", self._ask_about("2026-09-17"))


class NearestTwoTest(_PlannerCase):
    """Only the two nearest gym sessions are checked (§9). It is Tuesday. Thursday, Monday,
    the next Thursday and the Monday after hold sets, and the history changed since all
    four were weighed."""

    DAYS = ["2026-09-17", "2026-09-21", "2026-09-24", "2026-09-28"]

    def setUp(self):
        super().setUp()
        self.lineages = {}
        for day in self.DAYS:
            self.lineages[day] = self.gym(day, row("SQUAT/BELT_SQUAT", 3, 4, 6, 140.0))["id"]
        test_db.bump_strength_history()

    def sent(self, entries=(), start=TODAY):
        """The dates the strength planner is asked to write, and those it is asked to check."""
        live = test_db.get_workouts(start_date=start, end_date=MESO_END)
        to_write, to_check = planner_sessions.collect(entries, live, start, MESO_END)
        planner_sessions.evidence(to_check, test_db.get_constraints(start, MESO_END))
        checked = planner_sessions.limit(to_write, to_check)
        return [s.date for s in to_write], sorted(s.date for s in checked)

    def weigh(self, *days):
        stamp = test_db.strength_history_stamp()
        for day in days:
            test_db.record_strength_check(self.lineages[day], stamp)

    def test_the_far_two_keep_their_sets_and_get_no_check_row(self):
        kept = {"date": self.DAYS[2], "sport_type": "strength_training", "keep": True}
        moved_up = [answer(day, row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0), reason="Add 5.")
                    for day in self.DAYS]
        self.replies = [{"sessions": moved_up}]
        result = self.strength_pass([kept])
        self.assertEqual([a["date"] for a in result.added], self.DAYS[:2])
        self.assertEqual([day for day, _ in result.checked], self.DAYS[:2])
        self.assertNotIn("prescribed_sets", kept)

    def test_a_near_session_with_no_sets_takes_one_of_the_two_places(self):
        self.gym("2026-09-16")
        self.assertEqual(self.sent(), (["2026-09-16"], self.DAYS[:1]))

    def test_a_far_session_with_no_sets_is_still_written(self):
        self.gym("2026-10-01")
        self.assertEqual(self.sent(), (["2026-10-01"], self.DAYS[:2]))

    def test_a_far_session_the_week_planner_rewrote_or_moved_is_still_checked(self):
        rewritten = {"date": self.DAYS[2], "sport_type": "strength_training",
                     "title": "Gym", "description": "[Gym]\nA lighter week.",
                     "duration_minutes": 70}
        moved = {"date": "2026-09-29", "sport_type": "strength_training", "title": "Gym",
                 "description": BRIEF, "duration_minutes": 70,
                 "replaces_slot": (self.DAYS[3], "strength_training")}
        _, checked = self.sent([rewritten, moved])
        self.assertEqual(checked, self.DAYS[:3] + ["2026-09-29"])

    def test_the_two_nearest_are_counted_over_gym_sessions_only(self):
        save_workout(test_db, "2026-09-16", "cycling", "Ride", duration_minutes=60)
        live = test_db.get_workouts(start_date=TODAY, end_date=MESO_END)
        self.assertEqual(planner_sessions.nearest_dates(live, TODAY, MESO_END), self.DAYS[:2])

    def test_strength_only_sends_all_four(self):
        self.replies = [{"sessions": [
            answer(day, row("SQUAT/BELT_SQUAT", 3, 4, 6, 145.0), reason="Add 5.")
            for day in self.DAYS
        ]}]
        with patch("stamind.coach.engine.openrouter_client"):
            proposal = coach_service.workout_generate_strength(TODAY, MESO_END)
        self.assertEqual([w["date"] for w in proposal.workouts], self.DAYS)

    def test_has_work_only_for_a_near_session_and_the_third_once_the_first_is_past(self):
        self.weigh(*self.DAYS[:2])
        live = test_db.get_workouts(start_date=TODAY, end_date=MESO_END)
        self.assertFalse(planner_sessions.has_work(live, TODAY, MESO_END))
        friday = "2026-09-18"
        self.assertEqual(self.sent(start=friday)[1], self.DAYS[1:3])
        live = test_db.get_workouts(start_date=friday, end_date=MESO_END)
        self.assertTrue(planner_sessions.has_work(live, friday, MESO_END))

    def test_a_constraint_on_a_far_gym_day_still_rewrites_that_session(self):
        """All four were weighed. The athlete adds "Hotel gym, dumbbells only" for the 26th
        to the 29th, and the week planner changes nothing: the 28th is checked against it,
        and the 24th, with no constraint change, still waits."""
        self.weigh(*self.DAYS)
        test_db.add_constraint("Hotel gym, dumbbells only", "2026-09-26", "2026-09-29")
        live = test_db.get_workouts(start_date=TODAY, end_date=MESO_END)
        self.assertTrue(planner_sessions.has_work(live, TODAY, MESO_END))
        self.replies = [{"sessions": [
            answer(self.DAYS[3], row("SQUAT/DUMBBELL_SQUAT", 3, 8, 10, 24.0),
                   reason="Dumbbells only at the hotel."),
        ]}]
        result = self.strength_pass(
            [], constraints=test_db.get_constraints(TODAY, MESO_END),
        )
        self.assertEqual([a["date"] for a in result.added], [self.DAYS[3]])
        self.assertNotIn(self.DAYS[2], [day for day, _ in result.checked])


class WaitNoticeTest(unittest.TestCase):
    """What the chat reads while the strength planner runs (DESIGN_output_verbosity.md
    §8.2). Only the counts matter, so any object stands in for a session."""

    def test_a_lone_check_names_one_session(self):
        self.assertEqual(planner._wait_notice([], [object()]), "Checking 1 strength session")

    def test_writing_and_checking_says_both(self):
        self.assertEqual(
            planner._wait_notice([object(), object()], [object()]),
            "Writing 2 strength sessions and checking 1",
        )


class TypedSessionPlannerTest(_PlannerCase):
    """Typed session protection and `planner.fill_loads` (DESIGN_typed_strength_session.md)."""

    THU = "2026-09-17"
    FRI = "2026-09-18"
    TYPED_BRIEF = (
        f"{prescription.ATHLETE_WRITTEN_MARKER} belt squat, bench press. "
        "The coach keeps it as written unless the metrics call for a change."
    )

    def _typed_gym(self, day=THU):
        return self.gym(
            day,
            row("SQUAT/BELT_SQUAT", 3, 5, 5, 140.0),
            row("BENCH_PRESS/BENCH_PRESS", 4, 7, 7, 65.0),
            brief=self.TYPED_BRIEF,
        )

    def test_collect_has_work_and_strength_only_skip_kept_typed_session(self):
        live = self._typed_gym()
        test_db.bump_strength_history()
        # Unmentioned by week planner
        self.assertEqual(planner_sessions.collect([], [live], TODAY, MESO_END), ([], []))
        # Explicitly kept by `keep: True`
        kept = [{**live, "keep": True}]
        self.assertEqual(planner_sessions.collect(kept, [live], TODAY, MESO_END), ([], []))
        # Held beside another session rewritten on the same day
        self.assertEqual(
            planner_sessions.collect(
                [{"date": self.THU, "sport_type": "running", "description": "Easy."}],
                [live], TODAY, MESO_END, held=[(self.THU, "strength_training")],
            ),
            ([], []),
        )
        self.assertFalse(planner_sessions.has_work([live], TODAY, MESO_END))
        proposal = coach_service.workout_generate_strength(TODAY, MESO_END)
        self.assertEqual(proposal.workouts, [])
        self.assertEqual(self.asked, [])

    def test_rewritten_brief_or_move_ends_typed_session_protection(self):
        live = self._typed_gym()
        rewrite = [{"date": self.THU, "sport_type": "strength_training",
                    "title": "Light gym", "duration_minutes": 45,
                    "description": "Knee sore: go lighter."}]
        to_write, to_check = planner_sessions.collect(rewrite, [live], TODAY, MESO_END)
        self.assertEqual(to_write, [])
        self.assertEqual(len(to_check), 1)
        self.assertTrue(to_check[0].moved_on)

        move = [{"date": self.FRI, "sport_type": "strength_training",
                 "title": live["title"], "duration_minutes": 70,
                 "description": "Moved to Friday.",
                 "replaces": {"date": self.THU, "sport_type": "strength_training"}}]
        to_write, to_check = planner_sessions.collect(move, [live], TODAY, MESO_END)
        self.assertEqual(to_write, [])
        self.assertEqual([s.date for s in to_check], [self.FRI])

    def test_fill_loads_returns_last_positive_load_skips_jump_check_and_catches_failure(self):
        test_db.save_completed_activity(
            "act_prev", "2026-09-14", "2026-09-14 18:00:00", "Gym", "strength_training",
            3600.0, 0.0, None, None, None, 7, None,
        )
        test_db.store_exercise_sets("act_prev", [{
            "seq": 1, "set_type": "active", "exercise": "SQUAT/BELT_SQUAT",
            "garmin_name": "SQUAT/BELT_SQUAT", "reps": 5, "load_kg": 100.0,
            "duration_sec": None, "named_by": "athlete",
        }], TUESDAY_8AM)
        live = self.gym(
            self.THU,
            row("SQUAT/BELT_SQUAT", 3, 5, 5, 140.0),
            row("SQUAT/WALL_BALL", 2, 45, 45, None),
            brief=self.TYPED_BRIEF,
        )
        rows = [
            row("SQUAT/BELT_SQUAT", 3, 5, 5, 140.0),
            row("SQUAT/WALL_BALL", 2, 45, 45, None),
            row("ROW/SINGLE_ARM_CABLE_ROW", 3, 8, 8, None),
        ]
        # Belt squat lifted at 100 kg; 160 kg (> 1.5x) trips jump check if last_lifted() is passed.
        self.replies = [{"sessions": [answer(
            self.THU,
            row("SQUAT/BELT_SQUAT", 3, 5, 5, 160.0),
            row("SQUAT/WALL_BALL", 1, 15, 15, 6.0),
            row("SQUAT/WALL_BALL", 2, 45, 45, 99.0),
            row("ROW/SINGLE_ARM_CABLE_ROW", 3, 8, 8, 0.0),
        )]}]
        loads = planner.fill_loads(live, rows, TODAY, config.user_profile, [])
        self.assertEqual(loads, {"SQUAT/BELT_SQUAT": 160.0, "SQUAT/WALL_BALL": 99.0})
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.asked[0][0], planner_prompt.system_prompt())
        self.assertIn(planner_prompt.FILL_LOADS_BRIEF, self.asked[0][1])
        self.assertIn("SQUAT/WALL_BALL 2×45", self.asked[0][1])

        # Fails twice -> catches StrengthPlannerFailed and returns {}.
        self.replies = [RuntimeError("boom"), RuntimeError("boom again")]
        self.assertEqual(planner.fill_loads(live, rows, TODAY, config.user_profile, []), {})


if __name__ == "__main__":
    unittest.main()
