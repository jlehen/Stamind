"""How fresh is fresh enough, for Garmin and the Calendar: the age of the last pull and the
cache-hit line. The decision each makes from that age stays with the caller (ARCHITECTURE.md
§15).
"""
from datetime import timedelta
from typing import Any, Mapping, Optional

from stamind import clock
from stamind.output import step


def last_pull_age(state: Optional[Mapping[str, Any]]) -> Optional[timedelta]:
    """How long ago this sync last pulled, from its `sync_state` row. None when it never
    has or the timestamp will not parse; every caller reads None as "not fresh"."""
    return clock.age((state or {}).get("last_pull_utc"))


def age_minutes(age: timedelta) -> int:
    """An age in whole minutes, as both callers word it. Truncated: "0m ago" means seconds."""
    return int(age.total_seconds() // 60)


def fresh_notice(what: str, detail: str) -> None:
    """Says that a throttle, not a lack of work, is why nothing was fetched. `what` names
    the data ("Garmin data"), `detail` how it was judged ("last sync 3m ago")."""
    step(f"{what} is fresh ({detail}); using cache. Pass --force-pull to refresh now.")
