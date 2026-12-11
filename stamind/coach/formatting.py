import json
import os
from typing import Any, Callable, Dict, List, Optional, Tuple
from stamind.types import Workout, CompletedActivity
from stamind.analytics.load import activity_load, rpe_divergence
from stamind.analytics.pmc import PMC_TSB_LAG_NOTE, load_ratio
from stamind.sports import canonical_sport
from stamind.analytics.adherence import Performed
from stamind.clock import days_between, fmt_timestamp, local_day
from stamind.analytics import intensity
from stamind.plan_inputs import science_documents
from stamind.strength.prescription import body_of, brief_of, title_line


def mesocycle_text(mesocycle: Dict[str, Any]) -> str:
    """A mesocycle as every prompt that lists the plan writes it, with its deload when it has
    one (DESIGN_deload_weeks.md §4.2) and its strength aim when it has one
    (DESIGN_strength_season.md §4)."""
    line = (
        f"{mesocycle['name']} ({mesocycle['start_date']} to {mesocycle['end_date']}): "
        f"{mesocycle['focus']}"
    )
    if mesocycle.get('deload_start'):
        line += f" Deload {mesocycle['deload_start']} to {mesocycle['end_date']}."
    if mesocycle.get('strength_aim'):
        line += f" Strength {mesocycle['strength_aim']}s."
    return line


def _for_the_week_planner(workout: Workout) -> str:
    """A session's description as the week planner is shown it.

    A strength session whose kilograms the strength planner wrote is shown as its title and
    its brief and nothing below the seam, so the week planner never meets a kilogram and so
    never copies one into a revision (DESIGN_strength_tracking.md §9). A run, a ride or a
    swim with steps is shown as its title, its prose and its steps as JSON, never the
    printed watts (DESIGN_endurance_steps.md §5).
    """
    description = (workout.get('description') or '').strip()
    if workout.get('steps'):
        steps = json.dumps(workout['steps'], ensure_ascii=False)
        prose = body_of(description)
        return "\n".join(
            part for part in (title_line(description), prose, f"Steps: {steps}") if part
        )
    if not workout.get('prescribed_sets'):
        return description
    return brief_of(description)


def athlete_note_lines(workout: Workout, indent: str = "  ") -> List[str]:
    """What the athlete said about a session, one line per message, as every prompt that
    lists the session prints it (DESIGN_session_notes.md §4)."""
    return [
        f"{indent}The athlete said ({fmt_timestamp(note['sent_at'])}): "
        f"\"{' '.join(note['text'].split())}\""
        for note in workout.get('athlete_notes') or []
    ]


def _with_notes(block: str, workout: Workout) -> str:
    """A session's rendering with the athlete's words under it."""
    return "\n".join([block, *athlete_note_lines(workout)])


def _first_form(workout: Workout) -> str:
    """The load this session was first prescribed with, as the tag states it.

    Read off the lineage's first revision, which hydration already carries
    (DESIGN_plan_change_continuity.md §4.6). Empty when the numbers are not on record."""
    parts = []
    for field, label, suffix in (
        ("original_duration_minutes", "", "m"),
        ("original_rpe", "RPE ", ""),
        ("original_tss", "TSS ", ""),
    ):
        value = workout.get(field)
        if value is not None:
            parts.append(f"{label}{value}{suffix}")
    return ", ".join(parts)


