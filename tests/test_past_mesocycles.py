"""Keeping past goals and mesocycles across call-offs and plan replacements
(DESIGN_keep_past_plans.md §9).
"""
import unittest
from datetime import datetime

from tests import test_db_path
from tests.helpers import bind_test_db, clear_all_tables, pin_clock, run_cli, save_workout

test_db = bind_test_db(test_db_path("test_past_mesocycles.db"))

from stamind import calendar_days, clock, timeline_rows
from stamind.cli.common import deload_heads
from stamind.cli.render import calendar_files, calendar_page, plan_page, progress_page

AT = datetime(2026, 12, 12, 7, 0)


def _meso(name, start, end, deload=None, focus="focus"):
    row = {"name": name, "start_date": start, "end_date": end, "focus": focus}
    if deload is not None:
        row["deload_start"] = deload
    return row


def _goal(title, target, sport="cycling", description=""):
    return test_db.add_objective(
        title=title, target_date=target, sport_type=sport, description=description,
    )


def _plan(goal_id, *mesos, strategy="strategy"):
    return test_db.save_macrocycle(
        objective_id=goal_id, strategy=strategy, goals_hash="gh", constraints_hash="ch",
        mesocycles=list(mesos),
    )


class PastMesocyclesBase(unittest.TestCase):
    def setUp(self):
        global test_db
        test_db = bind_test_db(test_db_path("test_past_mesocycles.db"), fresh=False)
        clear_all_tables(test_db)


