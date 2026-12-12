"""Past (measured) and future (planned) load on one continuous day series, and the PMC run
across the seam, for every front-end (DESIGN_progress_timeline.md §5; a bare §N below is that
doc's). The past PMC is read from the stored rows, never recomputed; the future is the same
recurrence folded forward from the newest one (§4).
"""
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

from stamind.analytics import intensity
from stamind.analytics import pmc as pmc_math
from stamind.analytics.load import (
    activity_load, counts_in_hours, load_method, planned_load,
)
from stamind.analytics.runway import plan_dates, plan_end
from stamind.clock import day_str, parse_date, week_start


DayPoint = Dict[str, Any]  # {date, load, source: 'actual'|'planned',
#                            ctl, atl, tsb: float | None}
#   ctl/atl/tsb are None inside the warm-up window, on days with no stored
#   metrics row, and everywhere when there is no anchor (§4).
#   tsb is day-ENTERING form: CTL_{d-1} - ATL_{d-1}


def _window_end(workouts: List[Dict[str, Any]], today: str) -> str:
    """Last day of the series: the schedule's end when it is after `today`, else `today` (§2)."""
    end = plan_end(workouts)
    return end if (end and end > today) else today


def _series_start(
    activities: List[Dict[str, Any]], workouts: List[Dict[str, Any]]
) -> Optional[str]:
    """First day of the series: the first activity or planned session, so a plan about to
    start still draws (§5, §6.0)."""
    dates = [a["date"] for a in activities]
    dates += plan_dates(workouts)
    return min(dates) if dates else None


