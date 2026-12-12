"""The fitness/fatigue (PMC) model: the CTL/ATL/TSB series, and the bands that colour a ratio,
a TSB or a ramp, kept beside the maths they judge (DESIGN_pmc_fitness_fatigue.md; a bare §N
below is that doc's). No storage, no Garmin: `garmin/derived.py` reads and writes the rows.
"""
import math
from datetime import timedelta
from typing import Any, Dict, Optional, Tuple

from stamind.clock import parse_date, today_str
from stamind.config import config
from stamind.text import red, yellow

# The PMC CTL/ATL EWMA time constants are config-backed under `garmin:` and read live
# every sweep (not frozen at import) so an edit can't drift derived values apart.
# Non-default windows are experimental — calibration caveat in config_template_full.yaml and
# DESIGN_pmc_fitness_fatigue.md §3.4.


def derivation_pad_days() -> int:
    """Days of history to read before a displayed window so its first day has warm baselines
    and CTL: the longer of the baseline window and 1.5 × τ_ctl, CTL ~78% warm (§3.4)."""
    return max(
        config.baseline_days,
        math.ceil(1.5 * config.pmc_ctl_days),
    )
def load_ratio(atl: Optional[float], ctl: Optional[float]) -> Optional[float]:
    """ATL/CTL, fatigue against fitness (training_load.md §3); None when either is NULL or CTL
    is not above zero."""
    if atl is None or ctl is None or ctl <= 0.0:
        return None
    return atl / ctl
def compute_pmc(
    daily_load: Dict[str, float],
    start: str, end: str,
    ctl_days: int, atl_days: int,
    seed: Tuple[float, float] = (0.0, 0.0),
) -> Dict[str, Tuple[float, float, float]]:
    """`{ISO date: (ctl, atl, tsb)}` at full precision over every calendar day of [start, end]:
    the Coggan 1/τ EWMAs from `seed`, the state at the end of `start - 1`, and TSB from
    yesterday's values, never today's workout (§3.1). A seed from the last stored row continues
    the series exactly (DESIGN_progress_timeline.md §4)."""
    out: Dict[str, Tuple[float, float, float]] = {}
    if not start or not end:
        return out
    cur, last = parse_date(start), parse_date(end)
    if cur > last:
        return out
    ctl, atl = seed
    while cur <= last:
        ds = cur.isoformat()
        load = daily_load.get(ds, 0.0)
        tsb = ctl - atl                       # yesterday's (pre-update) balance
        ctl = ctl + (load - ctl) / ctl_days
        atl = atl + (load - atl) / atl_days
        out[ds] = (ctl, atl, tsb)
        cur += timedelta(days=1)
    return out
def pmc_warmup_cutoff_for(start: Optional[str], ctl_days: int) -> Optional[str]:
    """ISO date at/after which PMC display values have cleared the leading-edge warm-up.
    A date d is a warm-up artifact (suppress it) iff d < cutoff = start + ctl_days.
    Returns None when there is no history start."""
    if not start:
        return None
    return (parse_date(start) + timedelta(days=ctl_days)).isoformat()
def pmc_ramp(
    ctl_by_date: Dict[str, Optional[float]], date_iso: str, window: int = 7,
    warmup_cutoff: Optional[str] = None,
) -> Optional[float]:
    """CTL on `date_iso` minus CTL `window` days before, per `window`, from the nearest earlier
    value within `2 × window` (§3.1). None without a CTL or a baseline, or when the baseline is
    before `warmup_cutoff` (the straddle guard, §5.4). Pass the full stored series."""
    today_ctl = ctl_by_date.get(date_iso)
    if today_ctl is None:
        return None
    # The baseline can only live on one of the `window` days in [d-2w, d-w]; look
    # those up directly (nearest to d-w first) instead of scanning the whole series.
    d0 = parse_date(date_iso)
    for offset in range(window, 2 * window + 1):
        base_date = (d0 - timedelta(days=offset)).isoformat()
        val = ctl_by_date.get(base_date)
        if val is None:
            continue
        if warmup_cutoff and base_date < warmup_cutoff:
            return None
        return round((today_ctl - val) * window / offset, 1)
    return None