def _easing_recency_tag(workout: Workout, eval_date: Optional[str]) -> str:
    """Tags an already-eased session with what it was first prescribed as, and how
    recently and how often it was eased.

    Gated on the derived tally, NOT on the kind of the latest change: under revisions the
    marker reflects the latest change, so an eased session a rollback copied forward reads
    `rollback`, and a kind gate would silence this tag in exactly the scenario the lineage
    exists to protect (DESIGN_workout_revisions.md §7).

    Both prompts read the same tag. It used to close with an instruction — "do not
    compound" for `adapt`, "do not silently restore it" for `generate` — because neither
    was shown the form the numbers were reduced FROM, so the rule had to be flat. The
    first form replaces it (DESIGN_plan_change_continuity.md §4.6)."""
    count = workout.get("adaptation_count") or 0
    if count < 1:
        return ""
    adapted_at = workout.get("adapted_at")
    if not adapted_at:
        return ""
    times = "once" if count == 1 else f"{count}x"
    when = ""
    if eval_date:
        try:
            days = days_between(local_day(adapted_at), eval_date)
            if days <= 0:
                when = ", most recently TODAY"
            elif days == 1:
                when = ", most recently YESTERDAY"
            else:
                when = f", most recently {days} days ago"
        except (ValueError, TypeError):
            when = ""
    first = _first_form(workout)
    opener = (
        f"first prescribed as {first} — eased {times}" if first
        else f"eased by a prior adaptation {times}"
    )
    tail = "" if first else " — current form is the reduced plan, not the original"
    return f" [{opener}{when}{tail}]"


def format_metrics_history(
    metrics: List[Dict[str, Any]], warmup_cutoff: Optional[str] = None
) -> str:
    """Formats metrics cache history to readable text for LLM prompts.

    One None-omission convention for the whole line: every field (RHR, HRV, Sleep,
    Stress, and the PMC triple CTL/ATL/TSB plus the ATL:CTL ratio) is emitted only when
    present, so a NULL value is silently dropped rather than crashing a `:.2f`/rendering
    `Nonebpm` (DESIGN_pmc_fitness_fatigue.md §5.1). The PMC lines are additionally
    suppressed for rows dated before `warmup_cutoff` (garmin.warmup_cutoff),
    where the EWMAs are still leading-edge warm-up artifacts (§3.3a) — the ratio rides
    inside that gate since it divides two of them. The TSB-lag footnote is appended once
    when any row showed TSB (it explains the TSB lag; a CTL/ATL-only history has no lag
    to explain)."""
    metrics_lines = []
    shown_tsb = False
    for m in metrics:
        fields = []
        if m.get('rhr') is not None:
            fields.append(f"RHR={m['rhr']}bpm")
        if m.get('hrv') is not None:
            fields.append(f"HRV={m['hrv']}ms")
        if m.get('sleep_score') is not None:
            fields.append(f"Sleep={m['sleep_score']}")
        if m.get('stress') is not None:
            fields.append(f"Stress={m['stress']}")
        in_warmup = bool(warmup_cutoff and m['date'] < warmup_cutoff)
        if not in_warmup:
            pmc_fields = [
                f"{label}={m[key]:.1f}"
                for label, key in (("CTL", "ctl"), ("ATL", "atl"), ("TSB", "tsb"))
                if m.get(key) is not None
            ]
            ratio = load_ratio(m.get('atl'), m.get('ctl'))
            if ratio is not None:
                pmc_fields.append(f"ATL:CTL={ratio:.2f}")
            if pmc_fields:
                fields.extend(pmc_fields)
                if m.get('tsb') is not None:
                    shown_tsb = True
        # An all-null row (pulled, but Garmin had nothing) still gets a line — marked
        # explicitly rather than left dangling as "- 2026-07-02: ".
        metrics_lines.append(
            f"- {m['date']}: " + (", ".join(fields) if fields else "(no data)")
        )
    out = "\n".join(metrics_lines)
    if shown_tsb:
        out += "\n" + PMC_TSB_LAG_NOTE
    return out


def format_daily_signals(daily_signals: List[Dict[str, Any]]) -> str:
    """Formats externally-logged daily signals (alcohol, poor sleep, etc.)
    to readable text for LLM prompts. One line per logged signal-day."""
    lines = []
    for c in daily_signals:
        line = f"- {c['date']}: {c['metric']}"
        if c.get('value') is not None:
            line += f"={c['value']:g}"
        if c.get('text'):
            line += f' — "{c["text"]}"'
        lines.append(line)
    return "\n".join(lines)


