"""Which sessions the strength planner is asked about (DESIGN_strength_tracking.md §9): the
gym sessions of the span split into those to write and those to check, the evidence a check
weighs, and `has_work`, the same test asked by the morning push (DESIGN_quiet_morning.md §3).
`planner.py` asks the strength planner and folds its answers in."""
import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from stamind import runtime
from stamind.config import config
from stamind.sports import canonical_sport
from stamind.strength import prescription
from stamind.strength.planner_prompt import Session, constraints_for

STRENGTH = canonical_sport("strength_training")

# What this call reads of the profile. An edit to it is new evidence (§9, "An edit to the
# profile"); the two `settings` rows hold its fingerprint and when an edit was first seen.
PROFILE_KEYS = ("preferences", "chronic_injuries", "equipment", "weekly_schedule")
PROFILE_SEEN_KEY = "strength_profile_seen"
PROFILE_EDITED_KEY = "strength_profile_edited_at"

# How many of the nearest gym sessions a check reaches; a farther kept one waits (§9, "Only the
# two nearest are checked").
NEAREST_CHECKED = 2


def _brief_now(session: Dict[str, Any]) -> str:
    """A standing strength session's brief above the seam (§9)."""
    if session.get("prescribed_sets"):
        return prescription.brief_of(session.get("description"))
    return prescription.title_line(session.get("description")) or f"[{session['title']}]"


