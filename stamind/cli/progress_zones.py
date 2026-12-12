"""`sm progress intensity`: time in zone, by week and by mesocycle (DESIGN_progress_page.md §6,
DESIGN_intensity_distribution.md §9.6). It shares the load table's week column and band walk
(`cli/progress_load.py`); `analytics/zone_tables.py` keeps the table the coach reads."""
import argparse
import textwrap
from typing import Any, Dict, List, Optional, Sequence, Tuple

from stamind import runtime
from stamind.analytics import intensity, timeline, zone_tables
from stamind.analytics.mesocycle_report import mesocycle_report
from stamind.config import config
from stamind.output import warn
from stamind.plan_versions import delta_baseline
# Which sports get a table, and in which currency: aggregation, not layout, so it lives
# in `intensity`.
from stamind.analytics.intensity import (
    ZONE_SPORT_MIN_SHARE, select_zone_sports, window_sport_stats, zone_currency,
)
from stamind.sports import SPORT_MAPPING, canonical_sport
from stamind.text import asides_enabled, bold, gray, pad_visible, yellow
from stamind.clock import shift, today_str as _today_str
from stamind.cli.common import ensure_recent_data
from stamind.cli.progress_load import (
    NO_BAND, WEEK_COL_WIDTH, band_header, short_date,
)


TABLE_WIDTH = 48  # the zone tables' rows, band rules and notes

# Zone-table columns (DESIGN_intensity_distribution.md §9.6). Z1 and Z2 get a sixth
# character so they keep their minutes past ten hours — the only two zones that ever get
# there, and they get there on exactly the hiking, ski-touring and high-volume cycling
# weeks where the aerobic base is the whole question. 11 + 6 + 6 + 5x5 = 48 for the
# 7-zone power table, 11 + 6 + 6 + 3x5 = 38 for the 5-zone HR one.
ZONE_WIDE_COL = 6
ZONE_COL = 5
NOT_TRAINED = "—"
UNDERCOUNTED = "!"

# The future half: this week's cells are what the plan PRESCRIBES, not what was measured
# (DESIGN_intensity_distribution.md §9.8).
PLANNED = "+"
# Not a glyph — a footer note. The plan for this sport was written in the other currency,
# so no comparison is offered: power Z6/Z7 have no HR equivalent and collapsing seven onto
# five would be banding by the back door.
CURRENCY_MISMATCH = "~mismatch"


def fmt_zone_cell(seconds: float) -> str:
    """A zone's time in four characters at most: `55m`, `5h00`, `12h`, `—` for none (§9.6)."""
    minutes = int(round((seconds or 0.0) / 60.0))
    if minutes <= 0:
        return NOT_TRAINED
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    return f"{hours}h" if hours >= 10 else f"{hours}h{minutes % 60:02d}"


def zone_col_widths(n_zones: int) -> List[int]:
    return [ZONE_WIDE_COL, ZONE_WIDE_COL][:n_zones] + [ZONE_COL] * max(0, n_zones - 2)


def _zone_cells_row(label: str, cells: Sequence[str]) -> str:
    widths = zone_col_widths(len(cells))
    body = "".join(
        pad_visible(c, w, align_left=False) for c, w in zip(cells, widths)
    )
    return pad_visible(label, WEEK_COL_WIDTH) + body


def zone_week_cells(
    week: Dict[str, Any], sport: str, currency: str, n_zones: int
) -> Tuple[List[str], bool]:
    """`(cells, undercounted)` for one past week of one sport: `—` when not trained, `—` and a
    `!` for time with no zone record, else the minutes, with a `!` below the coverage bar
    (§9.6, §11)."""
    state = intensity.week_zone_state(week, sport, currency)
    if state.seconds is None:
        return [NOT_TRAINED] * n_zones, state.undercounted
    return [fmt_zone_cell(s) for s in state.seconds], state.undercounted