def format_completed_activities(completed_activities: List[CompletedActivity]) -> str:
    """Formats Garmin completed activities to readable text for LLM prompts."""
    completed_list = []
    for act in completed_activities:
        line = (
            f"- {act['date']} ({act['activity_type'].upper()}): "
            f"'{act['activity_name']}' | "
            f"Duration: {act['duration_sec']/60:.0f}m, Avg HR: {act['avg_hr']}, "
            f"Load: {activity_load(act):.1f}"
        )
        divergence = rpe_divergence(act)
        if divergence is not None:
            line += (
                f" (load taken from RPE {act.get('rpe')}: ~{divergence:.1f}x the "
                f"measured TSS {act.get('tss'):.0f} — meters under-counted, e.g. "
                "resistance load or hidden fatigue from heat, sleep, muscular damage)"
            )
        extras = []
        if act.get('bike_avg_watts') is not None:
            extras.append(f"Avg Power: {act['bike_avg_watts']}W")
        zone_parts = [
            f"Z{i}={act[f'zone{i}_sec'] // 60}m"
            for i in range(1, 6)
            if act.get(f'zone{i}_sec') is not None
        ]
        if zone_parts:
            extras.append(f"HR Zones: {', '.join(zone_parts)}")
        power_zone_parts = [
            f"PZ{i}={act[f'power_zone{i}_sec'] // 60}m"
            for i in range(1, 8)
            if act.get(f'power_zone{i}_sec') is not None
        ]
        if power_zone_parts:
            extras.append(f"Power Zones: {', '.join(power_zone_parts)}")
        if extras:
            line += " | " + ", ".join(extras)
        completed_list.append(line)
    return "\n".join(completed_list)


def _planned_summary(
    w: Workout, eval_date: Optional[str], markers: str = "",
) -> str:
    """What both planned-workout renderings share: identity, load, why it was last
    changed, and the intensity target under it.

    `markers` are the caller's own bracketed tags, spliced between the load and the
    already-eased tag; :func:`format_planned_workouts_detailed` appends the description
    below what this returns.
    """
    line = (
        f"- {w['date']} ({w['sport_type'].upper()}): {w['title']} | "
        f"Expected duration: {w.get('duration_minutes')}m, "
        f"RPE: {w.get('rpe')}, TSS: {w.get('tss')}"
        f"{markers}"
    )
    line += _easing_recency_tag(w, eval_date)
    mod_reason = w.get('modification_reason')
    if mod_reason:
        line += f" — {mod_reason}"
    # The stated intensity target (DESIGN_intensity_distribution.md §9.8) — duration and
    # TSS fold intensity away, and both prompts are asked to weigh a session against the
    # mesocycle's hard/easy split (DESIGN_workout_revisions.md §7.1).
    target = intensity.format_planned_zones(w)
    if target:
        line += f"\n  {target}"
    return line


def _described(
    workouts: List[Workout], eval_date: Optional[str], markers: Callable[[Workout], str],
) -> str:
    """Each session's summary with its tags from `markers`, then its full description."""
    sections = []
    for w in workouts:
        header = _planned_summary(w, eval_date, markers(w))
        desc = _for_the_week_planner(w)
        if not desc:
            sections.append(_with_notes(header, w))
            continue
        indented = "\n".join("    " + ln for ln in desc.splitlines())
        sections.append(_with_notes(f"{header}\n  Full description:\n{indented}", w))
    return "\n\n".join(sections)


def _standing_markers(w: Workout) -> str:
    """The tags a standing session carries into the generate prompt (§4.6). Each says
    what kind of commitment the session is, so the model sees it once rather than in a
    section of its own."""
    markers = ""
    if w.get('benchmark_type'):
        markers += f" [BENCHMARK: {w['benchmark_type']}]"
    if canonical_sport(w.get('sport_type', '')) == canonical_sport('rest'):
        markers += " [REST DAY]"
    return markers


