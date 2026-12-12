"""Whether the schedule reflects a constraint yet, and who may say that it does
(DESIGN_constraint_honoring.md).

`constraints.honored_at` means a coach pass had the constraint in scope, with authority
over every day of it still ahead (§2 there). Who may stamp it (`covers`, `covered_ids`,
`stamp`) and whether the schedule misses it (`needs_a_pass`, for every surface) live here
and nowhere else (§4 there).
"""
from datetime import timedelta
from typing import Any, Iterable, List, Optional, Tuple

from stamind.clock import day_str, parse_date
from stamind.types import Constraint


def constraint_window(
    start_date: str, end_date: str, today: str
) -> Optional[Tuple[str, str]]:
    """The days of the constraint a future pass could still act on, from tomorrow (today is
    `workout adapt`'s); None when it ends today or earlier (DESIGN_constraint_honoring.md §4)."""
    tomorrow = parse_date(today) + timedelta(days=1)
    if parse_date(end_date) < tomorrow:
        return None
    return day_str(max(parse_date(start_date), tomorrow)), end_date


def needs_a_pass(db: Any, constraint: Constraint, today: str) -> bool:
    """Whether the schedule misses this constraint and something could still be done: not
    stamped, not `replan = 1`, with days after today that hold a session
    (DESIGN_constraint_honoring.md §4)."""
    if constraint.get('honored_at'):
        return False
    if constraint.get('replan'):
        return False
    window = constraint_window(constraint['start_date'], constraint['end_date'], today)
    if not window:
        return False
    return bool(db.get_workouts(start_date=window[0], end_date=window[1]))


def constraints_needing_a_pass(db: Any, today: str) -> List[Constraint]:
    """Every constraint the schedule does not reflect yet, oldest first: the one set every
    screen reports."""
    return [c for c in db.get_constraints(start=today) if needs_a_pass(db, c, today)]


def covers(constraint: Constraint, range_start: str, range_end: str) -> bool:
    """Whether a pass over `range_start..range_end` had authority over every day of
    `constraint` still ahead: it ends inside the range (DESIGN_constraint_honoring.md §2)."""
    return range_start <= constraint['end_date'] <= range_end


def covered_ids(
    constraints: Iterable[Constraint], range_start: str, range_end: str
) -> Tuple[int, ...]:
    """The ids a pass over this range may stamp. Decided at proposal time and carried on
    the proposal, so apply never re-derives it from a set edited since (§3)."""
    return tuple(
        c['id'] for c in constraints if covers(c, range_start, range_end)
    )


def stamp(db: Any, constraint_ids: Iterable[int]) -> None:
    """Records the pass. The one write site — every command reaches `honored_at` here."""
    for constraint_id in constraint_ids:
        db.mark_honored(constraint_id)