class TestCallOffAndReinstate(PastMesocyclesBase):
    """Calling a goal off stamps `archived_on`, clips its timeline at yesterday, and
    reinstating restores the untouched rows (§2.1–§2.3, §3)."""

    def test_calling_off_clips_inflight_drops_future_and_adjusts_deloads(self):
        pin_clock(self, "2026-12-09")
        gid = _goal("Alpe du Zwift", "2026-12-22", "cycling", "Climb target")
        _plan(
            gid,
            _meso("Base", "2026-10-01", "2026-10-25", deload="2026-10-19"),
            _meso("Build", "2026-10-26", "2026-11-29", deload="2026-11-23"),
            _meso("Peak", "2026-11-30", "2026-12-15", deload="2026-12-10"),
            _meso("Taper", "2026-12-16", "2026-12-22"),
        )
        test_db.update_objective(gid, status="archived")
        self.assertEqual(test_db.get_objective(gid)["archived_on"], "2026-12-09")

        # Archiving again on a later day preserves the original archived_on stamp.
        pin_clock(self, "2026-12-15")
        test_db.update_objective(gid, status="archived")
        self.assertEqual(test_db.get_objective(gid)["archived_on"], "2026-12-09")

        timeline = test_db.get_mesocycle_timeline()
        self.assertEqual(
            [(m["name"], m["start_date"], m["end_date"], m["deload_start"]) for m in timeline],
            [
                ("Base", "2026-10-01", "2026-10-25", "2026-10-19"),
                ("Build", "2026-10-26", "2026-11-29", "2026-11-23"),
                # Peak is clipped to Dec 8; its Dec 10 deload hadn't started and drops.
                ("Peak", "2026-11-30", "2026-12-08", None),
            ],
        )

    def test_deload_already_started_before_cutoff_is_preserved(self):
        pin_clock(self, "2026-12-09")
        gid = _goal("Alpe du Zwift", "2026-12-22", "cycling")
        _plan(gid, _meso("Peak", "2026-11-30", "2026-12-15", deload="2026-12-06"))
        test_db.update_objective(gid, status="archived")

        [peak] = test_db.get_mesocycle_timeline()
        self.assertEqual((peak["start_date"], peak["end_date"]), ("2026-11-30", "2026-12-08"))
        self.assertEqual(peak["deload_start"], "2026-12-06")

    def test_reinstating_clears_archived_on_and_restores_original_mesocycles(self):
        pin_clock(self, "2026-12-09")
        gid = _goal("Alpe du Zwift", "2026-12-22", "cycling")
        _plan(
            gid,
            _meso("Peak", "2026-11-30", "2026-12-15", deload="2026-12-10"),
            _meso("Taper", "2026-12-16", "2026-12-22"),
        )
        test_db.update_objective(gid, status="archived")
        test_db.update_objective(gid, status="active")
        self.assertIsNone(test_db.get_objective(gid)["archived_on"])

        timeline = test_db.get_mesocycle_timeline()
        self.assertEqual(
            [(m["name"], m["start_date"], m["end_date"], m["deload_start"]) for m in timeline],
            [
                ("Peak", "2026-11-30", "2026-12-15", "2026-12-10"),
                ("Taper", "2026-12-16", "2026-12-22", None),
            ],
        )

    def test_reinstating_beside_newer_plan_never_overlaps(self):
        pin_clock(self, "2026-12-09")
        old_goal = _goal("Alpe du Zwift", "2026-12-22", "cycling")
        _plan(old_goal, _meso("Old Peak", "2026-11-30", "2026-12-22", deload="2026-12-15"))
        test_db.update_objective(old_goal, status="archived")

        new_goal = _goal("Ski", "2027-04-09", "ski_touring")
        _plan(new_goal, _meso("Ski Base", "2026-12-09", "2027-01-10"))
        test_db.update_objective(old_goal, status="active")

        timeline = test_db.get_mesocycle_timeline()
        self.assertEqual(
            [(m["name"], m["start_date"], m["end_date"]) for m in timeline],
            [("Old Peak", "2026-11-30", "2026-12-08"), ("Ski Base", "2026-12-09", "2027-01-10")],
        )

    def test_archived_goal_with_null_archived_on_is_skipped(self):
        pin_clock(self, "2026-11-04")
        gid = _goal("Legacy Off", "2026-12-22", "cycling")
        _plan(gid, _meso("V1", "2026-10-01", "2026-11-15"))
        pin_clock(self, "2026-11-10")
        _plan(gid, _meso("V2", "2026-11-10", "2026-12-22"))
        test_db.update_objective(gid, status="archived", archived_on=None)

        self.assertEqual(test_db.get_mesocycle_timeline(), [])

    def test_called_off_before_or_on_day_one_produces_zero_mesocycles(self):
        pin_clock(self, "2026-12-15")
        gid = _goal("Future", "2027-02-01", "running")
        _plan(gid, _meso("Base", "2026-12-15", "2027-01-15"))
        test_db.update_objective(gid, status="archived")
        self.assertEqual(test_db.get_mesocycle_timeline(), [])

    def test_update_objective_preserves_archived_on_without_status_transition(self):
        # Legacy archived row with NULL archived_on must stay NULL when edited with
        # status="archived" (no status transition -> never fabricate a call-off date).
        pin_clock(self, "2026-12-12")
        legacy = _goal("Legacy Off", "2026-11-15", "running")
        test_db.update_objective(legacy, status="archived", archived_on=None)
        test_db.update_objective(legacy, status="archived", title="Legacy Off Renamed")
        self.assertIsNone(test_db.get_objective(legacy)["archived_on"])

        # Editing a non-status field on a dated archived goal preserves archived_on.
        pin_clock(self, "2026-12-09")
        dated = _goal("Alpe du Zwift", "2026-12-22", "cycling")
        test_db.update_objective(dated, status="archived")
        pin_clock(self, "2026-12-15")
        test_db.update_objective(dated, title="Alpe du Zwift Renamed")
        self.assertEqual(test_db.get_objective(dated)["archived_on"], "2026-12-09")


