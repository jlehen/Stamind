from typing import Dict, List, Optional, Tuple

from stamind import clock
from stamind.db.objectives import ARCHIVED
from stamind.types import Mesocycle


def _version_cutoff(
    macro_status: str, superseded_at: Optional[str],
    objective_status: str, archived_on: Optional[str],
) -> Tuple[bool, Optional[str]]:
    """`(keep, cutoff)` for one plan version (DESIGN_keep_past_plans.md §2.1)."""
    cutoffs: List[str] = []
    if objective_status == ARCHIVED:
        if not archived_on:
            return False, None
        cutoffs.append(clock.shift(archived_on, -1))
    if macro_status != 'active':
        if not superseded_at:
            return False, None
        cutoffs.append(clock.shift(clock.local_day(superseded_at), -1))
    if not cutoffs:
        return True, None
    return True, min(cutoffs)


def _clipped_deload(
    deload_start: Optional[str], piece_start: str, piece_end: str
) -> Optional[str]:
    """Adjusts a mesocycle's `deload_start` to a surviving `[piece_start, piece_end]` piece
    (DESIGN_keep_past_plans.md §2.2)."""
    if deload_start is None or deload_start > piece_end:
        return None
    if deload_start < piece_start:
        return piece_start
    return deload_start


class MesocyclesMixin:
    """Reading the mesocycles of a plan, and which one covers a given date.

    Three readers answer that last question, and they differ only in what they do when
    no mesocycle covers the date: `_get_covering_mesocycles` and `get_covering_mesocycle`
    return nothing, `get_governing_mesocycles` falls back to the nearest one, and
    `get_active_mesocycle` falls back to the next future one and then to the first of all.
    The rows themselves are written by `save_macrocycle` in `db/periodization.py`.
    """

    def get_mesocycles_for_macrocycle(self, macrocycle_id: int) -> List[Mesocycle]:
        """Fetches all mesocycles in chronological order belonging to a macrocycle."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM mesocycles WHERE macrocycle_id = ? ORDER BY start_date ASC",
                (macrocycle_id,)
            )
            return [dict(row) for row in cursor.fetchall()]  # type: ignore

    def _get_covering_mesocycles(
        self, start_date: str, end_date: Optional[str] = None,
        prefer_macro_id: Optional[int] = None
    ) -> Tuple[List[Mesocycle], List[int]]:
        """The mesocycles that ACTUALLY overlap a window — or none — plus the macrocycle IDs
        dropped as conflicts. The strict half of `get_governing_mesocycles`, its one
        caller: an empty answer means no mesocycle covers any of these days, which is what
        lets the governing reader fall back only when it should.

        Sequential plans both survive — a long span legitimately crosses from one goal's
        last mesocycle into the next goal's first — but two plans covering the *same* dates
        cannot both be followed, so the most recently created wins — the same tiebreak
        get_periodization_ids_for_date makes on active plans. `prefer_macro_id` settles that
        contest by hand instead.

        `end_date=None` means no upper bound — "every mesocycle from here to the plan's end",
        the form `get_constraints` already takes, so no caller has to invent a far-future
        date to stand in for one.
        """
        clauses = ["m.end_date >= ?"]
        params: List[str] = [start_date]
        if end_date is not None:
            clauses.append("m.start_date <= ?")
            params.append(end_date)
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"""
                SELECT m.* FROM mesocycles m
                JOIN macrocycles mac ON m.macrocycle_id = mac.id
                JOIN objectives o ON mac.objective_id = o.id
                WHERE o.status = 'active' AND COALESCE(mac.status, 'active') = 'active'
                  AND {' AND '.join(clauses)}
                ORDER BY m.start_date ASC, m.id ASC
            """, params)
            mesos = [dict(row) for row in cursor.fetchall()]
        if not mesos:
            return [], []

        spans: Dict[int, Tuple[str, str]] = {}
        for m in mesos:
            mid = m['macrocycle_id']
            start, end = spans.get(mid, (m['start_date'], m['end_date']))
            spans[mid] = (min(start, m['start_date']), max(end, m['end_date']))

        kept: List[int] = []
        dropped: List[int] = []
        # Newest plan first, unless one was named; a plan is dropped only when it fights
        # an already-kept plan for the same days.
        for mid in sorted(spans, key=lambda i: (i == prefer_macro_id, i), reverse=True):
            start, end = spans[mid]
            if any(start <= spans[k][1] and end >= spans[k][0] for k in kept):
                dropped.append(mid)
            else:
                kept.append(mid)
        return [m for m in mesos if m['macrocycle_id'] in kept], sorted(dropped)

    def get_governing_mesocycles(
        self, start_date: str, end_date: Optional[str] = None,
        prefer_macro_id: Optional[int] = None
    ) -> Tuple[List[Mesocycle], List[int]]:
        """The mesocycles that govern a window, plus the macrocycle IDs dropped as
        conflicts — the one window reader (DESIGN_cli_selectors.md §8).

        Overlap and arbitration are `_get_covering_mesocycles`'s: whole plans survive or
        drop, the most recently created wins, `prefer_macro_id` overrides. When nothing
        overlaps at all, answers with get_active_mesocycle's nearest mesocycle instead — so
        a plan that starts after the window still answers, and an empty result means
        there is genuinely no plan. A caller that treats the answer as covering a *date*
        wants the strict single-date reader, `get_covering_mesocycle`."""
        mesos, dropped = self._get_covering_mesocycles(
            start_date, end_date, prefer_macro_id
        )
        if mesos:
            return mesos, dropped
        nearest = self.get_active_mesocycle(start_date)
        return ([nearest] if nearest else []), []

    def _mesocycle_timeline_entries(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None,
        goal_id: Optional[int] = None,
    ) -> List[Tuple[int, Mesocycle]]:
        """Non-overlapping `(objective_id, Mesocycle)` timeline across goals and kept plan
        versions, built in one query (DESIGN_keep_past_plans.md §2.2). With `goal_id`, that
        goal's plan is kept as if it were not called off (DESIGN_backward_evaluation.md §14.3)."""
        with self._get_connection() as conn:
            rows = conn.execute("""
                SELECT m.*,
                       mac.objective_id AS _objective_id,
                       COALESCE(mac.status, 'active') AS _macro_status,
                       mac.superseded_at AS _superseded_at,
                       o.status AS _objective_status,
                       o.archived_on AS _archived_on
                FROM mesocycles m
                JOIN macrocycles mac ON m.macrocycle_id = mac.id
                JOIN objectives o ON mac.objective_id = o.id
                ORDER BY CASE WHEN COALESCE(mac.status, 'active') = 'active'
                              THEN 0 ELSE 1 END ASC,
                         mac.id DESC,
                         m.start_date ASC,
                         m.id ASC
            """).fetchall()

        claimed: List[Tuple[str, str]] = []
        emitted: List[Tuple[int, Mesocycle]] = []
        for row in rows:
            objective_status = row['_objective_status']
            if row['_objective_id'] == goal_id:
                objective_status = 'active'
            keep, cutoff = _version_cutoff(
                row['_macro_status'], row['_superseded_at'],
                objective_status, row['_archived_on'],
            )
            if not keep:
                continue
            start = str(row['start_date'])
            end = str(row['end_date'])
            if cutoff is not None:
                end = min(end, cutoff)
            if start > end:
                continue
            base = {k: row[k] for k in row.keys() if not k.startswith('_')}
            for piece_start, piece_end in clock.subtract_spans((start, end), claimed):
                meso = {
                    **base,
                    'start_date': piece_start,
                    'end_date': piece_end,
                    'deload_start': _clipped_deload(
                        row['deload_start'], piece_start, piece_end
                    ),
                }
                emitted.append((int(row['_objective_id']), meso))  # type: ignore
                claimed.append((piece_start, piece_end))

        emitted.sort(key=lambda pair: pair[1]['start_date'])
        if start_date is not None:
            emitted = [pair for pair in emitted if pair[1]['end_date'] >= start_date]
        if end_date is not None:
            emitted = [pair for pair in emitted if pair[1]['start_date'] <= end_date]
        return emitted

    def get_mesocycle_timeline(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> List[Mesocycle]:
        """The non-overlapping chronological list of kept mesocycles across goals and plan
        versions, optionally filtered to those overlapping `[start_date, end_date]`
        (DESIGN_keep_past_plans.md §2.2)."""
        return [meso for _obj_id, meso in self._mesocycle_timeline_entries(start_date, end_date)]

    def get_mesocycle_ranges(self, start_date: str, end_date: str) -> List[Tuple[str, str]]:
        """Returns the non-overlapping `(start_date, end_date)` spans of all kept mesocycles
        overlapping the given window (DESIGN_keep_past_plans.md §4.4)."""
        return [
            (meso['start_date'], meso['end_date'])
            for meso in self.get_mesocycle_timeline(start_date, end_date)
        ]

    def get_periodization_ids_for_date(
        self, date: str, goal_id: Optional[int] = None
    ) -> Optional[Tuple[int, int, int]]:
        """Resolves the `(objective_id, macrocycle_id, mesocycle_id)` covering a date from
        the kept mesocycle timeline, or None when uncovered (DESIGN_keep_past_plans.md §4.4).
        With `goal_id`, that goal's plan counts even though it is being called off: which goal
        owns a day, for calling that goal off (DESIGN_backward_evaluation.md §14.3)."""
        entries = self._mesocycle_timeline_entries(date, date, goal_id)
        if not entries:
            return None
        objective_id, meso = entries[0]
        return (objective_id, meso['macrocycle_id'], meso['id'])

    def get_mesocycle(self, mesocycle_id: int) -> Optional[Mesocycle]:
        """Fetches a specific mesocycle by its unique ID."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM mesocycles WHERE id = ?", (mesocycle_id,))
            row = cursor.fetchone()
            return dict(row) if row else None  # type: ignore

    def get_covering_mesocycle(self, target_date: str) -> Optional[Mesocycle]:
        """The active mesocycle that actually CONTAINS this date, or None. The strict
        reader: what every caller wants that goes on to read the answer's dates as
        covering the target. Only considers active objectives. When overlapping plans
        both contain the date, the most recently created wins — the same tiebreak
        get_periodization_ids_for_date makes on active plans (for historical dates,
        get_periodization_ids_for_date reads get_mesocycle_timeline,
        DESIGN_keep_past_plans.md §4.4)."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT m.* FROM mesocycles m
                JOIN macrocycles mac ON m.macrocycle_id = mac.id
                JOIN objectives o ON mac.objective_id = o.id
                WHERE o.status = 'active' AND COALESCE(mac.status, 'active') = 'active'
                  AND m.start_date <= ? AND m.end_date >= ?
                ORDER BY mac.id DESC, m.start_date ASC LIMIT 1
            """, (target_date, target_date))
            row = cursor.fetchone()
            return dict(row) if row else None  # type: ignore

    def get_active_mesocycle(self, target_date: str) -> Optional[Mesocycle]:
        """`get_covering_mesocycle`, falling back to the next future mesocycle, or the
        absolute first one, when none contains the date — the mesocycle a command should act
        RELATIVE to, not necessarily one containing the date. A caller that reads the
        answer's dates as covering the target wants the strict reader instead."""
        covering = self.get_covering_mesocycle(target_date)
        if covering:
            return covering
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Fallback 1: first mesocycle that ends in the future
            cursor.execute("""
                SELECT m.* FROM mesocycles m
                JOIN macrocycles mac ON m.macrocycle_id = mac.id
                JOIN objectives o ON mac.objective_id = o.id
                WHERE o.status = 'active' AND COALESCE(mac.status, 'active') = 'active'
                  AND m.end_date >= ?
                ORDER BY m.start_date ASC, mac.id DESC LIMIT 1
            """, (target_date,))
            row = cursor.fetchone()
            if row: return dict(row) # type: ignore

            # Fallback 2: absolute first mesocycle
            cursor.execute("""
                SELECT m.* FROM mesocycles m
                JOIN macrocycles mac ON m.macrocycle_id = mac.id
                JOIN objectives o ON mac.objective_id = o.id
                WHERE o.status = 'active' AND COALESCE(mac.status, 'active') = 'active'
                ORDER BY m.start_date ASC, mac.id DESC LIMIT 1
            """)
            row = cursor.fetchone()
            return dict(row) if row else None # type: ignore
