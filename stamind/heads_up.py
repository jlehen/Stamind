"""Telling the athlete when the week changes out of their sight (DESIGN_change_heads_up.md):
the wording (§3), the one rule for when the bot sends a waiting change (§4), and when the
terminal says it will go out (§8). `stamind.db` is reached through `runtime` at call time,
so the database layer imports this module and opens nothing.
"""
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence

from stamind import clock, runtime, settings

# The id of the newest change `workout notify` asked the bot to send at once (§4).
NOTIFY_MARKER = "changes_notify_upto"

# English, as every fixed string in the companion is; the coach's own sentence follows in
# the athlete's language.
CHANGE_LEAD = "Your coach changed your week:"
UNDONE_ONE = "Your coach undid this change:"
UNDONE_SEVERAL = "Your coach undid these changes:"
UNDONE_PLAIN = "The change to your week was undone."


def undone_note(told: Sequence[Dict[str, Any]]) -> Optional[str]:
    """What a rollback tells the athlete, or None when it tells nothing (§6).

    `told` holds the changes the rollback undoes that the athlete was told about and that
    wrote a session dated today or later, oldest first. Each one's own line is quoted; a
    rollback among them is not."""
    if not told:
        return None
    quoted = [c["note"] for c in told if c["kind"] != "rollback" and c.get("note")]
    if not quoted:
        return UNDONE_PLAIN
    if len(quoted) == 1:
        return f"{UNDONE_ONE} {quoted[0]}"
    return UNDONE_SEVERAL + "\n" + "\n".join(f"- {line}" for line in quoted)


def message(change: Dict[str, Any]) -> str:
    """The message `bot changes` sends for one waiting change: a rollback's line as it is,
    any other line after the lead (§6)."""
    if change["kind"] == "rollback":
        return change["note"]
    return f"{CHANGE_LEAD} {change['note']}"


def at_time(moment: datetime, hhmm: str) -> datetime:
    """`moment`'s day at the local time `hhmm`."""
    hours, minutes = settings.parse_hhmm(hhmm).split(":")
    return moment.replace(hour=int(hours), minute=int(minutes), second=0, microsecond=0)


def _made_at(change: Dict[str, Any]) -> datetime:
    return clock.to_local(datetime.fromisoformat(change["created_at"]))


def due(
    waiting: Sequence[Dict[str, Any]], now: datetime, morning: str, evening: str,
    notify_upto: Optional[int], delay_minutes: int = 0,
) -> bool:
    """Whether the scheduler sends the waiting changes on this wake (§4): at once for one
    `workout notify` asked for; else between the morning and evening times, once one was made
    before this morning's morning time, or, for a change to today, once none is younger than
    `delay_minutes`."""
    if not waiting:
        return False
    if notify_upto is not None and any(c["id"] <= notify_upto for c in waiting):
        return True
    morning_at = at_time(now, morning)
    if not morning_at <= now < at_time(now, evening):
        return False
    if any(_made_at(c) < morning_at for c in waiting):
        return True
    if not any(c.get("touches_today") for c in waiting):
        return False
    return now - max(_made_at(c) for c in waiting) >= timedelta(minutes=delay_minutes)


def sends_after_delay(
    now: datetime, morning: str, evening: str, touches_today: bool, delay_minutes: int
) -> bool:
    """Whether a change made now goes out `delay_minutes` from now rather than at a morning
    time (§4): only a change to today, and only when the wait ends before the evening.
    `sends_at` and the terminal notice both key on this."""
    if now < at_time(now, morning):
        return False
    return touches_today and now + timedelta(minutes=delay_minutes) < at_time(now, evening)


def sends_at(
    now: datetime, morning: str, evening: str, touches_today: bool = False,
    delay_minutes: int = 0,
) -> datetime:
    """When a change made now reaches the athlete, unless `workout notify` sends it sooner
    (§8): `delay_minutes` from now for a change to today, else this morning's morning time
    while it is still ahead, else tomorrow's."""
    if sends_after_delay(now, morning, evening, touches_today, delay_minutes):
        return now + timedelta(minutes=delay_minutes)
    morning_at = at_time(now, morning)
    if now < morning_at:
        return morning_at
    return morning_at + timedelta(days=1)


def waiting() -> List[Dict[str, Any]]:
    """The changes waiting to be told, oldest first, each carrying `touches_today`: whether
    it wrote a session dated today, which is what stops it waiting for the next morning
    (§4)."""
    today = clock.today_str()
    changes = runtime.db.waiting_changes()
    for change in changes:
        change["touches_today"] = runtime.db.change_writes_day(change["id"], today)
    return changes


def _notify_upto() -> Optional[int]:
    try:
        return int(runtime.db.get_setting(NOTIFY_MARKER) or "")
    except ValueError:
        return None


def changes_due() -> bool:
    """The check the bot's scheduler makes on each wake (§4)."""
    return due(
        waiting(), clock.now(), settings.morning_time(), settings.evening_time(),
        _notify_upto(), settings.change_delay_minutes(),
    )
