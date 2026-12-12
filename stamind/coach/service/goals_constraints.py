"""Goals and constraints: standing a goal down, and sizing what gets in its way.

A goal is archived (its sessions stood down, its plan kept) and reinstated. A constraint
is sized before it is written: the planned load it displaces, and whether that warrants
proposing a new plan. Also the two captures, where a constraint or a signal the athlete
typed becomes a row.
"""
from typing import Any, Dict, List, Optional, Tuple

from stamind.config import config
from stamind.analytics.load import planned_load
from stamind.sports import canonical_sport
from stamind import cycle_records, signals
from stamind.clock import days_between, shift, today_str as _today_str


class GoalsConstraintsMixin:
    def _goal_of(self, session: Dict[str, Any], calling_off: int) -> Optional[int]:
        """The goal a session belongs to: the one whose plan is in force on its date, else,
        on a day past every plan, the one whose plan wrote it (DESIGN_backward_evaluation.md
        §14.3). The plans of goals already called off are skipped; `calling_off`'s own is
        not. None when neither says."""
        ids = self._db.get_periodization_ids_for_date(session['date'], calling_off)
        if ids:
            return ids[0]
        if session.get('macrocycle_id') is None:
            return None
        macro = self._db.get_macrocycle(session['macrocycle_id'])
        if macro is None:
            return None
        return macro['objective_id']

    def goal_archive(self, objective_id: int) -> Dict[str, Any]:
        """Stands the goal's sessions from today on down, under one `stand-down` change, and
        records the mesocycle under way as cut short. The plan and the past sessions stay
        (DESIGN_backward_evaluation.md §14, DESIGN_cycle_retrospective.md §3).

        Returns {archived_workouts, untagged, first_date, last_date}.
        """
        today_str = _today_str()
        cycle_records.record_call_off(self._db, objective_id, today_str)
        owners = [
            (w, self._goal_of(w, objective_id))
            for w in self._db.get_workouts(start_date=today_str)
        ]
        sessions = [w for w, goal in owners if goal == objective_id]
        if sessions:
            plan = self._db.get_macrocycle_for_objective(objective_id)
            with self._db.workout_change(
                kind="stand-down", summary="Goal called off.", macrocycle_id=plan['id']
            ) as change:
                for w in sessions:
                    change.void(
                        date=w['date'], sport_type=w['sport_type'],
                        reason="Goal called off",
                    )
        return {
            'archived_workouts': len(sessions),
            'untagged': sum(1 for _, goal in owners if goal is None),
            'first_date': min((w['date'] for w in sessions), default=None),
            'last_date': max((w['date'] for w in sessions), default=None),
        }

    def goal_reinstate(self, objective_id: int) -> Dict[str, Any]:
        """Brings back, from today on, the sessions `goal_archive` stood down whose void is still
        live; a slot written since is left alone (DESIGN_backward_evaluation.md §14,
        DESIGN_workout_revisions.md §10).

        Returns {restored_workouts, unhonored, first_date, last_date}.
        """
        today_str = _today_str()
        stood_down = self._db.stood_down_sessions(
            [m['id'] for m in self._db.get_macrocycle_versions(objective_id)], today_str
        )
        if not stood_down:
            return {
                'restored_workouts': 0, 'unhonored': [],
                'first_date': None, 'last_date': None,
            }
        with self._db.workout_change(
            kind="reinstate", summary="Goal reinstated."
        ) as change:
            for revision in stood_down:
                change.restore(revision)
            appended = list(change.appended)
        restored = self._db.hydrate_revisions(appended)
        # As in `plan rollback` (DESIGN_plan_rollback.md §8): the restored sessions
        # predate any honoring made while the goal was stood down, so they cannot
        # reflect it.
        unhonored = self._db.clear_honored_after(
            max(r['stood_down_at'] for r in stood_down), today_str
        )
        return {
            'restored_workouts': len(restored),
            'unhonored': unhonored,
            'first_date': min((w['date'] for w in restored), default=None),
            'last_date': max((w['date'] for w in restored), default=None),
        }

    def constraint_plan_impact(self, constraint: Dict[str, Any]) -> Dict[str, Any]:
        """The planned load a constraint displaces, as a percentage of the 7 days before it starts,
        and its span in days (DESIGN_constraints.md §7). Feeds the replan proposal only."""
        start, end = constraint['start_date'], constraint['end_date']
        window_start = max(start, _today_str())
        rest = canonical_sport('rest')

        def _load(w_start: str, w_end: str) -> float:
            sessions = [
                w for w in self._db.get_workouts(start_date=w_start, end_date=w_end)
                if canonical_sport(w.get('sport_type', '')) != rest
            ]
            return sum(planned_load(w) for w in sessions)

        displaced_load = _load(window_start, end)
        days = days_between(start, end) + 1

        trailing_weekly_load = _load(shift(start, -7), shift(start, -1))
        displaced_pct = (
            (displaced_load / trailing_weekly_load * 100) if trailing_weekly_load > 0 else 0.0
        )
        return {
            'days': days,
            'displaced_load': displaced_load,
            'trailing_weekly_load': trailing_weekly_load,
            'displaced_pct': displaced_pct,
        }

    def capture_message_constraint(
        self, candidate: Dict[str, Any], default_date_str: str
    ) -> Tuple[Optional[int], Optional[Dict[str, Any]]]:
        """Writes one constraint from a `new_constraints` candidate the athlete has confirmed:
        `source='message'`, `rest=0`, `replan=0` (DESIGN_constraints.md §8).

        Returns its id, and its impact when that makes it plan-shaping; the caller words the
        escalation (DESIGN_bot_simple_frontend.md §12.10).
        """
        title = (candidate.get('title') or '').strip()
        if not title:
            return None, None
        start = candidate.get('start_date') or default_date_str
        end = candidate.get('end_date') or start
        if end < start:
            end = start
        cid = self._db.add_constraint(
            title=title, start_date=start, end_date=end, rest=0,
            description=candidate.get('description'), replan=0, source='message',
        )
        constraint = self._db.get_constraint(cid)
        impact = self.constraint_plan_impact(constraint)
        if not self.constraint_is_plan_shaping(constraint, impact):
            return cid, None
        return cid, impact

    def known_signal_metrics(self) -> List[str]:
        """`signals.known_metrics` for this instance's config and history (§5)."""
        return signals.known_metrics(signals.signal_metrics(), self._db.list_signal_metrics())

    def capture_message_signal(
        self, candidate: Dict[str, Any], default_date_str: str,
        metric_override: Optional[str] = None
    ) -> List[dict]:
        """Writes the daily-signal rows of one confirmed `new_signals` candidate
        (DESIGN_signal_extraction.md §2). `metric_override` is the athlete's category (§6); a
        `value` that is not a number is dropped, never coerced (§3)."""
        metric = signals.normalize_metric(metric_override or candidate.get("metric"))
        if not metric:
            return []
        start = candidate.get("date") or default_date_str
        end = candidate.get("end_date") or start
        if end < start:
            end = start
        value = candidate.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            value = None
        note = str(candidate.get("text") or "").strip()
        return signals.write_signal_days(start, end, metric, value, note)

    @staticmethod
    def constraint_is_plan_shaping(
        constraint: Dict[str, Any], impact: Dict[str, Any]
    ) -> bool:
        """True when a constraint should propose a new plan (DESIGN_constraints.md §7): it displaces
        `replan_displaced_load_pct` or more of a week's load, or it is a rest window of
        `replan_rest_span_days` or more."""
        if impact['displaced_pct'] >= config.replan_displaced_load_pct:
            return True
        if (
            constraint.get('rest')
            and impact['days'] >= config.replan_rest_span_days
        ):
            return True
        return False
