"""Making Google Calendar agree with the workouts log (DESIGN_workout_revisions.md §8; a bare §N
is DESIGN_plan_change_continuity.md's). `reconcile` pushes and tears down events after each
change commits, called by the `workout_change` handle once `runtime._build_db` attaches it; the
bottom pass stamps the adherence verdict onto past days' events.
"""
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from stamind import runtime
from stamind.analytics.compare import adherence_window, format_actual
from stamind.workout_state import adherence_signature, calendar_status
from stamind.clock import fmt_date, today_str as _today_str
from stamind.config import config
from stamind.db.workout_change import ATHLETE_VOID_KINDS
from stamind.text import green
from stamind.output import Progress, fail, step, warn

# Whether a pass renders as one summary line and a bar, or as the per-event lines. The
# commands that take `-v` flip this around their write.
_verbose: bool = False

# Set by `no_calendar_sync()` while a write that must not reach the Calendar is running.
_suppressed: bool = False


@contextmanager
def no_calendar_sync() -> Iterator[None]:
    """Makes the pass a no-op for the writes inside it, leaving them `[STALE]` for the next
    `workout push` (DESIGN_workout_revisions.md §8). No command reaches it; it is how a test
    writes fixture state without the write path reconciling it first."""
    global _suppressed
    was, _suppressed = _suppressed, True
    try:
        yield
    finally:
        _suppressed = was


@contextmanager
def verbose_events() -> Iterator[None]:
    """Keeps the per-event Calendar lines, and no bar, so they scroll undisturbed (`-v`)."""
    global _verbose
    was, _verbose = _verbose, True
    try:
        yield
    finally:
        _verbose = was


def reconcile(db, lineage_ids: Sequence[int]) -> None:
    """Pushes, moves or tears down the events of the given lineages, decided per lineage by
    `_plan` first, so the batch shows as one bar and one summary line."""
    if _suppressed:
        return
    pushes, teardowns = _plan(db, lineage_ids)
    total = len(pushes) + len(teardowns)
    if not total:
        return
    syncer = runtime.calendar_syncer
    with _framing(total) as bar:
        for workout in pushes:
            _push(syncer, workout)
            bar.step()
        for lineage_id, event_id in teardowns:
            _tear_down(db, syncer, lineage_id, event_id)
            bar.step()
    step("Google Calendar updated: " + _summary(len(pushes), len(teardowns)) + ".", green)


@contextmanager
def _framing(total: int) -> Iterator[Progress]:
    """A batch of Calendar writes under one bar; `-v` keeps the per-event lines instead."""
    if _verbose:
        yield Progress(0)
        return
    # Imported here, not at module load: `runtime._build_db` imports this module, so a
    # module-scope import would make every command that opens the database pay for
    # googleapiclient whether or not it has an event to push (ARCHITECTURE.md §15).
    from stamind.gcal.client import quiet_events
    with quiet_events(), Progress(total) as bar:
        yield bar


def leaves_trace(head: Dict[str, Any]) -> bool:
    """Whether a void keeps its event, retitled: the athlete decided it, or its date fell in the
    commitment window of the change that wrote it (DESIGN_plan_change_continuity.md §5.2)."""
    if head["change_kind"] in ATHLETE_VOID_KINDS:
        return True
    commitment_end = head.get("commitment_end")
    return commitment_end is not None and head["date"] <= commitment_end


def _plan(
    db, lineage_ids: Sequence[int]
) -> Tuple[List[Dict[str, Any]], List[Tuple[int, Optional[str]]]]:
    """`(pushes, teardowns)` for the lineages, read from each one's newest revision, not its
    slot, so a covered void keeps its marker (§5.2)."""
    pushes: List[Dict[str, Any]] = []
    teardowns: List[Tuple[int, Optional[str]]] = []
    for lineage_id in lineage_ids:
        head = db.get_lineage_head(lineage_id)
        state = db.get_calendar_state(lineage_id)
        event_id = (state or {}).get("google_event_id")
        if head is None:
            if state:
                teardowns.append((lineage_id, event_id))
            continue
        if not head["removed"]:
            # A session, but not its slot's live one: something was appended over it, so
            # the lineage was superseded and its event belongs to nothing.
            if head.get("superseded"):
                if state:
                    teardowns.append((lineage_id, event_id))
                continue
            if calendar_status(head) != "synced":
                pushes.append(head)
            continue
        # A void that leaves a trace keeps its event, retitled — and gets one when it
        # never had one, or a session written and dropped between two syncs would leave
        # no trace at all (§5.2).
        if leaves_trace(head):
            if calendar_status(head) != "synced":
                pushes.append(head)
            continue
        if state:
            teardowns.append((lineage_id, event_id))
    return pushes, teardowns


def _summary(pushed: int, removed: int) -> str:
    parts = []
    if pushed:
        parts.append(f"{pushed} event(s) pushed")
    if removed:
        parts.append(f"{removed} removed")
    return ", ".join(parts)


def _push(syncer, workout) -> None:
    try:
        syncer.sync_workout(workout)
    except Exception as e:
        fail(f"Google Calendar sync of {workout['title']} failed: {e}")


def _tear_down(db, syncer, lineage_id: int, event_id: Optional[str]) -> None:
    if event_id:
        try:
            syncer.delete_event(event_id)
        except Exception as e:
            fail(f"Google Calendar event delete failed: {e}")
    db.clear_calendar_state(lineage_id)


def mark_adherence_from_results(
    matching_results: List[Dict[str, Any]], today_str: Optional[str] = None
) -> int:
    """Stamps each verdict (title tag, "Adherence" header) onto its session's existing event,
    up to today, today only once an activity matched it, skipping an event that already carries
    it (`adherence_pushed_signature`). A failure is a warning. Returns the events marked."""
    today_str = today_str or _today_str()
    marked = 0
    for r in matching_results:
        w = r['planned']
        if not w.get('google_event_id'):
            continue
        # Skip future dates always, and anything analyze_adherence flagged pending — a
        # not-yet-done session would falsely read as missed. The date test behind
        # `pending` is owned there; it is repeated here only for hand-built rows.
        if r['date'] > today_str or r.get('pending'):
            continue
        if r['date'] == today_str and not r['completed']:
            continue
        actual = format_actual(r['completed']) if r['completed'] else None
        adherence = {"status": r['status'], "actual": actual, "reasons": r['reasons']}
        # Skip a no-op Calendar write: if the event already carries this exact
        # verdict over unchanged content, re-pushing would just re-issue an
        # identical update. Re-running compare over a settled past range is the
        # common case, so this avoids a burst of pointless API writes.
        signature = adherence_signature(w, adherence)
        if w.get('adherence_pushed_signature') == signature:
            continue
        try:
            runtime.calendar_syncer.sync_workout(w, adherence=adherence)
            marked += 1
        except Exception as e:
            warn(f"could not mark {fmt_date(w['date'])} on Calendar: {e}")
    return marked


def mark_adherence_range(start_date: str, end_date: str) -> int:
    """Computes adherence over [start_date, end_date] and marks strictly-past
    Calendar events with the verdict. No-op (returns 0) when no calendar is
    configured. Reads the shared `analytics.compare.adherence_window` pairing; the
    `data pull` ride-along
    calls this once fresh activity data has landed."""
    if not config.google_calendar_id:
        return 0
    today = _today_str()
    window = adherence_window(runtime.db, start_date, end_date, today)
    return mark_adherence_from_results(window.results, today)
