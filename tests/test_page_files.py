"""The pages' files in the bucket (DESIGN_miniapp_storage.md): the recipe both languages
hold, the files built from the database, the step after every command, the two commands
and their guard, the button and the status line. Google is an in-memory bucket here.
"""
import base64
import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_db_path
from tests.helpers import (
    clear_all_tables, pin_clock, rebind_test_db, run_cli, save_workout, started_from,
)

from stamind import calendar_days, clock, settings
from stamind.cli import status
from stamind.cli.data import publish
from stamind.cli.render import calendar_files, calendar_page, plan_page, progress_page
from stamind.config import config
from stamind.db import Database
from stamind.db.strength import ACTIVE, GARMIN, STRENGTH_TYPE
from stamind.page_files import bucket, recipe, sync

TEST_DB_PATH = test_db_path("test_page_files.db")
test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = "2026-09-30"
TOKEN = "123456789:AAFakeTokenForTheTestsOnly"
BUCKET = "stamind-pages"
FOLDER = "123456789"

# One example both languages open: `miniapp/tests/storage.test.mjs` holds the same three.
KEY = "IiDj40QCoCdJWU3MtQSdXiIUxAfdHa2tsSjfchSeSAg"
SEPTEMBER = "e1e44c0cd3c43d90cc87728e35c3f0e9"
BLOB = ("Tpon53mKKQfBlovsF9sQxlNkm8jRYsUCh1PTsdNyd5/5EeXX5sL7WTRERu+/F1xZuu8m8LVIedBKY0vLwHC+T1m"
        "QMgUBBssllEOSdH7P4ILDwB5FheWS2005KBo2NoDMfrZh3UrCDP7D+6mh4KGdOjZZMYxjlIP5HLsXZ9noL8FxZZT"
        "Z35XCaIcKu15NR/SAXfxWCKK5F2rPconycyjRcCeMb2M=")
CONTENT = {"v": 1, "days": {"2026-09-22": {
    "x": [{"i": "🏃", "g": "ok"}], "u": [], "c": 0, "s": 0,
    "sheet": [["Planned", ["🏃 Easy run — 50 min", "Easy run in zone 2."]]]}}}

# A workout text with a line longer than any terminal, so wrapping would show.
EASY_TEXT = ("Easy run in zone 2, at a pace where a whole sentence comes out without a breath "
             "in the middle of it.\n\n- 10 min warm-up\n- 30 min steady")


def _read(*parts):
    with open(os.path.join(REPO, *parts), encoding="utf-8") as handle:
        return handle.read()


class FakeBucket:
    """The bucket in memory. Every instance shares `files`, keyed by (bucket, folder,
    name), and `uploads` lists each upload's name in order."""
    files = {}
    uploads = []
    failing = False
    listable = False

    def __init__(self, name, folder):
        self.name = name
        self.folder = folder

    @classmethod
    def reset(cls):
        cls.files, cls.uploads, cls.failing, cls.listable = {}, [], False, False

    def sign_in(self):
        pass

    def upload(self, name, data, seconds=bucket.SECONDS):
        if FakeBucket.failing:
            raise bucket.BucketError(503)
        FakeBucket.files[(self.name, self.folder, name)] = data
        FakeBucket.uploads.append(name)

    def download(self, name, origin):
        data = FakeBucket.files.get((self.name, self.folder, name))
        return SimpleNamespace(status_code=200 if data else 404, content=data,
                               headers={"Access-Control-Allow-Origin": origin})

    def names(self):
        return [n for (b, f, n) in FakeBucket.files if (b, f) == (self.name, self.folder)]

    def open_to_listing(self):
        return FakeBucket.listable

    def delete(self, name):
        FakeBucket.files.pop((self.name, self.folder, name), None)


def use_storage(testcase, token=TOKEN, bucket_name=BUCKET):
    """Pins the bucket and the bot token for one test, with the in-memory bucket."""
    google = {**(config.data.get("google") or {}), "storage_bucket": bucket_name}
    telegram = {**(config.data.get("telegram") or {}), "bot_token": token}
    patchers = [
        patch.dict(config.data, {"google": google, "telegram": telegram}),
        patch.dict(os.environ),
        patch.object(bucket, "Bucket", FakeBucket),
        patch.object(publish, "WRITE_GAP_SECONDS", 0),
    ]
    for patcher in patchers:
        patcher.start()
        testcase.addCleanup(patcher.stop)
    os.environ.pop("TELEGRAM_BOT_TOKEN", None)
    # The step after a command says what it uploaded; a test that reads the line unsets this.
    os.environ["STAMIND_VERBOSE"] = "0"


def the_month():
    """A goal in October, two mesocycles and one that ended on 1 September, a run with a
    long text, and an activity in May, the first day of the history."""
    goal = test_db.add_objective(title="Autumn 10k", target_date="2026-10-18",
                                 sport_type="running")
    test_db.save_macrocycle(
        objective_id=goal, strategy="s", goals_hash="h", constraints_hash="c",
        mesocycles=[
            {"name": "Summer", "start_date": "2026-08-01", "end_date": "2026-09-01",
             "focus": "Keep moving."},
            {"name": "Build", "start_date": "2026-09-02", "end_date": "2026-09-27",
             "focus": "Build the engine.\n\nMost of it easy, one quality day a week."},
            {"name": "Taper", "start_date": "2026-09-28", "end_date": "2026-10-18",
             "focus": "Arrive fresh."},
        ],
    )
    save_workout(test_db, date="2026-09-29", sport_type="running", title="Easy run",
                 description=EASY_TEXT, duration_minutes=40, tss=30)
    save_workout(test_db, date="2026-10-02", sport_type="running", title="Tempo run",
                 duration_minutes=45, tss=50)
    _activity("a0510", "2026-05-10")


def _activity(activity_id, day):
    test_db.save_completed_activity(
        activity_id=activity_id, date=day, start_time=f"{day} 08:00:00",
        activity_name="Run", activity_type="running", duration_sec=2400.0,
        distance_km=6.0, elevation_gain_m=10.0, avg_hr=140, max_hr=160, rpe=4, tss=30.0,
    )


def _gym_log(day, log):
    """A gym log as `bot strength_ingest` stores it, on the day's placeholder activity."""
    activity_id = test_db.upsert_logged_activity(day, f"{day} 18:02:00", 3780.0)
    now = datetime(2026, 9, 24, 19, 6).astimezone()
    test_db.store_exercise_sets(activity_id, [], now)
    test_db.save_gym_log(activity_id, log["r"], json.dumps(log))


class RecipeTest(unittest.TestCase):
    """The key, the names and the encryption (§5)."""

    def test_the_example_both_languages_open(self):
        key = recipe.page_key(TOKEN)
        self.assertEqual(recipe.key_param(key), KEY)
        self.assertEqual(recipe.file_name(key, "calendar/2026-09"), SEPTEMBER)
        self.assertEqual(recipe.unseal(key, base64.b64decode(BLOB)), CONTENT)
        page_test = _read("miniapp", "tests", "storage.test.mjs")
        for constant in (KEY, SEPTEMBER, BLOB[:60], BLOB[-20:]):
            self.assertIn(constant, page_test)

    def test_every_upload_draws_fresh_bytes(self):
        key = recipe.page_key(TOKEN)
        one, two = recipe.seal(key, CONTENT), recipe.seal(key, CONTENT)
        self.assertNotEqual(one[:recipe.NONCE_BYTES], two[:recipe.NONCE_BYTES])
        self.assertEqual(recipe.unseal(key, two), CONTENT)

    def test_the_folder_is_the_bots_number(self):
        self.assertEqual(recipe.folder(TOKEN), FOLDER)

    def test_the_page_names_the_files_as_python_does(self):
        page = _read("miniapp", "storage.js")
        self.assertIn(f'INDEX = "{sync.INDEX}"', page)
        self.assertIn(f'PLAN = "{sync.PLAN}"', page)
        self.assertIn(f'PROPOSAL = "{sync.PROPOSAL}"', page)
        self.assertIn(f'PROGRESS = "{sync.PROGRESS}"', page)
        self.assertIn(f'STRENGTH = "{sync.STRENGTH}"', page)
        # The file is read from the queue kind of the same name.
        from stamind.cli.workouts import proposal
        self.assertEqual(sync.PROPOSAL, proposal.KIND)
        self.assertEqual(calendar_page.month_label("2026-09"), "calendar/2026-09")
        self.assertIn("`calendar/${monthKey(month)}`", _read("miniapp", "calendar_logic.js"))


class FilesTestCase(unittest.TestCase):

    def setUp(self):
        rebind_test_db(test_db)
        clear_all_tables(test_db)
        pin_clock(self, TODAY)
        FakeBucket.reset()
        the_month()


