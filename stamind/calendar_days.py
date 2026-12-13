"""One list of days, the facts the calendar page and `sm calendar` both show, with no text
(DESIGN_calendar_miniapp.md §4). `gather` reads the database and returns a `Calendar` of
`Day`s, each also held against what `workout generate` wrote (DESIGN_calendar_as_written.md
§2). It writes nothing and never pulls from Garmin: a caller that wants fresh grades pulls
first, as `sm calendar` does.
"""
from typing import Any, Dict, List, NamedTuple, Optional, Set, Tuple

from stamind import signals
from stamind.analytics.adherence import MINOR, MISSED, classify_adherence, unplanned_kind
from stamind.analytics.baselines import classify_metric
from stamind.analytics.compare import adherence_window, compare_days
from stamind.analytics.load import activity_load
from stamind.analytics.runway import plan_end
from stamind.analytics.written_week import (
    UNGRADED, Changed, SportGrade, WrittenSession, calendar_change, departed, graded_weeks,
    written_week,
)
from stamind.clock import date_range, parse_date, shift, week_start
from stamind.config import config
from stamind.db.objectives import ARCHIVED
from stamind.sports import canonical_sport
from stamind.strength.comparison import carries_gym_log


# Minimum training load for an unmatched activity to appear on the calendar, decoupled from
# `coach.minor_activity_load_threshold` (25) so easy rides, short runs, swims and long walks
# show without triggering rest-day violations or adherence discrepancies
# (DESIGN_calendar_miniapp.md §3.3).
MIN_UNPLANNED_LOAD = 10.0


class Reading(NamedTuple):
    """One recovery reading (RHR or HRV), graded against its rolling baseline."""
    value: int
    status: str
    baseline: Optional[float]


class Day(NamedTuple):
    """One date's facts.

    `results` are the day's `analyze_adherence` rows (planned session, matched activity,
    `pending`), each with the `status` `classify_adherence` gives it, and its `fill`: a row
    of the same shape graded against what `workout generate` wrote, or None where the day
    gets no colour from it (DESIGN_calendar_as_written.md §2). `unplanned` pairs each
    activity that matched no session with its `unplanned_kind`, minor ones included, so each
    view decides what it leaves out. `dropped` are the sessions written for the day that
    count as dropped, `changes` what became of each one the coach changed (§3), `changed`
    whether the coach changed the day at all, which earns it a corner (§2), and `recovery`
    the day's resting HR and overnight HRV graded against its rolling baseline."""
    date: str
    results: List[Dict[str, Any]]
    unplanned: List[Tuple[Dict[str, Any], str]]
    constraints: List[Dict[str, Any]]
    signals: List[Dict[str, Any]]
    dropped: List[Dict[str, Any]]
    changes: List[Changed]
    changed: bool
    recovery: Optional[Dict[str, Reading]] = None

    def worth_showing(self) -> List[Dict[str, Any]]:
        """The unmatched activities shown on the calendar: every non-minor one and any
        lighter effort whose load reaches `MIN_UNPLANNED_LOAD`
        (DESIGN_calendar_miniapp.md §3.3)."""
        return [
            act for act, kind in self.unplanned
            if kind != MINOR or activity_load(act) >= MIN_UNPLANNED_LOAD
        ]

    def has_unplanned_training(self) -> bool:
        """Whether any unmatched activity reached the coaching cutoff (not minor): on an
        unwritten rest day, only those displace the Rest day card
        (DESIGN_calendar_list_view.md §4.2)."""
        return any(kind != MINOR for _, kind in self.unplanned)


class Calendar(NamedTuple):
    """The days of `[start, end]`, and what surrounds them.

    `mesocycles` is the full non-overlapping mesocycle timeline from
    `get_mesocycle_timeline()` (DESIGN_keep_past_plans.md §4.1); button snapshots slice it
    with `calendar_page.window_mesocycles`. `goals` are every goal not archived, in date
    order. `called_off_goals` pairs each called-off goal that has at least one kept mesocycle
    with the `end_date` of its last kept mesocycle, for "Goals & plan" only (§4.2).
    `schedule_end` is the last day the written schedule covers, the date `workout list` marks
    as its end. `weeks` are `graded_weeks`' for the range: each ended week's Monday and its
    grade per sport (DESIGN_calendar_as_written.md §2). `signal_metrics` is the athlete's
    known signal categories in vocabulary order (DESIGN_calendar_signals.md §4.1).
    `macrocycles` maps `objective_id` to each active macrocycle across `goals` and
    `called_off_goals` (DESIGN_plan_markdown.md §4.1)."""
    start: str
    end: str
    today: str
    days: List[Day]
    mesocycles: List[Dict[str, Any]]
    goals: List[Dict[str, Any]]
    called_off_goals: List[Tuple[Dict[str, Any], str]]
    schedule_end: Optional[str]
    weeks: List[Tuple[str, List[SportGrade]]]
    signal_metrics: List[str]
    macrocycles: Dict[int, Dict[str, Any]]


def _covering(rows: List[Dict[str, Any]], day: str) -> List[Dict[str, Any]]:
    return [c for c in rows if str(c["start_date"]) <= day <= str(c["end_date"])]


