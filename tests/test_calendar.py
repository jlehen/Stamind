"""The calendar: its list of days, the page's snapshot, and `sm calendar`
(DESIGN_calendar_miniapp.md §4, §5, §7).

The week is the design's. It is Friday 25 September 2026. One plan ends on 30 September
and the next starts on 1 October. Tuesday's run was cut short but counts as done, Wednesday
holds a run that was done and a gym session that was missed, Saturday's run was skipped,
and on Sunday a two-hour hike nothing planned sits beside the planned run, with a ten-minute
walk too small to mention.
"""
import hashlib
import json
import os
import re
import unittest
from datetime import datetime
from unittest.mock import patch

from tests import test_db_path
from tests.helpers import clear_all_tables, pin_clock, rebind_test_db, run_cli, save_workout

from stamind import calendar_days, signals
from stamind.analytics.adherence import DURATION, LOAD, Gap, off_plan_gaps
from stamind.cli.render import calendar_grid
from stamind.cli.render import calendar_files, calendar_page, plan_page
from stamind.cli.render.session_lines import simple_gap_words
from stamind.config import config
from stamind.db import Database

TEST_DB_PATH = test_db_path("test_calendar.db")
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = "2026-09-25"
AT = datetime(2026, 9, 25, 7, 2)


def _activity(activity_id, day, kind, minutes, tss, name, rpe=4):
    test_db.save_completed_activity(
        activity_id=activity_id, date=day, start_time=f"{day} 08:00:00",
        activity_name=name, activity_type=kind, duration_sec=minutes * 60.0,
        distance_km=5.0, elevation_gain_m=10.0, avg_hr=140, max_hr=160, rpe=rpe, tss=tss,
    )


def _plan(title, target, meso_name, start, end):
    goal_id = test_db.add_objective(title=title, target_date=target, sport_type="running")
    test_db.save_macrocycle(
        objective_id=goal_id, strategy="s", goals_hash=title, constraints_hash="c",
        mesocycles=[{"name": meso_name, "start_date": start, "end_date": end, "focus": "f"}],
    )


def the_week():
    """The design's week, written into the test database."""
    _plan("Autumn 10k", "2026-09-30", "Build", "2026-09-01", "2026-09-30")
    _plan("Sylvesterlauf", "2026-12-13", "Aerobic base", "2026-10-01", "2026-10-18")
    save_workout(test_db, date="2026-09-19", sport_type="running", title="Tempo run",
                 duration_minutes=45, tss=50)
    save_workout(test_db, date="2026-09-20", sport_type="running", title="Long run",
                 duration_minutes=120, tss=90)
    save_workout(test_db, date="2026-09-22", sport_type="running", title="Easy run",
                 description="Easy run in zone 2.", duration_minutes=50, tss=40)
    save_workout(test_db, date="2026-09-23", sport_type="running", title="Easy run",
                 duration_minutes=40, tss=30)
    save_workout(test_db, date="2026-09-23", sport_type="strength_training",
                 title="Gym: lower body", duration_minutes=60, tss=40)
    save_workout(test_db, date="2026-09-25", sport_type="cycling", title="Hills",
                 duration_minutes=90, tss=80)
    save_workout(test_db, date="2026-09-27", sport_type="rest", title="Rest")
    _activity("a22", "2026-09-22", "running", 32, 25.0, "Tuesday Run")
    _activity("a23", "2026-09-23", "running", 40, 30.0, "Wednesday Run")
    _activity("a20run", "2026-09-20", "running", 120, 90.0, "Long Run")
    _activity("a20hike", "2026-09-20", "hiking", 120, 80.0, "Hike")
    _activity("a20walk", "2026-09-20", "walking", 10, 3.0, "Walk to the shops")
    test_db.add_constraint("Wedding", "2026-09-26", "2026-09-27",
                           description="Away, no training")
    test_db.upsert_daily_signal_by_event("ev1", "2026-09-22", "alcohol", 2.0,
                                         "Two drinks the evening before")


class CalendarTestCase(unittest.TestCase):

    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        pin_clock(self, TODAY)
        coach_cfg = dict(config.data.get("coach") or {})
        coach_cfg["minor_activity_load_threshold"] = 25.0
        cfg_patch = patch.dict(config.data, {"coach": coach_cfg})
        cfg_patch.start()
        self.addCleanup(cfg_patch.stop)
        the_week()

    def gather(self, start="2026-09-19", end="2026-09-27"):
        return calendar_days.gather(test_db, start, end, TODAY)