class BuildTest(FilesTestCase):
    """What the files hold (§4)."""

    def test_after_a_command_the_months_the_window_touches(self):
        # The window runs from 2 September to 11 November.
        self.assertEqual(set(sync.build(test_db, TODAY)), {
            "calendar/2026-09", "calendar/2026-10", "calendar/2026-11", sync.INDEX, sync.PLAN,
            sync.PROGRESS, sync.STRENGTH})

    def test_the_first_months_first_week_is_whole_in_its_file(self):
        """It is 30 September and the window starts on 2 September. September's file carries
        the week of 31 August from its Monday, and August gets no file
        (DESIGN_calendar_week_sheet.md §6)."""
        save_workout(test_db, date="2026-08-31", sport_type="running", title="Easy run",
                     duration_minutes=40, tss=30)
        files = sync.build(test_db, TODAY)
        [monday, cards] = files["calendar/2026-09"]["sheets"]["2026-08-31"]["days"][0]
        self.assertEqual((monday, cards[0]["w"]), ("2026-08-31", "Missed"))
        self.assertNotIn("calendar/2026-08", files)

    def test_the_lifts_file_belongs_to_no_month_and_goes_up_last(self):
        """DESIGN_strength_progress.md §8: its upload does not force the index file up."""
        self.assertIn(sync.STRENGTH, sync.NOT_MONTHS)
        labels = [sync.STRENGTH, sync.PROGRESS, sync.INDEX, "calendar/2026-10", sync.PLAN,
                  sync.PROPOSAL, "calendar/2026-09"]
        self.assertEqual(sync._in_upload_order(labels, "calendar/2026-09"), [
            sync.PROPOSAL, "calendar/2026-09", "calendar/2026-10", sync.INDEX, sync.PLAN,
            sync.PROGRESS, sync.STRENGTH])
        # Near months upload ahead of distant future and backfilled past months.
        spread = ["calendar/2025-10", "calendar/2027-02", "calendar/2026-08",
                  "calendar/2026-10", "calendar/2026-09", sync.INDEX]
        self.assertEqual(sync._in_upload_order(spread, "calendar/2026-09"), [
            "calendar/2026-09", "calendar/2026-10", "calendar/2026-08",
            "calendar/2027-02", "calendar/2025-10", sync.INDEX])

    def test_publish_builds_every_month_from_the_first_empty_ones_included(self):
        files = sync.build(test_db, TODAY, every_month=True)
        months = sorted(label for label in files if label not in sync.NOT_MONTHS)
        self.assertEqual(months[0], "calendar/2026-05")
        self.assertEqual(months[-1], "calendar/2026-11")
        self.assertEqual(len(months), 7)
        # Each begun week opens, an empty one too (DESIGN_calendar_week_sheet.md §2).
        empty_weeks = {monday: {"days": []} for monday in
                       ("2026-06-01", "2026-06-08", "2026-06-15", "2026-06-22", "2026-06-29")}
        self.assertEqual(files["calendar/2026-06"],
                         {"v": 1, "weeks": {}, "sheets": empty_weeks, "days": {}})
        self.assertIn("2026-05-10", files["calendar/2026-05"]["days"])

    def test_a_month_file_holds_the_workout_text_as_stored(self):
        save_workout(test_db, date="2026-10-01", sport_type="running", title="Easy run",
                     description=EASY_TEXT, duration_minutes=40, tss=30)
        october = sync.build(test_db, TODAY)["calendar/2026-10"]
        planned = dict(october["days"]["2026-10-01"]["sheet"])["Planned"]
        self.assertIn(EASY_TEXT, planned)
        # A day with nothing on it but inside the schedule says it is a rest day.
        september = sync.build(test_db, TODAY)["calendar/2026-09"]
        self.assertIn("sheet", september["days"]["2026-09-30"])

    def test_a_day_that_is_over_shows_the_short_line(self):
        """DESIGN_short_messages.md §4 (D6). It is Wednesday 30 September. Monday's tempo
        run shows its short line and what the athlete said about it; Tuesday's easy run,
        written before short lines existed, shows its title and length only (A22)."""
        with test_db.workout_change(kind="generate") as change:
            change.append(date="2026-09-28", sport_type="running", title="Tempo run",
                          description="[Tempo run]\nWarm up, then 3x10 min at threshold.",
                          duration_minutes=60, summary="Three 10-minute blocks at threshold.")
        tempo = test_db.get_workout("2026-09-28", "running")
        test_db.add_session_note(tempo["id"], "Legs felt heavy on the last block.")
        september = sync.build(test_db, TODAY)["calendar/2026-09"]

        monday = dict(september["days"]["2026-09-28"]["sheet"])["Planned"]
        self.assertIn("Three 10-minute blocks at threshold.", monday)
        self.assertIn("You said: “Legs felt heavy on the last block.”", monday)
        self.assertNotIn("3x10 min at threshold", "\n".join(monday))

        tuesday = dict(september["days"]["2026-09-29"]["sheet"])["Planned"]
        self.assertEqual(len(tuesday), 1)
        self.assertIn("Easy run", tuesday[0])
        self.assertNotIn(EASY_TEXT, tuesday)

    def test_a_month_file_holds_a_days_gym_log_beside_its_session(self):
        """Thursday's gym was logged from the page, so its day carries the two things the
        gym logger opens that log from (DESIGN_gym_logger.md §8)."""
        save_workout(test_db, date="2026-09-24", sport_type="strength_training", title="Gym",
                     duration_minutes=50, prescribed_sets=[
                         {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4,
                          "reps_high": 6, "load_kg": 140.0}])
        session = test_db.get_workout("2026-09-24", "strength_training")
        log = {"v": 2, "r": session["revision_id"], "d": "2026-09-24", "st": "18:02",
               "en": "19:05",
               "x": [{"n": "SQUAT/BELT_SQUAT", "p": 1, "sets": [[5, 140, 40]]}]}
        _gym_log("2026-09-24", log)
        day = sync.build(test_db, TODAY)["calendar/2026-09"]["days"]["2026-09-24"]
        self.assertEqual(day["gym"]["l"], log)
        self.assertEqual(day["gym"]["s"]["r"], session["revision_id"])
        # Both name the exercise by its key, and the session is the version the page draws
        # (DESIGN_exercise_table.md §8).
        self.assertEqual(day["gym"]["s"]["v"], 2)
        self.assertEqual(day["gym"]["s"]["x"],
                         [{"n": "SQUAT/BELT_SQUAT", "s": 3, "lo": 4, "hi": 6, "kg": 140.0}])
        # The sheet beside it is for a person, so it names the exercise in words.
        sheet = json.dumps(day["sheet"], ensure_ascii=False)
        self.assertIn("Squat: belt squat", sheet)
        self.assertNotIn("SQUAT/BELT_SQUAT", sheet)
        # The button's own data does not carry it: a log would eat its budget.
        cal = calendar_days.gather(test_db, *calendar_page.window(TODAY), TODAY)
        payload, _sheets = calendar_page.snapshot(cal, datetime(2026, 9, 30, 7, 2))
        self.assertNotIn("gym", payload["days"]["2026-09-24"])
        # The page reads the day's log under the name Python writes it.
        cal_js = _read("miniapp", "calendar.js")
        self.assertIn("(snapshot.days[iso] || {}).gym", cal_js)
        self.assertIn(
            'nav.openLink("index.html", '
            "{ s: encodeSession(logged.s), l: encodeSession(logged.l) })",
            cal_js,
        )
        # A log written against another revision has no session to open beside it.
        _gym_log("2026-09-24", {**log, "r": session["revision_id"] + 1})
        day = sync.build(test_db, TODAY)["calendar/2026-09"]["days"]["2026-09-24"]
        self.assertNotIn("gym", day)

    def test_a_log_stored_before_the_names_became_keys_still_opens_once_converted(self):
        """The conversion rewrites a stored log's names and leaves its version at 1
        (DESIGN_exercise_table.md §9). The month file carries the log as stored, beside a
        session built now at version 2, which is the version the page checks."""
        save_workout(test_db, date="2026-09-24", sport_type="strength_training", title="Gym",
                     duration_minutes=50, prescribed_sets=[
                         {"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4,
                          "reps_high": 6, "load_kg": 140.0}])
        session = test_db.get_workout("2026-09-24", "strength_training")
        converted = {"v": 1, "r": session["revision_id"], "d": "2026-09-24", "st": "18:02",
                     "en": "19:05",
                     "x": [{"n": "SQUAT/BELT_SQUAT", "p": 1, "sets": [[5, 140, 40]]}]}
        _gym_log("2026-09-24", converted)
        gym = sync.build(test_db, TODAY)["calendar/2026-09"]["days"]["2026-09-24"]["gym"]
        self.assertEqual(gym["l"], converted)
        self.assertEqual(gym["s"]["v"], 2)
        # The page never reads the log's own version: it checks the session's.
        logic = _read("miniapp", "logic.js")
        opening = logic.split("export function stateFromLog")[1].split("\nexport function")[0]
        self.assertNotIn("log.v", opening)
        self.assertIn("if (!logic.isCurrent(session))", _read("miniapp", "app.js"))

    def test_the_content_is_the_same_whatever_width_the_process_wraps_at(self):
        with patch.dict(os.environ, {"STAMIND_WRAP_WIDTH": "80"}):
            narrow = sync.build(test_db, TODAY)
        with patch.dict(os.environ, {"STAMIND_WRAP_WIDTH": "900"}):
            wide = sync.build(test_db, TODAY)
        self.assertEqual({k: sync.fingerprint(v) for k, v in narrow.items()},
                         {k: sync.fingerprint(v) for k, v in wide.items()})

    def test_the_index_file(self):
        index = sync.build(test_db, TODAY)[sync.INDEX]
        self.assertEqual((index["first"], index["last"]), ("2026-05", "2026-11"))
        self.assertEqual((index["from"], index["to"]), ("2026-09-02", "2026-11-11"))
        self.assertNotIn("days", index)
        self.assertNotIn("fit", index)
        self.assertEqual(index["end"], "2026-10-02")

    def test_the_button_and_the_files_carry_one_list_of_mesocycles(self):
        # Summer ended on 1 September, the day before the window: both lists hold it.
        index = sync.build(test_db, TODAY)[sync.INDEX]
        start, end = calendar_page.window(TODAY)
        cal = calendar_days.gather(test_db, start, end, TODAY)
        button = calendar_page.unpack(
            calendar_page.calendar_url(cal, datetime(2026, 9, 30, 7, 2)).split("#c=")[1])
        self.assertEqual([m["n"] for m in index["meso"]], ["Summer", "Build", "Taper"])
        self.assertEqual(button["meso"], index["meso"])
        self.assertNotIn("mo", button)
        self.assertNotIn("mo", index)

    def test_earlier_mesocycles_live_in_bucket_files_and_button_carries_offset(self):
        """A past plan before month_start(window) stays in index and plan files with no `mo`,
        while button snapshots slice to the window and carry `mo` so colour slots match
        (DESIGN_keep_past_plans.md §4.1)."""
        spring = test_db.add_objective(title="Spring 10k", target_date="2026-07-31",
                                       sport_type="running")
        test_db.save_macrocycle(
            objective_id=spring, strategy="s", goals_hash="hs", constraints_hash="c",
            mesocycles=[
                {"name": "Spring Base", "start_date": "2026-06-01", "end_date": "2026-06-30",
                 "focus": "Base"},
                {"name": "Spring Peak", "start_date": "2026-07-01", "end_date": "2026-07-31",
                 "focus": "Peak"},
            ],
        )
        files = sync.build(test_db, TODAY)
        index, plan = files[sync.INDEX], files[sync.PLAN]
        start, end = calendar_page.window(TODAY)
        cal = calendar_days.gather(test_db, start, end, TODAY)
        button = calendar_page.unpack(
            calendar_page.calendar_url(cal, datetime(2026, 9, 30, 7, 2)).split("#c=")[1])
        self.assertEqual([m["n"] for m in index["meso"]],
                         ["Spring Base", "Spring Peak", "Summer", "Build", "Taper"])
        self.assertEqual([m["n"] for m in plan["meso"]],
                         ["Spring Base", "Spring Peak", "Summer", "Build", "Taper"])
        self.assertNotIn("mo", index)
        self.assertNotIn("mo", plan)
        self.assertEqual([m["n"] for m in button["meso"]], ["Summer", "Build", "Taper"])
        self.assertEqual(button["mo"], 2)

    def test_a_schedule_that_ended_before_the_window_reaches_the_button_too(self):
        # 5 November: the window starts on 8 October, the last session was on 2 October.
        # Both draws grey the window, so nothing moves when the index file arrives.
        today = "2026-11-05"
        start, end = calendar_page.window(today)
        cal = calendar_days.gather(test_db, start, end, today)
        button = calendar_page.unpack(
            calendar_page.calendar_url(cal, datetime(2026, 11, 5, 7, 2)).split("#c=")[1])
        self.assertEqual(button["end"], "2026-10-02")
        self.assertEqual(sync.build(test_db, today)[sync.INDEX]["end"], "2026-10-02")

    def test_the_plan_file_carries_each_long_text(self):
        plan = sync.build(test_db, TODAY)[sync.PLAN]
        build = [m for m in plan["meso"] if m["n"] == "Build"][0]
        self.assertEqual(build["f"],
                         "Build the engine.\n\nMost of it easy, one quality day a week.")
        self.assertNotIn("docs", plan)

    def test_plan_file_carries_goal_strategy_and_button_snapshot_omits_it(self):
        """DESIGN_plan_markdown.md §4.1: `plan_file` emits `s` for upcoming, completed, and
        called-off goals with a plan and omits `s` when a goal has no plan; `plan_url` and
        `snapshot` omit `s` to keep the 2 KB button budget untouched."""
        past = test_db.add_objective(title="Summer Half", target_date="2026-07-15",
                                     sport_type="running")
        test_db.save_macrocycle(
            objective_id=past, strategy="### Summer\n\nHold steady.", summary="Hold steady.",
            goals_hash="hp", constraints_hash="c",
            mesocycles=[{"name": "Past Base", "start_date": "2026-06-01",
                         "end_date": "2026-07-15", "focus": "Easy."}],
        )
        called = test_db.add_objective(title="Cancelled Climb", target_date="2026-11-20",
                                       sport_type="cycling")
        test_db.save_macrocycle(
            objective_id=called, strategy="### Climb\n\nThreshold focus.",
            goals_hash="hc", constraints_hash="c",
            mesocycles=[{"name": "Climb Base", "start_date": "2026-09-10",
                         "end_date": "2026-11-20", "focus": "Watts."}],
        )
        test_db.update_objective(called, status="archived")
        unplanned = test_db.add_objective(title="Unplanned Goal", target_date="2026-12-20",
                                          sport_type="running")
        self.assertIsNotNone(unplanned)

        plan = sync.build(test_db, TODAY)[sync.PLAN]
        by_title = {
            next(name for name in ("Summer Half", "Autumn 10k", "Cancelled Climb",
                                   "Unplanned Goal") if name in g["t"]): g
            for g in plan["goals"]
        }
        self.assertEqual(by_title["Summer Half"]["s"], "### Summer\n\nHold steady.")
        self.assertEqual(by_title["Autumn 10k"]["s"], "s")
        self.assertEqual(by_title["Cancelled Climb"]["s"], "### Climb\n\nThreshold focus.")
        self.assertNotIn("s", by_title["Unplanned Goal"])
        self.assertTrue(all("m" not in g for g in plan["goals"]))

        start, end = calendar_page.window(TODAY)
        cal = calendar_days.gather(test_db, start, end, TODAY)
        snap = plan_page.snapshot(cal, datetime(2026, 9, 30, 7, 2))
        url_payload = calendar_page.unpack(
            plan_page.plan_url(cal, datetime(2026, 9, 30, 7, 2)).split("#c=")[1]
        )
        self.assertTrue(all("s" not in g for g in snap["goals"]))
        self.assertTrue(all("s" not in g for g in url_payload["goals"]))

    def test_the_plan_file_carries_sorted_science_documents_when_present(self):
        with tempfile.TemporaryDirectory() as s_dir:
            for name, body in [("b_second.md", "# Second\n"), ("a_first.md", "# First\n")]:
                with open(os.path.join(s_dir, name), "w", encoding="utf-8") as handle:
                    handle.write(body)
            with patch.dict(config.data, {"science_dir": s_dir}):
                plan = sync.build(test_db, TODAY)[sync.PLAN]
        self.assertEqual(plan["docs"], [
            {"name": "a_first.md", "body": "# First\n"},
            {"name": "b_second.md", "body": "# Second\n"},
        ])

    def test_the_stamp_is_left_out_of_the_comparison(self):
        index = sync.build(test_db, TODAY)[sync.INDEX]
        self.assertEqual(sync.fingerprint(index), sync.fingerprint({**index, "at": "later"}))

    def test_last_month_on_empty_database_and_isolated_workout_and_mesocycle_sources(self):
        """Each branch of `last_calendar_day()` extends `last_month` on its own, and an empty
        database stays at the window's end."""
        clear_all_tables(test_db)
        self.assertIsNone(test_db.last_calendar_day())
        self.assertEqual(sync.last_month(test_db, TODAY), "2026-11")

        # Isolated live workout past window[1] (no goals, mesocycles, constraints or signals).
        save_workout(test_db, date="2027-01-20", sport_type="running", title="Long run",
                     duration_minutes=90, tss=85)
        self.assertEqual(sync.last_month(test_db, TODAY), "2027-01")

        # Isolated active mesocycle ending past its goal and past the workout.
        goal = test_db.add_objective(title="Winter base", target_date="2027-01-15",
                                     sport_type="running")
        test_db.save_macrocycle(
            objective_id=goal, strategy="Base.", goals_hash="h", constraints_hash="c",
            mesocycles=[{"name": "Extended", "start_date": "2027-01-01",
                         "end_date": "2027-02-28", "focus": "Carry over."}],
        )
        self.assertEqual(sync.last_month(test_db, TODAY), "2027-02")

    def test_future_months_extend_to_scheduled_plan_constraints_signals_and_cap_at_12_months(self):
        """Published month files reach past today + 42d to cover future sessions, active goals,
        active mesocycles, constraints and signals, capped at MAX_MONTHS_AHEAD past today
        (DESIGN_miniapp_storage.md §4)."""
        # Active goal + mesocycle in March 2027 (5 months past 2026-09-30), sessions through
        # February 2027: months run to 2027-03 and `index["end"]` still marks 2027-02-10.
        spring = test_db.add_objective(title="Spring Marathon", target_date="2027-03-14",
                                       sport_type="running")
        test_db.save_macrocycle(
            objective_id=spring, strategy="Build.", goals_hash="h2", constraints_hash="c2",
            mesocycles=[{"name": "Spring Build", "start_date": "2027-01-01",
                         "end_date": "2027-03-14", "focus": "Long runs."}],
        )
        save_workout(test_db, date="2027-02-10", sport_type="running", title="Long run",
                     duration_minutes=90, tss=85)
        files = sync.build(test_db, TODAY)
        self.assertEqual(files[sync.INDEX]["last"], "2027-03")
        self.assertEqual(files[sync.PLAN]["last"], "2027-03")
        self.assertEqual(files[sync.INDEX]["end"], "2027-02-10")
        self.assertIn("calendar/2027-02", files)
        self.assertIn("calendar/2027-03", files)
        self.assertIn("2027-02-10", files["calendar/2027-02"]["days"])
        # The Plan page reads `last` under the name Python writes it.
        self.assertIn("snapshot.last", _read("miniapp", "plan.js"))
        self.assertIn("calendarLast", _read("miniapp", "plan_logic.js"))

        # A constraint in April 2027 extends `last` to 2027-04.
        test_db.add_constraint(title="Ski camp", start_date="2027-04-08", end_date="2027-04-12")
        self.assertEqual(sync.last_month(test_db, TODAY), "2027-04")

        # A daily signal in May 2027 extends `last` to 2027-05.
        test_db.upsert_daily_signal_by_event("ev-may", "2027-05-03", "travel", None, "Trip")
        self.assertEqual(sync.last_month(test_db, TODAY), "2027-05")

        # Voided workouts, archived goals, and superseded plans do not extend `last`.
        with test_db.workout_change(kind="generate") as change:
            change.append(date="2027-07-01", sport_type="running", title="Temp",
                          duration_minutes=40, tss=30)
        with test_db.workout_change(kind="tweak") as change:
            change.void(date="2027-07-01", sport_type="running", reason="dropped")
        called = test_db.add_objective(title="Cancelled", target_date="2027-08-15",
                                       sport_type="running")
        test_db.save_macrocycle(
            objective_id=called, strategy="s", goals_hash="hc", constraints_hash="c",
            mesocycles=[{"name": "Far", "start_date": "2027-06-01", "end_date": "2027-08-15",
                         "focus": "None"}],
        )
        test_db.update_objective(called, status="archived")
        # Supersede `spring`'s macrocycle with one whose mesocycle ends earlier, after first
        # giving it a superseded version ending in June 2027.
        test_db.save_macrocycle(
            objective_id=spring, strategy="Longer.", goals_hash="h3", constraints_hash="c3",
            mesocycles=[{"name": "Old Peak", "start_date": "2027-01-01",
                         "end_date": "2027-06-20", "focus": "Old."}],
        )
        test_db.save_macrocycle(
            objective_id=spring, strategy="Build.", goals_hash="h4", constraints_hash="c4",
            mesocycles=[{"name": "Spring Build", "start_date": "2027-01-01",
                         "end_date": "2027-03-14", "focus": "Long runs."}],
        )
        self.assertEqual(sync.last_month(test_db, TODAY), "2027-05")

        # A goal 2 years out is capped at MAX_MONTHS_AHEAD (2027-09 for TODAY=2026-09-30),
        # and a session past that cap omits `index["end"]`.
        test_db.add_objective(title="Far Future", target_date="2028-11-01", sport_type="running")
        self.assertEqual(sync.last_month(test_db, TODAY), "2027-09")
        save_workout(test_db, date="2028-02-01", sport_type="running", title="Beyond cap",
                     duration_minutes=45, tss=40)
        capped = sync.build(test_db, TODAY)
        self.assertEqual(capped[sync.INDEX]["last"], "2027-09")
        self.assertNotIn("end", capped[sync.INDEX])
        self.assertNotIn("calendar/2027-10", capped)