def planned_week_cells(
    week: Dict[str, Any], sport: str, currency: str, n_zones: int
) -> Tuple[List[str], bool]:
    """`(cells, currency_mismatch)` for a future week, what its sessions prescribe; `—` when the
    planned currency is not the one shown, never converted (§9.8)."""
    state = intensity.week_zone_state(week, sport, currency, is_future=True)
    if state.seconds is not None:
        return [fmt_zone_cell(s) for s in state.seconds], False
    return [NOT_TRAINED] * n_zones, state.currency_mismatch


def _legend(text: str) -> List[str]:
    """One legend paragraph wrapped into the table's budget, continuations indented so
    they read as the same line rather than as a new one."""
    return textwrap.wrap(
        text, width=TABLE_WIDTH, subsequent_indent="  ", break_on_hyphens=False
    ) or [text]


def zone_table(
    weeks: List[Dict[str, Any]], sport: str, currency: str,
    sport_seconds: float, window_seconds: float, coverage: float,
    today: Optional[str] = None,
) -> Tuple[List[str], set]:
    """One sport's weekly zone table and the set of glyphs it used: measured weeks up to today,
    the current one marked `*`, then what the sessions prescribe (§9.6, §9.8)."""
    spec = intensity.CURRENCY_BY_KEY[currency]
    n_zones = len(spec.labels)
    tag = "pwr" if currency == "power" else "HR"
    lines = _legend(
        f"ZONES {sport} [{tag} {coverage * 100:.0f}%] — "
        f"{zone_tables.fmt_duration(sport_seconds)} of "
        f"{zone_tables.fmt_duration(window_seconds)} total"
    )
    lines = [bold(lines[0])] + lines[1:]
    lines.append(_zone_cells_row(
        "week", [f"Z{i}" for i in range(1, n_zones + 1)]
    ))

    used: set = set()
    current_label: Any = NO_BAND
    for week in weeks:
        label = week.get("meso_label")
        if label != current_label:
            lines.append(gray(band_header(label, TABLE_WIDTH)))
            current_label = label
        week_label = f"w/c {short_date(week['week_commencing'])}"
        is_future = (
            today is not None
            and week["week_commencing"] > today
            and not week.get("in_progress")
        )
        if is_future:
            cells, mismatch = planned_week_cells(week, sport, currency, n_zones)
            if any(c != NOT_TRAINED for c in cells):
                week_label += PLANNED
                used.add(PLANNED)
            if mismatch:
                used.add(CURRENCY_MISMATCH)
        else:
            cells, undercounted = zone_week_cells(week, sport, currency, n_zones)
            if week.get("in_progress"):
                week_label += "*"
            if undercounted:
                week_label += UNDERCOUNTED
                used.add(UNDERCOUNTED)
        used.update(c for c in cells if c == NOT_TRAINED)
        lines.append(_zone_cells_row(week_label, cells))

    names = " · ".join(
        f"Z{i} {label}" for i, label in enumerate(spec.labels, start=1)
    )
    lines.extend(gray(l) for l in _legend(f"{names} · * in progress"))
    return lines, used


