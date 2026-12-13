"""The week's sheet on the calendar (DESIGN_calendar_week_sheet.md): a card per session against
what the coach last asked (§3), the sheet of each begun week (§2), and the month files that
carry them whole (§6).

It is Friday 11 December 2026. The mesocycle runs through November and December. The week of
Monday 30 November has ended and crosses two months: a rest day kept, a ride as asked, a gym
session missed, a run cut short, a Friday nobody wrote, a rest day trained through, a long ride
longer but easier. The week of Monday 7 December is under way: a hike with no length asked, a
ride at twice the load, a run nobody asked for, an indoor ride, and today's run still ahead.
"""
import json
import os
import unittest
from datetime import datetime
from unittest.mock import patch

from tests import test_db_path
from tests.helpers import clear_all_tables, pin_clock, rebind_test_db, save_workout

TEST_DB_PATH = test_db_path("test_calendar_week_sheet.db")

from stamind import calendar_days
from stamind.analytics.written_week import graded_weeks
from stamind.cli.render import calendar_files, calendar_page, progress_page
from stamind.config import config
from stamind.db import Database

if os.path.exists(TEST_DB_PATH):
    os.remove(TEST_DB_PATH)
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)


def tearDownModule():
    try:
        os.remove(TEST_DB_PATH)
    except OSError:
        pass


TODAY = "2026-12-11"
AT = datetime(2026, 12, 11, 7, 2)
GYM = "strength_training"
# The Monday before 1 November: where the files' pass starts (§6).
FROM = "2026-10-26"


def _plan():
    goal = test_db.add_objective(title="Spring ride", target_date="2027-03-01",
                                 sport_type="cycling")
    test_db.save_macrocycle(
        objective_id=goal, strategy="s", goals_hash="h", constraints_hash="c",
        mesocycles=[{"name": "Base", "start_date": "2026-11-01", "end_date": "2026-12-31",
                     "focus": "Base."}],
    )


def _session(day, sport="cycling", title="Ride", minutes=60, tss=50, **extra):
    save_workout(test_db, date=day, sport_type=sport, title=title, duration_minutes=minutes,
                 tss=tss, **extra)


def _act(day, sport="cycling", minutes=60, tss=50.0, km=0.0, name="Session"):
    test_db.save_completed_activity(
        activity_id=f"{sport}-{day}", date=day, start_time=f"{day}T07:00:00",
        activity_name=name, activity_type=sport, duration_sec=minutes * 60.0,
        distance_km=km, elevation_gain_m=0.0, avg_hr=None, max_hr=None, rpe=None, tss=tss,
    )


def the_two_weeks():
    _plan()
    _session("2026-11-30", "rest", "Rest", 0, 0)
    _session("2026-12-01", title="Endurance ride")
    _act("2026-12-01", minutes=62, tss=52.0, km=28.4)
    _session("2026-12-02", GYM, "Strength — Upper body", 50, 30)
    _session("2026-12-03", "running", "Steady run")
    _act("2026-12-03", "running", minutes=30, tss=50.0, km=5.2)
    _session("2026-12-05", "rest", "Rest", 0, 0)
    _act("2026-12-05", minutes=90, tss=60.0, km=30.0, name="Evening Ride")
    _session("2026-12-06", title="Long ride", minutes=150, tss=100)
    _act("2026-12-06", minutes=200, tss=60.0, km=71.3)
    _session("2026-12-07", "hiking", "Hike", None, None)
    _act("2026-12-07", "hiking", minutes=35, tss=None, km=5.1)
    _session("2026-12-08", title="Tempo ride")
    _act("2026-12-08", minutes=60, tss=100.0, km=30.0)
    _act("2026-12-09", "running", minutes=30, tss=30.0, km=1.2, name="Lunch run")
    _session("2026-12-10", title="Indoor ride")
    _act("2026-12-10", minutes=60, tss=50.0, km=0.04)
    _session(TODAY, "running", "Easy run", 40, 30)
    _session("2026-12-12", "running", "Easy run", 40, 30)


class _Case(unittest.TestCase):
    def setUp(self):
        clear_all_tables(test_db)
        rebind_test_db(test_db)
        pin_clock(self, TODAY)
        coach_cfg = dict(config.data.get("coach") or {})
        coach_cfg["minor_activity_load_threshold"] = 25.0
        cfg_patch = patch.dict(config.data, {"coach": coach_cfg})
        cfg_patch.start()
        self.addCleanup(cfg_patch.stop)

    def gather(self):
        return calendar_days.gather(test_db, FROM, "2026-12-31", TODAY)