class AfterCommandTest(FilesTestCase):
    """The step after every command (§6)."""

    def publish(self, expected=11):
        code, out, _err = run_cli(["data", "publish"])
        self.assertIn(f"Updated {expected} files", out)
        FakeBucket.uploads.clear()

    def test_a_database_never_published_uploads_nothing(self):
        use_storage(self)
        sync.after_command()
        run_cli(["calendar", "--no-pull"])
        self.assertEqual(FakeBucket.files, {})

    def test_no_bucket_configured_uploads_nothing(self):
        use_storage(self, bucket_name=None)
        sync.after_command()
        self.assertEqual(FakeBucket.uploads, [])

    def test_an_unchanged_database_uploads_nothing(self):
        use_storage(self)
        self.publish()
        sync.after_command()
        self.assertEqual(FakeBucket.uploads, [])

    def test_science_edits_reupload_only_the_plan_file_and_drop_docs_when_emptied(self):
        use_storage(self)
        key = recipe.page_key(TOKEN)
        plan_name = recipe.file_name(key, sync.PLAN)
        with tempfile.TemporaryDirectory() as s_dir, \
                patch.dict(config.data, {"science_dir": s_dir}):
            self.publish()
            guide = os.path.join(s_dir, "manual.md")
            with open(guide, "w", encoding="utf-8") as handle:
                handle.write("# Manual\n\nVersion 1.\n")
            sync.after_command()
            self.assertEqual(FakeBucket.uploads, [plan_name])
            loaded = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, plan_name)])
            self.assertEqual(loaded["docs"],
                             [{"name": "manual.md", "body": "# Manual\n\nVersion 1.\n"}])

            # Unchanged science/ uploads nothing.
            FakeBucket.uploads.clear()
            sync.after_command()
            self.assertEqual(FakeBucket.uploads, [])

            # Editing the file re-uploads plan with the new text.
            with open(guide, "w", encoding="utf-8") as handle:
                handle.write("# Manual\n\nVersion 2.\n")
            sync.after_command()
            self.assertEqual(FakeBucket.uploads, [plan_name])
            loaded = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, plan_name)])
            self.assertEqual(loaded["docs"][0]["body"], "# Manual\n\nVersion 2.\n")

            # Removing the last file re-uploads plan with "docs" omitted.
            FakeBucket.uploads.clear()
            os.remove(guide)
            sync.after_command()
            self.assertEqual(FakeBucket.uploads, [plan_name])
            loaded = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, plan_name)])
            self.assertNotIn("docs", loaded)

    def test_a_new_activity_uploads_its_months_then_the_index_and_the_progress_last(self):
        use_storage(self)
        self.publish()
        _activity("a0930", TODAY)
        run_cli(["calendar", "--no-pull"])
        key = recipe.page_key(TOKEN)
        # The week of Monday 28 September is whole in both months' files
        # (DESIGN_calendar_week_sheet.md §6).
        self.assertEqual(FakeBucket.uploads, [recipe.file_name(key, "calendar/2026-09"),
                                              recipe.file_name(key, "calendar/2026-10"),
                                              recipe.file_name(key, sync.INDEX),
                                              recipe.file_name(key, sync.PROGRESS)])

    def test_a_terminal_reads_one_line_about_the_upload_and_the_chat_none(self):
        line = "Pages' files updated: 4 file(s) uploaded to the bucket."
        use_storage(self)
        os.environ.pop("STAMIND_VERBOSE", None)
        self.publish()
        started_from(self, "terminal")
        _activity("a0930", TODAY)
        self.assertIn(line, run_cli(["calendar", "--no-pull"])[1])
        # Nothing changed since, so nothing went up and nothing is said.
        self.assertNotIn("Pages' files updated", run_cli(["calendar", "--no-pull"])[1])
        started_from(self, "chat")
        _activity("a0929", "2026-09-29")
        self.assertNotIn("Pages' files updated", run_cli(["calendar", "--no-pull"])[1])
        self.assertEqual(len(FakeBucket.uploads), 8)

    def test_a_line_that_only_printed_help_uploads_nothing(self):
        use_storage(self)
        self.publish()
        _activity("a0930", TODAY)
        run_cli(["goal"])
        self.assertEqual(FakeBucket.uploads, [])

    def test_past_the_time_limit_the_rest_waits_for_the_next_command(self):
        use_storage(self)
        self.publish()
        _activity("a0930", TODAY)
        with patch.object(sync, "UPLOAD_SECONDS", 0):
            sync.after_command()
        self.assertEqual(FakeBucket.uploads, [])
        sync.after_command()
        self.assertEqual(len(FakeBucket.uploads), 4)

    def test_a_failed_upload_goes_to_the_journal_and_status_and_the_command_goes_on(self):
        use_storage(self)
        self.publish()
        _activity("a0930", TODAY)
        FakeBucket.failing = True
        with patch.object(sync.journal, "note") as note:
            sync.after_command()
        labels = [c.kwargs.get("label") for c in note.call_args_list]
        self.assertIn("calendar/2026-09", labels)
        self.assertTrue(all(c.kwargs.get("error") == "HTTP 503" for c in note.call_args_list))
        line = status._page_files_line()
        self.assertIn("calendar/2026-09", line)
        self.assertIn("HTTP 503", line)
        FakeBucket.failing = False
        sync.after_command()
        self.assertIsNone(status._page_files_line())

    def test_a_failed_upload_goes_again_though_its_content_is_the_same(self):
        # The index file that failed after its month went up, and a month two commands
        # raced for: the record's fingerprint already matches (§6 step 3).
        use_storage(self)
        self.publish()
        where = sync.target()
        for label in (sync.INDEX, "calendar/2026-09"):
            test_db.record_page_error(where.address(where.name(label)), label, "HTTP 503")
            self.assertIn("The next command uploads it again", status._page_files_line())
            sync.after_command()
            self.assertIn(where.name(label), FakeBucket.uploads)
            self.assertIsNone(status._page_files_line())

    def test_a_failed_month_older_than_the_window_sends_the_operator_to_publish(self):
        # 30 September: the window starts on 2 September, so no command builds August.
        use_storage(self)
        self.publish()
        where = sync.target()
        august = "calendar/2026-08"
        test_db.record_page_error(where.address(where.name(august)), august, "HTTP 503")
        line = status._page_files_line()
        self.assertIn("sm data publish", line)
        self.assertNotIn("next command", line)

    def test_failed_future_month_retries_while_in_range_and_orphaned_one_sends_to_publish(self):
        use_storage(self)
        goal = test_db.add_objective(title="Feb Race", target_date="2027-02-15",
                                     sport_type="running")
        self.publish(expected=14)
        where = sync.target()
        feb = "calendar/2027-02"
        test_db.record_page_error(where.address(where.name(feb)), feb, "HTTP 503")
        self.assertIn("The next command uploads it again", status._page_files_line())
        # Once the goal is called off, 2027-02 is past `last_month` and no longer rebuilt.
        test_db.update_objective(goal, status="archived")
        self.assertIn("sm data publish", status._page_files_line())

    def test_publish_clears_ghost_error_row_that_never_reached_the_bucket(self):
        """A never-uploaded future month that fails and is later pruned leaves no stuck error
        in `page_files` after `sm data publish`."""
        use_storage(self)
        self.publish()
        where = sync.target()
        goal = test_db.add_objective(title="Feb Race", target_date="2027-02-15",
                                     sport_type="running")
        FakeBucket.failing = True
        sync.after_command()
        FakeBucket.failing = False
        self.assertNotIn((BUCKET, FOLDER, where.name("calendar/2027-02")), FakeBucket.files)
        test_db.update_objective(goal, status="archived")
        self.assertIn("sm data publish", status._page_files_line())
        self.publish(expected=11)
        self.assertIsNone(status._page_files_line())
        self.assertNotIn(where.address(where.name("calendar/2027-02")),
                         test_db.get_page_files())

    def test_backfilled_past_months_auto_upload_and_hold_index_until_complete(self):
        """Pulling an older activity into a published DB uploads the newly covered past
        months automatically, and never uploads `calendar/index` advertising a `first` month
        whose upload has not succeeded yet."""
        use_storage(self)
        self.publish()
        key = recipe.page_key(TOKEN)
        where = sync.target()
        _activity("a0315", "2026-03-15")

        # While the bucket fails, 2026-03 and 2026-04 fail without advancing index.first, and
        # status tells the operator the next command will retry them.
        FakeBucket.failing = True
        sync.after_command()
        old_index = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, where.name(sync.INDEX))])
        self.assertEqual(old_index["first"], "2026-05")
        self.assertIn("The next command uploads it again", status._page_files_line())

        # Once the bucket recovers, the missing past months upload first, then index advances.
        FakeBucket.failing = False
        FakeBucket.uploads.clear()
        sync.after_command()
        self.assertIn(where.name("calendar/2026-03"), FakeBucket.uploads)
        self.assertIn(where.name("calendar/2026-04"), FakeBucket.uploads)
        self.assertIn(where.name(sync.INDEX), FakeBucket.uploads)
        self.assertLess(
            FakeBucket.uploads.index(where.name("calendar/2026-03")),
            FakeBucket.uploads.index(where.name(sync.INDEX)),
        )
        new_index = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, where.name(sync.INDEX))])
        self.assertEqual(new_index["first"], "2026-03")
        self.assertIsNone(status._page_files_line())

    def test_failed_new_future_month_holds_index_and_plan_until_it_uploads(self):
        use_storage(self)
        self.publish()
        key = recipe.page_key(TOKEN)
        where = sync.target()
        test_db.add_objective(title="Jan Race", target_date="2027-01-10", sport_type="running")

        # Fail only 2027-01 while allowing 2026-12, index and plan to pass if attempted.
        jan_name = where.name("calendar/2027-01")
        orig_upload = FakeBucket.upload

        def fail_jan(self_b, name, data, seconds=bucket.SECONDS):
            if name == jan_name:
                raise bucket.BucketError(503)
            orig_upload(self_b, name, data, seconds)

        with patch.object(FakeBucket, "upload", fail_jan):
            sync.after_command()
        # 2026-12 uploaded, 2027-01 failed, so index and plan both stay at last=2026-11.
        self.assertIn(where.name("calendar/2026-12"), FakeBucket.uploads)
        self.assertNotIn(where.name(sync.INDEX), FakeBucket.uploads)
        self.assertNotIn(where.name(sync.PLAN), FakeBucket.uploads)
        idx = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, where.name(sync.INDEX))])
        plan = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, where.name(sync.PLAN))])
        self.assertEqual((idx["last"], plan["last"]), ("2026-11", "2026-11"))

        # Next command retries 2027-01 and advances index and plan to 2027-01.
        FakeBucket.uploads.clear()
        sync.after_command()
        self.assertIn(jan_name, FakeBucket.uploads)
        self.assertIn(where.name(sync.INDEX), FakeBucket.uploads)
        self.assertIn(where.name(sync.PLAN), FakeBucket.uploads)
        idx = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, where.name(sync.INDEX))])
        plan = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, where.name(sync.PLAN))])
        self.assertEqual((idx["last"], plan["last"]), ("2027-01", "2027-01"))

    def test_upload_budget_exhausted_mid_extension_resumes_before_index_and_plan(self):
        use_storage(self)
        self.publish()
        key = recipe.page_key(TOKEN)
        where = sync.target()
        test_db.add_objective(title="Jan Race", target_date="2027-01-10", sport_type="running")

        # Allow exactly one upload before the 3-second deadline expires.
        ticks = iter([0.0, 0.5, 5.0, 5.0])
        with patch.object(sync.time, "monotonic", side_effect=lambda: next(ticks)):
            sync.after_command()
        self.assertEqual(FakeBucket.uploads, [where.name("calendar/2026-12")])
        self.assertNotIn(where.name(sync.INDEX), FakeBucket.uploads)
        self.assertNotIn(where.name(sync.PLAN), FakeBucket.uploads)

        # The next command finishes 2027-01, then uploads index and plan.
        FakeBucket.uploads.clear()
        sync.after_command()
        self.assertIn(where.name("calendar/2027-01"), FakeBucket.uploads)
        self.assertIn(where.name(sync.INDEX), FakeBucket.uploads)
        self.assertIn(where.name(sync.PLAN), FakeBucket.uploads)
        idx = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, where.name(sync.INDEX))])
        plan = recipe.unseal(key, FakeBucket.files[(BUCKET, FOLDER, where.name(sync.PLAN))])
        self.assertEqual((idx["last"], plan["last"]), ("2027-01", "2027-01"))


