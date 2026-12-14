"""Which activity was which session, and what the athlete ruled about it.

A pairing thin enough to be a guess is a question to the athlete. A terminal run of
`workout adapt` asks it before calling the week planner. A run from the chat or the morning
queues it and goes on. The answer is stored, so the question is never offered twice
(ARCHITECTURE.md §15). `workout generate` and `--strength-only` only check whether today's
session was performed. The pairing itself is `analytics/adherence.py`.
"""
from typing import Any, Dict, List, Optional

from stamind.config import config
from stamind.analytics.adherence import analyze_adherence
from stamind.sports import canonical_sport
from stamind.clock import parse_date, shift, today_str as _today_str


class MatchingMixin:
    def _today_workout_completed(
        self, today_str: str, completed_activities: List[Dict[str, Any]],
        sport: Optional[str] = None,
    ) -> bool:
        """True when a non-rest session planned today is paired with an activity, by
        `analyze_adherence` over the one day, so `workout generate` keeps it as history. `sport`
        counts only that canonical sport's sessions; the whole day is still paired
        (DESIGN_strength_tracking.md §9)."""
        planned = [
            w for w in self._db.get_workouts(start_date=today_str, end_date=today_str)
            if w['sport_type'] != 'rest'
        ]
        if not planned:
            return False
        today_date_obj = parse_date(today_str)
        _, matching, _ = analyze_adherence(
            planned_workouts=planned,
            completed_activities=completed_activities or [],
            start_date_obj=today_date_obj,
            history_days=1,
            minor_activity_load_threshold=config.minor_activity_load_threshold,
            rejected_matches=self._db.get_rejected_matches(),
        )
        for result in matching:
            if not result['completed']:
                continue
            if sport and canonical_sport(result['planned']['sport_type']) != sport:
                continue
            return True
        return False

    def pending_match_questions(
        self, target_date_str: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """The guessed pairings in the adapt window the athlete has not ruled on
        (`adherence.is_ambiguous_match`, ARCHITECTURE.md §15), each with its session and its
        activity."""
        if not target_date_str:
            target_date_str = _today_str()
        history_days = config.metrics_lookback_days
        start_date_str = shift(target_date_str, 1 - history_days)
        start_date_obj = parse_date(start_date_str)

        active_meso = self._db.get_active_mesocycle(target_date_str)
        end_date_str = active_meso['end_date'] if active_meso else target_date_str
        planned = [
            w for w in self._db.get_workouts(
                start_date=start_date_str, end_date=end_date_str, include_removed=True
            ) if not w.get('removed')
        ]
        activities = self._db.get_completed_activities(
            start_date=start_date_str, end_date=target_date_str
        )

        # Pair with NO rejections applied: a pairing already answered "no" would other-
        # wise vanish before we could tell it apart from one never asked about.
        _d, matching_results, _i = analyze_adherence(
            planned_workouts=planned,
            completed_activities=activities,
            start_date_obj=start_date_obj,
            history_days=history_days,
            minor_activity_load_threshold=config.minor_activity_load_threshold,
            covered_ranges=self._db.get_mesocycle_ranges(start_date_str, target_date_str),
            pending_from=target_date_str,
        )

        decided = self._db.get_match_decisions()
        questions = []
        for m in matching_results:
            if not m.get("ambiguous"):
                continue
            act = m["completed"]
            sport = canonical_sport(m["planned"]["sport_type"])
            if (act["activity_id"], sport) in decided:
                continue
            questions.append({
                "activity_id": act["activity_id"],
                "sport": sport,
                "date": m["date"],
                "planned": m["planned"],
                "completed": act,
            })
        return questions

    def record_match_decision(
        self, activity_id: str, sport: str, accepted: bool
    ) -> None:
        """Stores one answer, so it is asked once and every adherence surface reads it."""
        self._db.save_match_decision(activity_id, canonical_sport(sport), accepted)
