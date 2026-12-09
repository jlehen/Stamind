"""The question a long constraint puts to the athlete a few days before it ends: is that end
date still right? (DESIGN_constraint_ending.md §3).

`date_check` queues it, from the morning message and `workout adapt`. An extension writes
the new end date itself and asks nothing after it (§3.2).
"""
from typing import Any, Dict, Optional

from stamind import clock, runtime
from stamind.config import config
from stamind.output import step
from stamind.queue_kind import QUESTION, Kind, queue

KIND = "constraint_ending"

# Asked this many days before the end, and alive this many days after it (§3.4, §3.5).
ASK_DAYS_BEFORE = 3
LIVES_DAYS_AFTER = 7

# The extensions count from the old end date, never from the day of the tap (§3.1).
ANSWERS = (
    {"label": "✅ That's right"},
    {"label": "⏳ Two more weeks", "days": 14},
    {"label": "⏳ A month more", "days": 28},
)


def ending_words(end: str, today: str) -> str:
    """'ends on Sunday', 'ends today', 'ended on Sunday'."""
    if end == today:
        return "ends today"
    weekday = f"{clock.parse_date(end):%A}"
    if end < today:
        return f"ended on {weekday}"
    return f"ends on {weekday}"


def _title(payload: Dict[str, Any]) -> str:
    """The row's title as it stands, or the one queued when the row is gone: `queue list
    --closed` still words the item."""
    constraint = runtime.db.get_constraint(payload["constraint_id"])
    if constraint is None:
        return payload["title"]
    return constraint["title"]


def _wording(item: Dict[str, Any]) -> str:
    payload = item["payload"]
    verb = "ends"
    if payload["end_date"] < clock.today_str():
        verb = "ended"
    return (f"Constraint [{payload['constraint_id']}] “{_title(payload)}” {verb} on "
            f"{clock.fmt_date(payload['end_date'])}. Is that still right?")


def _companion_wording(item: Dict[str, Any]) -> str:
    payload = item["payload"]
    ends = ending_words(payload["end_date"], clock.today_str())
    return f"📌 “{_title(payload)}” {ends}. Is that still right?"


def _is_stale(item: Dict[str, Any]) -> bool:
    """Removed, given another end date, or that end more than 7 days behind (§3.5)."""
    payload = item["payload"]
    constraint = runtime.db.get_constraint(payload["constraint_id"])
    if constraint is None or constraint["end_date"] != payload["end_date"]:
        return True
    return clock.days_between(payload["end_date"], clock.today_str()) > LIVES_DAYS_AFTER


def _apply(item: Dict[str, Any], index: int, text: Optional[str]) -> str:
    """"That's right" writes nothing. An extension moves the end date and marks the
    constraint as not yet reflected in the schedule, leaving `replan` alone (§3.2)."""
    payload = item["payload"]
    cid, end = payload["constraint_id"], payload["end_date"]
    days = payload["answers"][index].get("days")
    if not days:
        return runtime.render.constraint_end_kept(cid, end, clock.today_str())
    new_end = clock.shift(end, days)
    runtime.db.update_constraint(cid, end_date=new_end)
    runtime.db.clear_honored(cid)
    return runtime.render.constraint_extended(cid, new_end)


# An ordinary item of the line: "Not now", back each morning, no drop (§8 choices 11, 12).
CONSTRAINT_ENDING_KIND = Kind(
    name=KIND, shape=QUESTION,
    wording=_wording, companion_wording=_companion_wording,
    is_stale=_is_stale, apply=_apply,
)


def date_check(db: Any, today: str) -> None:
    """Queues the question for each constraint about to end (§3.4). A failure never stops
    the command that runs the check: the next run tries again."""
    try:
        _queue_endings(db, today)
    except Exception as e:
        step(f"Could not check the constraints about to end: {e}")


def _queue_endings(db: Any, today: str) -> None:
    """One question for each constraint of `coach.long_constraint_days` or more that ends
    today or in the next 3 days. Once per end date: the subject carries it."""
    last = clock.shift(today, ASK_DAYS_BEFORE)
    for constraint in db.get_constraints(today, last):
        end = constraint["end_date"]
        if end > last:
            continue
        if clock.days_between(constraint["start_date"], end) + 1 < config.long_constraint_days:
            continue
        queue(KIND, f"{constraint['id']}:{end}", {
            "constraint_id": constraint["id"], "title": constraint["title"], "end_date": end,
            "answers": list(ANSWERS),
        })