def _fill(
    row: Dict[str, Any], session: Optional[WrittenSession], threshold: float
) -> Optional[Dict[str, Any]]:
    """A standing session's fill (DESIGN_calendar_as_written.md §2): a miss as it is, whatever
    it replaced (choice 12); graded against its written version; against the coach's ask when
    it was added, took a written rest or yoga's place, or its sets grade it; none for an added
    rest day, or for a session that replaced a written one of another sport, which counts as
    dropped."""
    if row["status"] == MISSED:
        return dict(row)
    sport = canonical_sport(row["planned"]["sport_type"])
    written = session.written if session is not None else None
    if written is not None and canonical_sport(written["sport_type"]) != sport:
        if canonical_sport(written["sport_type"]) not in UNGRADED:
            return None
        written = None
    if written is None:
        return None if sport == "rest" else dict(row)
    if carries_gym_log(row["completed"]):
        return dict(row)
    verdict = classify_adherence(
        written, row["completed"], threshold, pending=row.get("pending", False)
    )
    return {**row, "planned": written, **verdict}


def _dropped(session: WrittenSession, standing: Set[str]) -> bool:
    """A written training session removed, or replaced by another sport, unless a session of
    its sport stands on its day (§2, choice 5). Rest and yoga never count."""
    sport = canonical_sport(session.written["sport_type"])
    if sport in UNGRADED or sport in standing:
        return False
    return session.now is None or canonical_sport(session.now["sport_type"]) != sport


def _recovery(
    metric: Optional[Dict[str, Any]], baseline: Optional[Dict[str, Any]]
) -> Optional[Dict[str, Reading]]:
    """Graded RHR and HRV for one day, or None when neither was recorded."""
    if not metric:
        return None
    found: Dict[str, Reading] = {}
    for kind in ("rhr", "hrv"):
        value = metric.get(kind)
        if value is None:
            continue
        mean = baseline.get(f"{kind}_baseline_mean") if baseline else None
        found[kind] = Reading(value, classify_metric(kind, value, baseline), mean)
    return found or None


def gather(dbh, start: str, end: str, today: str) -> Calendar:
    """The facts for `[start, end]` as of `today`, read from `dbh`."""
    window = adherence_window(dbh, start, end, today)
    threshold = config.minor_activity_load_threshold
    walked = compare_days(parse_date(start), window.history_days, window.results,
                          window.activities, None)
    by_date = {day: (results, unplanned) for day, results, unplanned in walked}
    constraints = dbh.get_constraints(start, end)
    day_signals = dbh.get_daily_signals(start, end)
    metrics_by_date = {m["date"]: m for m in dbh.get_metrics_cache(start, end)}
    baselines = dbh.get_baselines(start, end)
    # Whole weeks, so a session moved into the first days keeps its written version.
    written = written_week(dbh, week_start(start), shift(week_start(end), 6))
    by_now = {s.now["id"]: s for s in written if s.now is not None}
    written_on: Dict[str, List[WrittenSession]] = {}
    changed_days: Set[str] = set()
    for session in written:
        written_on.setdefault(session.written["date"], []).append(session)
        if not departed(session):
            continue
        changed_days.add(session.written["date"])
        if session.now is not None:
            changed_days.add(session.now["date"])

    days = []
    baseline_idx = 0
    active_baseline: Optional[Dict[str, Any]] = None
    for day in date_range(start, end):
        while baseline_idx < len(baselines) and baselines[baseline_idx]["date"] <= day:
            active_baseline = baselines[baseline_idx]
            baseline_idx += 1
        results, unplanned = by_date.get(day, ([], []))
        graded = []
        for r in results:
            row = dict(r)
            session = by_now.get(r["planned"]["revision_id"])
            if session is None:
                changed_days.add(day)
            row["fill"] = _fill(row, session, threshold)
            graded.append(row)
        kinds = [(act, unplanned_kind(act, day, window.covered_ranges, threshold))
                 for act in unplanned]
        standing = {canonical_sport(r["planned"]["sport_type"]) for r in results}
        own = written_on.get(day, [])
        days.append(Day(
            date=day, results=graded, unplanned=kinds,
            constraints=_covering(constraints, day),
            signals=[s for s in day_signals if s["date"] == day],
            dropped=[s.written for s in own if _dropped(s, standing)],
            changes=[c for c in map(calendar_change, own) if c is not None],
            changed=day in changed_days,
            recovery=_recovery(metrics_by_date.get(day), active_baseline),
        ))

    all_goals = dbh.get_objectives()
    goals = [g for g in all_goals if g.get("status") != ARCHIVED]
    mesocycles = dbh.get_mesocycle_timeline()
    called_off_goals: List[Tuple[Dict[str, Any], str]] = []
    for g in all_goals:
        if g.get("status") != ARCHIVED or not g.get("archived_on"):
            continue
        version_ids = {v["id"] for v in dbh.get_macrocycle_versions(g["id"])}
        kept = [m for m in mesocycles if m["macrocycle_id"] in version_ids]
        if not kept:
            continue
        called_off_goals.append((g, max(str(m["end_date"]) for m in kept)))
    called_off_goals.sort(key=lambda pair: pair[1])
    macrocycles: Dict[int, Dict[str, Any]] = {}
    for g in goals + [goal for goal, _ in called_off_goals]:
        macro = dbh.get_macrocycle_for_objective(g["id"])
        if macro:
            macrocycles[g["id"]] = macro
    return Calendar(
        start=start, end=end, today=today, days=days,
        mesocycles=mesocycles,
        goals=sorted(goals, key=lambda g: str(g["target_date"])),
        called_off_goals=called_off_goals,
        schedule_end=plan_end(dbh.get_workouts()),
        weeks=graded_weeks(dbh, start, end, today),
        signal_metrics=signals.known_metrics(
            signals.signal_metrics(), dbh.list_signal_metrics()
        ),
        macrocycles=macrocycles,
    )


def next_goal(goals: List[Dict[str, Any]], today: str) -> Optional[Dict[str, Any]]:
    """The nearest goal still ahead of `today`, or None (§3.5)."""
    ahead = [g for g in goals if str(g["target_date"]) >= today]
    return ahead[0] if ahead else None