def pmc_display_values(
    m: Dict[str, Any], warmup_cutoff: Optional[str]
) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """A metrics row's `(ctl, atl, tsb)` for display, all None before `warmup_cutoff`
    (§3.3a): the one blanking rule of every surface."""
    if warmup_cutoff and m["date"] < warmup_cutoff:
        return None, None, None
    return m.get("ctl"), m.get("atl"), m.get("tsb")
def pmc_data_caveat(
    history_start: Optional[str],
    as_of: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """`{'n_days', 'history_start'}` while today's PMC rests on under 3 × τ_ctl days of
    history, else None (§3.3b). A flag, not an accuracy figure: whether a low CTL is an
    artifact is the model's to judge. With no `as_of` it reads the clock, which reads the
    stored time zone."""
    if not history_start:
        return None
    end = as_of or today_str()
    n_days = (parse_date(end) - parse_date(history_start)).days
    if n_days < 0 or n_days >= 3 * config.pmc_ctl_days:
        return None
    return {"n_days": n_days, "history_start": history_start}


def color_load_ratio(ratio: float) -> str:
    """ATL/CTL coloured at the overload end only, since a low ratio depends on the phase
    (DESIGN_load_ratio.md)."""
    s = f"{ratio:.2f}"
    if ratio > 1.5:
        return red(s)
    if ratio > 1.3:
        return yellow(s)
    return s


# The printed CTL | ATL | TSB triple won't subtract to the shown TSB, because TSB is
# CTL(yesterday) - ATL(yesterday) (training_load.md §1) while CTL/ATL are today's. This
# lag is correct (matching TrainingPeaks) but reads as an arithmetic error, so this
# one-line footnote rides wherever TSB is surfaced (per-day prompt lines, coach summary,
# sm status). Lives here — not in coach.formatting — because both the CLI and the coach
# layer render it.
PMC_TSB_LAG_NOTE = (
    "(Note: TSB is CTL(yesterday) - ATL(yesterday), so it won't equal the shown "
    "same-day CTL - ATL; this ~1-day lag is expected, not an error.)"
)


def color_tsb(tsb: float) -> str:
    """TSB coloured at its two risk ends only; the middle depends on the phase, which is the
    coach's to read (§6.1)."""
    s = f"{tsb:.1f}"
    if tsb < -30:
        return red(s)
    if tsb > 25:
        return yellow(s)
    return s


def color_ramp(ramp: float) -> str:
    """CTL ramp-rate coloring, bands touching so no value falls in an uncolored gap
    (§6.1): >= 8 red (unsustainable), 5 <= ramp < 8 yellow (watch), else plain. No green
    band — a low ramp is correct during a taper, so green would wrongly bless it."""
    s = f"{ramp:+.1f}"
    if ramp >= 8:
        return red(s)
    if 5 <= ramp < 8:
        return yellow(s)
    return s


def pmc_cells(
    ctl: Optional[float], atl: Optional[float], tsb: Optional[float]
) -> Tuple[str, str, str]:
    """The CTL/ATL/TSB triple from `pmc_display_values` as display strings; a missing value is
    "—", never "0.0" (§6.1)."""
    return (
        f"{ctl:.1f}" if ctl is not None else "—",
        f"{atl:.1f}" if atl is not None else "—",
        color_tsb(tsb) if tsb is not None else "—",
    )


def pmc_warming_note(n_days: int, ctl_days: int) -> str:
    """The §3.3(b) "PMC still warming" caveat, parameterized by τ_ctl so it never
    hardcodes a 42 that a non-default config would make a lie."""
    return (
        f"PMC still warming: CTL based on {n_days} days of history (a {ctl_days}-day "
        f"average needs ~{3 * ctl_days} days to settle); fitness/freshness may read low."
    )