class DaysTest(CalendarTestCase):
    """The list of days on a fixed week (§4)."""

    def test_every_date_gets_a_day_in_order(self):
        cal = self.gather()
        self.assertEqual([d.date for d in cal.days][0], "2026-09-19")
        self.assertEqual(len(cal.days), 9)

    def test_a_day_with_two_sessions_keeps_both_grades(self):
        day = {d.date: d for d in self.gather().days}["2026-09-23"]
        statuses = sorted(r["status"] for r in day.results)
        self.assertEqual(statuses, ["done", "missed"])

    def test_an_unplanned_activity_carries_its_kind_and_a_minor_one_is_not_shown(self):
        day = {d.date: d for d in self.gather().days}["2026-09-20"]
        kinds = {act["activity_id"]: kind for act, kind in day.unplanned}
        self.assertEqual(kinds, {"a20hike": "unplanned", "a20walk": "minor"})
        self.assertEqual([a["activity_id"] for a in day.worth_showing()], ["a20hike"])

    def test_light_unplanned_from_load_ten_shows_while_staying_minor(self):
        _activity("a20run_light", "2026-09-20", "running", 11, 12.1, "Short run", rpe=3)
        _activity("a20swim_edge", "2026-09-20", "lap_swimming", 25, 10.0, "Edge swim", rpe=None)
        _activity("a20rpe_only", "2026-09-20", "hiking", 30, None, "Hill walk", rpe=3)
        _activity("a20warmup", "2026-09-20", "indoor_cardio", 12, 9.9, "Warm-up", rpe=1)
        day = {d.date: d for d in self.gather().days}["2026-09-20"]
        kinds = {act["activity_id"]: kind for act, kind in day.unplanned}
        self.assertEqual(kinds, {
            "a20hike": "unplanned",
            "a20walk": "minor",
            "a20run_light": "minor",
            "a20swim_edge": "minor",
            "a20rpe_only": "minor",
            "a20warmup": "minor",
        })
        self.assertEqual([a["activity_id"] for a in day.worth_showing()],
                         ["a20hike", "a20run_light", "a20swim_edge", "a20rpe_only"])
        self.assertTrue(day.has_unplanned_training())

        # A day holding only light (< 25) activities shows them without counting as training.
        _activity("a24light", "2026-09-24", "walking", 75, 12.8, "Long walk", rpe=1)
        thu = {d.date: d for d in self.gather().days}["2026-09-24"]
        self.assertEqual([a["activity_id"] for a in thu.worth_showing()], ["a24light"])
        self.assertFalse(thu.has_unplanned_training())

        # An off-plan day (outside mesocycles) with a light activity shows it without Rest day.
        _activity("a29off", "2026-08-29", "cycling", 35, 14.0, "Off-plan spin", rpe=None)
        off_cal = calendar_days.gather(test_db, "2026-08-29", "2026-08-29", TODAY)
        off_day = off_cal.days[0]
        self.assertEqual([a["activity_id"] for a in off_day.worth_showing()], ["a29off"])
        self.assertFalse(off_day.has_unplanned_training())
        self.assertEqual(calendar_page.day_marks(off_day, TODAY)["u"], ["🚴"])
        self.assertEqual([c["w"] for c in calendar_files.cards(off_cal, off_day)], ["Extra"])
        self.assertEqual(calendar_files.ahead(off_cal, off_day), [])

        # A configured adherence threshold below 10 still keeps non-minor activities visible.
        _activity("a24tiny", "2026-09-24", "indoor_cardio", 10, 7.0, "Cardio", rpe=1)
        coach_cfg = dict(config.data.get("coach") or {})
        coach_cfg["minor_activity_load_threshold"] = 5.0
        with patch.dict(config.data, {"coach": coach_cfg}):
            thu_low = {d.date: d for d in self.gather().days}["2026-09-24"]
        self.assertEqual([a["activity_id"] for a in thu_low.worth_showing()],
                         ["a24light", "a24tiny"])
        self.assertTrue(thu_low.has_unplanned_training())

    def test_constraints_and_signals_land_on_the_days_they_cover(self):
        days = {d.date: d for d in self.gather().days}
        self.assertEqual([c["title"] for c in days["2026-09-26"].constraints], ["Wedding"])
        self.assertEqual([c["title"] for c in days["2026-09-27"].constraints], ["Wedding"])
        self.assertEqual(days["2026-09-25"].constraints, [])
        self.assertEqual([s["metric"] for s in days["2026-09-22"].signals], ["alcohol"])

    def test_two_plans_back_to_back_give_one_list_of_mesocycles(self):
        cal = self.gather("2026-09-19", "2026-10-06")
        self.assertEqual([m["name"] for m in cal.mesocycles], ["Build", "Aerobic base"])

    def test_the_goals_and_the_end_of_the_schedule(self):
        cal = self.gather()
        self.assertEqual([g["title"] for g in cal.goals], ["Autumn 10k", "Sylvesterlauf"])
        self.assertEqual(cal.schedule_end, "2026-09-27")
        self.assertEqual(calendar_days.next_goal(cal.goals, TODAY)["title"], "Autumn 10k")


class LabelTest(unittest.TestCase):
    """What a cell writes under its icon (§3.1)."""

    def test_the_short_name_wins(self):
        run = {"sport_type": "running", "short_name": "Hills", "duration_minutes": 90}
        self.assertEqual(calendar_page.session_label([run]), "Hills")

    def test_without_one_the_planned_length(self):
        self.assertEqual(calendar_page.session_label(
            [{"sport_type": "running", "duration_minutes": 90}]), "90′")
        self.assertEqual(calendar_page.session_label(
            [{"sport_type": "cycling", "duration_minutes": 150}]), "2h30")
        self.assertEqual(calendar_page.session_label(
            [{"sport_type": "cycling", "duration_minutes": 120}]), "2h")

    def test_rest_two_sessions_and_nothing_have_no_label(self):
        self.assertIsNone(calendar_page.session_label([{"sport_type": "rest"}]))
        self.assertIsNone(calendar_page.session_label([{"sport_type": "running"}]))
        two = [{"sport_type": "running", "short_name": "Easy"},
               {"sport_type": "cycling", "short_name": "Z2"}]
        self.assertIsNone(calendar_page.session_label(two))