def _moved_from(
    entry: Dict[str, Any], live_by_slot: Dict[Tuple[str, str], Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """The source strength session of a move, or None (DESIGN_workout_revisions.md §4, §11)."""
    named = entry.get("replaces_slot") or entry.get("replaces")
    if not named:
        return None
    if isinstance(named, dict):
        named = (named.get("date"), named.get("sport_type"))
    source = live_by_slot.get((named[0], canonical_sport(named[1] or "")))
    if source is None or canonical_sport(source["sport_type"]) != STRENGTH:
        return None
    return source


def collect(
    entries: Sequence[Dict[str, Any]], live_sessions: Sequence[Dict[str, Any]],
    span_start: str, span_end: str, held: Sequence[Tuple[str, str]] = (),
) -> Tuple[List[Session], List[Session]]:
    """Splits strength sessions in the span into `(to_write, to_check)` (§9, §11.2)."""
    live_by_slot = {
        (w["date"], canonical_sport(w["sport_type"])): w for w in live_sessions
        if not w.get("removed")
    }
    live_by_date = {
        day: w for (day, sport), w in live_by_slot.items() if sport == STRENGTH
    }
    to_write: List[Session] = []
    to_check: List[Session] = []
    answered: Set[str] = set()
    # A session a move came from stands on its new day: it is no session of its old day (§9).
    moved_away = {
        source["id"] for source in (_moved_from(entry, live_by_slot) for entry in entries)
        if source is not None
    }

    for entry in entries:
        if canonical_sport(entry.get("sport_type", "")) != STRENGTH:
            continue
        day = entry.get("date", "")
        if not (span_start <= day <= span_end):
            continue
        answered.add(day)
        kept = bool(entry.get("keep"))
        # Sets follow the lineage on a move (§9).
        live = _moved_from(entry, live_by_slot)
        if live is None and live_by_date.get(day, {}).get("id") not in moved_away:
            live = live_by_date.get(day)
        rows = list(live["prescribed_sets"]) if live else []
        brief = (
            _brief_now(live) if kept and live
            else prescription.collapse_brief(entry.get("description"))
        )
        # DESIGN_typed_strength_session.md §5: leave a kept typed session alone.
        if kept and live and brief.startswith(prescription.ATHLETE_WRITTEN_MARKER):
            continue
        session = Session(
            date=day, sport_type=entry.get("sport_type", "strength_training"),
            title=entry.get("title") or (live or {}).get("title") or "Strength",
            duration=entry.get("duration_minutes"), brief=brief, entry=entry, live=live,
            rows=rows, to_write=not rows,
        )
        (to_check if rows else to_write).append(session)

    # A standing session no answer named: the week planner kept it by saying nothing.
    mentioned = {
        entry.get("date", "") for entry in entries
        if span_start <= entry.get("date", "") <= span_end
    }
    held_here = {day for day, sport in held if canonical_sport(sport) == STRENGTH}
    for day, live in sorted(live_by_date.items()):
        if day in answered or not (span_start <= day <= span_end):
            continue
        if day in mentioned and day not in held_here:
            continue
        if live["id"] in moved_away:
            continue
        brief = _brief_now(live)
        if brief.startswith(prescription.ATHLETE_WRITTEN_MARKER):
            continue
        rows = list(live["prescribed_sets"])
        session = Session(
            date=day, sport_type=live["sport_type"], title=live["title"],
            duration=live.get("duration_minutes"), brief=brief, entry=None,
            live=live, rows=rows, to_write=not rows,
        )
        (to_check if rows else to_write).append(session)
    return to_write, to_check


def nearest_dates(
    live_sessions: Sequence[Dict[str, Any]], span_start: str, span_end: str
) -> List[str]:
    """The dates of the two nearest gym sessions of the span, which `workout tweak` takes
    before it narrows the span to its own days (§9)."""
    return _two_earliest(*collect([], live_sessions, span_start, span_end))


def _two_earliest(to_write: Sequence[Session], to_check: Sequence[Session]) -> List[str]:
    return sorted({s.date for s in (*to_write, *to_check)})[:NEAREST_CHECKED]


def limit(
    to_write: Sequence[Session], to_check: Sequence[Session],
    nearest: Optional[Sequence[str]] = None,
) -> List[Session]:
    """The sessions to check the strength planner is asked about: the two nearest, counted
    over `to_write` and `to_check` unless `nearest` names them, those `written_this_run`, and
    those whose day's constraints changed. Runs after `evidence`, which marks the last (§9,
    "Only the two nearest are checked")."""
    if nearest is None:
        nearest = _two_earliest(to_write, to_check)
    return [
        s for s in to_check
        if s.date in nearest or written_this_run(s) or s.constraints_changed
    ]


def written_this_run(session: Session) -> bool:
    """Whether the week planner wrote, rewrote or moved this session in this run: its entry is
    not a keep. A move is an entry of its own, never a keep (§9)."""
    return session.entry is not None and not session.entry.get("keep")


def weighed_before(session: Session, stamp: str, checks: Dict[int, str]) -> bool:
    """Whether this session's kilograms were already weighed against `stamp` (§9)."""
    lineage_id = session.lineage_id
    return lineage_id is not None and checks.get(lineage_id, "") >= stamp


def evidence(
    to_check: Sequence[Session], constraints: Sequence[Dict[str, Any]]
) -> Tuple[str, Dict[int, str]]:
    """History stamp and prior check rows (§9); marks profile-edited and constraint-changed
    sessions."""
    edited_at = _profile_edited_at()
    stamp = runtime.db.strength_history_stamp()
    lineages = [s.lineage_id for s in to_check if s.lineage_id is not None]
    checks = runtime.db.strength_checks_for(lineages)
    seen = runtime.db.strength_constraints_for(lineages)
    for session in to_check:
        weighed = checks.get(session.lineage_id, "") if session.lineage_id else ""
        session.profile_edited = weighed < edited_at
        before = seen.get(session.lineage_id, "") if session.lineage_id else ""
        session.constraints_changed = constraints_for(session.date, constraints) != before
    return stamp, checks


def _profile_edited_at() -> str:
    """When an edit to `PROFILE_KEYS` was first seen, or ""; bumps strength history (§9)."""
    profile = config.user_profile
    seen = json.dumps({key: profile.get(key) for key in PROFILE_KEYS}, sort_keys=True,
                      default=str)
    fingerprint = hashlib.sha256(seen.encode("utf-8")).hexdigest()
    stored = runtime.db.get_setting(PROFILE_SEEN_KEY)
    if stored == fingerprint:
        return runtime.db.get_setting(PROFILE_EDITED_KEY) or ""
    runtime.db.set_setting(PROFILE_SEEN_KEY, fingerprint)
    if stored is None:
        return ""
    runtime.db.bump_strength_history()
    edited_at = runtime.db.strength_history_stamp()
    runtime.db.set_setting(PROFILE_EDITED_KEY, edited_at)
    return edited_at


def has_work(
    live_sessions: Sequence[Dict[str, Any]], span_start: str, span_end: str
) -> bool:
    """Whether a run where the week planner changes nothing still calls the strength planner
    (§9, DESIGN_quiet_morning.md §3)."""
    to_write, to_check = collect([], live_sessions, span_start, span_end)
    if to_write:
        return True
    if not to_check:
        return False
    constraints = runtime.db.get_constraints(span_start, span_end)
    stamp, checks = evidence(to_check, constraints)
    return any(
        not weighed_before(s, stamp, checks) or s.constraints_changed
        for s in limit(to_write, to_check)
    )