class CardsTest(_Case):
    """§3's table, row by row."""

    def setUp(self):
        super().setUp()
        the_two_weeks()
        self.cal = self.gather()
        self.days = {day.date: day for day in self.cal.days}

    def cards(self, day):
        return calendar_files.cards(self.cal, self.days[day])

    def test_done_nothing_off(self):
        self.assertEqual(self.cards("2026-12-01"), [
            {"i": "🚴", "t": "Endurance ride", "w": "As asked", "g": "ok", "b": [62, 60],
             "n": "62 of 60 min · 28.4 km", "m": ["Load 52"]}])

    def test_done_off_what_was_asked_takes_the_lines_words(self):
        self.assertEqual(self.cards("2026-12-03"), [
            {"i": "🏃", "t": "Steady run", "w": "Shorter", "g": "less", "b": [30, 60],
             "n": "30 of 60 min · 5.2 km", "m": ["Load 50"]}])

    def test_the_load_decides_the_colour_and_the_bar_counts_minutes(self):
        # Sunday: longer but easier is blue over a bar that ends in orange (choice 21).
        [sunday] = self.cards("2026-12-06")
        self.assertEqual((sunday["w"], sunday["g"], sunday["b"]),
                         ("Longer but easier", "less", [200, 150]))
        # Tuesday 8: twice the load in the minutes asked, orange over an all-green bar.
        [tuesday] = self.cards("2026-12-08")
        self.assertEqual((tuesday["w"], tuesday["g"], tuesday["b"]), ("Harder", "more", [60, 60]))

    def test_done_with_no_length_asked_has_no_bar(self):
        self.assertEqual(self.cards("2026-12-07"), [
            {"i": "🥾", "t": "Hike", "w": "As asked", "g": "ok", "n": "35 min · 5.1 km"}])

    def test_missed(self):
        self.assertEqual(self.cards("2026-12-02"), [
            {"i": "🏋️", "t": "Strength — Upper body", "w": "Missed", "g": "miss",
             "n": "50 min asked"}])

    def test_missed_with_no_length_asked_has_no_numbers(self):
        _session("2026-12-04", "yoga", "Yoga", None, None)
        cal = self.gather()
        friday = {day.date: day for day in cal.days}["2026-12-04"]
        self.assertEqual(calendar_files.cards(cal, friday),
                         [{"i": "🧘", "t": "Yoga", "w": "Missed", "g": "miss"}])

    def test_rest_day_kept(self):
        self.assertEqual(self.cards("2026-11-30"),
                         [{"i": "🛌", "t": "Rest day", "w": "As asked", "g": "ok", "rest": 1}])

    def test_a_day_inside_the_schedule_with_no_session_is_a_rest_day(self):
        self.assertEqual(self.cards("2026-12-04"),
                         [{"i": "🛌", "t": "Rest day", "w": "As asked", "g": "ok", "rest": 1}])
        # 1 November is the mesocycle's first day; the October days are outside it.
        self.assertEqual(self.cards("2026-11-01"), self.cards("2026-12-04"))
        self.assertEqual(self.cards("2026-10-31"), [])

    def test_an_empty_day_with_an_activity_has_its_extra_card_alone(self):
        self.assertEqual(self.cards("2026-12-09"), [
            {"i": "🏃", "t": "Lunch run", "w": "Extra", "g": "extra", "n": "30 min · 1.2 km",
             "m": ["Load 30"]}])

    def test_light_unplanned_on_unwritten_rest_keeps_rest_day_beside_extra(self):
        # Empty scheduled day (2026-12-04) with two light activities summing >= 25 (14 + 15)
        # still keeps Rest day · As asked before both Extra cards (per-activity cutoff), matching
        # a written rest day (2026-11-30). Warm-up (< 10) stays hidden.
        _act("2026-12-04", "walking", minutes=77, tss=14.0, km=4.1, name="Zurich Walking")
        _act("2026-12-04", "lap_swimming", minutes=30, tss=15.0, km=1.0, name="Pool Swim")
        _act("2026-12-04", "indoor_cardio", minutes=12, tss=5.4, km=0.0, name="Warm-up")
        _act("2026-11-30", "cycling", minutes=94, tss=22.4, km=27.0, name="Easy Ride")
        # Mixed day (2026-12-09 already has load 30 run): adding a light walk drops Rest day
        # and shows both Extra cards.
        _act("2026-12-09", "walking", minutes=70, tss=12.8, km=4.0, name="Evening Walk")
        # Off-plan day (2026-10-31, outside mesocycles) with a light ride shows Extra alone.
        _act("2026-10-31", "cycling", minutes=40, tss=14.0, km=15.0, name="Off-plan Spin")
        cal = self.gather()
        by_date = {day.date: day for day in cal.days}
        self.assertEqual(calendar_files.cards(cal, by_date["2026-12-04"]), [
            {"i": "🛌", "t": "Rest day", "w": "As asked", "g": "ok", "rest": 1},
            {"i": "🥾", "t": "Zurich Walking", "w": "Extra", "g": "extra",
             "n": "77 min · 4.1 km", "m": ["Load 14"]},
            {"i": "🏊", "t": "Pool Swim", "w": "Extra", "g": "extra",
             "n": "30 min · 1.0 km", "m": ["Load 15"]},
        ])
        self.assertEqual(calendar_files.cards(cal, by_date["2026-11-30"]), [
            {"i": "🛌", "t": "Rest day", "w": "As asked", "g": "ok", "rest": 1},
            {"i": "🚴", "t": "Easy Ride", "w": "Extra", "g": "extra",
             "n": "94 min · 27.0 km", "m": ["Load 22"]},
        ])
        self.assertEqual([c["t"] for c in calendar_files.cards(cal, by_date["2026-12-09"])],
                         ["Lunch run", "Evening Walk"])
        self.assertEqual(calendar_files.cards(cal, by_date["2026-10-31"]), [
            {"i": "🚴", "t": "Off-plan Spin", "w": "Extra", "g": "extra",
             "n": "40 min · 15.0 km", "m": ["Load 14"]},
        ])

    def test_rest_day_trained_through(self):
        self.assertEqual(self.cards("2026-12-05"), [
            {"i": "🛌", "t": "Rest day", "w": "Trained", "g": "more", "rest": 1,
             "n": "🚴 Evening Ride — 90 min", "m": ["Load 60"]}])

    def test_a_session_still_ahead_today_has_no_card(self):
        self.assertEqual(self.cards(TODAY), [])

    def test_no_distance_under_a_tenth(self):
        [thursday] = self.cards("2026-12-10")
        self.assertEqual(thursday["n"], "60 of 60 min")

    def test_today_empty_has_no_rest_card_yet(self):
        _act(TODAY, "running", minutes=40, tss=30.0, km=6.0)
        cal = self.gather()
        today = {day.date: day for day in cal.days}[TODAY]
        self.assertEqual([card["w"] for card in calendar_files.cards(cal, today)], ["As asked"])
        empty = today._replace(results=[], unplanned=[])
        self.assertEqual(calendar_files.cards(cal, empty), [])