class SnapshotTest(CalendarTestCase):
    """What the page is sent (§5)."""

    def snapshot(self):
        start, end = calendar_page.window(TODAY)
        return calendar_page.snapshot(calendar_days.gather(test_db, start, end, TODAY), AT)

    def test_the_window_is_four_weeks_back_and_six_ahead(self):
        self.assertEqual(calendar_page.window(TODAY), ("2026-08-28", "2026-11-06"))

    def test_the_packing_survives_a_round_trip(self):
        payload, _sheets = self.snapshot()
        self.assertEqual(calendar_page.unpack(calendar_page.pack(payload)), payload)

    def test_the_url_carries_the_snapshot_after_c(self):
        start, end = calendar_page.window(TODAY)
        url = calendar_page.calendar_url(
            calendar_days.gather(test_db, start, end, TODAY), AT)
        head, packed = url.split("#c=")
        self.assertEqual(head, calendar_page.PAGE_URL)
        payload = calendar_page.unpack(packed)
        self.assertEqual((payload["v"], payload["at"], payload["today"]),
                         (1, "2026-09-25T07:02", TODAY))
        self.assertTrue(payload["goal"].startswith("🏃 Autumn 10k — on "), payload["goal"])
        self.assertEqual([m["n"] for m in payload["meso"]], ["Build", "Aerobic base"])
        self.assertEqual(payload["end"], "2026-09-27")
        self.assertEqual(payload["fit"], ["2026-08-28", "2026-11-06"])
        self.assertIn("sheet", payload["days"]["2026-09-22"])

    def test_the_marks(self):
        days = self.snapshot()[0]["days"]
        self.assertEqual(days["2026-09-22"]["x"], [{"i": "🏃", "l": "50′", "g": "ok"}])
        self.assertEqual(days["2026-09-22"]["s"], ["🍷"])
        self.assertNotIn("s", days["2026-09-25"])
        self.assertEqual(days["2026-09-19"]["x"][0]["g"], "miss")
        self.assertEqual(days["2026-09-25"]["x"], [{"i": "🚴", "l": "90′", "g": "ahead"}])
        self.assertEqual(days["2026-09-27"]["x"], [{"i": "🛌", "g": "ahead"}])
        self.assertEqual(days["2026-09-27"]["c"], 1)

    def test_multiple_and_custom_signals_list_distinct_emojis_and_structured_sig(self):
        test_db.upsert_daily_signal_by_event("ev2", "2026-09-22", "heat", 34.0, "Hot")
        test_db.upsert_daily_signal_by_event("ev3", "2026-09-22", "drugs", None, "ibuprofen")
        test_db.upsert_daily_signal_by_event("ev4", "2026-09-22", "altitude", 0.0, "sea level")
        payload, sheets = self.snapshot()
        # Ordered by metric ASC: alcohol, altitude, drugs, heat -> distinct emojis keep first.
        self.assertEqual(payload["days"]["2026-09-22"]["s"], ["🍷", "📌", "🥵"])
        self.assertEqual(payload["days"]["2026-09-22"]["sig"], [
            {"m": "alcohol", "v": 2, "t": "Two drinks the evening before"},
            {"m": "altitude", "v": 0, "t": "sea level"},
            {"m": "drugs", "t": "ibuprofen"},
            {"m": "heat", "v": 34, "t": "Hot"},
        ])
        self.assertNotIn("Signals and constraints", dict(sheets["2026-09-22"]))
        self.assertNotIn("Constraints", dict(sheets["2026-09-22"]))
        # Month files carry the same structured `sig` and emit `"Constraints"` alone.
        cal = self.gather("2026-09-01", "2026-09-30")
        days = calendar_files.month_files(cal)["calendar/2026-09"]["days"]
        self.assertEqual(days["2026-09-22"]["sig"], payload["days"]["2026-09-22"]["sig"])
        self.assertEqual(dict(days["2026-09-26"]["sheet"])["Constraints"],
                         ["Wedding — Away, no training"])

    def test_month_files_attaches_llm_export_only_on_today_and_future_prescribed_gym(self):
        rows = [{"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
                 "load_kg": 140.0}]
        # Past gym day with prescribed sets, today with prescribed sets, future with/without.
        save_workout(test_db, "2026-09-21", "strength_training", "Past gym",
                     description="[Past gym]\nPast.", prescribed_sets=rows)
        save_workout(test_db, TODAY, "strength_training", "Today gym",
                     description="[Today gym]\nHeavy day.",
                     original_description="[Today gym]\nInitial.", prescribed_sets=rows)
        save_workout(test_db, "2026-09-26", "running", "Easy run", description="Zone 2.")
        save_workout(test_db, "2026-09-28", "strength_training", "Future gym",
                     description="[Future gym]\nHinge day.", prescribed_sets=rows)
        save_workout(test_db, "2026-09-29", "strength_training", "No sets gym",
                     description="Brief only.")
        today_w = test_db.get_workout(TODAY, "strength_training")
        future_w = test_db.get_workout("2026-09-28", "strength_training")
        # Revising today's gym separates revision_id from lineage id so r is genuinely checked.
        self.assertNotEqual(today_w["revision_id"], today_w["id"])
        cal = self.gather("2026-09-01", "2026-09-30")
        days = calendar_files.month_files(cal)["calendar/2026-09"]["days"]
        self.assertNotIn("llm", days["2026-09-21"])
        self.assertNotIn("llm", days["2026-09-26"])  # non-strength future day
        self.assertNotIn("llm", days["2026-09-29"])  # strength without prescribed_sets
        self.assertEqual(days[TODAY]["llm"]["r"], today_w["revision_id"])
        self.assertIn("- Squat: belt squat — 3×4–6 @ 140 kg", days[TODAY]["llm"]["text"])
        self.assertNotIn("## Injuries & preferences", days[TODAY]["llm"]["text"])
        self.assertEqual(days["2026-09-28"]["llm"]["r"], future_w["revision_id"])
        self.assertIn("Future gym", days["2026-09-28"]["llm"]["text"])

    def test_month_files_attaches_gym_session_only_on_unlogged_upcoming_gym(self):
        rows = [{"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
                 "load_kg": 140.0}]
        save_workout(test_db, "2026-09-21", "strength_training", "Past gym",
                     description="[Past gym]\nPast.", prescribed_sets=rows)
        save_workout(test_db, TODAY, "strength_training", "Today gym",
                     description="[Today gym]\nHeavy day.",
                     original_description="[Today gym]\nInitial.", prescribed_sets=rows)
        save_workout(test_db, "2026-09-26", "running", "Easy run", description="Zone 2.")
        save_workout(test_db, "2026-09-28", "strength_training", "Future gym",
                     description="[Future gym]\nHinge day.", prescribed_sets=rows)
        save_workout(test_db, "2026-09-29", "strength_training", "No sets gym",
                     description="Brief only.")
        today_w = test_db.get_workout(TODAY, "strength_training")
        future_w = test_db.get_workout("2026-09-28", "strength_training")

        days = calendar_files.month_files(self.gather("2026-09-01", "2026-09-30"))[
            "calendar/2026-09"
        ]["days"]
        self.assertNotIn("gym_session", days["2026-09-21"])  # past gym day
        self.assertNotIn("gym_session", days["2026-09-26"])  # non-strength future day
        self.assertNotIn("gym_session", days["2026-09-29"])  # strength without prescribed_sets
        self.assertEqual(days[TODAY]["gym_session"]["v"], 2)
        self.assertEqual(days[TODAY]["gym_session"]["r"], today_w["revision_id"])
        self.assertEqual(days[TODAY]["gym_session"]["d"], TODAY)
        self.assertEqual(days[TODAY]["gym_session"]["t"], "Today gym")
        self.assertEqual(days[TODAY]["gym_session"]["x"],
                         [{"n": "SQUAT/BELT_SQUAT", "s": 3, "lo": 4, "hi": 6, "kg": 140.0}])
        self.assertEqual(days["2026-09-28"]["gym_session"]["r"], future_w["revision_id"])
        self.assertEqual(days["2026-09-28"]["gym_session"]["d"], "2026-09-28")

        # A watch-only strength activity on today (no gym log) still keeps `gym_session`.
        _activity("garmin-today-gym", TODAY, "strength_training", 45, 35.0, "Strength")
        days_watch = calendar_files.month_files(self.gather("2026-09-01", "2026-09-30"))[
            "calendar/2026-09"
        ]["days"]
        self.assertNotIn("gym", days_watch[TODAY])
        self.assertEqual(days_watch[TODAY]["gym_session"]["r"], today_w["revision_id"])

        # Once today has a matching gym log, `gym` takes over and `gym_session` is omitted.
        log = {"v": 2, "r": today_w["revision_id"], "d": TODAY, "st": "18:00", "en": "18:45",
               "x": [{"n": "SQUAT/BELT_SQUAT", "p": 1, "sets": [[5, 140, 40]]}]}
        test_db.store_exercise_sets("garmin-today-gym", [], AT.astimezone())
        test_db.save_gym_log("garmin-today-gym", today_w["revision_id"], json.dumps(log))
        days_logged = calendar_files.month_files(self.gather("2026-09-01", "2026-09-30"))[
            "calendar/2026-09"
        ]["days"]
        self.assertIn("gym", days_logged[TODAY])
        self.assertNotIn("gym_session", days_logged[TODAY])

        # A log against another revision leaves `gym` absent and restores `gym_session`.
        test_db.save_gym_log("garmin-today-gym", today_w["revision_id"] + 1,
                             json.dumps({**log, "r": today_w["revision_id"] + 1}))
        days_stale = calendar_files.month_files(self.gather("2026-09-01", "2026-09-30"))[
            "calendar/2026-09"
        ]["days"]
        self.assertNotIn("gym", days_stale[TODAY])
        self.assertEqual(days_stale[TODAY]["gym_session"]["r"], today_w["revision_id"])

        # Non-canonical sport spelling matches; removed workouts are skipped.
        self.assertIsNone(calendar_files.gym_session([
            {"sport_type": "strength_training", "removed": True, "prescribed_sets": rows},
        ]))
        aliased = calendar_files.gym_session([{
            "sport_type": "strength", "revision_id": 99, "date": "2026-09-30",
            "title": "Strength alias", "description": "", "prescribed_sets": rows,
        }])
        self.assertEqual(aliased["r"], 99)
        self.assertEqual(aliased["d"], "2026-09-30")

    def test_signal_without_note_omits_generated_title_in_structured_sig(self):
        test_db.upsert_daily_signal_by_event("ev5", "2026-09-24", "alcohol", 1.5, "🍷 Alcohol: 1.5")
        test_db.upsert_daily_signal_by_event("ev6", "2026-09-24", "illness", None, "🤒 Illness")
        payload, _sheets = self.snapshot()
        self.assertEqual(payload["days"]["2026-09-24"]["sig"], [
            {"m": "alcohol", "v": 1.5},
            {"m": "illness"},
        ])

    def test_header_carries_sig_in_known_metrics_order(self):
        test_db.upsert_daily_signal_by_event("ev-z", "2026-09-22", "sauna", None, "hot")
        test_db.upsert_daily_signal_by_event("ev-a", "2026-09-22", "caffeine", 200.0, "late")
        coach_cfg = dict(config.data.get("coach") or {})
        coach_cfg["signal_metrics"] = {"altitude": "meters"}
        with patch.dict(config.data, {"coach": coach_cfg}):
            payload, _sheets = self.snapshot()
        expected = list(signals.DEFAULT_SIGNAL_METRICS.keys()) + ["altitude", "caffeine", "sauna"]
        self.assertEqual(payload["sig"], expected)

    def test_two_sessions_show_two_icons_and_no_label(self):
        marks = self.snapshot()[0]["days"]["2026-09-23"]["x"]
        self.assertEqual(sorted((m["i"], m["g"]) for m in marks),
                         [("🏃", "ok"), ("🏋️", "miss")])
        self.assertTrue(all("l" not in m for m in marks))

    def test_an_unplanned_hike_is_faded_and_the_walk_is_nowhere(self):
        self.assertEqual(self.snapshot()[0]["days"]["2026-09-20"]["u"], ["🥾"])

    def test_light_unplanned_activities_appear_on_grid_sheet_and_terminal(self):
        _activity("a25run", TODAY, "running", 11, 12.1, "Zurich Running", rpe=3)
        _activity("a25swim", TODAY, "lap_swimming", 37, 24.6, "Pool Swim", rpe=None)
        _activity("a25warm", TODAY, "indoor_cardio", 12, 5.4, "Warm-up", rpe=1)
        # Past completed day with two light unplanned activities fits under one "+" beside ✓.
        _activity("a22bike", "2026-09-22", "cycling", 40, 20.0, "Easy Spin", rpe=None)
        _activity("a22swim", "2026-09-22", "lap_swimming", 30, 15.0, "Swim", rpe=None)
        # Empty day with only a warm-up proves exclusion in terminal grid (not clipping).
        _activity("a24warm", "2026-09-24", "indoor_cardio", 12, 5.4, "Warm-up", rpe=1)

        payload, sheets = self.snapshot()
        self.assertEqual(payload["days"][TODAY]["u"], ["🏃", "🏊"])
        done = dict(sheets[TODAY])["Done"]
        self.assertEqual(done, [
            "➕ 🏃 Zurich Running — 11 min, not on the plan",
            "➕ 🏊 Pool Swim — 37 min, not on the plan",
        ])
        days = {d.date: d for d in self.gather().days}
        self.assertEqual(calendar_grid.cell_lines(days[TODAY], TODAY)[1], " 🚴 +🏃🏊  ")
        self.assertEqual(calendar_grid.cell_lines(days["2026-09-22"], TODAY)[1], " 🏃 ✓ +🚴🏊")
        self.assertEqual(calendar_grid.cell_lines(days["2026-09-24"], TODAY)[1].strip(), "")

    def test_the_sheet_is_built_from_the_chat_lines(self):
        payload, sheets = self.snapshot()
        sheet = dict((h, lines) for h, lines in sheets["2026-09-22"])
        # The session line only: the description stays in the chat (§5).
        self.assertEqual(sheet["Planned"], ["🏃 2026-09-22 Tue: Easy run — 50 min"])
        self.assertEqual(sheet["Done"], ["✅ 🏃 Easy run — 50 min (you did 32 min)"])
        self.assertEqual(payload["days"]["2026-09-22"]["sig"],
                         [{"m": "alcohol", "v": 2, "t": "Two drinks the evening before"}])
        self.assertEqual(dict(sheets["2026-09-26"])["Constraints"],
                         ["Wedding — Away, no training"])

    def test_a_day_ahead_has_no_done_part_and_an_empty_scheduled_day_says_rest(self):
        sheets = self.snapshot()[1]
        self.assertEqual([h for h, _ in sheets["2026-09-25"]], ["Planned"])
        self.assertEqual(sheets["2026-09-24"], [["Planned", ["Rest day — enjoy it 🎉"]]])
        self.assertNotIn("2026-10-20", sheets)

    def test_the_page_constants_match_python(self):
        with open(os.path.join(REPO, "miniapp", "calendar_logic.js"), encoding="utf-8") as handle:
            js = handle.read()
        self.assertIn(f'DAY_REQUEST = "{calendar_page.DAY_REQUEST}"', js)
        self.assertIn(f'SIGNAL_REQUEST = "{calendar_page.SIGNAL_REQUEST}"', js)
        self.assertIn(f"MAX_SIGNAL_SPAN_DAYS = {calendar_page.MAX_SIGNAL_SPAN_DAYS}", js)
        match = re.search(r"export const SIGNAL_EMOJI = \{([^}]+)\};", js)
        self.assertIsNotNone(match, "SIGNAL_EMOJI missing in calendar_logic.js")
        js_emojis = dict(re.findall(r'(\w+):\s*"([^"]+)"', match.group(1)))
        self.assertEqual(js_emojis, signals.SIGNAL_EMOJI)


