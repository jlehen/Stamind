"""The only file that calls the Google Calendar API. `CalendarSyncer` pushes, lists and deletes
session events, with bodies from `event.py`, and pulls tagged signal events into `daily_signals`
(DESIGN_calendar_signal_ingest.md). The constructor reads the credentials file, so
`runtime.calendar_syncer` builds it on first use (ARCHITECTURE.md §6).
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator, List, Optional

from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from stamind import freshness, runtime, signals
from stamind.clock import fmt_date, shift
from stamind.config import config
from stamind.gcal.event import WORKOUT_EVENT_TAG, event_body, event_day
from stamind.output import Progress, aside, warn
from stamind.types import Workout
from stamind.workout_state import adherence_signature, calendar_signature

# Events fetched per Calendar API page during a signal sync (the response is paged
# through with pageToken regardless, so this only tunes round-trips vs payload size).
CALENDAR_SYNC_PAGE_SIZE = 250

# Whether each event write announces itself. Callers that push a whole batch render a
# count and a progress bar instead, and silence the per-event lines with `quiet_events()`.
_event_log: bool = True


@contextmanager
def quiet_events() -> Iterator[None]:
    """Silences the per-event 'Created'/'Deleted' lines; warnings and errors still print."""
    global _event_log
    was, _event_log = _event_log, False
    try:
        yield
    finally:
        _event_log = was


class CalendarSyncer:
    """Synchronizes planned and adapted workouts to Google Calendar as all-day events."""

    def __init__(self) -> None:
        """Initializes Google API calendar service using configured service account."""
        self.scopes: List[str] = ['https://www.googleapis.com/auth/calendar']
        self.creds: service_account.Credentials = (
            service_account.Credentials.from_service_account_file(
                config.service_account_file, scopes=self.scopes
            )
        )
        self.service: Any = build('calendar', 'v3', credentials=self.creds)
        self.calendar_id: Optional[str] = config.google_calendar_id

    def sync_workout(
        self, workout: Workout, adherence: Optional[dict] = None
    ) -> Optional[str]:
        """Updates the session's event, or creates it when it has none or Google deleted it,
        records the push (`mark_workout_pushed`) and returns the event id. `adherence` is a
        past session's verdict for `event_body`. Raises `HttpError` on any other API error."""
        google_event_id = workout.get('google_event_id')
        body = event_body(workout, adherence)
        # What the event now carries, recorded so a later pass can skip an identical write.
        signature = calendar_signature(workout)
        marked = None
        if adherence:
            marked = adherence_signature(workout, adherence)

        # If we have a saved google_event_id, try updating it
        if google_event_id:
            try:
                self.service.events().update(
                    calendarId=self.calendar_id,
                    eventId=google_event_id,
                    body=body
                ).execute()

                if workout.get('id') is not None:
                    runtime.db.mark_workout_pushed(
                        workout['id'], google_event_id, signature, marked
                    )
                return google_event_id
            except HttpError as e:
                if e.resp.status not in (404, 410):
                    raise
                warn(
                    f"Calendar event {google_event_id} was deleted on Google "
                    f"Calendar. Re-creating a new one..."
                )
                # Fall through to insert new event

        # Create a new event
        created_event = self.service.events().insert(
            calendarId=self.calendar_id,
            body=body
        ).execute()
        new_event_id = created_event.get('id')
        if _event_log:
            print(
                f"Created new calendar event for {fmt_date(workout['date'])} "
                f"({workout['sport_type']})."
            )

        if workout.get('id') is not None:
            runtime.db.mark_workout_pushed(workout['id'], new_event_id, signature, marked)
        return str(new_event_id)

    def sync_multiple(self, workouts: List[Workout]) -> List[Optional[str]]:
        """`sync_workout` on each, under one self-erasing progress bar as the reconcile pass
        shows (DESIGN_workout_revisions.md §8); returns the event ids."""
        synced_ids = []
        with quiet_events(), Progress(len(workouts)) as bar:
            for w in workouts:
                synced_ids.append(self.sync_workout(w))
                bar.step()
        return synced_ids

    # ------------------------------------------------------------------
    # Inbound: external daily signals (alcohol, sleep, stress, …)
    # ------------------------------------------------------------------
    def sync_signals(self) -> int:
        """Pulls tagged signal events into `daily_signals` and returns the rows changed. It is
        incremental by `syncToken`, with a full pull the first time or on HTTP 410. Only the full
        pull filters by tag on the server, as the API forbids it beside `syncToken`; otherwise
        each event is filtered here (DESIGN_calendar_signal_ingest.md §3, §6)."""
        if not self.calendar_id:
            return 0

        state = runtime.db.get_sync_state(key="calendar_signals")
        use_token: Optional[str] = state.get("sync_token") if state else None

        changed = 0
        page_token: Optional[str] = None
        next_sync_token: Optional[str] = None
        while True:
            params: dict = {
                'calendarId': self.calendar_id,
                'showDeleted': True,
                'singleEvents': True,
                'maxResults': CALENDAR_SYNC_PAGE_SIZE,
            }
            # syncToken and the initial-sync params are mutually exclusive beyond
            # pageToken; reuse the *same* base params so the token stays valid.
            if use_token:
                params['syncToken'] = use_token
            else:
                params['privateExtendedProperty'] = f"source={config.calendar_signal_tag}"

            if page_token:
                params['pageToken'] = page_token
            try:
                resp = self.service.events().list(**params).execute()
            except HttpError as e:
                if e.resp.status == 410 and use_token:
                    # Expired token: discard it and restart with a full pull.
                    use_token = None
                    page_token = None
                    changed = 0
                    continue
                raise
            for event in resp.get('items', []):
                changed += self._ingest_signal_event(event)
            page_token = resp.get('nextPageToken')
            if not page_token:
                next_sync_token = resp.get('nextSyncToken')
                break

        runtime.db.set_sync_state(
            through_date=None,
            last_pull_utc=datetime.now(timezone.utc).isoformat(),
            key="calendar_signals",
            sync_token=next_sync_token,
        )
        return changed

    def _ingest_signal_event(self, event: dict) -> int:
        """Reconciles a single signal event into `daily_signals`. A cancelled event
        deletes its row; otherwise the row is upserted by event id. Returns 1 if the DB
        changed, else 0."""
        event_id = event.get('id')
        if not event_id:
            return 0
        if event.get('status') == 'cancelled':
            # Cancelled events arrive stripped of extendedProperties, so the tag guard
            # below can't run: a deleted row is the proof it was ours (§6).
            return 1 if runtime.db.delete_daily_signal_by_event(event_id) else 0

        private = (event.get('extendedProperties', {}) or {}).get('private', {}) or {}
        # On the incremental path this is the *only* filter (no server-side one is
        # allowed with a syncToken) — skip anything not actually ours (§3).
        if private.get('source') != config.calendar_signal_tag:
            return 0

        date = event_day(event)
        if not date:
            return 0

        metric = private.get('metric') or 'signal'
        value = self._parse_float(private.get('value'))
        runtime.db.upsert_daily_signal_by_event(
            google_event_id=event_id,
            date=date,
            metric=metric,
            value=value,
            text=self._signal_text(event, metric, value),
            updated=event.get('updated'),
        )
        return 1

    @staticmethod
    def _parse_float(raw: Any) -> Optional[float]:
        """Best-effort parse of the optional numeric `value` tag; None when absent/bad."""
        if raw is None:
            return None
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _signal_text(
        event: dict, metric: str, value: Optional[float]
    ) -> Optional[str]:
        """The event's title and description for the coach, or the description alone under a
        title `signal_summary` wrote, as `write_signal_days` stored it (DESIGN_signal_authoring.md
        §3)."""
        summary = (event.get('summary') or '').strip()
        description = (event.get('description') or '').strip()
        if description and summary == signals.signal_summary(metric, value):
            return description
        text = "\n".join(p for p in (summary, description) if p)
        return text or None

    def add_signal_event(
        self, date: str, metric: str, value: Optional[float],
        note: Optional[str] = None, existing_event_id: Optional[str] = None,
    ) -> Optional[str]:
        """Writes one day's tagged all-day signal event, titled by `signal_summary` with `note` as
        its description, updating `existing_event_id` in place when given
        (DESIGN_signal_authoring.md). Returns the event id, None with no calendar configured."""
        if not self.calendar_id:
            return None

        end_date_str = shift(date, 1)
        private = {'source': config.calendar_signal_tag, 'metric': metric}
        if value is not None:
            private['value'] = str(value)
        body: dict = {
            'summary': signals.signal_summary(metric, value) or metric,
            'start': {'date': date},
            'end': {'date': end_date_str},
            'extendedProperties': {'private': private},
        }
        description = (note or "").strip()
        if description:
            body['description'] = description

        if existing_event_id:
            updated = self.service.events().update(
                calendarId=self.calendar_id, eventId=existing_event_id, body=body
            ).execute()
            return updated.get('id')
        created = self.service.events().insert(
            calendarId=self.calendar_id, body=body
        ).execute()
        return created.get('id')

    def list_workout_events(self) -> List[dict]:
        """Every workout event, by its tag, which outlives the database (`prune-calendar`)."""
        return self.list_events_by_tag(WORKOUT_EVENT_TAG)

    def list_events_by_tag(self, tag: str) -> List[dict]:
        """Every live event carrying `source=<tag>`, whole calendar, no date window.

        Cancelled events are left out (`showDeleted` defaults to False), so a caller
        that writes to what comes back never patches a deleted event.
        """
        if not self.calendar_id:
            return []

        events: List[dict] = []
        page_token: Optional[str] = None
        while True:
            params: dict = {
                'calendarId': self.calendar_id,
                'singleEvents': True,
                'maxResults': CALENDAR_SYNC_PAGE_SIZE,
                'privateExtendedProperty': f"source={tag}",
            }
            if page_token:
                params['pageToken'] = page_token
            resp = self.service.events().list(**params).execute()
            events.extend(resp.get('items', []))
            page_token = resp.get('nextPageToken')
            if not page_token:
                return events

    def delete_event(self, google_event_id: str) -> bool:
        """Deletes any event by id. Returns False and warns when the API refuses, never raises,
        so a teardown carries on."""
        try:
            self.service.events().delete(
                calendarId=self.calendar_id,
                eventId=google_event_id
            ).execute()
            if _event_log:
                aside(f"Deleted Google Calendar event {google_event_id}.")
            return True
        except HttpError as e:
            if e.resp.status in (404, 410):
                return True
            warn(f"failed to delete Google Calendar event {google_event_id}: {e}")
            return False
        except Exception as e:
            warn(f"failed to delete Google Calendar event {google_event_id}: {e}")
            return False


# Per-process memo: a single CLI command syncs signals at most once.
_signals_synced: bool = False


def sync_calendar_signals(force: bool = False) -> None:
    """Runs `sync_signals` for `data pull` (`force`) and before a read, at most once a process and
    not while the last sync is fresh. No calendar does nothing; an error is a warning, so a
    read never stops on it (DESIGN_calendar_signal_ingest.md §6)."""
    global _signals_synced
    if not config.google_calendar_id:
        return
    if not force:
        if _signals_synced:
            return
        # Skip while a recent sync still covers the freshness window — the same window
        # the Garmin pull uses (stamind/freshness.py).
        age = freshness.last_pull_age(
            runtime.db.get_sync_state(key="calendar_signals")
        )
        if age is not None and age <= timedelta(minutes=config.data_refresh_minutes):
            freshness.fresh_notice(
                "Calendar signals", f"last sync {freshness.age_minutes(age)}m ago"
            )
            _signals_synced = True
            return
    try:
        runtime.calendar_syncer.sync_signals()
        _signals_synced = True
    except Exception as e:
        warn(f"calendar signal sync skipped: {e}")