class TestPlanReplacementAndPrecedence(PastMesocyclesBase):
    """Superseded plan versions, same-day regen, rollback, multi-version call-off,
    and overlapping plans (§2.1–§2.3)."""

    def test_superseding_keeps_past_mesocycles_without_overlap(self):
        gid = _goal("Sylvesterlauf", "2026-12-13", "running")
        pin_clock(self, "2026-08-30")
        v1 = _plan(
            gid,
            _meso("M1", "2026-08-30", "2026-09-26", deload="2026-09-20"),
            _meso("M2", "2026-09-27", "2026-10-24", deload="2026-10-18"),
            _meso("M3", "2026-10-25", "2026-11-28", deload="2026-11-22"),
        )
        pin_clock(self, "2026-11-04")
        v2 = _plan(
            gid,
            _meso("M4", "2026-11-04", "2026-11-29"),
            _meso("M5", "2026-11-30", "2026-12-13"),
        )
        timeline = test_db.get_mesocycle_timeline()
        self.assertEqual(
            [(m["macrocycle_id"], m["name"], m["start_date"], m["end_date"], m["deload_start"])
             for m in timeline],
            [
                (v1, "M1", "2026-08-30", "2026-09-26", "2026-09-20"),
                (v1, "M2", "2026-09-27", "2026-10-24", "2026-10-18"),
                (v1, "M3", "2026-10-25", "2026-11-03", None),
                (v2, "M4", "2026-11-04", "2026-11-29", None),
                (v2, "M5", "2026-11-30", "2026-12-13", None),
            ],
        )

    def test_same_day_regeneration_drops_first_version(self):
        gid = _goal("Ski", "2027-04-09", "ski_touring")
        pin_clock(self, "2026-12-09")
        _plan(gid, _meso("Draft", "2026-12-09", "2027-01-10"))
        v2 = _plan(gid, _meso("Final", "2026-12-09", "2027-01-10"))

        timeline = test_db.get_mesocycle_timeline()
        self.assertEqual([(m["macrocycle_id"], m["name"]) for m in timeline], [(v2, "Final")])

    def test_multi_version_history_and_rollback(self):
        gid = _goal("Autumn", "2026-12-22", "cycling")
        pin_clock(self, "2026-10-01")
        v1 = _plan(gid, _meso("V1", "2026-10-01", "2026-12-22"))
        pin_clock(self, "2026-11-04")
        v2 = _plan(gid, _meso("V2", "2026-11-04", "2026-12-22"))
        pin_clock(self, "2026-11-20")
        v3 = _plan(gid, _meso("V3", "2026-11-20", "2026-12-22"))

        timeline = test_db.get_mesocycle_timeline()
        self.assertEqual(
            [(m["macrocycle_id"], m["start_date"], m["end_date"]) for m in timeline],
            [
                (v1, "2026-10-01", "2026-11-03"),
                (v2, "2026-11-04", "2026-11-19"),
                (v3, "2026-11-20", "2026-12-22"),
            ],
        )

        # Rolling back to v1 makes v1 active again; v2 and v3 are completely covered.
        pin_clock(self, "2026-11-22")
        test_db.set_active_macrocycle(v1)
        rolled = test_db.get_mesocycle_timeline()
        self.assertEqual(
            [(m["macrocycle_id"], m["start_date"], m["end_date"]) for m in rolled],
            [(v1, "2026-10-01", "2026-12-22")],
        )

    def test_superseded_once_then_goal_called_off(self):
        gid = _goal("Goal A", "2026-12-22", "cycling")
        pin_clock(self, "2026-08-30")
        v1 = _plan(gid, _meso("V1", "2026-08-30", "2026-12-22"))
        pin_clock(self, "2026-10-15")
        v2 = _plan(gid, _meso("V2", "2026-10-15", "2026-12-22"))
        pin_clock(self, "2026-11-04")
        test_db.update_objective(gid, status="archived")

        timeline = test_db.get_mesocycle_timeline()
        self.assertEqual(
            [(m["macrocycle_id"], m["start_date"], m["end_date"]) for m in timeline],
            [(v1, "2026-08-30", "2026-10-14"), (v2, "2026-10-15", "2026-11-03")],
        )

    def test_called_off_newer_plan_keeps_trained_days_and_older_gets_remainder(self):
        """§2.3: Goal A runs Sep 1–Nov 30; newer Goal B runs Nov 1–Nov 30; B is called off
        Nov 15. B keeps Nov 1–14; A keeps Sep 1–Oct 31 and Nov 15–30 (deload clamped)."""
        pin_clock(self, "2026-09-01")
        goal_a = _goal("Goal A", "2026-11-30", "running")
        mac_a = _plan(goal_a, _meso("A", "2026-09-01", "2026-11-30", deload="2026-11-10"))
        pin_clock(self, "2026-11-01")
        goal_b = _goal("Goal B", "2026-11-30", "cycling")
        mac_b = _plan(goal_b, _meso("B", "2026-11-01", "2026-11-30"))
        pin_clock(self, "2026-11-15")
        test_db.update_objective(goal_b, status="archived")

        timeline = test_db.get_mesocycle_timeline()
        self.assertEqual(
            [(m["macrocycle_id"], m["start_date"], m["end_date"], m["deload_start"])
             for m in timeline],
            [
                (mac_a, "2026-09-01", "2026-10-31", None),
                (mac_b, "2026-11-01", "2026-11-14", None),
                # A's Nov 10 deload clamps to the surviving piece's start (Nov 15).
                (mac_a, "2026-11-15", "2026-11-30", "2026-11-15"),
            ],
        )

    def test_superseded_cutoff_uses_athletes_local_day(self):
        """23:30 UTC on 3 Nov is 00:30 on 4 Nov in Europe/Paris, so cutoff is 3 Nov (§2.1)."""
        test_db.set_setting(clock.TIMEZONE_SETTING, "Europe/Paris")
        clock.reset_cache()
        self.addCleanup(clock.reset_cache)
        gid = _goal("Sylvesterlauf", "2026-12-13", "running")
        v1 = _plan(gid, _meso("Old", "2026-10-25", "2026-11-28"))
        v2 = _plan(gid, _meso("New", "2026-11-04", "2026-12-13"))
        with test_db._get_connection() as conn:
            conn.execute(
                "UPDATE macrocycles SET superseded_at = ? WHERE id = ?",
                ("2026-11-03T23:30:00+00:00", v1),
            )
            conn.commit()
        timeline = test_db.get_mesocycle_timeline()
        self.assertEqual(
            [(m["macrocycle_id"], m["start_date"], m["end_date"]) for m in timeline],
            [(v1, "2026-10-25", "2026-11-03"), (v2, "2026-11-04", "2026-12-13")],
        )