def format_standing_workouts(
    standing: List[Workout], eval_date: Optional[str] = None,
) -> str:
    """The SESSIONS ALREADY STANDING section of the generate prompt
    (DESIGN_plan_change_continuity.md §4.6), and its RECENT SESSIONS THE ATHLETE SPOKE ABOUT
    (DESIGN_session_notes.md §4).

    Each session also carries its full description, so a revision can be minimal rather
    than re-invented."""
    return _described(standing, eval_date, _standing_markers)


def format_neighbour_workouts(
    neighbours: List[Workout], eval_date: Optional[str] = None,
) -> str:
    """The SESSIONS JUST OUTSIDE THE SPAN section of the generate prompt: one summary per
    session and no description, since the week planner only counts them
    (DESIGN_mesocycle_boundary.md §7)."""
    return "\n".join(_with_notes(_planned_summary(w, eval_date), w) for w in neighbours)


def _performed_marker(p: Performed) -> str:
    """The done/partial tag for a session that matched an activity. A partial says what
    was actually performed rather than claiming the session happened — a 10-minute
    warm-up against a 65-minute lift is not a completed session (ARCHITECTURE.md §15)."""
    if p.status == "done":
        return " [COMPLETED — locked history, not adaptable]"
    # Neutral wording: a partial is as often an overshoot as a shortfall, and the planned
    # numbers already sit on the line above, so the tag states only what was performed.
    if p.locked:
        return (
            f" [PARTIAL — actually performed: {p.duration_min:.0f}m, load {p.load:.1f}"
            " — locked history, not adaptable]"
        )
    return (
        f" [PARTIAL — performed so far today: {p.duration_min:.0f}m, load {p.load:.1f};"
        " this is TODAY, so it is not yet history — salvage what remains of it, move the"
        " exposure, or write the day off — never restate it as done]"
    )


def _adapt_markers(w: Workout, performed: Dict[Tuple[str, str], Performed]) -> str:
    """The tags a planned session carries into the adapt prompt."""
    markers = ""
    p = performed.get((w['date'], canonical_sport(w['sport_type'])))
    if p is not None:
        markers += _performed_marker(p)
    # A benchmark (fitness test) must be rescheduled intact, never softened — see the
    # adapt prompt's PROTECTING A BENCHMARK rule (DESIGN_benchmark_workouts.md §4.2).
    if w.get('benchmark_type'):
        markers += (
            f" [BENCHMARK: {w['benchmark_type']} — if changed at all, move intact; "
            "never dilute]"
        )
    return markers


def format_planned_workouts_detailed(
    planned_workouts: List[Workout],
    performed: Optional[Dict[Tuple[str, str], Performed]] = None,
    eval_date: Optional[str] = None,
) -> str:
    """Like `format_standing_workouts` but includes each session's full description.

    Used by the adaptation prompt so the model can preserve interval structure,
    heart-rate zones, and rest/recovery durations it is not deliberately changing.
    The one-line summary alone omits these details, so adaptations otherwise lose
    them (the model reconstructs the session from title + duration + RPE + TSS).

    `performed` maps `(date, canonical_sport)` to what the session actually got
    (`adherence.performed_sessions`), so the model has the authoritative verdict instead
    of re-pairing the plan against the completed-activity list itself. A full session is
    tagged "[COMPLETED — locked history, not adaptable]"; one only partly performed says
    so and reports what was actually done, and on the evaluation date stays adaptable.

    Sessions a prior `workout adapt` already eased are tagged with what they were first
    prescribed as and how recently and how many times they were eased (relative to
    `eval_date`), so a re-run does not stack a second reduction on a session whose current
    form is already the reduced plan.
    """
    performed = performed or {}
    return _described(planned_workouts, eval_date, lambda w: _adapt_markers(w, performed))