class GapColourTest(CalendarTestCase):
    """Monday 21 September: a session off its plan is blue for less and orange for more,
    with the ratio its depth follows, and the Done line says which way it was off (§3.2)."""

    def monday(self, sport, planned_minutes, planned_tss, minutes, tss):
        save_workout(test_db, date="2026-09-21", sport_type=sport, title="Intervals",
                     duration_minutes=planned_minutes, tss=planned_tss)
        test_db.save_completed_activity(
            activity_id="a21", date="2026-09-21", start_time="2026-09-21 08:00:00",
            activity_name="Monday Run", activity_type="running", duration_sec=minutes * 60.0,
            distance_km=5.0, elevation_gain_m=10.0, avg_hr=140, max_hr=160, rpe=None, tss=tss,
        )
        start, end = calendar_page.window(TODAY)
        payload, sheets = calendar_page.snapshot(
            calendar_days.gather(test_db, start, end, TODAY), AT)
        return payload["days"]["2026-09-21"]["x"][0], dict(sheets["2026-09-21"])["Done"]

    def test_cut_short_and_easy_is_blue_with_the_load_ratio(self):
        mark, done = self.monday("running", 60, 60, 25, 20)
        self.assertEqual((mark["g"], mark["r"]), ("less", 0.33))
        self.assertEqual(done, ["✅ 🏃 Intervals — 60 min "
                                "(you did 25 min, shorter and easier than planned)"])

    def test_longer_but_easier_follows_the_load(self):
        mark, done = self.monday("running", 60, 60, 100, 30)
        self.assertEqual((mark["g"], mark["r"]), ("less", 0.5))
        self.assertIn("(you did 100 min, longer but easier than planned)", done[0])

    def test_a_session_on_its_plan_carries_no_ratio(self):
        mark, done = self.monday("running", 60, 60, 60, 60)
        self.assertEqual(mark, {"i": "🏃", "l": "60′", "g": "ok"})
        self.assertEqual(done, ["✅ 🏃 Intervals — 60 min (you did 60 min)"])

    def test_a_rest_day_trained_through_is_full_orange(self):
        mark, _done = self.monday("rest", None, None, 60, 50)
        self.assertEqual(mark, {"i": "🛌", "g": "more"})

    def test_an_rpe_load_is_held_against_the_plans_rpe(self):
        # 1 September: 55 minutes planned at RPE 5 (TSS 22), done in 51 at RPE 6. On the RPE
        # scale that is 51 against 46, not 51 against 22.
        gym = {"sport_type": "strength_training", "duration_minutes": 55, "tss": 22, "rpe": 5}
        done = {"duration_sec": 51 * 60.0, "tss": None, "rpe": 6}
        self.assertEqual(off_plan_gaps(gym, done), [])
        # 17 September: 30 minutes at RPE 5 planned, 53 at RPE 7 done, is more either way.
        gym = {"sport_type": "strength_training", "duration_minutes": 30, "tss": 20, "rpe": 5}
        done = {"duration_sec": 53 * 60.0, "tss": None, "rpe": 7}
        self.assertEqual([g.measure for g in off_plan_gaps(gym, done)], [DURATION, LOAD])

    def test_heart_rate_alone_does_not_measure_a_gym_session(self):
        # 21 September before its RPE: 56 of 60 minutes, heart rate reading 13 against 26.
        done = {"duration_sec": 56 * 60.0, "tss": 13.0, "rpe": None, "zone1_sec": 56 * 60.0}
        gym = {"sport_type": "strength_training", "duration_minutes": 60, "tss": 26, "rpe": 5}
        self.assertEqual(off_plan_gaps(gym, done), [])
        # A run keeps its heart-rate load.
        run = dict(gym, sport_type="running")
        self.assertEqual([g.measure for g in off_plan_gaps(run, done)], [LOAD])

    def test_the_words_for_each_way_off(self):
        def gap(measure, ratio):
            return Gap(measure, 100.0, 100.0 * ratio, 0.2)
        self.assertEqual(simple_gap_words([gap(DURATION, 0.5)]), "shorter than planned")
        self.assertEqual(simple_gap_words([gap(LOAD, 1.6)]), "harder than planned")
        self.assertEqual(simple_gap_words([gap(DURATION, 0.5), gap(LOAD, 1.6)]),
                         "shorter but harder than planned")
        self.assertEqual(simple_gap_words([gap(DURATION, 1.5), gap(LOAD, 1.6)]),
                         "longer and harder than planned")


