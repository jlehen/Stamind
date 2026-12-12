"""Two of a planned session's three axes (ARCHITECTURE.md §5): what changed about it
(`modification_markers`), and how far its Calendar event has fallen behind
(`calendar_status`: the stored `pushed_signature` against `calendar_signature` of the row
now). Both are derived from a row the caller has, with no database.
"""

import hashlib
import json
from typing import Literal

# Exactly the fields `gcal.event.event_body` renders into the event's
# summary/description. Deliberately EXCLUDES the periodization footer, which
# derives deterministically from the date and effectively never changes.
#
# `revision_id` stands in for the whole lineage the event now renders as its
# history: a lineage only changes by gaining a revision, so the live revision's
# id moves exactly when the `History` section does (DESIGN_calendar_lineage.md §6).
CALENDAR_FIELDS = (
    "revision_id", "date", "sport_type", "title", "description",
    "original_description", "modification_reason", "duration_minutes", "tss",
    "rpe", "removed", "removed_reason",
)

CalendarStatus = Literal["unpushed", "synced", "stale"]


def calendar_signature(workout) -> str:
    """Stable hash of the calendar-relevant fields of a workout."""
    payload = []
    for field in CALENDAR_FIELDS:
        value = workout.get(field)
        if field == "removed":
            value = bool(value)  # normalize 0/1/None/False to a stable bool
        payload.append(value)
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def adherence_signature(workout, adherence) -> str:
    """Stable hash of a workout's calendar fields plus its adherence verdict
    (``{"status", "actual", "reasons"}``), so a push skips an event already marked so. Apart
    from `calendar_signature`: folded in, a marked past row would read `stale`."""
    payload = [calendar_signature(workout)]
    payload.append(adherence.get("status") if adherence else None)
    payload.append(adherence.get("actual") if adherence else None)
    payload.append(list(adherence.get("reasons") or []) if adherence else None)
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def calendar_status(workout) -> CalendarStatus:
    """Derives {unpushed, synced, stale} from the row's stored signature."""
    if not workout.get("google_event_id"):
        return "unpushed"
    if workout.get("pushed_signature") == calendar_signature(workout):
        return "synced"
    return "stale"


# The change kind of a session's live revision, as the athlete reads it
# (DESIGN_workout_revisions.md §7). A `generate` is the plan saying what it says, so it
# gets no marker, and a void carries [REMOVED] instead.
_KIND_MARKERS = {
    'adapt': 'ADAPTED',
    'tweak': 'TWEAKED',
}


def modification_markers(w: dict) -> list:
    """What has happened to a session: the kind of its latest change, plus the easings
    that still stand, with no precedence between them (DESIGN_workout_revisions.md §12)."""
    kind = w.get('change_kind')
    count = w.get('adaptation_count') or 0
    eased = f"ADAPTED ×{count}" if count > 1 else ("ADAPTED" if count else "")
    if kind == 'adapt':
        # The tally is the whole story here; an adapt that eased nothing still reads
        # [ADAPTED], because the prescription did change.
        return [eased or "ADAPTED"]
    return [m for m in (_KIND_MARKERS.get(kind), eased) if m]
