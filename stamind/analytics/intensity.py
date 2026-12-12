"""Time in zone per sport and currency, the intensity TSS folds away
(DESIGN_intensity_distribution.md; a bare §N below is that doc's). The currencies, which sports
qualify and in which, the per-sport sums, and a planned session's zone target; `zone_tables.py`
renders the rows and `mesocycle_report.py` assembles the report. Callers pass the rows.
"""
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

from stamind.config import config
from stamind.sports import canonical_sport


class Currency(NamedTuple):
    """One measurement currency and the zone model it is bucketed into (§4/§5)."""
    key: str
    tag: str
    prefix: str
    labels: Tuple[str, ...]


# Power first: it is instantaneous, so it is the currency to read on a short-interval
# session (§7). Every zone stands alone — no Z1-2/Z3/Z4-5 banding (§5).
CURRENCIES: Tuple[Currency, ...] = (
    Currency("power", "[pwr]", "power_zone", (
        "recovery", "endurance", "tempo", "threshold", "VO2max",
        "anaerobic", "neuromuscular",
    )),
    Currency("hr", "[HR]", "zone", (
        "recovery", "aerobic", "tempo", "threshold", "VO2max+",
    )),
)
CURRENCY_BY_KEY: Dict[str, Currency] = {c.key: c for c in CURRENCIES}


# A week's row admits it is incomplete below this. Uncovered time is not always a
# recording failure — it is also the rest between sets, the chairlift back up, the held
# pose — so the bar is per sport, each set near that sport's own 25th percentile (§11).
# Deliberately NOT `hr_zone_coverage_min`, which is a "safe to compute load from" bar
# (§9.6). Keys must be CANONICAL sports: the lookup canonicalizes first, so an alias key
# is unreachable and falls back to the global bar.
COVERAGE_MIN_BY_SPORT: Dict[str, float] = {
    "strength_training": 0.45,
    "downhill_skiing": 0.15,
    "indoor_climbing": 0.15,
    "hiking": 0.10,
    "yoga": 0.05,
}


def coverage_display_min(sport: str) -> float:
    """The bar one sport's weekly row is graded against: a config override first, then
    the shipped per-sport table, then the global default (§11)."""
    key = canonical_sport(sport)
    override = config.zone_coverage_display_min_by_sport.get(key)
    if override is not None:
        return override
    return COVERAGE_MIN_BY_SPORT.get(key, config.zone_coverage_display_min)


def judgeable(act: Dict[str, Any]) -> bool:
    """Long enough (`config.min_activity_minutes`) to vote on the undercount markers (§11)."""
    return float(act.get("duration_sec") or 0.0) / 60.0 >= config.min_activity_minutes
# Power is instantaneous and so the currency to read, but only once it can see the whole
# window — the fraction it cannot see is the meterless easy commutes (§9.6). Shares a
# number with the bar above and nothing else: that one grades a single week's row, this
# one picks the column a whole table is drawn in.
PREFER_POWER_COVERAGE_MIN = 0.8

# --------------------------------------------------------- zone aggregation

class ZoneRow(NamedTuple):
    """One (canonical sport x currency) row: seconds per zone over a window (§4). `coverage` is
    the currency's recorded seconds over the sport's whole duration, one denominator for both
    currencies (§7); `judged_coverage` is the same over `judgeable` activities, what the `!`
    marker reads, None when none clears the floor (§11)."""
    sport: str
    currency: str
    seconds: Tuple[float, ...]
    coverage: float
    judged_coverage: Optional[float] = None

    @property
    def total(self) -> float:
        return sum(self.seconds)

    @property
    def undercounted(self) -> bool:
        """Whether this row should mark itself incomplete (§11): a judgeable coverage
        below the sport's own bar. Unjudgeable rows never mark."""
        return (
            self.judged_coverage is not None
            and self.judged_coverage < coverage_display_min(self.sport)
        )


def sport_durations(activities: Sequence[Dict[str, Any]]) -> Dict[str, float]:
    """Recorded duration per canonical sport, `zone_rows`' denominator, on its own because a
    sport may have duration and no zone rows: trained but not recorded (§9.6)."""
    out: Dict[str, float] = {}
    for act in activities:
        sport = canonical_sport(act.get("activity_type") or "unknown")
        out[sport] = out.get(sport, 0.0) + float(act.get("duration_sec") or 0.0)
    return out


