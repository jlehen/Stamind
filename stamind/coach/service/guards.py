"""The rules the app enforces whatever the week planner wrote, on `workout generate` and
`workout adapt` alike.

A `rest` constraint's days are forced to rest (DESIGN_constraints.md §5, §6). Every date
of a generated span gets a row (DESIGN_runway_nudge.md §2.1). `workout adapt` keeps one
entry per date and sport, a fitness test winning (DESIGN_benchmark_workouts.md §4.1). An
entry outside the days a run writes is dropped with a notice
(DESIGN_mesocycle_boundary.md §7).
"""
from typing import Any, Dict, List, Optional, Tuple

from stamind.types import Constraint, Workout
from stamind.clock import date_range, fmt_date
from stamind.sports import canonical_sport
from stamind.output import notice, step
from stamind.text import yellow
from stamind.coach.revisions import tests_first


class GuardsMixin:
    @staticmethod
    def _keep_inside(
        workouts: List[Dict[str, Any]], first: str, last: str
    ) -> List[Dict[str, Any]]:
        """The entries dated inside the days this run writes, with a notice for the rest:
        the days outside were shown to the week planner as not its own
        (DESIGN_mesocycle_boundary.md §7)."""
        outside = sorted({
            w.get('date', '') for w in workouts if not first <= w.get('date', '') <= last
        })
        if outside:
            notice(
                f"The coach wrote sessions outside the days this run writes "
                f"({', '.join(fmt_date(d) for d in outside)}) — leaving those days as they are.",
            )
        return [w for w in workouts if first <= w.get('date', '') <= last]

    def _one_per_slot(self, workouts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """One entry per date and sport, the first in the week planner's order winning, a fitness
        test ahead and a keep marker behind (DESIGN_benchmark_workouts.md §4.1). A dropped keep
        marker is not reported (DESIGN_workout_revisions.md §9.1)."""
        winners: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for w in sorted(tests_first(workouts), key=self._is_keep_marker):
            winners.setdefault((w.get('date'), canonical_sport(w.get('sport_type', ''))), w)
        kept = []
        for w in workouts:
            if winners[(w.get('date'), canonical_sport(w.get('sport_type', '')))] is w:
                kept.append(w)
                continue
            if self._is_keep_marker(w) or not self._revision_is_change(w):
                continue
            step(
                f"Two {w.get('sport_type', '')} sessions came back for "
                f"{fmt_date(w.get('date', ''))} — dropping \"{w.get('title', '')}\".",
                yellow,
            )
        return kept

    @staticmethod
    def _rest_workout(
        date: str, cause: str, title: str = 'Rest (forced constraint)'
    ) -> Dict[str, Any]:
        """A rest session on `date` whose change reason names `cause`, so a later adaptation reads
        the cause back. `title` names the pass: a forced constraint (DESIGN_constraints.md §6), or
        the coverage backstop's ordinary "Rest Day" (DESIGN_runway_nudge.md §2.1)."""
        return {
            'date': date,
            'sport_type': 'rest',
            'title': title,
            'description': f"[{title}]\nNo training — {cause}.",
            'duration_minutes': 0,
            'rpe': 0,
            'tss': 0,
            'change_reason': f"Rest — {cause}.",
        }

    @classmethod
    def _hard_rest_windows(
        cls, constraints: List[Constraint]
    ) -> List[Tuple[str, str, str]]:
        """The `rest` windows — the only edge that skips the LLM (§5): a full no-training
        window whose dates are forced to rest. Every other constraint is advisory prose
        the LLM honors itself, so it is deliberately excluded here. Returns
        [(start, end, title)]."""
        return [
            (c['start_date'], c['end_date'], c['title'])
            for c in constraints
            if c.get('rest')
        ]

    @classmethod
    def _enforce_rest_windows_generate(
        cls, workouts: List[Dict[str, Any]], constraints: List[Constraint], gen_start: str,
        gen_end: str, span_sessions: Optional[List[Workout]] = None
    ) -> Tuple[List[Dict[str, Any]], Dict[Tuple[str, str], str]]:
        """Makes every `rest` constraint date of the requested span one rest row, whether or not the
        week planner wrote that date (DESIGN_constraints.md §6). The rest row continues the
        date's first session and the others are voided; the returned `{slot: reason}` map carries
        the constraint's title (DESIGN_plan_change_continuity.md §5.5)."""
        full_rest = cls._hard_rest_windows(constraints)
        if not full_rest:
            return workouts, {}

        span_end = gen_end
        forced: Dict[str, str] = {}          # date -> constraint title
        for (s, e, title) in full_rest:
            for day in date_range(max(s, gen_start), min(e, span_end)):
                forced.setdefault(day, title)
        if not forced:
            return workouts, {}

        rest_sport = canonical_sport('rest')
        by_date: Dict[str, List[Workout]] = {}
        for live in span_sessions or []:
            by_date.setdefault(live['date'], []).append(live)

        out = [w for w in workouts if w.get('date', '') not in forced]
        void_reasons: Dict[Tuple[str, str], str] = {}
        for day, title in sorted(forced.items()):
            rest = cls._rest_workout(day, f"constraint '{title}'")
            rows = sorted(
                by_date.get(day, []), key=lambda w: canonical_sport(w['sport_type'])
            )
            # A rest day already on the date is the slot the rest row lands in,
            # so it is revised in place and no lineage is carried across.
            carrier = None
            sports_there = {canonical_sport(r['sport_type']) for r in rows}
            if rest_sport not in sports_there and rows:
                carrier = rows[0]
            if carrier is not None:
                rest['replaces_slot'] = (carrier['date'], carrier['sport_type'])
                rest['replaces_lineage'] = carrier['id']
            for row in rows:
                slot = (row['date'], canonical_sport(row['sport_type']))
                if row is carrier or slot[1] == rest_sport:
                    continue
                void_reasons[slot] = rest['change_reason']
            out.append(rest)
        return out, void_reasons

    @classmethod
    def _fill_coverage_gaps(
        cls, workouts: List[Dict[str, Any]], gen_start: str, gen_end: str
    ) -> List[Dict[str, Any]]:
        """Writes an explicit rest row on every empty date of the span, so generation covers its
        span by construction (DESIGN_runway_nudge.md §2.1). A proposal with no sessions at all
        is a failed generation and is left alone."""
        if not workouts:
            return workouts
        covered = {w.get('date', '') for w in workouts}
        filled = list(workouts)
        for date_str in date_range(gen_start, gen_end):
            if date_str in covered:
                continue
            filled.append(cls._rest_workout(
                date_str, "no session planned for this day", title='Rest Day'
            ))
        return filled

    @classmethod
    def _forced_rest_days(
        cls, planned_workouts: List[Workout], constraints: List[Constraint],
        completed_keys: Optional[set], from_date: str
    ) -> Dict[str, str]:
        """`date -> constraint title` for the days a `rest` constraint clears outright.

        One reading of the rule, because two callers act on it: the pass below replaces
        those days with rest, and the adaptation drops anything it was holding there."""
        full_rest = cls._hard_rest_windows(constraints)
        if not full_rest:
            return {}
        completed = completed_keys or set()
        rest_sport = canonical_sport('rest')

        forced_rest: Dict[str, str] = {}
        for w in planned_workouts:
            day = w.get('date', '')
            if day < from_date:
                continue
            sport = canonical_sport(w.get('sport_type', ''))
            if sport == rest_sport or (day, sport) in completed:
                continue
            fr = next((t for (s, e, t) in full_rest if s <= day <= e), None)
            if fr is not None:
                forced_rest[day] = fr
        return forced_rest

    @classmethod
    def _enforce_rest_windows_revision(
        cls, adapted: List[Dict[str, Any]], planned_workouts: List[Workout],
        constraints: List[Constraint], completed_keys: Optional[set], from_date: str
    ) -> List[Dict[str, Any]]:
        """Eases planned sessions to rest on `rest` constraint dates (§6). Every other
        constraint is advisory only (§5) — left to the model, not enforced here. Only
        touches sessions on or after `from_date` that aren't already rest or completed."""
        forced_rest = cls._forced_rest_days(
            planned_workouts, constraints, completed_keys, from_date
        )
        if not forced_rest:
            return adapted

        cleaned = []
        for w in adapted:
            day = w.get('date', '')
            if day in forced_rest:
                continue  # whole day replaced with rest below
            cleaned.append(w)

        for day, title in sorted(forced_rest.items()):
            cleaned.append(cls._rest_workout(day, f"constraint '{title}'"))
        return cleaned
