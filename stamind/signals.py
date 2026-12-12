"""The daily-signal vocabulary suggested to the coach, the exclusion table that keys on its
spelling, and `write_signal_days`. A metric stays opaque free text everywhere else
(DESIGN_signal_authoring.md §1). The two tables live together because
`SIGNAL_CHANNEL_EXCLUSIONS` matches by substring: renaming a category can silently switch
off its self-correlation guard (DESIGN_signal_extraction.md §4).
"""
import difflib
import textwrap
from typing import Dict, List, Optional, Tuple

from stamind import runtime
from stamind.config import config
from stamind.clock import date_range

# Categories shipped with the app, each mapped to the gloss shown to the LLM. Config
# augments and overrides this (`coach.signal_metrics`); situational categories that do not
# apply to every athlete — altitude, menstrual_cycle, medication — are left to config
# rather than shipped here (DESIGN_signal_extraction.md §5).
#
# A category name is an exact-match clustering key, so its spelling is effectively
# permanent: renaming one splits its history into two categories that never cluster.
DEFAULT_SIGNAL_METRICS: Dict[str, str] = {
    "alcohol": (
        "alcohol drunk the evening before; value = number of standard drinks "
        "(1 drink = 10 g pure alcohol ~ 250 ml beer at 5%, 100 ml wine at 12%, "
        "30 ml spirits at 40%). Count the drinks, do not rate the hangover."
    ),
    "disturbed_sleep": (
        "a short or broken night, whatever the cause — trouble falling asleep, woken by "
        "a child/noise/pain, a deliberate late night; value = hours actually slept if "
        "known. Not for a night the watch already scored badly on its own."
    ),
    "illness": (
        "your own illness, or a vaccination reaction — not a family member's illness "
        "(that is disturbed_sleep or stress)."
    ),
    "heat": (
        "ambient heat you trained, worked or slept in; value = the day's peak air "
        "temperature in whole degrees Celsius (e.g. 34). Log it from about 25 C upward, "
        "when the heat is a load rather than the weather."
    ),
    "stress": "life stress outside training — work, family, money, a bad week.",
    "travel": "time-zone change, a long drive/flight, or nights in an unfamiliar bed.",
    "underfuelling": (
        "eating clearly less than the training asked for — a deliberate cut, a skipped "
        "day of meals, a long session done fasted."
    ),
}

# Emoji per standard signal category, mirroring `DEFAULT_SIGNAL_METRICS` above. Reused on
# Google Calendar titles (`signal_summary`), Telegram's calendar tiles and day sheet, and
# `sm calendar` (DESIGN_signal_authoring.md §3, DESIGN_calendar_miniapp.md §3.1). Every
# entry is a single natively wide glyph so terminal grids stay aligned, and none clash with
# existing calendar icons: 🔥 (HIIT), 🛌 (rest day), 🎯 (goal), 🔋 (deload).
SIGNAL_EMOJI: Dict[str, str] = {
    "alcohol": "🍷",
    "disturbed_sleep": "😴",
    "illness": "🤒",
    "heat": "🥵",
    "stress": "🤯",
    "travel": "🛫",
    "underfuelling": "🍴",
}
DEFAULT_SIGNAL_EMOJI = "📌"

# `metric` substring -> response channels dropped from that category's aligned rows, so a
# signal is never correlated against a reading that measures the same construct
# (DESIGN_quantitative_signal_impact.md §3.2). Substring, not equality: every sleep-ish
# spelling (disturbed_sleep, poor_sleep) has to trip it, which is why a sleep category
# whose name omits "sleep" would silently lose the guard (DESIGN_signal_extraction.md §4).
SIGNAL_CHANNEL_EXCLUSIONS: Tuple[Tuple[str, set], ...] = (
    ("sleep", {"sleep"}),
)


def excluded_channels(metric: str) -> set:
    """Response channels to drop for `metric`, per the substring table above."""
    metric_l = (metric or "").lower()
    excluded: set = set()
    for substring, channels in SIGNAL_CHANNEL_EXCLUSIONS:
        if substring not in metric_l:
            continue
        excluded |= channels
    return excluded


def normalize_metric(metric: str) -> str:
    """The one spelling rule for a category key, trimmed and lowercased: `daily_signals`
    compares metrics case-sensitively (DESIGN_signal_extraction.md §3)."""
    return str(metric or "").strip().lower()