class PlanPageTest(CalendarTestCase):
    """The "Goals & plan" page's snapshot, built from the calendar's list of days (§3.7)."""

    def payload(self, packed_url):
        head, packed = packed_url.split("#c=")
        self.assertEqual(head, plan_page.PAGE_URL)
        return calendar_page.unpack(packed)

    def cal(self):
        start, end = calendar_page.window(TODAY)
        return calendar_days.gather(test_db, start, end, TODAY)

    def test_mesocycles_and_goals_in_companion_words(self):
        snap = plan_page.snapshot(self.cal(), AT)
        self.assertTrue(all("p" not in m for m in snap["meso"]))
        payload = self.payload(plan_page.plan_url(self.cal(), AT))
        self.assertEqual([m["n"] for m in payload["meso"]], ["Build", "Aerobic base"])
        self.assertNotIn("m", payload["meso"][0])
        self.assertNotIn("p", payload["meso"][0])
        self.assertTrue(payload["goals"][0]["t"].startswith("🏃 Autumn 10k — on "))
        self.assertNotIn("k", payload["goals"][0])

    def test_a_summary_a_description_and_a_completed_goal(self):
        goal = test_db.add_objective(title="Spring half", target_date="2026-09-06",
                                     sport_type="running", description="Sub 1:50.")
        test_db.save_macrocycle(
            objective_id=goal, strategy="s", goals_hash="h", constraints_hash="c",
            mesocycles=[{"name": "Spring", "start_date": "2026-08-20",
                         "end_date": "2026-09-06", "focus": "f",
                         "summary": "Sharpen for the half."}],
        )
        payload = self.payload(plan_page.plan_url(self.cal(), AT))
        spring = [m for m in payload["meso"] if m["n"] == "Spring"][0]
        self.assertEqual(spring["m"], "Sharpen for the half.")
        self.assertNotIn("p", spring)
        half = [g for g in payload["goals"] if "Spring half" in g["t"]][0]
        self.assertEqual((half["x"], half["k"]), ("Sub 1:50.", 1))

    def test_past_the_budget_the_words_go_and_the_timeline_stays(self):
        test_db.add_objective(title="Long words", target_date="2026-11-20",
                              sport_type="running", description=os.urandom(3000).hex())
        with patch.object(plan_page, "BUDGET_BYTES", 1500):
            payload = self.payload(plan_page.plan_url(self.cal(), AT))
        self.assertTrue(all("x" not in g for g in payload["goals"]))
        self.assertIn("Long words", " ".join(g["t"] for g in payload["goals"]))


