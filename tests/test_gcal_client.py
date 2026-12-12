"""Putting a workout on the calendar and reading signal events back off it.

The push, the signal ingest and its token expiry, the event listing, and the per-event
print. Most tests here patch `.service` on this module's own `CalendarSyncer`, so the
real Google connection is never used; what the event *says* is asserted through the body
the mocked API was handed (`gcal/event.py` builds it).
"""
import os
import unittest
from unittest.mock import patch, MagicMock

from tests.helpers import rebind_test_db, started_from
from tests import test_db_path

TEST_DB_PATH = test_db_path("test_stamind_gcal_client.db")

from stamind import clock
from stamind.db import Database
import stamind.gcal.client
from stamind.gcal.client import CalendarSyncer, quiet_events

# Its own client, since nothing builds one at import any more. The tests below patch
# `.service` on it, so the real Google connection is never used.
calendar_syncer = CalendarSyncer()

test_db = Database(db_path=TEST_DB_PATH)
rebind_test_db(test_db)

class TestCalendarSync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.path.exists(TEST_DB_PATH):
            os.remove(TEST_DB_PATH)
        global test_db
        test_db = Database(db_path=TEST_DB_PATH)
        rebind_test_db(test_db)

    @classmethod
    def tearDownClass(cls):
        if os.path.exists(TEST_DB_PATH):
            try:
                os.remove(TEST_DB_PATH)
            except OSError:
                pass

    def setUp(self):
        from tests.helpers import clear_all_tables, rebind_test_db
        clear_all_tables(test_db)
        # The fixtures stamp UTC instants and expect them back as written, so the athlete's
        # zone is pinned rather than left to the machine's (DESIGN_user_timezone.md §3).
        test_db.set_setting(clock.TIMEZONE_SETTING, "UTC")
        clock.reset_cache()
        self.addCleanup(clock.reset_cache)

    def test_sync_workout_adapted_body_is_the_current_form_only(self):
        """The body states what the session IS now, plus why. Every earlier form is the
        `History` section's job (DESIGN_calendar_lineage.md §5), so the old
        "Adapted:"/"Originally:" prose pair is gone."""
        workout = {
            "date": "2026-06-12",
            "sport_type": "running",
            "title": "Easy Run",
            "description": "Short 20 min recovery jog.",
            "original_description": "Long 60 min intervals.",
            "modification_reason": "Swapped with yoga due to fatigue.",
            "change_kind": "adapt",
            "duration_minutes": 20,
            "tss": 15,
            "google_event_id": None
        }

        # Mock the event insert API response
        mock_service = MagicMock()
        mock_event_result = {"id": "evt-new-123", "htmlLink": "http://calendar/event/1"}
        mock_service.events().insert().execute.return_value = mock_event_result

        # Run the sync with patched service
        with patch.object(calendar_syncer, "service", mock_service), quiet_events():
            event_id = calendar_syncer.sync_workout(workout)

        # Verify returned event ID
        self.assertEqual(event_id, "evt-new-123")

        # Find the call that has the body parameter
        insert_calls = [
            call for call in mock_service.events().insert.call_args_list
            if call.kwargs.get("body")
        ]
        self.assertEqual(len(insert_calls), 1)
        body = insert_calls[0].kwargs["body"]
        self.assertEqual(body.get("summary"), "[Adapted] Easy Run")

        desc = body.get("description", "")
        self.assertIn("Duration: 20m | TSS: 15", desc)
        self.assertIn("Short 20 min recovery jog.", desc)
        self.assertIn("Reason:\nSwapped with yoga due to fatigue.", desc)
        self.assertNotIn("Adapted:", desc)
        self.assertNotIn("Originally:", desc)
        self.assertNotIn("Long 60 min intervals.", desc)

    def test_sync_workout_lifecycle_footer(self):
        # An adapted session surfaces its plan->adapt lifecycle in the footer. The load it
        # was planned with is NOT repeated here: the `History` section carries it, with its
        # date and target (DESIGN_calendar_lineage.md §5).
        workout = {
            "date": "2026-06-12",
            "sport_type": "running",
            "title": "Easy Run",
            "description": "Short 20 min recovery jog.",
            "original_description": "Long 60 min intervals.",
            "modification_reason": "Fatigue.",
            "duration_minutes": 20,
            "tss": 15,
            "rpe": 4,
            "original_duration_minutes": 60,
            "original_tss": 80,
            "original_rpe": 7,
            "created_at": "2026-06-01T14:30:00+00:00",
            "adapted_at": "2026-06-11T09:00:00+00:00",
            "adaptation_count": 2,
            "id": 42,
            "google_event_id": None,
        }

        mock_service = MagicMock()
        mock_service.events().insert().execute.return_value = {"id": "evt-1"}
        with patch.object(calendar_syncer, "service", mock_service), quiet_events():
            calendar_syncer.sync_workout(workout)

        body = [
            c for c in mock_service.events().insert.call_args_list
            if c.kwargs.get("body")
        ][0].kwargs["body"]
        desc = body.get("description", "")

        # Current load line now carries RPE too.
        self.assertIn("Duration: 20m | TSS: 15 | RPE: 4", desc)
        self.assertNotIn("Originally:", desc)
        # Lifecycle line: planned timestamp, last-adapted timestamp, ease count.
        self.assertIn("Planned: 2026-06-01 Mon 14:30", desc)
        self.assertIn("Last adapted: 2026-06-11 Thu 09:00", desc)
        self.assertIn("Adapted ×2", desc)
        # The lifecycle line sits above the technical ID footer.
        self.assertTrue(desc.index("Planned: 2026-06-01") < desc.index("Workout: 42"))

    def test_sync_workout_unadapted_shows_planned_only(self):
        # A session that has never been eased shows the Planned line and nothing else:
        # no last-adapted timestamp and no count.
        workout = {
            "date": "2026-06-12",
            "sport_type": "running",
            "title": "Easy Run",
            "description": "30 min jog.",
            "original_description": "30 min jog.",
            "duration_minutes": 30,
            "tss": 25,
            "rpe": 3,
            "original_duration_minutes": 30,
            "original_tss": 25,
            "original_rpe": 3,
            "created_at": "2026-06-01T14:30:00+00:00",
            "adapted_at": None,
            "adaptation_count": 0,
            "id": 7,
            "google_event_id": None,
        }

        mock_service = MagicMock()
        mock_service.events().insert().execute.return_value = {"id": "evt-2"}
        with patch.object(calendar_syncer, "service", mock_service), quiet_events():
            calendar_syncer.sync_workout(workout)

        body = [
            c for c in mock_service.events().insert.call_args_list
            if c.kwargs.get("body")
        ][0].kwargs["body"]
        desc = body.get("description", "")

        self.assertIn("Planned: 2026-06-01 Mon 14:30", desc)
        self.assertNotIn("Originally:", desc)
        self.assertNotIn("Last adapted:", desc)
        self.assertNotIn("Adapted ×", desc)

    def test_sync_workout_move_does_not_duplicate_description(self):
        # A move changes a workout's date without changing its content, so
        # description == original_description. The calendar should show the
        # description once rather than identical "Adapted"/"Originally" lines.
        workout = {
            "date": "2026-06-11",
            "sport_type": "running",
            "title": "Tempo Run",
            "description": "40 min tempo at threshold.",
            "original_description": "40 min tempo at threshold.",
            "modification_reason": "Moved from 2026-06-09 to 2026-06-11",
            "change_kind": "adapt",
            "duration_minutes": 40,
            "tss": 50,
            "google_event_id": None,
        }

        mock_service = MagicMock()
        mock_event_result = {"id": "evt-move-1", "htmlLink": "http://calendar/event/2"}
        mock_service.events().insert().execute.return_value = mock_event_result

        with patch.object(calendar_syncer, "service", mock_service), quiet_events():
            calendar_syncer.sync_workout(workout)

        insert_calls = [
            call for call in mock_service.events().insert.call_args_list
            if call.kwargs.get("body")
        ]
        self.assertEqual(len(insert_calls), 1)
        body = insert_calls[0].kwargs["body"]
        self.assertEqual(body.get("summary"), "[Adapted] Tempo Run")

        desc = body.get("description", "")
        self.assertNotIn("Adapted:", desc)
        self.assertNotIn("Originally:", desc)
        self.assertIn("40 min tempo at threshold.", desc)
        self.assertIn("Reason:\nMoved from 2026-06-09 to 2026-06-11", desc)
        # The description text appears exactly once.
        self.assertEqual(desc.count("40 min tempo at threshold."), 1)

    def test_sync_workout_adherence_marks_title_and_header(self):
        # A past event marked with an adherence verdict gets a [Partial] title tag
        # and an "Adherence" header (status + actual effort + notes) at the top of
        # the description, above the planned Duration/TSS prefix.
        workout = {
            "date": "2026-06-15",
            "sport_type": "running",
            "title": "Tempo Run",
            "description": "45 min tempo.",
            "original_description": "45 min tempo.",
            "duration_minutes": 45,
            "tss": 55,
            "google_event_id": "evt-existing-1",
        }
        adherence = {
            "status": "partial",
            "actual": "[running] Morning Run (52min, load 70, TSS 66)",
            "reasons": ["duration mismatch +/-15% (planned 45m, actual 52m)"],
        }

        mock_service = MagicMock()
        mock_event_result = {"id": "evt-existing-1", "htmlLink": "http://calendar/event/5"}
        mock_service.events().update().execute.return_value = mock_event_result

        with patch.object(calendar_syncer, "service", mock_service):
            calendar_syncer.sync_workout(workout, adherence=adherence)

        update_calls = [
            call for call in mock_service.events().update.call_args_list
            if call.kwargs.get("body")
        ]
        self.assertEqual(len(update_calls), 1)
        body = update_calls[0].kwargs["body"]
        self.assertEqual(body.get("summary"), "[Partial] Tempo Run")
        desc = body.get("description")
        self.assertTrue(desc.startswith("Adherence: Partial\n"))
        self.assertIn("Actual: [running] Morning Run (52min, load 70, TSS 66)", desc)
        self.assertIn("Notes: duration mismatch +/-15% (planned 45m, actual 52m)", desc)
        # Header sits above the planned prefix and the original body.
        self.assertLess(desc.index("Adherence:"), desc.index("Duration: 45m"))
        self.assertLess(desc.index("Duration: 45m"), desc.index("45 min tempo."))

    def test_sync_workout_adherence_rest_ok_omits_actual_and_notes(self):
        # An adhered rest day: [Rest OK] tag, no Actual/Notes lines.
        workout = {
            "date": "2026-06-15",
            "sport_type": "rest",
            "title": "Rest",
            "description": "Recovery day.",
            "original_description": "Recovery day.",
            "google_event_id": "evt-rest-1",
        }
        adherence = {"status": "rest_ok", "actual": None, "reasons": []}

        mock_service = MagicMock()
        mock_service.events().update().execute.return_value = {
            "id": "evt-rest-1", "htmlLink": "http://calendar/event/6"
        }

        with patch.object(calendar_syncer, "service", mock_service):
            calendar_syncer.sync_workout(workout, adherence=adherence)

        update_calls = [
            call for call in mock_service.events().update.call_args_list
            if call.kwargs.get("body")
        ]
        body = update_calls[0].kwargs["body"]
        self.assertEqual(body.get("summary"), "[Rest OK] Rest")
        desc = body.get("description")
        self.assertTrue(desc.startswith("Adherence: Rest OK"))
        self.assertNotIn("Actual:", desc)
        self.assertNotIn("Notes:", desc)

    def test_forced_push_over_a_marked_day_keeps_its_mark(self):
        """It is Wednesday. Monday's ride was done and its event reads "[Done] Endurance
        Ride". `workout push -f` over Monday rewrites the whole event, without the mark,
        then writes the mark again straight away. A marking pass after that has nothing
        left to write (DESIGN_workout_revisions.md §8)."""
        from datetime import datetime, timedelta, timezone
        from stamind.config import config
        from tests.helpers import run_cli, save_workout
        monday = (datetime.now(timezone.utc).date() - timedelta(days=2)).isoformat()
        mock_service = MagicMock()
        mock_service.events().insert().execute.return_value = {"id": "evt-ride"}
        google = {**config.data.get("google", {}), "calendar_id": "test-calendar"}

        def summaries():
            return [
                call.kwargs["body"]["summary"]
                for call in mock_service.events().update.call_args_list
                if call.kwargs.get("body")
            ]

        def run(*args):
            exit_code, _, stderr = run_cli(list(args))
            self.assertEqual(exit_code, 0, stderr)

        with patch("stamind.runtime.calendar_syncer", calendar_syncer), \
                patch.object(calendar_syncer, "service", mock_service), \
                patch.dict(config.data, {"google": google}):
            save_workout(test_db,
                date=monday, sport_type="cycling", title="Endurance Ride",
                description="60 min easy", duration_minutes=60, tss=45,
            )
            test_db.save_completed_activity(
                activity_id="ride_1", date=monday, start_time=f"{monday} 08:00:00",
                activity_name="Morning Ride", activity_type="cycling", duration_sec=3600.0,
                distance_km=30.0, elevation_gain_m=200.0, avg_hr=135, max_hr=150,
                rpe=4, tss=45.0,
            )
            run("workout", "compare", "-d", monday, "--no-pull")
            self.assertEqual(summaries(), ["[Done] Endurance Ride"])
            run("workout", "push", "-f", "-d", f"{monday}..")
            self.assertEqual(summaries()[1:], ["Endurance Ride", "[Done] Endurance Ride"])
            run("workout", "compare", "-d", monday, "--no-pull")
            self.assertEqual(len(summaries()), 3)

    def test_sync_workout_removed(self):
        # Setup workout dictionary with removed details
        workout = {
            "date": "2026-06-12",
            "sport_type": "running",
            "title": "Easy Run",
            "description": "Short recovery jog.",
            "original_description": "Short recovery jog.",
            "duration_minutes": 20,
            "tss": 15,
            "google_event_id": "evt-removed-123",
            "removed": True,
            "change_kind": "stand-down",
            "removed_reason": "Injury flare-up",
        }

        # Mock the event update API response
        mock_service = MagicMock()
        mock_event_result = {"id": "evt-removed-123", "htmlLink": "http://calendar/event/1"}
        mock_service.events().update().execute.return_value = mock_event_result

        # Run the sync with patched service
        with patch.object(calendar_syncer, "service", mock_service):
            event_id = calendar_syncer.sync_workout(workout)

        # Verify returned event ID
        self.assertEqual(event_id, "evt-removed-123")

        # Find the call that has the body parameter
        update_calls = [
            call for call in mock_service.events().update.call_args_list
            if call.kwargs.get("body")
        ]
        self.assertEqual(len(update_calls), 1)
        body = update_calls[0].kwargs["body"]
        self.assertEqual(body.get("summary"), "[Deleted] Easy Run")

        # Verify description contains Duration, TSS, and Reason
        desc = body.get("description", "")
        self.assertIn("Duration: 20m | TSS: 15", desc)
        self.assertIn("Short recovery jog.", desc)
        self.assertIn("Reason:\nInjury flare-up", desc)

    def test_sync_signals_ingests_tagged_events(self):
        """sync_signals upserts tagged events, deletes cancelled ones, skips untagged
        events, and persists the nextSyncToken (DESIGN_calendar_signal_ingest.md §6)."""
        # Pre-seed a row that an incoming cancelled event will delete.
        test_db.upsert_daily_signal_by_event(
            google_event_id="evt-old", date="2026-06-10", metric="alcohol",
            value=1.0, text="1 drink", updated=None,
        )

        items = [
            {
                "id": "evt-1",
                "status": "confirmed",
                "summary": "Alcohol: 2 drinks",
                "description": "wine",
                "updated": "2026-06-13T20:00:00Z",
                "start": {"date": "2026-06-13"},
                "extendedProperties": {"private": {
                    "source": "stamind-context", "metric": "alcohol", "value": "2",
                }},
            },
            {"id": "evt-old", "status": "cancelled"},  # deletes the pre-seeded row
            {  # not ours: defensive skip (server-side filter normally excludes it)
                "id": "evt-foreign",
                "status": "confirmed",
                "summary": "Dentist",
                "start": {"date": "2026-06-13"},
                "extendedProperties": {"private": {"source": "something-else"}},
            },
        ]
        mock_service = MagicMock()
        mock_service.events().list.return_value.execute.return_value = {
            "items": items, "nextSyncToken": "tok-next",
        }

        with patch.object(calendar_syncer, "service", mock_service), \
                patch.object(calendar_syncer, "calendar_id", "cal-test"):
            changed = calendar_syncer.sync_signals()

        # evt-1 upserted + evt-old deleted; evt-foreign skipped.
        self.assertEqual(changed, 2)
        rows = test_db.get_daily_signals()
        self.assertEqual([r["google_event_id"] for r in rows], ["evt-1"])
        self.assertEqual(rows[0]["metric"], "alcohol")
        self.assertEqual(rows[0]["value"], 2.0)
        self.assertIn("2 drinks", rows[0]["text"])

        # Token persisted for the next incremental sync.
        self.assertEqual(
            test_db.get_sync_state(key="calendar_signals")["sync_token"], "tok-next"
        )
        # The list query used the server-side signal filter.
        _, kwargs = mock_service.events().list.call_args
        self.assertEqual(kwargs.get("privateExtendedProperty"), "source=stamind-context")

    def test_sync_signals_ignores_cancelled_events_that_are_not_ours(self):
        """On the incremental path the stream carries every cancelled event, not just
        tagged ones; a cancellation that deletes no row must not count as a change
        (DESIGN_calendar_signal_ingest.md §6)."""
        test_db.set_sync_state(
            through_date=None, last_pull_utc="t0", key="calendar_signals",
            sync_token="tok-prev",
        )
        test_db.upsert_daily_signal_by_event(
            google_event_id="evt-ctx", date="2026-06-10", metric="alcohol",
            value=1.0, text="1 drink", updated=None,
        )

        mock_service = MagicMock()
        mock_service.events().list.return_value.execute.return_value = {
            "items": [
                {"id": "evt-ctx", "status": "cancelled"},      # ours: deletes a row
                {"id": "evt-workout", "status": "cancelled"},  # a cancelled workout
                {"id": "evt-dentist", "status": "cancelled"},  # a private appointment
            ],
            "nextSyncToken": "tok-next",
        }

        with patch.object(calendar_syncer, "service", mock_service), \
                patch.object(calendar_syncer, "calendar_id", "cal-test"):
            changed = calendar_syncer.sync_signals()

        self.assertEqual(changed, 1)
        self.assertEqual(test_db.get_daily_signals(), [])
        # The incremental query cannot carry the server-side filter alongside the token.
        _, kwargs = mock_service.events().list.call_args
        self.assertEqual(kwargs.get("syncToken"), "tok-prev")
        self.assertNotIn("privateExtendedProperty", kwargs)

    def test_sync_signals_expired_token_falls_back_to_full_pull(self):
        """A 410 on the stored syncToken discards it and restarts with a full pull."""
        from googleapiclient.errors import HttpError

        test_db.set_sync_state(
            through_date=None, last_pull_utc="t0", key="calendar_signals",
            sync_token="stale-tok",
        )

        resp_410 = MagicMock()
        resp_410.status = 410
        full_pull_result = {
            "items": [{
                "id": "evt-2",
                "status": "confirmed",
                "summary": "Poor sleep",
                "start": {"date": "2026-06-14"},
                "extendedProperties": {"private": {
                    "source": "stamind-context", "metric": "sleep_quality",
                }},
            }],
            "nextSyncToken": "fresh-tok",
        }

        mock_service = MagicMock()
        mock_service.events().list.return_value.execute.side_effect = [
            HttpError(resp_410, b"gone"),  # incremental with stale token -> 410
            full_pull_result,              # restarted full pull
        ]

        with patch.object(calendar_syncer, "service", mock_service), \
                patch.object(calendar_syncer, "calendar_id", "cal-test"):
            changed = calendar_syncer.sync_signals()

        self.assertEqual(changed, 1)
        rows = test_db.get_daily_signals()
        self.assertEqual([r["metric"] for r in rows], ["sleep_quality"])
        self.assertIsNone(rows[0]["value"])  # no value tag -> NULL
        self.assertEqual(
            test_db.get_sync_state(key="calendar_signals")["sync_token"], "fresh-tok"
        )

    def test_add_signal_event_puts_note_in_description_and_round_trips(self):
        """An authored signal derives `summary` from the category, puts any note in
        `description`, and re-ingests to the note alone without repeating the title."""
        mock_service = MagicMock()
        mock_service.events().insert.return_value.execute.return_value = {"id": "evt-sick"}

        with patch.object(calendar_syncer, "service", mock_service), \
                patch.object(calendar_syncer, "calendar_id", "cal-test"):
            eid = calendar_syncer.add_signal_event(
                "2026-12-08", "illness", None, "I'm a bit sick today",
            )
            self.assertEqual(eid, "evt-sick")
            body = mock_service.events().insert.call_args.kwargs["body"]
            self.assertEqual(body["summary"], "🤒 Illness")
            self.assertEqual(body["description"], "I'm a bit sick today")

            # Re-pulling the exact event body keeps only the note in daily_signals.text.
            calendar_syncer._ingest_signal_event({**body, "id": "evt-sick", "status": "confirmed"})
            row = test_db.get_daily_signals("2026-12-08", "2026-12-08")[0]
            self.assertEqual(row["metric"], "illness")
            self.assertEqual(row["text"], "I'm a bit sick today")

            # Valued signal written with an int (as capture_message_signal does) round-trips.
            mock_service.events().insert.return_value.execute.return_value = {"id": "evt-alc"}
            calendar_syncer.add_signal_event("2026-12-08", "alcohol", 3, "three beers")
            body_alc = mock_service.events().insert.call_args.kwargs["body"]
            self.assertEqual(body_alc["summary"], "🍷 Alcohol: 3.0")
            self.assertEqual(body_alc["description"], "three beers")
            calendar_syncer._ingest_signal_event(
                {**body_alc, "id": "evt-alc", "status": "confirmed"}
            )
            row_alc = test_db.get_daily_signals("2026-12-08", "2026-12-08", metric="alcohol")[0]
            self.assertEqual(row_alc["text"], "three beers")

            # Custom signal gets the fallback emoji and still round-trips cleanly.
            mock_service.events().insert.return_value.execute.return_value = {"id": "evt-custom"}
            calendar_syncer.add_signal_event("2026-12-08", "drugs", None, "ibuprofen")
            body_custom = mock_service.events().insert.call_args.kwargs["body"]
            self.assertEqual(body_custom["summary"], "📌 Drugs")
            self.assertEqual(body_custom["description"], "ibuprofen")
            calendar_syncer._ingest_signal_event(
                {**body_custom, "id": "evt-custom", "status": "confirmed"}
            )
            row_custom = test_db.get_daily_signals("2026-12-08", "2026-12-08", metric="drugs")[0]
            self.assertEqual(row_custom["text"], "ibuprofen")

            # Omitting note leaves `description` off the event body and keeps `summary`.
            calendar_syncer.add_signal_event("2026-12-09", "alcohol", 2.0)
            body_no_desc = mock_service.events().insert.call_args.kwargs["body"]
            self.assertEqual(body_no_desc["summary"], "🍷 Alcohol: 2.0")
            self.assertNotIn("description", body_no_desc)
            calendar_syncer._ingest_signal_event(
                {**body_no_desc, "id": "evt-2", "status": "confirmed"}
            )
            self.assertEqual(
                test_db.get_daily_signals("2026-12-09", "2026-12-09")[0]["text"],
                "🍷 Alcohol: 2.0",
            )

    def test_list_workout_events_pages_and_filters_by_tag(self):
        """list_workout_events follows nextPageToken and asks the server for the
        workout tag only (the ownership handle a wiped database no longer has)."""
        mock_service = MagicMock()
        mock_service.events().list.return_value.execute.side_effect = [
            {"items": [{"id": "evt-a"}], "nextPageToken": "page-2"},
            {"items": [{"id": "evt-b"}]},
        ]

        with patch.object(calendar_syncer, "service", mock_service), \
                patch.object(calendar_syncer, "calendar_id", "cal-test"):
            events = calendar_syncer.list_workout_events()

        self.assertEqual([e["id"] for e in events], ["evt-a", "evt-b"])
        first_kwargs = mock_service.events().list.call_args_list[-2][1]
        second_kwargs = mock_service.events().list.call_args_list[-1][1]
        self.assertEqual(
            first_kwargs.get("privateExtendedProperty"), "source=stamind"
        )
        self.assertNotIn("pageToken", first_kwargs)
        self.assertEqual(second_kwargs.get("pageToken"), "page-2")

    def test_quiet_events_silences_per_event_lines_but_not_failures(self):
        """`quiet_events` hides the routine 'Created'/'Deleted' lines a batch push would
        repeat per session; failures stay visible, and the flag is restored on exit."""
        started_from(self, "terminal")
        mock_service = MagicMock()
        with patch.object(calendar_syncer, "service", mock_service), \
                patch.object(calendar_syncer, "calendar_id", "cal-test"):
            with quiet_events():
                with patch("builtins.print") as quiet_print:
                    calendar_syncer.delete_event("evt-a")
                mock_service.events().delete.return_value.execute.side_effect = (
                    RuntimeError("boom")
                )
                with patch("builtins.print") as failure_print:
                    calendar_syncer.delete_event("evt-b")
            mock_service.events().delete.return_value.execute.side_effect = None
            with patch("builtins.print") as loud_print:
                calendar_syncer.delete_event("evt-c")

        quiet_print.assert_not_called()
        self.assertIn("boom", failure_print.call_args.args[0])
        self.assertIn("evt-c", loud_print.call_args.args[0])

    def test_delete_event_uses_aside_and_treats_404_or_410_as_deleted(self):
        """In chat (`STAMIND_FRONTEND=json`), `delete_event` prints nothing; HTTP 404/410
        returns True silently because the event is already gone (DESIGN_calendar_signals.md
        §5.4)."""
        from googleapiclient.errors import HttpError

        mock_service = MagicMock()
        started_from(self, "chat")
        with patch.object(calendar_syncer, "service", mock_service), \
                patch.object(calendar_syncer, "calendar_id", "cal-test"), \
                patch("builtins.print") as chat_print:
            self.assertTrue(calendar_syncer.delete_event("evt-quiet"))
        chat_print.assert_not_called()

        for status in (404, 410):
            resp = MagicMock()
            resp.status = status
            mock_service.events().delete.return_value.execute.side_effect = HttpError(
                resp, b"gone"
            )
            with patch.object(calendar_syncer, "service", mock_service), \
                    patch.object(calendar_syncer, "calendar_id", "cal-test"), \
                    patch("stamind.gcal.client.warn") as mock_warn:
                self.assertTrue(calendar_syncer.delete_event(f"evt-{status}"))
            mock_warn.assert_not_called()

    def test_sync_multiple_draws_one_bar_and_silences_the_per_event_lines(self):
        """A batch push shows a bar stepped once per session, not a page of per-event
        lines — the same framing the reconcile pass gives a workout change
        (DESIGN_workout_revisions.md §8). `workout push` updates existing events, which
        print nothing of their own, so without the bar it is silent for the whole batch."""
        workouts = [
            {
                "date": f"2026-06-{day:02d}", "sport_type": "running",
                "title": "Easy Run", "description": "20 min jog.",
                "google_event_id": None,
            }
            for day in (12, 13, 14)
        ]

        mock_service = MagicMock()
        mock_service.events().insert().execute.return_value = {"id": "evt-new"}
        with patch.object(calendar_syncer, "service", mock_service), \
                patch.object(calendar_syncer, "calendar_id", "cal-test"), \
                patch("stamind.gcal.client.Progress") as mock_progress, \
                patch("builtins.print") as mock_print:
            calendar_syncer.sync_multiple(workouts)

        mock_progress.assert_called_once_with(3)
        bar = mock_progress.return_value.__enter__.return_value
        self.assertEqual(bar.step.call_count, 3)
        printed = " ".join(str(c.args[0]) for c in mock_print.call_args_list if c.args)
        self.assertNotIn("Created new calendar event", printed)


if __name__ == "__main__":
    unittest.main()
