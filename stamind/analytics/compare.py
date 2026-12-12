"""Which activity was which session, over a window of days, for `workout compare`, the
listings and the Calendar marking pass. `adherence_window` is the one step that reads the
database, through the handle it is given; each surface renders the pairing its own way.
"""
from datetime import timedelta
from typing import Any, Dict, List, NamedTuple, Optional

from stamind.analytics.adherence import STATUS_LABELS, analyze_adherence
from stamind.analytics.load import activity_load, rpe_divergence
from stamind.clock import parse_date
from stamind.config import config

__all__ = [
    "AdherenceWindow", "adherence_window", "adherence_verdicts", "compare_days",
    "format_actual",
]


class AdherenceWindow(NamedTuple):
    """One window planned against actual: `analyze_adherence`'s three lists, plus the rows
    and spans every caller walks afterwards."""
    discrepancies: List[Any]
    results: List[Dict[str, Any]]
    informational: List[Dict[str, Any]]
    activities: List[Dict[str, Any]]
    covered_ranges: List[Any]
    history_days: int


def adherence_window(dbh, start_date: str, end_date: str, today: str) -> AdherenceWindow:
    """The pairing over [start_date, end_date] read from `dbh`, every session of the window
    included, so a narrowed listing is graded against the whole day (ARCHITECTURE.md §15 "A
    session already behind us carries its verdict"). A session from `today` on is pending, not
    missed. Never pulls Garmin and never clamps the window: the caller does both."""
    workouts = dbh.get_workouts(start_date=start_date, end_date=end_date)
    activities = dbh.get_completed_activities(start_date=start_date, end_date=end_date)
    covered_ranges = dbh.get_mesocycle_ranges(start_date, end_date)
    history_days = (parse_date(end_date) - parse_date(start_date)).days + 1
    discrepancies, results, informational = analyze_adherence(
        planned_workouts=workouts,
        completed_activities=activities,
        start_date_obj=parse_date(start_date),
        history_days=history_days,
        minor_activity_load_threshold=config.minor_activity_load_threshold,
        covered_ranges=covered_ranges,
        pending_from=today,
        rejected_matches=dbh.get_rejected_matches(),
    )
    return AdherenceWindow(
        discrepancies, results, informational, activities, covered_ranges, history_days
    )


def adherence_verdicts(
    dbh, start_date: str, end_date: str, today: str
) -> Dict[int, Dict[str, Any]]:
    """`classify_adherence`'s verdict per workout id over the window, with its `label` and the
    `completed` activity it graded against (ARCHITECTURE.md §15 "A session already behind us
    carries its verdict")."""
    verdicts: Dict[int, Dict[str, Any]] = {}
    for r in adherence_window(dbh, start_date, end_date, today).results:
        w = r['planned']
        if w.get('id') is None:
            continue
        verdicts[w['id']] = {
            "status": r["status"], "reasons": r["reasons"],
            "label": STATUS_LABELS.get(r["status"], r["status"]),
            "completed": r['completed'],
        }
    return verdicts


def compare_days(
    start_date_obj, history_days: int, results: list, activities: list,
    sport_filter: Optional[str],
) -> list:
    """The days with something to say, as `(date, matched results, unmatched activities)`, the
    one walk both personas render (DESIGN_render_persona.md §3). The sport filter (a session's
    sport exactly, an activity's type by substring) runs after the pairing, so an activity paired
    with a filtered-out session stays hidden rather than showing as unplanned."""
    matched_act_ids = {
        r['completed']['activity_id'] for r in results if r['completed']
    }

    acts_by_date: dict = {}
    for act in activities:
        acts_by_date.setdefault(act['date'], []).append(act)

    results_by_date: dict = {}
    for r in results:
        results_by_date.setdefault(r['date'], []).append(r)

    days = []
    for d in range(history_days):
        date_curr = (start_date_obj + timedelta(days=d)).strftime("%Y-%m-%d")
        day_results = results_by_date.get(date_curr, [])
        day_acts = acts_by_date.get(date_curr, [])
        unplanned = [a for a in day_acts if a['activity_id'] not in matched_act_ids]

        if sport_filter:
            day_results = [
                r for r in day_results
                if r['planned']['sport_type'].lower() == sport_filter
            ]
            unplanned = [
                a for a in unplanned
                if sport_filter in a['activity_type'].lower()
            ]

        if not day_results and not unplanned:
            continue
        days.append((date_curr, day_results, unplanned))
    return days


def format_actual(act: Dict[str, Any], divergence: bool = False) -> str:
    """One activity as '[running] Morning Run (48min, load 62, TSS 58)', for every surface that
    names the effort a session matched; `divergence` adds the "load from RPE" note."""
    parts = [f"{act['duration_sec'] / 60:.0f}min", f"load {activity_load(act):.0f}"]
    if act.get('tss'):
        parts.append(f"TSS {act['tss']:.0f}")
    if act.get('rpe'):
        parts.append(f"RPE {act['rpe']}")
    line = f"[{act['activity_type']}] {act['activity_name']} ({', '.join(parts)})"
    if not divergence:
        return line
    div = rpe_divergence(act)
    if div is None:
        return line
    return f"{line} [load from RPE: HR under-counted {div:.1f}x]"