class RequestedDayTest(unittest.TestCase):
    """What "💬 Full day in chat" sends, told apart from the gym logger's log (§6)."""

    def test_the_calendars_message_names_the_day(self):
        self.assertEqual(calendar_page.requested_day('{"calendar_day": "2026-09-26"}'),
                         "2026-09-26")

    def test_anything_else_is_not_a_request(self):
        for data in ('{"v": 1, "d": "2026-09-24", "x": []}',
                     '{"calendar_day": "2026-09-26", "x": 1}',
                     '{"calendar_day": "tomorrow"}',
                     '{"calendar_day": 3}',
                     '["calendar_day"]',
                     "not json"):
            self.assertIsNone(calendar_page.requested_day(data), data)


class SignalActionTest(unittest.TestCase):
    """Validating `calendar_signal` payloads from the Calendar Mini App
    (DESIGN_calendar_signals.md §5.2)."""

    def _msg(self, body):
        return json.dumps({"calendar_signal": body})

    def test_valid_add_and_rm_payloads(self):
        self.assertEqual(
            calendar_page.signal_action(self._msg(
                {"op": "add", "start": "2026-12-10", "metric": "Alcohol"}
            )),
            ["signal", "add", "alcohol", "-d", "2026-12-10"],
        )
        self.assertEqual(
            calendar_page.signal_action(self._msg({
                "op": "add", "start": "2026-12-10", "end": "2026-12-12",
                "metric": "illness", "value": 38.5, "note": "sore throat",
            })),
            ["signal", "add", "illness", "-d", "2026-12-10..2026-12-12",
             "--value=38.5", "--label=sore throat"],
        )
        # Negative value, 0 value, and note starting with `-` stay safe behind `=`.
        self.assertEqual(
            calendar_page.signal_action(self._msg({
                "op": "add", "start": "2026-12-10", "metric": "heat",
                "value": -5, "note": "-2C wind chill",
            })),
            ["signal", "add", "heat", "-d", "2026-12-10",
             "--value=-5", "--label=-2C wind chill"],
        )
        self.assertEqual(
            calendar_page.signal_action(self._msg({
                "op": "add", "start": "2026-12-10", "metric": "alcohol", "value": 0,
            })),
            ["signal", "add", "alcohol", "-d", "2026-12-10", "--value=0"],
        )
        # Exactly 31 days is accepted.
        self.assertEqual(
            calendar_page.signal_action(self._msg({
                "op": "add", "start": "2026-12-01", "end": "2026-12-31", "metric": "travel",
            })),
            ["signal", "add", "travel", "-d", "2026-12-01..2026-12-31"],
        )
        # Remove uses `--metric=...` and `-y`.
        self.assertEqual(
            calendar_page.signal_action(self._msg({
                "op": "rm", "date": "2026-12-10", "metric": "Alcohol",
            })),
            ["signal", "rm", "--metric=alcohol", "-d", "2026-12-10", "-y"],
        )

    def test_non_signal_messages_return_none(self):
        for data in (
            '{"calendar_day": "2026-12-10"}',
            '{"v": 2, "d": "2026-12-10", "x": []}',
            '{"calendar_signal": {}, "extra": 1}',
            '["calendar_signal"]',
            "not json",
        ):
            self.assertIsNone(calendar_page.signal_action(data), data)

    def test_malformed_signal_payloads_raise_value_error(self):
        bad = [
            None,
            "add",
            {"op": "edit", "start": "2026-12-10", "metric": "alcohol"},
            {"op": "add", "metric": "alcohol"},
            {"op": "add", "start": 20261210, "metric": "alcohol"},
            {"op": "add", "start": "tomorrow", "metric": "alcohol"},
            {"op": "add", "start": "2026-12-10", "end": "2026-12-09", "metric": "alcohol"},
            {"op": "add", "start": "2026-12-01", "end": "2027-01-01", "metric": "travel"},
            {"op": "add", "start": "2026-12-10", "end": 123, "metric": "alcohol"},
            {"op": "add", "start": "2026-12-10", "metric": ""},
            {"op": "add", "start": "2026-12-10", "metric": 42},
            {"op": "add", "start": "2026-12-10", "metric": "-flag"},
            {"op": "add", "start": "2026-12-10", "metric": "alcohol", "value": True},
            {"op": "add", "start": "2026-12-10", "metric": "alcohol", "value": "2"},
            {"op": "add", "start": "2026-12-10", "metric": "alcohol", "note": 99},
            {"op": "rm", "date": 123, "metric": "alcohol"},
            {"op": "rm", "date": "bad", "metric": "alcohol"},
            {"op": "rm", "date": "2026-12-10", "metric": "-x"},
        ]
        for body in bad:
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    calendar_page.signal_action(self._msg(body))
        # Non-finite JSON float (NaN / Infinity) raises ValueError too.
        for raw in (
            '{"calendar_signal": {"op": "add", "start": "2026-12-10", "metric": "heat", '
            '"value": NaN}}',
            '{"calendar_signal": {"op": "add", "start": "2026-12-10", "metric": "heat", '
            '"value": Infinity}}',
        ):
            with self.assertRaises(ValueError):
                calendar_page.signal_action(raw)


