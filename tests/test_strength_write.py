"""`strength write` and the `typed_session` queue kind (DESIGN_typed_strength_session.md)."""
import json
import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from tests import test_db_path
from tests.helpers import clear_all_tables, rebind_test_db, run_cli, started_from

TEST_DB_PATH = test_db_path("test_strength_write.db")

from stamind.db import Database
import stamind_cli  # noqa: F401 — the CLI binds its handles at import, before the rebind

from stamind import athlete_queue, runtime, settings
from stamind.config import config
from stamind.sentinels import QUEUE_SENTINEL

if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


def tearDownModule():
    try:
        os.remove(TEST_DB_PATH)
    except OSError:
        pass


def queue_lines(out):
    return [json.loads(line[len(QUEUE_SENTINEL):]) for line in out.split("\n")
            if line.startswith(QUEUE_SENTINEL)]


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
        test_db.store_exercise_sets(act_id, rows, self.now)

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

        def fake_complete(system, user, label=None, wait_notice=None, reasoning_effort=None):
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

    def test_week_lock_recheck_closes_stale_and_skips_fill_on_third_answer(self):
        from stamind.cli.strength_write import CLOSED_LINE
        started_from(self, "chat")
        self._gym()
        reply = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/WALL_BALL", "sets": 2, "reps_low": 45, "reps_high": 45,
             "load_kg": None},
        ]}
        [queued] = queue_lines(self._run_write(reply)[0])
        with test_db.workout_change(kind="adapt") as ch:
            ch.append(date=self.MONDAY, sport_type="strength_training",
                      title="Lighter", description="New brief.")
        newer_rev = test_db.get_workout(self.MONDAY, "strength_training")["revision_id"]
        with patch("stamind.athlete_queue.settle_if_stale", return_value=False), \
                patch("stamind.strength.planner.fill_loads") as fill:
            _, tap_out, _ = run_cli(["bot", "queue", str(queued["id"]), "a3"])
        self.assertIn(CLOSED_LINE, " ".join(tap_out.split()))
        fill.assert_not_called()
        self.assertEqual(test_db.get_queue_item(queued["id"])["outcome"], athlete_queue.STALE)
        self.assertEqual(
            test_db.get_workout(self.MONDAY, "strength_training")["revision_id"], newer_rev,
        )

    def test_third_answer_skips_fill_when_revision_changes_before_fill(self):
        from stamind.cli import queue_commands, strength_write
        started_from(self, "chat")
        self._gym()
        reply = {"date": self.MONDAY, "exercises": [
            {"exercise": "SQUAT/WALL_BALL", "sets": 2, "reps_low": 45, "reps_high": 45,
             "load_kg": None},
        ]}
        [queued] = queue_lines(self._run_write(reply)[0])
        intervening = []

        def rewrite_then_fill(item):
            with test_db.workout_change(kind="adapt") as ch:
                ch.append(date=self.MONDAY, sport_type="strength_training",
                          title="Morning run rewrite", description="New brief.")
            intervening.append(
                test_db.get_workout(self.MONDAY, "strength_training")["revision_id"]
            )
            strength_write.fill_queued_loads(item)

        with patch.dict(queue_commands.GOES_ON, {strength_write.KIND: rewrite_then_fill}), \
                patch("stamind.strength.planner.fill_loads") as fill:
            _, tap_out, _ = run_cli(["bot", "queue", str(queued["id"]), "a3"])
        self.assertIn(strength_write.CLOSED_LINE, " ".join(tap_out.split()))
        fill.assert_not_called()
        self.assertEqual(
            test_db.get_workout(self.MONDAY, "strength_training")["revision_id"], intervening[0],
        )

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

        # Bare "y"/"yes" in unquoted text stays positional instead of turning into `--yes`.
        fake_prompt.confirm.reset_mock()
        with patch.object(runtime, "prompt", fake_prompt), \
                patch("stamind.cli.strength_write.capture_call", return_value=reply):
            code, out, err = run_cli(
                ["strength", "write", "squat", "3x5", "y", "yes", "bench", "4x7"]
            )
        self.assertEqual(code, 0, err)
        fake_prompt.confirm.assert_called_once()
        self.assertIn("Okay, I left Monday's session as it is.", out)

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
        self.assertEqual(fake_prompt.choose.call_args.kwargs["default"], "no")
        self.assertEqual(seen_models, ["think/model"])
        self.assertIn("Picked loads for Monday's gym session: wall ball 9 kg.", out)
        updated = test_db.get_workout(self.MONDAY, "strength_training")
        self.assertEqual(updated["prescribed_sets"][0]["load_kg"], 9.0)

    def test_unit_cue_and_optional_are_saved(self):
        started_from(self, "terminal")
        self._gym()
        reply = {
            "date": self.MONDAY,
            "exercises": [
                {"exercise": "SQUAT/BODY_WEIGHT_WALL_SQUAT", "sets": 2, "reps_low": 30,
                 "reps_high": 45, "unit": "s", "load_kg": None},
                {"exercise": "CARRY/SUITCASE_CARRY", "sets": 2, "reps_low": 30,
                 "reps_high": 40, "unit": "m", "load_kg": 36, "cue": "2 RIR; tall"},
                {"exercise": "ROW/FACE_PULL", "sets": 2, "reps_low": 12, "reps_high": 15,
                 "load_kg": 20, "optional": True},
            ],
            "unknown": [], "incomplete": [], "notes": None,
        }
        out, _ = self._run_write(reply, extra_args=("-y",))
        self.assertIn("Done.", out)
        saved = test_db.get_workout(self.MONDAY, "strength_training")
        rows = saved["prescribed_sets"]
        self.assertEqual([r["unit"] for r in rows], ["s", "m", None])
        self.assertEqual(rows[1]["cue"], "2 RIR; tall")
        self.assertEqual([r["optional"] for r in rows], [0, 0, 1])
        self.assertIn("2×30–45s", saved["description"])
        self.assertIn("2×30–40m/side @ 36 kg — 2 RIR; tall", saved["description"])
        self.assertIn("(optional)", saved["description"])

    def test_read_back_and_fill_loads_keep_unit_cue_and_optional(self):
        started_from(self, "chat")
        self._gym()
        reply = {
            "date": self.MONDAY,
            "exercises": [
                {"exercise": "CARRY/SUITCASE_CARRY", "sets": 2, "reps_low": 30,
                 "reps_high": 40, "unit": "m", "load_kg": None,
                 "cue": "1–2 RIR; tall", "optional": True},
            ],
            "unknown": [], "incomplete": [], "notes": None,
        }
        out, _ = self._run_write(reply)
        [queued] = queue_lines(out)
        self.assertIn("2×30–40m/side (optional) — 1–2 RIR; tall", queued["text"])
        with patch("stamind.strength.planner.fill_loads",
                   return_value={"CARRY/SUITCASE_CARRY": 32.0}):
            code, out2, err2 = run_cli(["bot", "queue", str(queued["id"]), "a3"])
        self.assertEqual(code, 0, err2)
        self.assertIn("Picked loads for Monday's gym session: suitcase carry 32 kg.", out2)
        saved = test_db.get_workout(self.MONDAY, "strength_training")
        row = saved["prescribed_sets"][0]
        self.assertEqual((row["unit"], row["cue"], row["optional"], row["load_kg"]),
                         ("m", "1–2 RIR; tall", 1, 32.0))
        self.assertIn("2×30–40m/side @ 32 kg (optional) — 1–2 RIR; tall", saved["description"])

    def test_date_flag_overrides_model_date_and_invalid_model_date(self):
        started_from(self, "chat")
        self._gym(self.MONDAY)
        self._gym(self.THURSDAY, title="Thursday Lower Strength")
        for model_date in (self.MONDAY, "someday", None):
            with self.subTest(model_date=model_date):
                clear_all_tables(test_db)
                self._gym(self.MONDAY)
                self._gym(self.THURSDAY, title="Thursday Lower Strength")
                reply = {
                    "date": model_date,
                    "exercises": [{"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5,
                                   "reps_high": 5, "load_kg": 140}],
                    "unknown": [], "incomplete": [], "notes": None,
                }
                out, _ = self._run_write(reply, extra_args=("-d", self.THURSDAY))
                [queued] = queue_lines(out)
                self.assertIn("Thursday's gym session, as you wrote it:", queued["text"])
                self.assertIn("Thursday Lower Strength", queued["text"])
                stored = test_db.get_queue_item(queued["id"])
                self.assertEqual(stored["payload"]["date"], self.THURSDAY)

    def test_date_flag_still_refuses_past_missing_and_completed_days(self):
        reply = {
            "date": self.MONDAY,
            "exercises": [{"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5,
                           "reps_high": 5, "load_kg": 140}],
            "unknown": [], "incomplete": [], "notes": None,
        }
        # Past date
        started_from(self, "terminal")
        self._gym(self.MONDAY)
        out, _ = self._run_write(reply, extra_args=("-d", "2026-12-06"))
        self.assertIn("before today", out)

        # Day with no gym session
        started_from(self, "chat")
        out, _ = self._run_write(reply, extra_args=("-d", self.THURSDAY))
        [item] = queue_lines(out)
        self.assertIn("Thursday has no gym session", item["text"])
        self.assertEqual(test_db.get_queue_item(item["id"])["payload"]["date"], self.THURSDAY)

        # Already completed session
        clear_all_tables(test_db)
        self._gym(self.MONDAY)
        self._save_activity("done-mon", self.MONDAY, start="07:00:00")
        out, _ = self._run_write(reply, extra_args=("-d", self.MONDAY))
        [item] = queue_lines(out)
        self.assertIn("Monday's gym session is already done", item["text"])

    def test_date_flag_keeps_bare_d_and_date_words_in_unquoted_text(self):
        started_from(self, "terminal")
        self._gym(self.MONDAY)
        reply = {
            "date": self.MONDAY,
            "exercises": [{"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5,
                           "reps_high": 5, "load_kg": 140}],
        }
        fake_prompt = MagicMock()
        fake_prompt.confirm.return_value = False
        with patch.object(runtime, "prompt", fake_prompt), \
                patch("stamind.cli.strength_write.capture_call", return_value=reply) as called:
            code, out, err = run_cli(
                ["strength", "write", "squat", "3x5", "d", "date", "bench", "4x7"]
            )
        self.assertEqual(code, 0, err)
        self.assertIn("Okay, I left Monday's session as it is.", out)
        self.assertEqual(called.call_args.args[1], "squat 3x5 d date bench 4x7")