def format_removed_workouts(removed_workouts: List[Workout]) -> str:
    """Formats workouts the athlete deliberately removed, for the adaptation prompt."""
    lines = []
    for w in removed_workouts:
        line = (
            f"- {w['date']} ({w['sport_type'].upper()}): {w['title']} | "
            f"Expected duration: {w.get('duration_minutes')}m, "
            f"RPE: {w.get('rpe')}, TSS: {w.get('tss')}"
        )
        reason = w.get('removed_reason')
        if reason:
            line += f" — reason: {reason}"
        lines.append(line)
    return "\n".join(lines)


def format_baseline(baseline: Optional[Dict[str, Any]]) -> str:
    """Formats the rolling baseline to readable text for LLM prompts."""
    if not baseline:
        return "No baseline data available."
    lines = []
    for label, key in (("Resting HR", "rhr"), ("HRV", "hrv"), ("Sleep Score", "sleep")):
        mean = baseline[f"{key}_baseline_mean"]
        if mean is None:
            lines.append(f"{label}: no baseline (too few readings)")
            continue
        std = baseline[f"{key}_baseline_std"]
        lines.append(f"{label}: Mean = {mean:.1f}, StdDev = {std:.2f}")
    return "\n".join(lines)


def preferences_text(profile: Optional[Dict[str, Any]]) -> str:
    """The profile's `preferences` as every prompt prints them: the block of prose, or a
    list joined by commas, and "" when the profile has none (DESIGN_plan_staleness.md §11)."""
    preferences = (profile or {}).get("preferences")
    if not preferences:
        return ""
    if isinstance(preferences, list):
        return ', '.join(preferences)
    return str(preferences)


def chronic_injuries_text(profile: Optional[Dict[str, Any]]) -> str:
    """The profile's `chronic_injuries` as every prompt prints them: the block of prose,
    or a list joined by commas, and "" when the profile has none."""
    injuries = (profile or {}).get("chronic_injuries")
    if not injuries:
        return ""
    if isinstance(injuries, list):
        return ", ".join(str(item) for item in injuries)
    return str(injuries)


BANNER_RULE = "=" * 80
SCIENCE_DIR = os.path.join(os.path.dirname(__file__), "science")


def science_section(s_dir: str, title: str, provenance: str) -> str:
    """One bannered section of quoted science documents, or "" when the directory holds none.

    The banner is the prompt's third marker (DESIGN_prompt_structure.md §3): everything
    inside it is verbatim source, so its own `#` headings are the document's and not the
    prompt's — which is why the frame never uses one.
    """
    docs = [
        f"--- {filename} ---\n{text}"
        for filename, text in science_documents(s_dir).items()
    ]
    if not docs:
        return ""
    return "\n".join([
        BANNER_RULE, f"START OF {title}", BANNER_RULE,
        provenance,
        "",
        "\n\n".join(docs),
        BANNER_RULE, f"END OF {title}", BANNER_RULE,
    ])


def _load_science_guidelines(app_science_dir: str, science_dir: str) -> str:
    """The sports-science reference documents, one banner per source.

    Split so the coach can tell whose material it is reading (§3): the app's own guidelines
    and the athlete's are different kinds of authority, and concatenating them under one
    banner hid that. Returns "" when neither directory has documents, so no caller emits an
    empty banner.
    """
    sections = [
        science_section(
            app_science_dir,
            "STAMIND SPORTS SCIENCE GUIDELINES",
            "Stamind's own reference material, shipped with the app. It defines how to\n"
            "measure training and what the terms mean; the athlete's documents below decide\n"
            "what to prescribe. Where the two disagree, these yield — except for the rules\n"
            "each document marks as a floor, which never yield.",
        ),
        science_section(
            science_dir,
            "ATHLETE-PROVIDED SPORTS SCIENCE GUIDELINES",
            "Reference material the athlete supplied themselves — the training philosophy\n"
            "and sources they want their coaching drawn from. These govern what is\n"
            "prescribed: volumes, durations, session counts, mesocycle order, taper depth.",
        ),
    ]
    return "\n\n".join(b for b in sections if b)