def zone_section(
    weeks: List[Dict[str, Any]], preferences: Sequence[str],
    explicit: Optional[Sequence[str]] = None, forced_currency: Optional[str] = None,
    hidden_weeks: int = 0, today: Optional[str] = None,
    stats_weeks: Optional[List[Dict[str, Any]]] = None,
) -> List[str]:
    """One zone table per qualifying sport and the shared footer, or the empty-state line
    (§9.6). `weeks` is the whole window, past and future (§9.8); `stats_weeks` the past half,
    since every filter reads measured coverage."""
    # The sport filter, the 10% floor and the currency choice all read MEASURED coverage,
    # so they are computed over the past weeks even when future ones are drawn (§9.6).
    stats = window_sport_stats(weeks if stats_weeks is None else stats_weeks)
    window_seconds = sum(agg["seconds"] for agg in stats.values())
    sports, low, no_data = select_zone_sports(explicit, preferences, stats)

    lines: List[str] = []
    drawn: List[str] = []
    used_markers: set = set()
    for sport in sports:
        agg = stats.get(sport)
        currency = zone_currency(stats, sport, forced_currency)
        if not agg or currency is None:
            continue
        if lines:
            lines.append("")
        table, markers = zone_table(
            weeks, sport, currency, agg["seconds"], window_seconds,
            agg["coverage"].get(currency, 0.0), today=today,
        )
        lines.extend(table)
        drawn.append(sport)
        used_markers |= markers

    if not drawn:
        # Both failures key on *no rows in the window*, not on *not a known sport*:
        # `canonical_sport` passes unknown values through stripped and lowercased, so
        # nothing is unrecognised at that layer and the list must come from the data.
        have = sorted(
            s for s, agg in stats.items() if any(agg["zone_seconds"].values())
        )
        asked = ", ".join(canonical_sport(s) for s in explicit) if explicit else None
        if asked:
            lines.extend(yellow(l) for l in _legend(
                f"No zone data for {asked} in this window."
            ))
        else:
            lines.extend(yellow(l) for l in _legend(
                "No zone data in this window."
            ))
        if have:
            lines.extend(gray(l) for l in _legend(
                f"Sports with zone data here: {', '.join(have)}"
            ))
        return lines

    footer: List[str] = []
    parts = []
    if NOT_TRAINED in used_markers:
        parts.append(f"{NOT_TRAINED} not trained")
    if UNDERCOUNTED in used_markers:
        # Says nothing about the TSS beside it: the load fallback swaps at
        # `hr_zone_coverage_min`, not at the display bar, so across most of the 0.5-0.8
        # band the week's TSS is still hrTSS computed from these very seconds (§9.6).
        parts.append(
            f"{UNDERCOUNTED} zone minutes undercounted — the recording missed time"
        )
    if PLANNED in used_markers:
        parts.append(f"{PLANNED} planned, not yet ridden")
    if parts:
        footer.extend(_legend(" · ".join(parts)))
    if CURRENCY_MISMATCH in used_markers:
        footer.extend(_legend(
            "Some planned sessions were written in the other currency — no comparison "
            "is offered for those weeks. The next plan generation re-picks it."
        ))
    if no_data:
        footer.extend(_legend(
            f"{', '.join(no_data)}: activities but no zone recording in this window"
        ))
    if low:
        footer.extend(_legend(
            f"{', '.join(low)} omitted (under {ZONE_SPORT_MIN_SHARE * 100:.0f}% of "
            f"volume) — name them to see: sm progress intensity {low[0]}"
        ))
    if hidden_weeks:
        footer.append(f"+{hidden_weeks} more weeks (--weeks all)")
    lines.extend(gray(l) for l in footer)
    return lines


def unknown_sport_preferences(preferences: Sequence[str]) -> List[str]:
    """Warnings, not errors, for `sport_preferences` entries that are not canonical sports;
    given where the list is read, not at config load (§9.6)."""
    import difflib
    out = []
    for name in preferences:
        key = canonical_sport(name)
        if key in SPORT_MAPPING:
            continue
        close = difflib.get_close_matches(key, list(SPORT_MAPPING), n=1, cutoff=0.6)
        hint = f" Did you mean '{close[0]}'?" if close else ""
        out.append(
            f"sport_preferences: '{name}' is not a known sport — it will be matched "
            f"literally against activity types.{hint}"
        )
    return out


def _orphan_week_note(
    weeks: List[Dict[str, Any]], reported: List[Dict[str, Any]]
) -> List[str]:
    """The note naming the window's weeks that belong to no reported mesocycle, and saying each
    mesocycle's partial last week is left out of its rate (§9.6)."""
    orphans = []
    for week in weeks:
        mon = week["week_commencing"]
        sun_s = shift(mon, 6)
        if not any(
            b["start_date"] <= sun_s and b["end_date"] >= mon for b in reported
        ):
            orphans.append(short_date(mon))
    if not orphans:
        return []
    shown = orphans[:2]
    tail = f", +{len(orphans) - len(shown)} more" if len(orphans) > len(shown) else ""
    return _legend(
        f"{len(orphans)} week{'s' if len(orphans) != 1 else ''} in this window "
        f"belong to no mesocycle ({', '.join(shown)}{tail}), and each mesocycle's final partial "
        f"week is excluded from its rate — run without --mesocycles for the weekly view"
    )