class GymImportActionTest(unittest.TestCase):
    """`logger.import_action` validation (DESIGN_gym_import.md §4.2)."""

    def test_valid_payload_returns_strength_write_argv_with_trimmed_text(self):
        from stamind.strength import logger
        payload = json.dumps({
            logger.IMPORT_REQUEST: {
                "d": "2026-12-12",
                "text": "  - Belt squat 3x5 @ 140\n- Bench press 4x7 @ 65  \n",
            }
        })
        self.assertEqual(
            logger.import_action(payload),
            ["strength", "write", "-d", "2026-12-12", "--",
             "- Belt squat 3x5 @ 140\n- Bench press 4x7 @ 65"],
        )

    def test_other_messages_and_non_json_return_none(self):
        from stamind.strength import logger
        others = [
            json.dumps({"v": 2, "r": 1, "d": "2026-12-12", "st": "18:00", "en": "19:00", "x": []}),
            json.dumps({"calendar_day": "2026-12-12"}),
            json.dumps({"calendar_signal": {"op": "rm", "date": "2026-12-12", "metric": "sauna"}}),
            json.dumps({"gym_import": {"d": "2026-12-12", "text": "x"}, "extra": 1}),
            json.dumps(["gym_import"]),
            "not json at all",
            "",
        ]
        for raw in others:
            with self.subTest(raw=raw):
                self.assertIsNone(logger.import_action(raw))

    def test_malformed_import_payloads_raise_value_error(self):
        from stamind.strength import logger
        bad_bodies = [
            "not a dict",
            [],
            None,
            {"text": "squat 3x5"},
            {"d": "2026-02-30", "text": "squat 3x5"},
            {"d": "tomorrow", "text": "squat 3x5"},
            {"d": 20261212, "text": "squat 3x5"},
            {"d": "2026-12-12"},
            {"d": "2026-12-12", "text": ""},
            {"d": "2026-12-12", "text": "   \n\t "},
            {"d": "2026-12-12", "text": 42},
            {"d": "2026-12-12", "text": "squat 3x5\x00bench 4x6"},
        ]
        for body in bad_bodies:
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    logger.import_action(json.dumps({logger.IMPORT_REQUEST: body}))


if __name__ == "__main__":
    unittest.main()