class BudgetTest(unittest.TestCase):
    """The sheets go in nearest today first, until the next would pass the budget (§5)."""

    def payload(self):
        start, end = calendar_page.window(TODAY)
        return {"v": 1, "today": TODAY, "from": start, "to": end, "days": {}}

    def sheets(self):
        # Text that does not compress, so each sheet costs about the same.
        start, end = calendar_page.window(TODAY)
        return {day: [["Planned", ["".join(hashlib.sha256(f"{day}{i}".encode()).hexdigest()
                                           for i in range(6))]]]
                for day in calendar_page.outward(TODAY, start, end)}

    def test_the_outward_order(self):
        self.assertEqual(calendar_page.outward(TODAY, "2026-09-23", "2026-09-26"),
                         ["2026-09-25", "2026-09-26", "2026-09-24", "2026-09-23"])

    def test_the_budget_keeps_the_sheets_nearest_today(self):
        packed = calendar_page.fit(self.payload(), self.sheets(), budget=4000)
        self.assertLessEqual(len(packed), 4000)
        payload = calendar_page.unpack(packed)
        kept = sorted(day for day, marks in payload["days"].items() if "sheet" in marks)
        first, last = payload["fit"]
        self.assertEqual(kept[0], first)
        self.assertEqual(kept[-1], last)
        self.assertLessEqual(first, TODAY)
        self.assertLessEqual(TODAY, last)
        self.assertLess(len(kept), 20)
        # Outward means balanced: the two sides differ by at most a day.
        before = len([d for d in kept if d < TODAY])
        after = len([d for d in kept if d > TODAY])
        self.assertIn(after - before, (0, 1))

    def test_everything_fits_under_a_big_budget(self):
        payload = calendar_page.unpack(
            calendar_page.fit(self.payload(), self.sheets(), budget=10 ** 6))
        self.assertEqual(payload["fit"], [payload["from"], payload["to"]])
        self.assertEqual(len(payload["days"]), 71)

    def test_not_even_today_fits(self):
        payload = calendar_page.unpack(
            calendar_page.fit(self.payload(), self.sheets(), budget=10))
        self.assertIsNone(payload["fit"])
        self.assertEqual(payload["days"], {})


class CalendarCommandTest(CalendarTestCase):
    """`sm calendar` on a fixed month (§7)."""

    def test_the_month_grid(self):
        code, out, err = run_cli(["calendar", "2026-09-10", "--no-pull"])
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertIn("September 2026", lines[0])
        self.assertIn("Next goal: Autumn 10k (2026-09-30 Wed)", lines[1])
        self.assertTrue(lines[2].startswith(" Mon        Tue"), lines[2])
        self.assertIn("── Build starts Tue 1 Sep", out)
        week = next(i for i, line in enumerate(lines) if line.startswith("             1"))
        self.assertNotIn("──", lines[week])
        # The week of 21 to 27 September: its numbers line, then its sessions.
        numbers = next(line for line in lines if " 21 " in line and " 27" in line)
        body = lines[lines.index(numbers) + 1]
        self.assertIn(" 22 🍷", numbers)
        self.assertIn(" 26 ◆", numbers)
        self.assertIn("🏃 50′ ✓", body)
        self.assertIn("🏃🏋️ ✓✗", body)
        self.assertIn("🚴 90′", body)
        # The week before has ended: its numbers on a line under it, as `progress weeks`
        # gives them (DESIGN_calendar_as_written.md §4). The week under way has none.
        self.assertEqual(lines[lines.index(numbers) - 1], "── running 64%, short")
        self.assertNotIn("──", lines[lines.index(numbers) + 2])
        # Sunday's run gives its label up to the hike nothing planned.
        previous = lines[lines.index(numbers) - 2]
        self.assertTrue(previous.endswith("🏃 ✓ +🥾"), previous)

    def test_it_pulls_the_month_up_to_today(self):
        with patch("stamind.runtime.garmin") as garmin:
            code, _out, err = run_cli(["calendar"])
        self.assertEqual(code, 0, err)
        garmin.ensure_data.assert_called_once_with("2026-09-01", TODAY, force=False)

    def test_a_month_ahead_pulls_nothing(self):
        with patch("stamind.runtime.garmin") as garmin:
            code, out, err = run_cli(["calendar", "2026-10-03"])
        self.assertEqual(code, 0, err)
        garmin.ensure_data.assert_not_called()
        self.assertIn("── Aerobic base starts Thu 1 Oct", out)

    def test_the_cell_is_eleven_columns(self):
        self.assertEqual(calendar_grid.columns(calendar_grid.fit_cell(" 🏋️ Gym ✓")), 11)
        self.assertEqual(calendar_grid.columns("🏃"), 2)
        # Variation-selector emojis at a 1-column remainder drop whole rather than bare.
        self.assertEqual(calendar_grid.fit_cell(" 22 🍷🥵😴🏋️"), " 22 🍷🥵😴 ")
        self.assertEqual(calendar_grid.fit_cell(" 22 🍷🥵😴⛷️"), " 22 🍷🥵😴 ")
        # Truncation never leaves a dangling "+" when the unplanned icon does not fit.
        self.assertEqual(calendar_grid.fit_cell(" 🏃🏋️ ✓✓ +🥾"), " 🏃🏋️ ✓✓   ")
        self.assertEqual(calendar_grid.fit_cell(" 22 🍷🥵😴+🏋️"), " 22 🍷🥵😴 ")

    def test_deload_mark_stays_ahead_of_signals_in_sm_calendar(self):
        day = calendar_days.Day(
            date="2026-09-22", results=[], unplanned=[],
            constraints=[{"title": "Trip"}],
            signals=[{"metric": "alcohol"}, {"metric": "disturbed_sleep"}, {"metric": "travel"}],
            dropped=[], changes=[], changed=False,
        )
        # 4 + 1 (◆) + 2 (🔋) + 4 (🍷😴) = 11: 🔋 stays visible and the 3rd signal yields.
        self.assertEqual(calendar_grid.cell_lines(day, TODAY, deload=True)[0], " 22 ◆🔋🍷😴")