def pick_currency(coverage: Dict[str, float]) -> Optional[str]:
    """The one currency a sport's table is drawn in, chosen over the whole window, never per
    row: power once its coverage reaches `PREFER_POWER_COVERAGE_MIN`, else whichever covers
    more (§9.6)."""
    power, hr = coverage.get("power") or 0.0, coverage.get("hr") or 0.0
    if power >= PREFER_POWER_COVERAGE_MIN:
        return "power"
    if not power and not hr:
        return None
    return "power" if power > hr else "hr"


def currency_by_sport(activities: Sequence[Dict[str, Any]]) -> Dict[str, str]:
    """`{canonical sport: 'power'|'hr'}` over raw activity rows by `pick_currency`, the currency
    `workout generate` prescribes in (§9.8). Sports with no zone seconds are absent."""
    coverage: Dict[str, Dict[str, float]] = {}
    for row in zone_rows(activities):
        coverage.setdefault(row.sport, {})[row.currency] = row.coverage
    out = {}
    for sport, cov in coverage.items():
        picked = pick_currency(cov)
        if picked:
            out[sport] = picked
    return out


# A sport must hold this share of the window's duration to earn a table by default; the
# rest are named in the footer, never silently dropped.
ZONE_SPORT_MIN_SHARE = 0.10