def format_vocabulary(vocabulary: Dict[str, str], usage: List[dict]) -> str:
    """The prompt's category list, each with its day count and gloss
    (DESIGN_signal_extraction.md §5). `usage` holds `list_signal_metrics()` rows; a category
    in use but missing from `vocabulary` is appended."""
    counts = {normalize_metric(row["metric"]): row for row in usage}
    glosses = {normalize_metric(key): value for key, value in vocabulary.items()}
    names = known_metrics(vocabulary, usage)

    lines = []
    for name in names:
        row = counts.get(name)
        seen = "not yet used"
        if row:
            days = row["count"]
            seen = f"{days} day{'s' if days != 1 else ''}, last {row['last_date']}"
        gloss = glosses.get(name) or "logged previously, no description configured"
        lines.append(textwrap.fill(
            f"- {name} ({seen}): {gloss}", width=100, subsequent_indent="  "
        ))
    return "\n".join(lines)


def signal_metrics() -> Dict[str, str]:
    """The daily-signal categories offered to the coach, `metric -> gloss`:
    `DEFAULT_SIGNAL_METRICS` with `coach.signal_metrics` over it, keys normalized. Suggested,
    never enforced (DESIGN_signal_extraction.md §5)."""
    merged = dict(DEFAULT_SIGNAL_METRICS)
    raw = config.get("coach", {}).get("signal_metrics") or {}
    for name, gloss in raw.items():
        key = normalize_metric(name)
        if not key:
            continue
        merged[key] = str(gloss or "").strip()
    return merged


def metric_words(metric: str) -> str:
    """A signal category as prose: `disturbed_sleep` reads 'disturbed sleep'. The underscore
    form is the storage key and stays expert detail (DESIGN_bot_simple_frontend.md §6)."""
    return (metric or "").replace("_", " ").strip()


def known_metrics(vocabulary: Dict[str, str], usage: List[dict]) -> List[str]:
    """Every category the athlete might reasonably reuse: `vocabulary` in definition order,
    then any extra logged categories sorted alphabetically (DESIGN_signal_extraction.md §5,
    DESIGN_calendar_signals.md §4.1).

    Takes both inputs rather than reading them, so `config` (which imports this module) and
    the CLI can each call it without a cycle or a coach-service build.
    """
    names = list(dict.fromkeys(k for k in (normalize_metric(m) for m in vocabulary) if k))
    seen = set(names)
    extras = {normalize_metric(row["metric"]) for row in usage}
    names.extend(sorted(k for k in extras if k and k not in seen))
    return names


def nearest_known(metric: str, known: List[str], cutoff: float = 0.6) -> Optional[str]:
    """The closest existing category to `metric`, or None when nothing is close. Advisory:
    it changes what the athlete is asked, never what is stored; the cutoff is calibrated
    (DESIGN_signal_extraction.md §6)."""
    others = [k for k in known if k != metric]
    matches = difflib.get_close_matches(metric, others, n=1, cutoff=cutoff)
    return matches[0] if matches else None


def signal_emoji(metric: str) -> str:
    """The emoji for a signal category, or `DEFAULT_SIGNAL_EMOJI` for a custom one."""
    return SIGNAL_EMOJI.get(normalize_metric(metric), DEFAULT_SIGNAL_EMOJI)


def signal_summary(metric: str, value: Optional[float]) -> str:
    """Builds the calendar event title: `<emoji> Metric` or `<emoji> Metric: value`
    (e.g. `🤒 Illness`, `😴 Disturbed sleep`, `🍷 Alcohol: 2.0`, `📌 Drugs`) —
    DESIGN_signal_authoring.md §3."""
    key = normalize_metric(metric)
    base = metric_words(key).capitalize()
    if not base:
        return ""
    emoji = SIGNAL_EMOJI.get(key, DEFAULT_SIGNAL_EMOJI)
    if value is None:
        return f"{emoji} {base}"
    return f"{emoji} {base}: {float(value)}"


def write_signal_days(
    start_date: str, end_date: str, metric: str, value: Optional[float], note: str = ""
) -> List[dict]:
    """Writes one tagged all-day Calendar event per day in [start, end], the source of truth,
    and mirrors each into `daily_signals` (DESIGN_signal_authoring.md §2); a day already
    holding the metric is updated. `note` is the event's description and the row's `text`;
    with no note the row's `text` is the title. Returns the rows written; a day whose
    Calendar write failed is absent."""
    description = (note or "").strip() or None
    stored_text = description or signal_summary(metric, value)
    written: List[dict] = []
    for day in date_range(start_date, end_date):
        existing = runtime.db.get_daily_signals(day, day, metric=metric)
        existing_id = existing[0]["google_event_id"] if existing else None
        event_id = runtime.calendar_syncer.add_signal_event(
            day, metric, value, description, existing_id
        )
        if not event_id:
            continue
        runtime.db.upsert_daily_signal_by_event(event_id, day, metric, value, stored_text)
        written.extend(runtime.db.get_daily_signals(day, day, metric=metric))
    return written