class TestSurfacesAndConsumers(PastMesocyclesBase):
    """Calendar, Goals & plan, Progress, coverage, workout tags, deload heads, CLI,
    and active-only forward readers (§4, §9)."""

    def _seed_primary_story(self):
        """Reproduces §1 Story 1: finished autumn goal, called-off Alpe du Zwift on Dec 9,
        unstarted called-off goal, and new Ski goal starting Dec 9."""
        pin_clock(self, "2026-08-17")
        g1 = _goal("Climb", "2026-09-30", "cycling")
        _plan(g1, _meso("Climb Build", "2026-08-17", "2026-09-30"))

        pin_clock(self, "2026-10-01")
        g2 = _goal("Alpe du Zwift", "2026-12-22", "cycling", "Sub 60 min.")
        m2 = _plan(
            g2,
            _meso("ADZ Base", "2026-10-01", "2026-10-31", deload="2026-10-25"),
            _meso("ADZ Peak", "2026-11-01", "2026-12-22", deload="2026-12-15"),
        )

        # Future goal called off before it started — must not appear anywhere.
        g_unstarted = _goal("Cancelled Future", "2027-06-01", "running")
        _plan(g_unstarted, _meso("Future Base", "2027-05-01", "2027-06-01"))

        pin_clock(self, "2026-12-09")
        test_db.update_objective(g2, status="archived")
        test_db.update_objective(g_unstarted, status="archived")

        g3 = _goal("Final Ski", "2027-04-09", "ski_touring")
        m3 = _plan(
            g3,
            _meso("Ski Base", "2026-12-09", "2027-01-31"),
            _meso("Ski Peak", "2027-02-01", "2027-04-09"),
        )
        pin_clock(self, "2026-12-12")
        return g1, g2, g3, m2, m3

    def test_calendar_and_plan_pages_keep_past_mesocycles_offset_and_called_off_goal(self):
        self._seed_primary_story()
        today = "2026-12-12"
        start, end = calendar_page.window(today)  # 2026-11-14 .. 2027-01-23
        cal = calendar_days.gather(test_db, start, end, today)

        self.assertEqual(
            [m["name"] for m in cal.mesocycles],
            ["Climb Build", "ADZ Base", "ADZ Peak", "Ski Base", "Ski Peak"],
        )
        # Window month_start is 2026-11-01, so Climb Build and ADZ Base precede it -> offset 2.
        window_mesos, offset = calendar_page.window_mesocycles(cal)
        self.assertEqual([m["name"] for m in window_mesos],
                         ["ADZ Peak", "Ski Base", "Ski Peak"])
        self.assertEqual(offset, 2)
        # cal.goals is strictly non-archived; Calendar shows no called-off goal.
        self.assertEqual([g["title"] for g in cal.goals], ["Climb", "Final Ski"])
        self.assertEqual(
            [(g["title"], ended) for g, ended in cal.called_off_goals],
            [("Alpe du Zwift", "2026-12-08")],
        )

        head = calendar_page.header(cal, AT)
        self.assertEqual(head["mo"], 2)
        self.assertEqual([m["n"] for m in head["meso"]], ["ADZ Peak", "Ski Base", "Ski Peak"])
        self.assertTrue(all("Alpe du Zwift" not in g["t"] for g in head["goals"]))

        idx = calendar_files.index_file(cal, AT, (start, end), "2026-08", "2027-01")
        self.assertNotIn("mo", idx)
        self.assertEqual([m["n"] for m in idx["meso"]],
                         ["Climb Build", "ADZ Base", "ADZ Peak", "Ski Base", "Ski Peak"])
        # Colour slot of ADZ Peak matches: (2 + 0) % 6 == 2 % 6.
        self.assertEqual((head["mo"] + 0) % 6,
                         [m["n"] for m in idx["meso"]].index("ADZ Peak") % 6)

        snap = plan_page.snapshot(cal, AT)
        pfile = plan_page.plan_file(cal, AT)
        self.assertEqual(snap["mo"], 2)
        self.assertNotIn("mo", pfile)
        self.assertEqual([m["n"] for m in snap["meso"]], ["ADZ Peak", "Ski Base", "Ski Peak"])
        self.assertEqual([m["n"] for m in pfile["meso"]],
                         ["Climb Build", "ADZ Base", "ADZ Peak", "Ski Base", "Ski Peak"])
        snap_adz = [g for g in snap["goals"] if "Alpe du Zwift" in g["t"]]
        self.assertEqual(snap_adz, [{
            "t": "🚴 Alpe du Zwift — Tue Dec 08 (called off)",
            "d": "2026-12-08", "c": 1, "x": "Sub 60 min.",
        }])
        pfile_adz = [g for g in pfile["goals"] if "Alpe du Zwift" in g["t"]]
        self.assertEqual(pfile_adz, [{
            "t": "🚴 Alpe du Zwift — Tue Dec 08 (called off)",
            "d": "2026-12-08", "c": 1, "x": "Sub 60 min.", "s": "strategy",
        }])
        for payload in (snap, pfile):
            self.assertTrue(all("Cancelled Future" not in g["t"] for g in payload["goals"]))

    def test_progress_timeline_and_governing_plan_span(self):
        self._seed_primary_story()
        # Bootstrap inferred band overlapping the history must be trimmed against all kept bands.
        test_db.save_analysis_cache(
            "long", "fp", "2026-07-01", "2026-12-10",
            {"inferred_mesocycles": [
                {"name": "Inferred", "start_date": "2026-07-15", "end_date": "2026-11-15"}
            ]},
        )
        payload = timeline_rows.build_timeline_payload(test_db)
        self.assertEqual(
            [(b["label"], b["source"], b["start_date"], b["end_date"])
             for b in payload["meso_bands"]],
            [
                ("~Inferred", "inferred", "2026-07-15", "2026-08-16"),
                ("Climb Build", "plan", "2026-08-17", "2026-09-30"),
                ("ADZ Base", "plan", "2026-10-01", "2026-10-31"),
                ("ADZ Peak", "plan", "2026-11-01", "2026-12-08"),
                ("Ski Base", "plan", "2026-12-09", "2027-01-31"),
                ("Ski Peak", "plan", "2027-02-01", "2027-04-09"),
            ],
        )
        # Called-off goals get no vertical flag on Progress.
        self.assertEqual([o["title"] for o in payload["objectives"]], ["Climb", "Final Ski"])
        pfile = progress_page.progress_file(test_db, "2026-12-12", AT)
        self.assertEqual(pfile["plan"], {"from": "2026-12-09", "to": "2027-04-09"})
        self.assertEqual([g["title"] for g in pfile["goals"]], ["Climb", "Final Ski"])

    def test_progress_plan_span_covers_superseded_versions_of_governing_goal_and_none(self):
        # No plan at all -> plan is None.
        pin_clock(self, "2026-11-10")
        self.assertIsNone(progress_page.progress_file(test_db, "2026-11-10", AT)["plan"])

        gid = _goal("Sylvesterlauf", "2026-12-13", "running")
        pin_clock(self, "2026-08-30")
        _plan(gid, _meso("Old", "2026-08-30", "2026-11-28"))
        pin_clock(self, "2026-11-04")
        _plan(gid, _meso("New", "2026-11-04", "2026-12-13"))
        pin_clock(self, "2026-11-10")

        pfile = progress_page.progress_file(test_db, "2026-11-10", AT)
        self.assertEqual(pfile["plan"], {"from": "2026-08-30", "to": "2026-12-13"})

    def test_coverage_periodization_ids_and_workout_macrocycle_tag(self):
        # Goal 1 replaced mid-way, then Goal 2 called off with no replacement after it.
        gid1 = _goal("Goal 1", "2026-11-20", "running")
        pin_clock(self, "2026-09-01")
        v1 = _plan(gid1, _meso("V1", "2026-09-01", "2026-11-20"))
        pin_clock(self, "2026-10-15")
        v2 = _plan(gid1, _meso("V2", "2026-10-15", "2026-11-20"))

        gid2 = _goal("Goal 2", "2026-12-22", "cycling")
        pin_clock(self, "2026-11-21")
        m2 = _plan(gid2, _meso("G2", "2026-11-21", "2026-12-22"))
        pin_clock(self, "2026-12-09")
        test_db.update_objective(gid2, status="archived")

        self.assertEqual(
            test_db.get_mesocycle_ranges("2026-09-01", "2026-12-31"),
            [
                ("2026-09-01", "2026-10-14"),
                ("2026-10-15", "2026-11-20"),
                ("2026-11-21", "2026-12-08"),
            ],
        )
        # Past superseded day resolves to v1; day on/after call-off is uncovered.
        self.assertEqual(test_db.get_periodization_ids_for_date("2026-09-15")[1], v1)
        self.assertEqual(test_db.get_periodization_ids_for_date("2026-10-20")[1], v2)
        self.assertEqual(test_db.get_periodization_ids_for_date("2026-12-08")[1], m2)
        self.assertIsNone(test_db.get_periodization_ids_for_date("2026-12-09"))

        # workout_change._macrocycle_tag follows the timeline.
        save_workout(test_db, "2026-09-15", "running", "Past Run")
        save_workout(test_db, "2026-12-10", "cycling", "After Call-off")
        self.assertEqual(test_db.get_workout("2026-09-15", "running")["macrocycle_id"], v1)
        self.assertIsNone(test_db.get_workout("2026-12-10", "cycling")["macrocycle_id"])

        # Once a new plan starts on Dec 9, a session written on Dec 10 gets its tag.
        gid3 = _goal("Ski", "2027-04-09", "ski_touring")
        m3 = _plan(gid3, _meso("Ski", "2026-12-09", "2027-04-09"))
        save_workout(test_db, "2026-12-11", "ski_touring", "Skin")
        self.assertEqual(test_db.get_workout("2026-12-11", "ski_touring")["macrocycle_id"], m3)

    def test_deload_heads_goal_list_and_forward_readers(self):
        _g1, _g2, _g3, _m2, _m3 = self._seed_primary_story()
        # deload_heads sees the past ADZ Base deload (Oct 25..31) via the timeline.
        self.assertEqual(
            deload_heads([{"date": "2026-10-24"}, {"date": "2026-10-26"}]),
            {1: "🔋 Deload Sun 25 Oct to Sat 31 Oct"},
        )
        # sm goal list --all appends `· called off <date>`.
        code, out, _err = run_cli(["goal", "list", "--all"])
        self.assertEqual(code, 0)
        self.assertIn("Alpe du Zwift", out)
        self.assertIn("· called off 2026-12-09 Wed", out)

        # Forward-planning readers stay strictly active-only.
        self.assertEqual([g["title"] for g in test_db.upcoming_objectives()], ["Final Ski"])
        self.assertIsNone(test_db.get_covering_mesocycle("2026-10-15"))
        self.assertIsNone(test_db.get_covering_mesocycle("2026-12-05"))
        self.assertEqual(test_db.get_covering_mesocycle("2026-12-12")["name"], "Ski Base")
        gov, _ = test_db.get_governing_mesocycles("2026-10-01", "2026-12-08")
        # Only active goals exist for governing fallback (Climb Build is completed/active, ADZ
        # is archived and must not appear).
        self.assertTrue(all("ADZ" not in m["name"] for m in gov))


if __name__ == "__main__":
    unittest.main()