def render_mesocycle_section(
    dbh, payload: Dict[str, Any], weeks_window: Any, today: str,
    explicit: Sequence[str], preferences: Sequence[str],
) -> List[str]:
    """`--mesocycles`: one sport's zone rates graded per mesocycle, in place of the weekly
    tables (§9.6)."""
    weeks, _, _ = timeline.select_weeks(payload["weeks"], weeks_window, today)
    if not weeks:
        return []
    window_start = weeks[0]["week_commencing"]

    stats = window_sport_stats(weeks)
    sports, _, _ = select_zone_sports(explicit, preferences, stats)
    if not sports:
        return [yellow("No sport with zone data in this window.")]
    sport = sports[0]

    def fetch(start: str, end: str) -> List[Dict[str, Any]]:
        return [
            a for a in dbh.get_completed_activities(start_date=start, end_date=end)
            if canonical_sport(a.get("activity_type") or "unknown") == sport
        ]

    mesocycles = dbh.get_mesocycle_timeline()
    benchmarks = dbh.get_benchmark_results()
    lines: List[str] = [bold(f"ZONES BY MESOCYCLE — {sport}")]
    reported: List[Dict[str, Any]] = []
    for i, meso in enumerate(mesocycles):
        if meso["end_date"] < window_start or meso["start_date"] > today:
            continue
        text = mesocycle_report(
            meso, today, fetch,
            current_week=meso["start_date"] <= today <= meso["end_date"],
            previous=delta_baseline(mesocycles, i),
            benchmarks=benchmarks, notes=False, indent="", width=TABLE_WIDTH,
        )
        if text:
            lines.append("")
            lines.extend(text.split("\n"))
            reported.append(meso)

    if not reported:
        return [yellow("No mesocycle overlaps this window.")]

    # Once per section, under the last mesocycle — `mesocycle_report` printing its own would
    # render the same two caveats three times over three mesocycles (§9.6). Standing
    # boilerplate, so terminal-only (DESIGN_output_verbosity.md §3.2).
    rows = intensity.zone_rows(fetch(window_start, today))
    notes = zone_tables.format_notes(rows, width=TABLE_WIDTH) if asides_enabled() else []
    if notes:
        lines.append("")
        lines.extend(gray(n) for n in notes)
    orphan = _orphan_week_note(weeks, reported)
    if orphan:
        lines.append("")
        lines.extend(gray(o) for o in orphan)
    return lines


def run_progress_intensity(args: argparse.Namespace) -> None:
    """The Intensity view: one weekly zone table per sport, measured behind today and
    prescribed ahead of it, or with `--mesocycles` one sport per mesocycle (§9.6, §9.8)."""
    from stamind import timeline_rows
    ensure_recent_data(no_pull=args.no_pull, force_pull=getattr(args, "force_pull", False))
    today = _today_str()
    payload = timeline_rows.build_timeline_payload(runtime.db)
    sports = list(args.sports or [])
    preferences: List[str] = []
    if not sports:
        preferences = list(config.user_profile.get("sport_preferences") or [])
        for warning in unknown_sport_preferences(preferences):
            warn(warning)
    if args.mesocycles:
        lines = render_mesocycle_section(
            runtime.db, payload, args.weeks, today, sports, preferences
        )
    else:
        forced = None
        if args.power:
            forced = "power"
        if args.hr:
            forced = "hr"
        past, future, hidden = timeline.select_weeks(payload["weeks"], args.weeks, today)
        lines = zone_section(
            past + future, preferences, explicit=sports, forced_currency=forced,
            hidden_weeks=hidden, today=today, stats_weeks=past,
        )
    # Printed as built: the tables lay one zone cell per column at phone width, and a
    # screen-width re-wrap would shred them (§9.6).
    for line in lines:
        print(line)