class RecoveryTest(CalendarTestCase):
    """Per-day RHR and HRV on the Calendar Mini App, graded against rolling baselines."""

    def test_get_baselines_includes_closest_prior_and_matches_get_baseline(self):
        self.assertEqual(test_db.get_baselines("2026-09-19", "2026-09-27"), [])
        test_db.save_baseline("2026-09-05", 45.0, 1.4, 60.0, 5.5, 81.0, 4.0)
        test_db.save_baseline("2026-09-10", 46.0, 1.5, 58.0, 6.0, 80.0, 5.0)
        test_db.save_baseline("2026-09-22", 47.0, 1.8, 56.0, 5.0, 79.0, 6.0)
        test_db.save_baseline("2026-09-28", 48.0, 1.9, 54.0, 5.0, 78.0, 6.0)
        rows = test_db.get_baselines("2026-09-19", "2026-09-25")
        self.assertEqual([r["date"] for r in rows], ["2026-09-10", "2026-09-22"])
        # Boundary: a row on start_date anchors itself and excludes older rows.
        on_start = test_db.get_baselines("2026-09-10", "2026-09-25")
        self.assertEqual([r["date"] for r in on_start], ["2026-09-10", "2026-09-22"])
        # When no row exists on or before start_date, only in-window rows return.
        early = test_db.get_baselines("2026-09-01", "2026-09-15")
        self.assertEqual([r["date"] for r in early], ["2026-09-05", "2026-09-10"])
        # Walking `get_baselines` matches `get_baseline(day)` for every date in range.
        idx, active = 0, None
        for day in ("2026-09-19", "2026-09-20", "2026-09-21", "2026-09-22", "2026-09-25"):
            while idx < len(rows) and rows[idx]["date"] <= day:
                active = rows[idx]
                idx += 1
            self.assertEqual(active, test_db.get_baseline(day))

    def test_gather_grades_recovery_and_packs_snapshot_without_changing_sm_calendar(self):
        # Prior baseline anchored before the window, a partial baseline on 23 Sep (HRV
        # baseline absent), and a shifted full baseline on 24 Sep.
        test_db.save_baseline("2026-09-18", 46.24, 1.5, 58.04, 6.0, 80.0, 5.0)
        test_db.save_baseline("2026-09-23", 46.24, 1.5, None, None, 80.0, 5.0)
        test_db.save_baseline("2026-09-24", 50.0, 1.5, 58.04, 6.0, 80.0, 5.0)
        # 21 Sep: empty calendar day with normal readings only (verifies has_marks keeps it).
        test_db.save_metric_cache("2026-09-21", rhr=47, hrv=61, sleep_score=82, stress=18)
        # 22 Sep: elevated RHR (> 46.24 + 3.0) and suppressed HRV (< 58.04 - 6.0).
        test_db.save_metric_cache("2026-09-22", rhr=52, hrv=44, sleep_score=65, stress=45)
        # 23 Sep: partial baseline -> RHR normal, HRV unknown.
        test_db.save_metric_cache("2026-09-23", rhr=47, hrv=44, sleep_score=75, stress=25)
        # 24 Sep: baseline shifted up to 50.0, so RHR 52 is now normal; HRV absent.
        test_db.save_metric_cache("2026-09-24", rhr=52, hrv=None, sleep_score=None, stress=None)
        # 25 Sep: pulled row with both metrics null -> no recovery entry.
        test_db.save_metric_cache("2026-09-25", rhr=None, hrv=None, sleep_score=None, stress=None)

        cal = self.gather()
        by_date = {d.date: d for d in cal.days}
        self.assertEqual(by_date["2026-09-21"].recovery["rhr"].status, "normal")
        self.assertEqual(by_date["2026-09-21"].recovery["hrv"].status, "normal")
        self.assertEqual(by_date["2026-09-22"].recovery["rhr"].status, "elevated")
        self.assertEqual(by_date["2026-09-22"].recovery["hrv"].status, "suppressed")
        self.assertEqual(by_date["2026-09-23"].recovery["rhr"].status, "normal")
        self.assertEqual(by_date["2026-09-23"].recovery["hrv"].status, "unknown")
        self.assertEqual(by_date["2026-09-24"].recovery["rhr"].status, "normal")
        self.assertNotIn("hrv", by_date["2026-09-24"].recovery)
        self.assertIsNone(by_date["2026-09-25"].recovery)
        self.assertIsNone(by_date["2026-09-26"].recovery)

        payload, sheets = calendar_page.snapshot(cal, AT)
        self.assertEqual(
            payload["days"]["2026-09-21"]["m"],
            {"r": [47, "ok", 46.2], "h": [61, "ok", 58.0]},
        )
        self.assertEqual(
            payload["days"]["2026-09-22"]["m"],
            {"r": [52, "bad", 46.2], "h": [44, "bad", 58.0]},
        )
        self.assertEqual(
            payload["days"]["2026-09-23"]["m"],
            {"r": [47, "ok", 46.2], "h": [44]},
        )
        self.assertEqual(payload["days"]["2026-09-24"]["m"], {"r": [52, "ok", 50.0]})
        self.assertNotIn("m", payload["days"].get("2026-09-25", {}))

        # Tight budget drops a metrics-only day's sheet without deleting its `m` entry.
        only_21 = {
            **payload, "today": "2026-09-21",
            "days": {"2026-09-21": dict(payload["days"]["2026-09-21"])},
        }
        fitted = calendar_page.unpack(calendar_page.fit(only_21, sheets, budget=10))
        self.assertNotIn("sheet", fitted["days"]["2026-09-21"])
        self.assertEqual(
            fitted["days"]["2026-09-21"]["m"],
            {"r": [47, "ok", 46.2], "h": [61, "ok", 58.0]},
        )

        # Month files keep a metrics-only day even outside the written schedule.
        test_db.save_metric_cache("2026-08-20", rhr=46, hrv=60, sleep_score=80, stress=20)
        aug_cal = calendar_days.gather(test_db, "2026-08-01", "2026-08-31", TODAY)
        aug_days = calendar_files.month_files(aug_cal)["calendar/2026-08"]["days"]
        self.assertEqual(aug_days["2026-08-20"]["m"], {"r": [46], "h": [60]})

        # Terminal `sm calendar` stays two lines per cell with no RHR/HRV digits.
        cell = calendar_grid.cell_lines(by_date["2026-09-22"], TODAY)
        self.assertEqual(len(cell), 2)
        self.assertNotIn("52", "\n".join(cell))
        self.assertNotIn("44", "\n".join(cell))


if __name__ == "__main__":
    unittest.main()