class PublishTest(FilesTestCase):
    """`sm data publish` and `sm data unpublish` (§9)."""

    def names(self, folder=FOLDER):
        return sorted(n for (b, f, n) in FakeBucket.files if f == folder)

    def expected(self, token=TOKEN):
        key = recipe.page_key(token)
        return sorted(recipe.file_name(key, label)
                      for label in sync.build(test_db, TODAY, every_month=True))

    def test_publish_checks_the_setup_then_uploads_every_file(self):
        use_storage(self)
        _code, out, _err = run_cli(["data", "publish"])
        # The test file of check 3 is gone with the fill, and is not counted.
        self.assertEqual(out.strip(), f"✓ Updated 11 files, removed 0 in GCS bucket {BUCKET}.")
        self.assertEqual(self.names(), self.expected())
        self.assertEqual(len(test_db.get_page_files()), 11)
        self.assertNotIn(KEY, out)

    def test_publish_skips_index_and_plan_when_a_month_upload_fails(self):
        use_storage(self)
        where = sync.target()
        sep_name = where.name("calendar/2026-09")
        orig_upload = FakeBucket.upload

        def fail_sep(self_b, name, data, seconds=bucket.SECONDS):
            if name == sep_name:
                raise bucket.BucketError(503)
            orig_upload(self_b, name, data, seconds)

        with patch.object(FakeBucket, "upload", fail_sep):
            _code, out, _err = run_cli(["data", "publish"])
        self.assertIn("calendar/2026-09", out)
        self.assertFalse(sync.published(test_db, where))
        self.assertNotIn((BUCKET, FOLDER, where.name(sync.INDEX)), FakeBucket.files)
        self.assertNotIn((BUCKET, FOLDER, where.name(sync.PLAN)), FakeBucket.files)

    def test_a_failed_check_names_the_step_and_nothing_is_uploaded(self):
        use_storage(self)
        FakeBucket.listable = True
        _code, out, _err = run_cli(["data", "publish"])
        self.assertIn("Storage Legacy Object Reader", out)
        self.assertIn("step 4", out)
        self.assertEqual(test_db.get_page_files(), {})

    def test_no_bucket_is_named_in_the_config(self):
        use_storage(self, bucket_name=None)
        _code, out, _err = run_cli(["data", "publish"])
        self.assertIn("google.storage_bucket", out)

    def test_both_commands_stop_at_a_folder_another_database_published(self):
        use_storage(self)
        FakeBucket.files[(BUCKET, FOLDER, "someone-elses")] = b"x"
        for command in ("publish", "unpublish"):
            _code, out, _err = run_cli(["data", command])
            self.assertIn("another database published", out)
        self.assertEqual(self.names(), ["someone-elses"])

    def test_force_goes_on_and_the_stranger_goes(self):
        use_storage(self)
        FakeBucket.files[(BUCKET, FOLDER, "someone-elses")] = b"x"
        _code, out, _err = run_cli(["data", "publish", "--force"])
        self.assertEqual(self.names(), self.expected())
        self.assertIn("removed 1 in GCS bucket", out)

    def test_after_a_new_bot_token_publish_passes_and_the_old_names_go(self):
        use_storage(self)
        run_cli(["data", "publish"])
        new = "123456789:AAANewTokenAfterARevocation"
        use_storage(self, token=new)
        self.assertEqual(sync.button_params(test_db), "")
        _code, out, _err = run_cli(["data", "publish"])
        self.assertNotIn("another database", out)
        self.assertEqual(self.names(), self.expected(new))

    def test_unpublish_empties_the_record_and_deletes_its_own_folder_only(self):
        use_storage(self)
        run_cli(["data", "publish"])
        FakeBucket.files[(BUCKET, "987654321", "another-bots")] = b"x"
        _code, out, _err = run_cli(["data", "unpublish"])
        self.assertIn("gone from the bucket", out)
        self.assertEqual(self.names(), [])
        self.assertEqual(self.names("987654321"), ["another-bots"])
        self.assertEqual(test_db.get_page_files(), {})
        _activity("a0930", TODAY)
        sync.after_command()
        self.assertEqual(self.names(), [])