class GymCardTest(_Case):
    """A gym session its gym log grades counts sets; one with no gym log counts minutes; one
    whose exercises are all optional asked for none, and has no bar (§3)."""

    DAY = "2026-12-09"

    def logged(self, optional):
        _plan()
        save_workout(test_db, date=self.DAY, sport_type=GYM, title="Legs", duration_minutes=50,
                     prescribed_sets=[{"exercise": "SQUAT/BELT_SQUAT", "sets": 5, "reps_low": 5,
                                       "reps_high": 5, "load_kg": 140.0,
                                       "optional": int(optional)}])
        session = test_db.get_workout(self.DAY, GYM)
        log = {"v": 2, "r": session["revision_id"], "d": self.DAY, "st": "18:02",
               "en": "19:05", "x": [{"n": "SQUAT/BELT_SQUAT", "p": 1,
                                     "sets": [[5, 140, 40], [5, 140, 40], [5, 140, 40]]}]}
        activity_id = test_db.upsert_logged_activity(self.DAY, f"{self.DAY} 18:02:00", 3780.0)
        now = datetime(2026, 12, 9, 19, 6).astimezone()
        test_db.store_exercise_sets(activity_id, [], now)
        test_db.save_gym_log(activity_id, log["r"], json.dumps(log))
        cal = self.gather()
        [card] = calendar_files.cards(cal, {day.date: day for day in cal.days}[self.DAY])
        return card

    def test_three_sets_of_five_count_sets(self):
        self.assertEqual(self.logged(optional=False), {
            "i": "🏋️", "t": "Legs", "w": "Fewer sets", "g": "less", "b": [3, 5],
            "n": "3 of 5 sets · 63 min",
            "sets": {"h": "3 of 5 planned sets · 1 of 1 exercises",
                     "rows": ["❌ Squat: belt squat, 3 of 5 sets: 3×5 @ 140"]}})

    def test_all_optional_asked_no_set(self):
        self.assertEqual(self.logged(optional=True), {
            "i": "🏋️", "t": "Legs", "w": "As asked", "g": "ok", "n": "63 min",
            "sets": {"h": "0 of 0 planned sets · 0 of 0 exercises (+3 optional sets)",
                     "rows": ["➕ Squat: belt squat 3×5 @ 140 (optional)"]}})

    def test_without_a_gym_log_it_counts_minutes(self):
        _plan()
        _session(self.DAY, GYM, "Legs", 50, 30,
                 prescribed_sets=[{"exercise": "SQUAT/BELT_SQUAT", "sets": 5, "reps_low": 5,
                                   "reps_high": 5, "load_kg": 140.0}])
        _act(self.DAY, GYM, minutes=45, tss=27.0)
        cal = self.gather()
        [card] = calendar_files.cards(cal, {day.date: day for day in cal.days}[self.DAY])
        self.assertEqual((card["b"], card["n"]), ([45, 50], "45 of 50 min"))