def window_sport_stats(weeks: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Per canonical sport over the displayed window: duration, and recorded seconds and
    coverage per currency, all the sport filter, the 10% floor and the currency choice read. So
    `--weeks all` may qualify other sports or currencies than the default, as expected (§9.6)."""
    stats: Dict[str, Dict[str, Any]] = {}

    def entry(sport: str) -> Dict[str, Any]:
        return stats.setdefault(sport, {"seconds": 0.0, "zone_seconds": {}})

    for week in weeks:
        for sport, secs in (week.get("sport_seconds") or {}).items():
            entry(sport)["seconds"] += secs
        for row in week.get("zone_rows") or []:
            zones = entry(row.sport)["zone_seconds"]
            zones[row.currency] = zones.get(row.currency, 0.0) + row.total
    for agg in stats.values():
        agg["coverage"] = {
            cur: (secs / agg["seconds"] if agg["seconds"] else 0.0)
            for cur, secs in agg["zone_seconds"].items()
        }
    return stats


def select_zone_sports(
    explicit: Optional[Sequence[str]], preferences: Sequence[str],
    stats: Dict[str, Dict[str, Any]],
) -> Tuple[List[str], List[str], List[str]]:
    """`(sports, omitted_low_volume, omitted_no_zone_data)`: the `explicit` sports, else each
    `sport_preferences` entry, in config order, with zone data and at least
    `ZONE_SPORT_MIN_SHARE` of the window's duration (§9.6)."""
    if explicit:
        return [canonical_sport(s) for s in explicit], [], []
    total = sum(agg["seconds"] for agg in stats.values())
    sports, low, no_data = [], [], []
    for name in preferences:
        sport = canonical_sport(name)
        agg = stats.get(sport)
        if not agg or not agg["seconds"]:
            continue
        if not any(agg["zone_seconds"].values()):
            no_data.append(sport)
        elif total and agg["seconds"] / total < ZONE_SPORT_MIN_SHARE:
            low.append(sport)
        else:
            sports.append(sport)
    return sports, low, no_data


def zone_currency(
    stats: Dict[str, Dict[str, Any]], sport: str, forced: Optional[str] = None
) -> Optional[str]:
    """The currency one sport's table is drawn in. `forced` (`--power`/`--hr`) wins where
    that currency has data, and has no effect on a sport that has only the other."""
    agg = stats.get(sport)
    if not agg:
        return None
    if forced and agg["zone_seconds"].get(forced):
        return forced
    return pick_currency(agg["coverage"])


# The window the planning currency is chosen over. Authoring has no window of its own —
# at generation time there is only forward plan — so it borrows the display default, and
# the ordinary case agrees by construction (§9.8).
PLANNING_COVERAGE_WEEKS = 8


def parse_planned_zones(
    payload: Dict[str, Any]
) -> Tuple[Optional[str], Optional[List[Optional[int]]]]:
    """`(currency, 7-slot seconds list)` from one session the week planner wrote, or `(None,
    None)` for an unknown currency, a non-list or all zeros. Validates and never rescales to
    `duration_minutes` (§9.8)."""
    currency = (payload.get("planned_zone_currency") or "").strip().lower()
    spec = CURRENCY_BY_KEY.get(currency)
    raw = payload.get("planned_zone_sec")
    if spec is None or not isinstance(raw, (list, tuple)):
        return None, None
    out: List[Optional[int]] = [None] * 7
    for i in range(min(len(raw), len(spec.labels))):
        try:
            value = int(round(float(raw[i])))
        except (TypeError, ValueError):
            continue
        out[i] = max(0, value)
    if not any(out):
        return None, None
    return currency, out


def planned_zone_seconds(workout: Dict[str, Any]) -> Optional[Tuple[str, Tuple[int, ...]]]:
    """`(currency, seconds per zone)` from a planned workout's columns, or None when the
    session carries no intensity target (§9.8). A proposal not yet written carries the week
    planner's list instead, read through the check the write applies to it."""
    if "planned_zone_sec" in workout:
        currency, raw = parse_planned_zones(workout)
        if currency is None:
            return None
        count = len(CURRENCY_BY_KEY[currency].labels)
        return currency, tuple(int(s or 0) for s in raw[:count])
    currency = (workout.get("planned_zone_currency") or "").strip().lower()
    spec = CURRENCY_BY_KEY.get(currency)
    if spec is None:
        return None
    secs = tuple(
        int(workout.get(f"planned_zone{i}_sec") or 0)
        for i in range(1, len(spec.labels) + 1)
    )
    return (currency, secs) if any(secs) else None


def format_planned_zones(workout: Dict[str, Any]) -> Optional[str]:
    """'Target: ~25min recovery, ~30min aerobic', zone names rather than indices, rendered from
    the columns at display time and never stored (§9.8)."""
    parsed = planned_zone_seconds(workout)
    if parsed is None:
        return None
    currency, secs = parsed
    labels = CURRENCY_BY_KEY[currency].labels
    parts = [
        f"~{int(round(s / 60.0))}min {labels[i]}"
        for i, s in enumerate(secs) if s
    ]
    return f"Target: {', '.join(parts)}" if parts else None


def zone_rows(activities: Sequence[Dict[str, Any]]) -> List[ZoneRow]:
    """Zone seconds per canonical sport and currency, busiest sport first. The currency is per
    activity (§6); a row exists only where its currency recorded seconds."""
    duration: Dict[str, float] = {}
    acc: Dict[Tuple[str, str], List[float]] = {}
    # The same two totals over judgeable activities only — the basis for `!` (§11).
    judged_duration: Dict[str, float] = {}
    judged: Dict[Tuple[str, str], float] = {}
    for act in activities:
        sport = canonical_sport(act.get("activity_type") or "unknown")
        secs = float(act.get("duration_sec") or 0.0)
        big = judgeable(act)
        duration[sport] = duration.get(sport, 0.0) + secs
        if big:
            judged_duration[sport] = judged_duration.get(sport, 0.0) + secs
        for cur in CURRENCIES:
            vals = [
                float(act.get(f"{cur.prefix}{i}_sec") or 0.0)
                for i in range(1, len(cur.labels) + 1)
            ]
            if not any(vals):
                continue
            bucket = acc.setdefault((sport, cur.key), [0.0] * len(cur.labels))
            for i, v in enumerate(vals):
                bucket[i] += v
            if big:
                key = (sport, cur.key)
                judged[key] = judged.get(key, 0.0) + sum(vals)

    def _judged_coverage(sport: str, key: str) -> Optional[float]:
        denom = judged_duration.get(sport)
        return (judged.get((sport, key), 0.0) / denom) if denom else None

    rows = [
        ZoneRow(
            sport=sport, currency=key, seconds=tuple(vals),
            coverage=(sum(vals) / duration[sport]) if duration.get(sport) else 0.0,
            judged_coverage=_judged_coverage(sport, key),
        )
        for (sport, key), vals in acc.items()
    ]
    order = [c.key for c in CURRENCIES]
    rows.sort(key=lambda r: (-duration.get(r.sport, 0.0), r.sport, order.index(r.currency)))
    return rows


def planned_zone_rows(workouts: Sequence[Dict[str, Any]]) -> List[ZoneRow]:
    """`zone_rows`' shape summed over planned sessions, the future half of the weekly table
    (§9.8); `coverage` is 1.0, since a prescription has no recording gap."""
    acc: Dict[Tuple[str, str], List[float]] = {}
    for w in workouts:
        parsed = planned_zone_seconds(w)
        if parsed is None:
            continue
        currency, secs = parsed
        sport = canonical_sport(w.get("sport_type") or "unknown")
        bucket = acc.setdefault((sport, currency), [0.0] * len(secs))
        for i, s in enumerate(secs):
            bucket[i] += s
    return [
        ZoneRow(sport=sport, currency=key, seconds=tuple(vals), coverage=1.0)
        for (sport, key), vals in acc.items()
    ]


class WeekZoneState(NamedTuple):
    """One week of one sport in one currency, in three states (§9.6): not trained,
    undercounted (judgeable duration and no row, §11), or its seconds. `currency_mismatch`,
    future weeks only: planned in the other currency, never converted (§9.8)."""
    seconds: Optional[Tuple[float, ...]]
    trained: bool
    undercounted: bool
    currency_mismatch: bool


def week_zone_state(
    week: Dict[str, Any], sport: str, currency: str, is_future: bool = False
) -> WeekZoneState:
    """The one derivation of a week's zone state, for every surface that shows it.

    """
    rows_key = "planned_zone_rows" if is_future else "zone_rows"
    rows = week.get(rows_key) or []
    row = next((r for r in rows if r.sport == sport and r.currency == currency), None)

    trained = bool((week.get("sport_seconds") or {}).get(sport))
    judged = bool((week.get("judged_sport_seconds") or {}).get(sport))

    if row is not None:
        undercounted = bool(row.undercounted)
    else:
        # No row in this currency: the week is undercounted only if it holds enough
        # judgeable duration to support the claim, and only in the measured past.
        undercounted = judged and not is_future

    mismatch = False
    if is_future and row is None:
        mismatch = any(r.sport == sport for r in (week.get("planned_zone_rows") or []))

    return WeekZoneState(
        seconds=tuple(row.seconds) if row is not None else None,
        trained=trained,
        undercounted=undercounted,
        currency_mismatch=mismatch,
    )


def zone_weeks(
    weeks: List[Dict[str, Any]], sports: Sequence[str], today: str,
    forced: Optional[str] = None, choose_from: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Each sport's time in zone week by week, measured behind today and prescribed ahead, as
    the Progress page draws it (DESIGN_progress_page.md §3.4, §10). The currency is chosen over
    `choose_from`, falling back to `weeks` (choice 16 there); a sport with none is left out."""
    stats = window_sport_stats(weeks)
    chosen = stats if choose_from is None else window_sport_stats(choose_from)
    out = []
    for sport in sports:
        currency = zone_currency(chosen, sport, forced) or zone_currency(stats, sport, forced)
        if not currency:
            continue
        spec = CURRENCY_BY_KEY[currency]
        agg = stats.get(sport) or {"seconds": 0.0, "coverage": {}}
        rows = []
        for week in weeks:
            future = week["week_commencing"] > today
            state = week_zone_state(week, sport, currency, is_future=future)
            row: Dict[str, Any] = {
                "week_commencing": week["week_commencing"],
                "meso_label": week.get("meso_label"),
                "in_progress": bool(week.get("in_progress")),
                "future": future,
                "seconds": list(state.seconds) if state.seconds is not None else None,
                "trained": state.trained,
                "undercounted": state.undercounted,
            }
            if future and state.seconds is None:
                # Planned in the other currency: offered as a fact, never converted (§9.8).
                row["currency_mismatch"] = state.currency_mismatch
            rows.append(row)
        out.append({
            "sport": sport, "currency": currency, "tag": spec.tag,
            "zone_labels": list(spec.labels),
            "coverage": (agg.get("coverage") or {}).get(currency, 0.0),
            "sport_seconds": agg["seconds"], "weeks": rows,
        })
    return out