def _proposal(cards=1, page=True):
    """A proposal as the queue keeps it, with its page or, saved before step 2, without."""
    payload = {"text": "long", "answers": [], "proposal": {}, "dates": [TODAY],
               "written_upto": 0}
    if page:
        payload["page"] = {"summary": "Rough night.", "notice": "",
                           "cards": [{"line": f"card {n}"} for n in range(cards)]}
    item_id = test_db.queue_item("proposal", f"2026-09-30T06:0{cards}:00", payload,
                                 datetime(2026, 9, 30, 6, cards).astimezone())
    return test_db.get_queue_item(item_id)


class ProposalFileTest(FilesTestCase):
    """The proposal's file and its button (DESIGN_short_messages.md §5, §6.2)."""

    def test_the_newest_proposal_is_the_file_and_one_saved_without_a_page_is_none(self):
        self.assertNotIn(sync.PROPOSAL, sync.build(test_db, TODAY))
        _proposal(page=False)
        self.assertNotIn(sync.PROPOSAL, sync.build(test_db, TODAY))
        _proposal(cards=1)
        newest = _proposal(cards=2)
        file = sync.build(test_db, TODAY)[sync.PROPOSAL]
        self.assertEqual((file["id"], len(file["cards"])), (newest["id"], 2))
        # Built from the database, so `sm data publish` builds it too.
        self.assertIn(sync.PROPOSAL, sync.build(test_db, TODAY, every_month=True))

    def test_the_button_uploads_the_proposal_first(self):
        use_storage(self)
        run_cli(["data", "publish"])
        item = _proposal()
        FakeBucket.uploads = []
        button = sync.page_button(test_db, item)
        where = sync.target()
        self.assertEqual(FakeBucket.uploads[0], where.name(sync.PROPOSAL))
        self.assertEqual(button["url"],
                         f"https://jlehen.github.io/Stamind/miniapp/details.html"
                         f"#p={item['id']}&k={KEY}&b={BUCKET}&f={FOLDER}")

    def test_no_button_where_the_pages_are_not_published(self):
        use_storage(self)
        self.assertIsNone(sync.page_button(test_db, _proposal()))