class WeekSheetsTest(_Case):
    """§2 and §6: which weeks have a sheet, what each holds, and the files that carry them."""

    def setUp(self):
        super().setUp()
        the_two_weeks()
        self.cal = self.gather()
        self.sheets = calendar_files.week_sheets(self.cal)

    def test_every_begun_week_and_no_week_ahead(self):
        self.assertEqual(list(self.sheets), ["2026-10-26", "2026-11-02", "2026-11-09",
                                             "2026-11-16", "2026-11-23", "2026-11-30",
                                             "2026-12-07"])

    def test_an_ended_week_has_its_grade(self):
        sheet = self.sheets["2026-11-30"]
        grades = dict(graded_weeks(test_db, FROM, "2026-12-31", TODAY))
        self.assertEqual(sheet["grade"], [progress_page.sport(one)
                                          for one in grades["2026-11-30"]])
        self.assertNotIn("now", sheet)
        self.assertEqual([day for day, _cards in sheet["days"]], [
            "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04",
            "2026-12-05", "2026-12-06"])

    def test_the_week_under_way_has_now_and_its_days_stop_at_today(self):
        sheet = self.sheets["2026-12-07"]
        self.assertEqual(sheet["now"], 1)
        self.assertNotIn("grade", sheet)
        # Friday's run is still ahead: the days stop at Thursday.
        self.assertEqual([day for day, _cards in sheet["days"]],
                         ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"])

    def test_a_week_outside_the_schedule_may_have_no_card(self):
        self.assertEqual(self.sheets["2026-10-26"]["days"][0][0], "2026-11-01")
        self.assertEqual(len(self.sheets["2026-10-26"]["days"]), 1)

    def test_a_week_across_two_months_is_whole_in_both_files(self):
        files = calendar_files.month_files(self.cal)
        november, december = files["calendar/2026-11"], files["calendar/2026-12"]
        self.assertEqual(november["sheets"]["2026-11-30"], december["sheets"]["2026-11-30"])
        self.assertEqual(list(december["sheets"]), ["2026-11-30", "2026-12-07"])
        self.assertEqual(list(november["sheets"])[0], "2026-10-26")

    def test_a_calendar_read_from_a_monday_in_the_month_before_writes_no_file_for_it(self):
        self.assertEqual(sorted(calendar_files.month_files(self.cal)),
                         ["calendar/2026-11", "calendar/2026-12"])

    def test_the_address_carries_no_sheet_of_a_week(self):
        start, end = calendar_page.window(TODAY)
        cal = calendar_days.gather(test_db, start, end, TODAY)
        packed = calendar_page.calendar_url(cal, AT).split("#c=")[1]
        self.assertNotIn("sheets", calendar_page.unpack(packed))

    def test_week_sheets_carry_recovery_metrics_across_months(self):
        self.assertNotIn("metrics", self.sheets["2026-11-30"])
        test_db.save_baseline("2026-11-29", 46.0, 1.5, 58.0, 6.0, 80.0, 5.0)
        test_db.save_metric_cache("2026-11-30", rhr=51, hrv=44, sleep_score=70, stress=30)
        test_db.save_metric_cache("2026-12-01", rhr=45, hrv=62, sleep_score=85, stress=20)
        cal = self.gather()
        files = calendar_files.month_files(cal)
        nov_sheet = files["calendar/2026-11"]["sheets"]["2026-11-30"]
        dec_sheet = files["calendar/2026-12"]["sheets"]["2026-11-30"]
        self.assertEqual(nov_sheet, dec_sheet)
        self.assertEqual(dec_sheet["metrics"], {
            "2026-11-30": {"r": [51, "bad", 46.0], "h": [44, "bad", 58.0]},
            "2026-12-01": {"r": [45, "ok", 46.0], "h": [62, "ok", 58.0]},
        })


if __name__ == "__main__":
    unittest.main()