def _group_by_date(rows: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        grouped.setdefault(r["date"], []).append(r)
    return grouped


def daily_loads(
    activities: List[Dict[str, Any]],
    workouts: List[Dict[str, Any]],
    today: str,
    *,
    window_end: Optional[str] = None,
) -> List[DayPoint]:
    """One point per day, zero-load days included, from `_series_start` to `_window_end`:
    measured load before today, planned load after, and today measured once an activity with
    load exists (§3). Empty when there is nothing to start from."""
    start = _series_start(activities, workouts)
    if start is None:
        return []
    end = window_end if window_end is not None else _window_end(workouts, today)

    acts_by_date = _group_by_date(activities)
    workouts_by_date = _group_by_date([w for w in workouts if not w.get("removed")])

    points: List[DayPoint] = []
    d = parse_date(start)
    end_d = parse_date(end)
    while d <= end_d:
        date_str = day_str(d)
        day_acts = acts_by_date.get(date_str, [])
        # Measured load computed once (activity_load is non-negative, so >0 ≡ the
        # "any completed activity with load" test of the §3 today-rule).
        actual = sum(activity_load(a) for a in day_acts) if day_acts else 0.0
        if date_str < today or (date_str == today and actual > 0):
            load, source = actual, "actual"
        else:
            load = sum(planned_load(w) for w in workouts_by_date.get(date_str, []))
            source = "planned"
        points.append({"date": date_str, "load": load, "source": source})
        d += timedelta(days=1)
    return points


def _anchor(
    metrics_rows: List[Dict[str, Any]], today: str
) -> Optional[Tuple[str, float, float]]:
    """`(date, ctl, atl)` of the newest metrics row strictly before today with both values, or
    None: today's row may predate today's session, and a pull that died leaves NULL rows (§4)."""
    best: Optional[Tuple[str, float, float]] = None
    for m in metrics_rows:  # sorted date ASC
        if m["date"] >= today:
            break
        if m.get("ctl") is not None and m.get("atl") is not None:
            best = (m["date"], float(m["ctl"]), float(m["atl"]))
    return best


def fitness_series(
    day_points: List[DayPoint],
    metrics_rows: List[Dict[str, Any]],
    today: str,
    ctl_days: int,
    atl_days: int,
    warmup_cutoff: Optional[str],
) -> List[DayPoint]:
    """Attaches CTL/ATL/TSB to each `daily_loads` point without recomputing the past (§4): up
    to the anchor, the stored row, blanked before `warmup_cutoff`; after it, `compute_pmc` folded
    forward from the anchor, which reproduces the stored series exactly (§7.1). No anchor: None
    everywhere."""
    metrics_by_date = {m["date"]: m for m in metrics_rows}
    anchor = _anchor(metrics_rows, today)
    folded: Dict[str, Tuple[float, float, float]] = {}
    if anchor and day_points:
        anchor_date, ctl_a, atl_a = anchor
        loads = {p["date"]: p["load"] for p in day_points}
        fold_start = day_str(parse_date(anchor_date) + timedelta(days=1))
        fold_end = day_points[-1]["date"]
        if fold_start <= fold_end:
            folded = pmc_math.compute_pmc(
                loads, fold_start, fold_end, ctl_days, atl_days,
                seed=(ctl_a, atl_a),
            )

    out: List[DayPoint] = []
    for p in day_points:
        date = p["date"]
        ctl = atl = tsb = None
        if anchor and date > anchor[0]:
            # Anchor+1 onward (incl. today and the whole projection) — the fold.
            vals = folded.get(date)
            if vals is not None:
                ctl, atl, tsb = vals
        elif date < today:
            # Stored past, blanked inside the warm-up window; None if no row.
            m = metrics_by_date.get(date)
            if m is not None:
                ctl, atl, tsb = pmc_math.pmc_display_values(m, warmup_cutoff)
        out.append({**p, "ctl": ctl, "atl": atl, "tsb": tsb})
    return out


def _done_seconds(activities: List[Dict[str, Any]]) -> float:
    """The time of the given activities that counts in a week's hours (§7.1)."""
    timed = [(activity_load(a), float(a.get("duration_sec") or 0.0)) for a in activities]
    return sum(seconds for load, seconds in timed if counts_in_hours(load, seconds))


def _planned_seconds(workouts: List[Dict[str, Any]]) -> float:
    """The time the given sessions ask for, counted on the rule `_done_seconds` uses."""
    timed = [(planned_load(w), (w.get("duration_minutes") or 0) * 60.0) for w in workouts]
    return sum(seconds for load, seconds in timed if counts_in_hours(load, seconds))


def _week_meso(week_dates: List[str], meso_spans: List[Dict[str, Any]]):
    """Majority-overlap mesocycle label/source for one Monday-aligned week (§6.1):
    the mesocycle covering the most of the week's 7 days wins; a tie favors the later
    mesocycle (spans are given chronological, so a later match on an equal count
    overwrites the earlier one)."""
    best = None
    best_count = 0
    for span in meso_spans:
        count = sum(
            1 for d in week_dates if span["start_date"] <= d <= span["end_date"]
        )
        if count and count >= best_count:
            best_count = count
            best = span
    if best is None:
        return None, None
    return best["label"], best["source"]


def weekly_aggregates(
    activities: List[Dict[str, Any]],
    workouts: List[Dict[str, Any]],
    today: str,
    meso_spans: List[Dict[str, Any]],
    *,
    window_end: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """One dict per Monday week of planned against actual load, from `_series_start` to
    `_window_end` (§5, §6). `planned_load` is None where no plan covered the week;
    `partial_plan` marks a week the plan covers only part of, and the week under way carries
    `planned_*_elapsed` (§3 'comparable days'). The week grade says which sport drove a gap
    (DESIGN_week_as_written.md §2)."""
    non_removed_workouts = [w for w in workouts if not w.get("removed")]
    start = _series_start(activities, non_removed_workouts)
    if start is None:
        return []
    end = window_end if window_end is not None else _window_end(workouts, today)
    w_start = parse_date(week_start(start))
    end_d = parse_date(end)

    # The span the plan speaks for. A week only partly inside it compares a partial
    # planned total against a whole week of training (§3).
    covered = plan_dates(workouts)
    plan_first = min(covered) if covered else None
    plan_last = plan_end(workouts)

    acts_by_date = _group_by_date(activities)
    workouts_by_date = _group_by_date(non_removed_workouts)

    weeks: List[Dict[str, Any]] = []
    while w_start <= end_d:
        week_dates = [day_str(w_start + timedelta(days=i)) for i in range(7)]
        week_mon, week_sun = week_dates[0], week_dates[-1]
        in_progress = week_mon <= today <= week_sun

        week_acts = [a for d in week_dates for a in acts_by_date.get(d, [])]
        actual_load = sum(activity_load(a) for a in week_acts)
        week_workouts = [w for d in week_dates for w in workouts_by_date.get(d, [])]

        meso_label, meso_source = _week_meso(week_dates, meso_spans)

        week: Dict[str, Any] = {
            "week_commencing": week_mon,
            "actual_load": actual_load,
            # The hours done, of the activities hard enough to count (§7.1).
            "actual_seconds": _done_seconds(week_acts),
            "in_progress": in_progress,
            "meso_label": meso_label,
            "meso_source": meso_source,
            # The intensity half of the same rows (DESIGN_intensity_distribution.md §9.6).
            # Joined here rather than fetched again: this function already holds every
            # activity bucketed by week, and `render_progress` is handed one payload and
            # reads no database — the property the one-payload rule exists to protect.
            "zone_rows": intensity.zone_rows(week_acts),
            "sport_seconds": intensity.sport_durations(week_acts),
            # The same durations over activities big enough to grade: what the "trained but
            # nothing recorded" `!` reads, so the floor applies there too
            # (DESIGN_intensity_distribution.md §11).
            "judged_sport_seconds": intensity.sport_durations(
                [a for a in week_acts if intensity.judgeable(a)]
            ),
            # The athlete trained normally, the strap died, and no RPE was entered — so
            # the week's own LOAD is undercounted and reads as an adherence miss the
            # week planner will then adapt the sessions around. A `progress` defect that predates
            # the zone tables (DESIGN_intensity_distribution.md §11). Only activities big
            # enough to hide material load count: a 5-minute mobility activity with a
            # cold strap lit this on two thirds of a real athlete's weeks.
            "load_sparse": any(
                load_method(a) == "hr_sparse" for a in week_acts
                if intensity.judgeable(a)
            ),
            # The future half of the zone table: what the plan PRESCRIBES per zone, ghost
            # rows under today exactly like the load table's ghost bars
            # (DESIGN_intensity_distribution.md §9.8). Empty for every week planned
            # before those columns existed — the rolling horizon rewrites the future on
            # each generation, so nothing needs backfilling.
            "planned_zone_rows": intensity.planned_zone_rows(week_workouts),
        }
        if week_workouts:
            week["planned_load"] = sum(planned_load(w) for w in week_workouts)
            week["planned_seconds"] = _planned_seconds(week_workouts)
            # Elapsed = Mon..yesterday, plus today only once its load has synced
            # (today's §3 source is 'actual'). Including an unfinished today would
            # make an evening athlete read <100% all day (§3).
            if in_progress:
                today_synced = any(
                    activity_load(a) > 0 for a in acts_by_date.get(today, [])
                )
                elapsed_end = today if today_synced else (
                    day_str(parse_date(today) - timedelta(days=1))
                )
                elapsed_workouts = [w for w in week_workouts if w["date"] <= elapsed_end]
                week["planned_load_elapsed"] = sum(
                    planned_load(w) for w in elapsed_workouts
                )
                week["planned_seconds_elapsed"] = _planned_seconds(elapsed_workouts)
            else:
                elapsed_end = week_sun
            # Comparable only if the plan speaks for every day already trained: the
            # week the plan *starts* otherwise divides three planned days by seven
            # trained ones and reads 477% (§3).
            if elapsed_end >= week_mon and not (
                plan_first is not None and plan_first <= week_mon
                and plan_last is not None and plan_last >= elapsed_end
            ):
                week["partial_plan"] = True
        else:
            week["planned_load"] = None

        weeks.append(week)
        w_start += timedelta(days=7)

    return weeks


def week_plan_denom(week: Dict[str, Any]) -> Optional[float]:
    """What a week's bar and percentage compare against: the elapsed part of the week under
    way, else the planned total, None with no plan (§3 'comparable days'). Here, not in a
    renderer, so the table and the PNG agree."""
    if week.get("planned_load") is None:
        return None
    if week.get("in_progress"):
        return week.get("planned_load_elapsed", 0.0)
    return week["planned_load"]


def week_plan_seconds(week: Dict[str, Any]) -> Optional[float]:
    """The time counterpart of `week_plan_denom`: same elapsed-vs-full rule, in seconds
    of planned sessions. None for a week no plan covered, matching the scalar."""
    if week.get("planned_seconds") is None:
        return None
    if week.get("in_progress"):
        return week.get("planned_seconds_elapsed", 0.0)
    return week["planned_seconds"]