class ButtonTest(FilesTestCase):
    """What the bot's buttons carry, and the status line (§8, §10)."""

    def test_the_button_carries_the_key_only_once_published(self):
        use_storage(self)
        self.assertEqual(sync.button_params(test_db), "")
        self.assertIn("never published", status._page_files_line())
        run_cli(["data", "publish"])
        params = sync.button_params(test_db)
        self.assertEqual(params, f"&k={KEY}&b={BUCKET}&f={FOLDER}")
        self.assertIsNone(status._page_files_line())

    def test_a_first_publish_whose_index_file_failed_is_not_published(self):
        # The failed upload leaves a row with its error and no fingerprint (§6 step 1).
        use_storage(self)
        where = sync.target()
        test_db.record_page_error(where.address(where.name(sync.INDEX)), sync.INDEX,
                                  "HTTP 503")
        self.assertEqual(sync.button_params(test_db), "")
        sync.after_command()
        self.assertEqual(FakeBucket.uploads, [])

    def test_what_storage_and_gym_add_come_out_of_the_published_budget(self):
        # Seed incompressible titles across the window so the snapshot exceeds
        # PUBLISHED_BUDGET_BYTES and fit() must trim; subtracting len(tail) keeps the
        # combined size within budget and trims more when gym= is present.
        with test_db.workout_change(kind="generate") as change:
            for offset in range(-20, 25):
                day = clock.shift(TODAY, offset)
                noise = "".join(
                    hashlib.sha256(f"{day}-{i}".encode()).hexdigest() for i in range(6)
                )
                change.append(
                    date=day, sport_type="running", title=noise,
                    description="Steady.", duration_minutes=45, tss=50,
                )
        start, end = calendar_page.window(TODAY)
        cal = calendar_days.gather(test_db, start, end, TODAY)
        storage = "&k=" + "x" * 100
        gym = "g" * 1900
        base = calendar_page.calendar_url(cal, datetime(2026, 9, 30, 7, 2), storage)
        url = calendar_page.calendar_url(cal, datetime(2026, 9, 30, 7, 2), storage, gym=gym)
        base_packed = base.split("#c=")[1].split("&k=")[0]
        packed, tail = url.split("#c=")[1].split("&k=")
        full_tail = "&k=" + tail
        self.assertEqual(full_tail, f"{storage}&gym={gym}")
        self.assertLess(len(packed), len(base_packed))
        self.assertLessEqual(
            len(packed) + len(full_tail), calendar_page.PUBLISHED_BUDGET_BYTES,
        )
        # Unpublished calendar ignores a stray gym argument.
        unpub = calendar_page.calendar_url(cal, datetime(2026, 9, 30, 7, 2), "", gym=gym)
        self.assertNotIn("&gym=", unpub)
        # Whole published keyboard stays under Telegram's ~9.9 KB limit with max gym +
        # calendar plus bucket-only Plan and Progress cells.
        gym_url = f"https://jlehen.github.io/Stamind/miniapp/#z={gym}{storage}"
        plan_url = plan_page.published_plan_url(storage)
        prog_url = progress_page.progress_url(storage)
        self.assertEqual(plan_url, f"{plan_page.PAGE_URL}#{storage.lstrip('&')}")
        self.assertEqual(prog_url, f"{progress_page.PAGE_URL}#{storage.lstrip('&')}")
        total = sum(len(u.encode()) for u in (url, gym_url, plan_url, prog_url))
        self.assertLess(total, 9500)

    def test_no_bucket_means_no_status_line(self):
        use_storage(self, bucket_name=None)
        self.assertIsNone(status._page_files_line())

    def test_sync_build_includes_month_llm_export_with_stable_fingerprint(self):
        rows = [{"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4, "reps_high": 6,
                 "load_kg": 140.0}]
        save_workout(test_db, "2026-10-02", "strength_training", "Gym A",
                     description="[Gym A]\nBuild legs.", prescribed_sets=rows)
        gym = test_db.get_workout("2026-10-02", "strength_training")
        first = sync.build(test_db, TODAY)
        second = sync.build(test_db, TODAY)
        oct_file = first["calendar/2026-10"]
        day = oct_file["days"]["2026-10-02"]
        llm = day["llm"]
        self.assertEqual(llm["r"], gym["revision_id"])
        self.assertIn("- Squat: belt squat — 3×4–6 @ 140 kg", llm["text"])
        self.assertNotIn("## Injuries & preferences", llm["text"])
        self.assertEqual(day["gym_session"]["v"], 2)
        self.assertEqual(day["gym_session"]["r"], gym["revision_id"])
        self.assertEqual(day["gym_session"]["d"], "2026-10-02")
        self.assertEqual(day["gym_session"]["x"],
                         [{"n": "SQUAT/BELT_SQUAT", "s": 3, "lo": 4, "hi": 6, "kg": 140.0}])
        # The button's own snapshot does not carry `gym_session`, keeping its budget free.
        cal = calendar_days.gather(test_db, *calendar_page.window(TODAY), TODAY)
        snap, _sheets = calendar_page.snapshot(cal, datetime(2026, 9, 30, 7, 2))
        self.assertNotIn("gym_session", snap["days"]["2026-10-02"])
        # The calendar page reads `gym_session` under the name Python writes it.
        cal_js = _read("miniapp", "calendar.js")
        self.assertIn("(snapshot.days[iso] || {}).gym_session", cal_js)
        self.assertIn('nav.openLink("index.html", { s: encodeSession(session) })', cal_js)
        self.assertEqual(sync.fingerprint(first["calendar/2026-10"]),
                         sync.fingerprint(second["calendar/2026-10"]))


class CalendarListFilesTest(FilesTestCase):
    """Month-file data added for the Calendar's List tab (DESIGN_calendar_list_view.md §4.2, §9)."""

    def _watch_sets(self, activity_id, rows):
        now = datetime(2026, 9, 25, 8, 0).astimezone()
        test_db.store_exercise_sets(activity_id, rows, now)

    def test_metric_chips_thresholds_rounding_and_no_distance(self):
        act = {
            "duration_sec": 3600.0,
            "distance_km": 58.1,
            "elevation_gain_m": 610.4,
            "avg_hr": 148,
            "bike_avg_watts": 215,
            "rpe": 7,
            "tss": 66.4,
        }
        self.assertEqual(calendar_files.metric_chips(act),
                         ["↑ 610 m", "HR 148", "215 W", "RPE 7", "Load 66"])
        # Elevation below 50 m is omitted; exactly 50 m is kept.
        self.assertEqual(calendar_files.metric_chips({"elevation_gain_m": 49.9, "tss": 0.4}), [])
        self.assertEqual(calendar_files.metric_chips({"elevation_gain_m": 50.0}), ["↑ 50 m"])
        # Load falls back to activity_load (sRPE) when measured TSS is absent.
        self.assertEqual(
            calendar_files.metric_chips({"duration_sec": 3600.0, "rpe": 6, "tss": None,
                                         "avg_hr": 0, "bike_avg_watts": 0}),
            ["RPE 6", "Load 60"],
        )

    def test_strength_sets_planned_watch_unplanned_and_unread(self):
        settings.write("strength-sets-since", "2026-09-01")
        prescribed = [{"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 4,
                       "reps_high": 6, "load_kg": 140.0}]
        save_workout(test_db, date="2026-09-24", sport_type=STRENGTH_TYPE, title="Legs",
                     duration_minutes=50, prescribed_sets=prescribed)
        session = test_db.get_workout("2026-09-24", STRENGTH_TYPE)

        # 1. Watch-recorded sets against planned lines include "graded by time and load".
        test_db.save_completed_activity(
            activity_id="watch-gym", date="2026-09-24", start_time="2026-09-24 18:00:00",
            activity_name="Strength", activity_type=STRENGTH_TYPE, duration_sec=3000.0,
            distance_km=0.0, elevation_gain_m=0.0, avg_hr=115, max_hr=140, rpe=6, tss=50.0,
        )
        # Before sets are read, `activity_lines` returns `[SETS_NOT_READ]` and `sets` is omitted.
        cal_unread = calendar_days.gather(test_db, "2026-09-24", "2026-09-24", TODAY)
        [unread_card] = calendar_files.cards(cal_unread, cal_unread.days[0])
        self.assertNotIn("sets", unread_card)
        self.assertEqual(unread_card["m"], ["HR 115", "RPE 6", "Load 50"])

        self._watch_sets("watch-gym", [
            {"seq": 1, "set_type": ACTIVE, "exercise": "SQUAT/BELT_SQUAT",
             "garmin_name": "BELT_SQUAT", "reps": 5, "load_kg": 140.0,
             "duration_sec": 30.0, "named_by": GARMIN},
            {"seq": 2, "set_type": ACTIVE, "exercise": "SQUAT/BELT_SQUAT",
             "garmin_name": "BELT_SQUAT", "reps": 5, "load_kg": 140.0,
             "duration_sec": 30.0, "named_by": GARMIN},
            {"seq": 3, "set_type": ACTIVE, "exercise": "SQUAT/BELT_SQUAT",
             "garmin_name": "BELT_SQUAT", "reps": 5, "load_kg": 140.0,
             "duration_sec": 30.0, "named_by": GARMIN},
        ])
        cal_watch = calendar_days.gather(test_db, "2026-09-24", "2026-09-24", TODAY)
        [watch_card] = calendar_files.cards(cal_watch, cal_watch.days[0])
        self.assertEqual(watch_card["sets"], {
            "h": "3 of 3 planned sets · 1 of 1 exercises · graded by time and load",
            "rows": ["✅ Squat: belt squat"],
        })

        # 2. Gym log against planned lines omits "graded by time and load".
        log = {"v": 2, "r": session["revision_id"], "d": "2026-09-24", "st": "18:02",
               "en": "19:05",
               "x": [{"n": "SQUAT/BELT_SQUAT", "p": 1, "sets": [[5, 140, 40]]}]}
        test_db.save_gym_log("watch-gym", log["r"], json.dumps(log))
        cal_logged = calendar_days.gather(test_db, "2026-09-24", "2026-09-24", TODAY)
        [logged_card] = calendar_files.cards(cal_logged, cal_logged.days[0])
        self.assertEqual(logged_card["sets"], {
            "h": "1 of 3 planned sets · 1 of 1 exercises",
            "rows": ["❌ Squat: belt squat, 1 of 3 sets: 1×5 @ 140"],
        })

        # 3. Extra (unplanned) strength activity and broken rest day both carry `sets` and `m`.
        save_workout(test_db, date="2026-09-25", sport_type="rest", title="Rest",
                     duration_minutes=0, tss=0)
        for act_id, day in (("rest-gym", "2026-09-25"), ("extra-gym", "2026-09-26")):
            test_db.save_completed_activity(
                activity_id=act_id, date=day, start_time=f"{day} 10:00:00",
                activity_name="Bonus lift", activity_type=STRENGTH_TYPE, duration_sec=2400.0,
                distance_km=0.0, elevation_gain_m=0.0, avg_hr=110, max_hr=135, rpe=5, tss=33.0,
            )
            self._watch_sets(act_id, [
                {"seq": 1, "set_type": ACTIVE, "exercise": "PULL_UP/PULL_UP",
                 "garmin_name": "PULL_UP", "reps": 8, "load_kg": None,
                 "duration_sec": 25.0, "named_by": GARMIN},
            ])
        cal_more = calendar_days.gather(test_db, "2026-09-25", "2026-09-26", TODAY)
        [rest_card] = calendar_files.cards(cal_more, cal_more.days[0])
        [extra_card] = calendar_files.cards(cal_more, cal_more.days[1])
        self.assertEqual(rest_card["rest"], 1)
        self.assertEqual(rest_card["w"], "Trained")
        self.assertEqual(rest_card["m"], ["HR 110", "RPE 5", "Load 33"])
        self.assertEqual(rest_card["sets"], {"h": "Logged sets", "rows": ["pull up 1×8"]})
        self.assertNotIn("rest", extra_card)
        self.assertEqual(extra_card["w"], "Extra")
        self.assertEqual(extra_card["m"], ["HR 110", "RPE 5", "Load 33"])
        self.assertEqual(extra_card["sets"], {"h": "Logged sets", "rows": ["pull up 1×8"]})

    def test_ahead_covers_sessions_written_rest_empty_schedule_and_past(self):
        with test_db.workout_change(kind="generate") as change:
            change.append(date=TODAY, sport_type="cycling", title="Tempo ride",
                          duration_minutes=75, summary="3 × 12 min at tempo")
            change.append(date="2026-10-01", sport_type="rest", title="Full Rest",
                          duration_minutes=0, summary="Feet up.")
            change.append(date="2026-10-04", sport_type="yoga", title="Mobility",
                          duration_minutes=None)
        # 2026-10-02 already has Tempo run (no summary); 2026-10-03 is empty inside schedule
        # (`schedule_end` is 2026-10-04); 2026-10-05 is outside the schedule.
        cal = calendar_days.gather(test_db, "2026-09-28", "2026-10-06", TODAY)
        by_date = {d.date: d for d in cal.days}

        # Past day never has ahead items.
        self.assertEqual(calendar_files.ahead(cal, by_date["2026-09-29"]), [])
        # Today before training: carries duration and summary.
        self.assertEqual(calendar_files.ahead(cal, by_date[TODAY]), [
            {"i": "🚴", "t": "Tempo ride", "g": "ahead", "n": "75 min",
             "sub": "3 × 12 min at tempo"}])
        # Written rest day emits the canonical rest item with no `n` or `sub`.
        self.assertEqual(calendar_files.ahead(cal, by_date["2026-10-01"]), [
            {"i": "🛌", "t": "Rest day", "g": "ahead", "rest": 1}])
        # Future session without summary omits `sub`; session without duration omits `n`.
        self.assertEqual(calendar_files.ahead(cal, by_date["2026-10-02"]), [
            {"i": "🏃", "t": "Tempo run", "g": "ahead", "n": "45 min"}])
        self.assertEqual(calendar_files.ahead(cal, by_date["2026-10-04"]), [
            {"i": "🧘", "t": "Mobility", "g": "ahead"}])
        # Empty day inside the schedule gets a rest item; outside gets none.
        self.assertEqual(calendar_files.ahead(cal, by_date["2026-10-03"]), [
            {"i": "🛌", "t": "Rest day", "g": "ahead", "rest": 1}])
        self.assertEqual(calendar_files.ahead(cal, by_date["2026-10-05"]), [])

        # Once today's activity is recorded, today's session leaves `ahead`.
        test_db.save_completed_activity(
            activity_id="ride-today", date=TODAY, start_time=f"{TODAY} 14:00:00",
            activity_name="Ride", activity_type="cycling", duration_sec=4500.0,
            distance_km=34.0, elevation_gain_m=100.0, avg_hr=148, max_hr=170, rpe=7, tss=66.0,
        )
        cal_done = calendar_days.gather(test_db, TODAY, TODAY, TODAY)
        self.assertEqual(calendar_files.ahead(cal_done, cal_done.days[0]), [])

    def test_ahead_written_rest_day_today_before_and_after_violation(self):
        with test_db.workout_change(kind="generate") as change:
            change.append(date=TODAY, sport_type="rest", title="Rest", duration_minutes=0)
        cal_before = calendar_days.gather(test_db, TODAY, TODAY, TODAY)
        self.assertEqual(calendar_files.ahead(cal_before, cal_before.days[0]), [
            {"i": "🛌", "t": "Rest day", "g": "ahead", "rest": 1}])
        self.assertEqual(calendar_files.cards(cal_before, cal_before.days[0]), [])

        _activity("viol-today", TODAY)
        cal_after = calendar_days.gather(test_db, TODAY, TODAY, TODAY)
        self.assertEqual(calendar_files.ahead(cal_after, cal_after.days[0]), [])
        self.assertEqual([c["w"] for c in calendar_files.cards(cal_after, cal_after.days[0])],
                         ["Trained"])

    def test_ahead_today_empty_rest_is_omitted_when_extra_activity_exists(self):
        # Empty day today inside the schedule: rest item before activity, none after an extra.
        cal_before = calendar_days.gather(test_db, TODAY, "2026-10-02", TODAY)
        self.assertEqual(calendar_files.ahead(cal_before, cal_before.days[0]), [
            {"i": "🛌", "t": "Rest day", "g": "ahead", "rest": 1}])
        _activity("extra-today", TODAY)
        cal_after = calendar_days.gather(test_db, TODAY, "2026-10-02", TODAY)
        self.assertEqual(calendar_files.ahead(cal_after, cal_after.days[0]), [])
        self.assertEqual([c["w"] for c in calendar_files.cards(cal_after, cal_after.days[0])],
                         ["Extra"])

    def test_ahead_and_cards_today_empty_rest_with_light_activity_matches_written_rest(self):
        # Empty scheduled day today with a light (< 25) activity keeps Rest day on Planned
        # and emits Extra on Done, matching a written rest day on today.
        coach_cfg = dict(config.data.get("coach") or {})
        coach_cfg["minor_activity_load_threshold"] = 25.0
        with patch.dict(config.data, {"coach": coach_cfg}):
            test_db.save_completed_activity(
                activity_id="light-today", date=TODAY, start_time=f"{TODAY} 10:00:00",
                activity_name="Easy Walk", activity_type="walking", duration_sec=4200.0,
                distance_km=4.5, elevation_gain_m=20.0, avg_hr=92, max_hr=105, rpe=1, tss=15.0,
            )
            cal_empty = calendar_days.gather(test_db, TODAY, "2026-10-05", TODAY)
            empty_ahead = calendar_files.ahead(cal_empty, cal_empty.days[0])
            empty_cards = calendar_files.cards(cal_empty, cal_empty.days[0])
            self.assertEqual(empty_ahead, [
                {"i": "🛌", "t": "Rest day", "g": "ahead", "rest": 1}])
            self.assertEqual(empty_cards, [
                {"i": "🥾", "t": "Easy Walk", "w": "Extra", "g": "extra",
                 "n": "70 min · 4.5 km", "m": ["HR 92", "RPE 1", "Load 15"]}])

            with test_db.workout_change(kind="generate") as change:
                change.append(date=TODAY, sport_type="rest", title="Rest", duration_minutes=0)
            cal_written = calendar_days.gather(test_db, TODAY, "2026-10-05", TODAY)
            self.assertEqual(calendar_files.ahead(cal_written, cal_written.days[0]), empty_ahead)
            self.assertEqual(calendar_files.cards(cal_written, cal_written.days[0]), empty_cards)

            # A light activity outside the schedule (past schedule_end) emits no ahead rest item.
            test_db.save_completed_activity(
                activity_id="light-off", date="2026-10-05", start_time="2026-10-05 10:00:00",
                activity_name="Off Spin", activity_type="cycling", duration_sec=2400.0,
                distance_km=15.0, elevation_gain_m=10.0, avg_hr=120, max_hr=140, rpe=None, tss=14.0,
            )
            cal_off = calendar_days.gather(test_db, TODAY, "2026-10-05", TODAY)
            self.assertEqual(calendar_files.ahead(cal_off, cal_off.days[-1]), [])

    def test_change_notes_and_month_files_vs_snapshot(self):
        # Write a long ride, then adapt it shorter with a reason.
        with test_db.workout_change(kind="generate") as change:
            change.append(date="2026-09-28", sport_type="cycling", title="Long ride",
                          duration_minutes=150, tss=100)
        written = test_db.get_workout("2026-09-28", "cycling")
        with test_db.workout_change(kind="adapt") as change:
            change.append(date="2026-09-28", sport_type="cycling", title="Long ride",
                          duration_minutes=120, tss=80, lineage_id=written["id"],
                          reason="heavy legs")
        cal = calendar_days.gather(test_db, "2026-09-01", "2026-10-31", TODAY)
        by_date = {d.date: d for d in cal.days}

        # `change_notes` uses `<title>: <what>` without the reason quoted in the day sheet.
        self.assertEqual(calendar_files.change_notes(by_date["2026-09-28"]),
                         ["Long ride: cut from 150 to 120 min"])

        files = calendar_files.month_files(cal)
        self.assertEqual(files["calendar/2026-09"]["days"]["2026-09-28"]["changes"],
                         ["Long ride: cut from 150 to 120 min"])
        self.assertEqual(files["calendar/2026-10"]["days"]["2026-10-02"]["ahead"],
                         [{"i": "🏃", "t": "Tempo run", "g": "ahead", "n": "45 min"}])
        self.assertNotIn("ahead", files["calendar/2026-09"]["days"]["2026-09-28"])

        # Neither `ahead` nor `changes` enters the `#c=` button snapshot.
        win_cal = calendar_days.gather(test_db, *calendar_page.window(TODAY), TODAY)
        payload, _sheets = calendar_page.snapshot(win_cal, datetime(2026, 9, 30, 7, 2))
        for entry in payload["days"].values():
            self.assertNotIn("ahead", entry)
            self.assertNotIn("changes", entry)


if __name__ == "__main__":
    unittest.main()
