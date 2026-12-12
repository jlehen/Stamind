"""What a prompt is told about the training already behind the athlete, all read-only.

The last fifteen days as totals; where CTL, ATL and TSB stand, with the caveat for a series
too young to read (DESIGN_pmc_fitness_fatigue.md §5.2); the planned-versus-actual review of
past mesocycles that `plan generate` opens with (DESIGN_backward_evaluation.md §6); and the
cached reconstructions of the training before Stamind. The mesocycle under way is
`mesocycle_context.py`.
"""
import textwrap
from typing import Any, Dict, List, Optional, Tuple

from stamind.config import config
from stamind import cycle_records, garmin
from stamind.analytics import zone_tables
from stamind.analytics.mesocycle_report import mesocycle_report
from stamind.analytics.pmc import PMC_TSB_LAG_NOTE, load_ratio, pmc_data_caveat, pmc_ramp
from stamind.analytics.written_week import graded_workouts
from stamind.clock import shift
from stamind.db.objectives import ARCHIVED
from stamind.db.retrospectives import MESOCYCLE, PLAN
from stamind.plan_versions import plan_lineage
from stamind.sports import canonical_sport
from stamind.text import wrap_text


class HistoryContextMixin:
    def _get_recent_history_summary(self, today_str: str) -> str:
        """Retrieves and constructs a summary of the past 15 days of workouts/metrics."""
        start_date_str = shift(today_str, -14)

        metrics = self._db.get_metrics_cache(
            start_date=start_date_str, end_date=today_str
        )
        completed_activities = self._db.get_completed_activities(
            start_date=start_date_str, end_date=today_str
        )

        lines = []

        # 1. Activities summary
        if completed_activities:
            sport_durations: Dict[str, float] = {}
            sport_counts: Dict[str, int] = {}
            for act in completed_activities:
                # The canonical sport, as every other surface counts it: road and indoor
                # cycling are one sport, so the prompt cannot read them as two
                # (stamind/sports.py).
                sport = canonical_sport(act.get('activity_type') or 'unknown')
                dur_min = act.get('duration_sec', 0.0) / 60.0
                sport_durations[sport] = sport_durations.get(sport, 0.0) + dur_min
                sport_counts[sport] = sport_counts.get(sport, 0) + 1

            lines.append("Completed Activities (Past 15 days):")
            total_duration_hours = 0.0
            for sport, count in sport_counts.items():
                dur_hours = sport_durations[sport] / 60.0
                total_duration_hours += dur_hours
                lines.append(
                    f"  - {sport}: {count} activit{'ies' if count != 1 else 'y'}, "
                    f"total duration {dur_hours:.1f} hours"
                )

            weekly_avg_hours = (total_duration_hours / 15.0) * 7.0
            lines.append(
                f"  - Total training volume: {total_duration_hours:.1f} hours "
                f"(~{weekly_avg_hours:.1f} hours/week)"
            )
        else:
            lines.append("Completed Activities (Past 15 days):\n  - No completed activities found.")

        # 2. Metrics summary
        if metrics:
            rhrs = [m['rhr'] for m in metrics if m.get('rhr') is not None]
            hrvs = [m['hrv'] for m in metrics if m.get('hrv') is not None]
            sleeps = [m['sleep_score'] for m in metrics if m.get('sleep_score') is not None]

            lines.append("Physiological Metrics (15-day average):")
            if rhrs:
                lines.append(f"  - Resting Heart Rate: {sum(rhrs)/len(rhrs):.1f} bpm")
            if hrvs:
                lines.append(f"  - Heart Rate Variability (HRV): {sum(hrvs)/len(hrvs):.1f} ms")
            if sleeps:
                lines.append(f"  - Sleep Score: {sum(sleeps)/len(sleeps):.1f}/100")
            # PMC (CTL/ATL/TSB) + the single ramp line, so the strategy/plan prompt can
            # reason about current freshness and a sustainable build rate against the
            # science directives (DESIGN_pmc_fitness_fatigue.md §5.2).
            for pmc_line in self._pmc_summary_lines(metrics, today_str):
                lines.append("  " + pmc_line)
        else:
            lines.append("Physiological Metrics (Past 15 days):\n  - No metrics found.")

        return "\n".join(lines)

    # ------------------------------------------------------------------ PMC helpers
    def _pmc_summary_lines(
        self, metrics: List[Dict[str, Any]], as_of: str
    ) -> List[str]:
        """The PMC lines for the data summary (strategy/plan prompt): the latest
        Fitness/Fatigue line, the single CTL ramp line, the §3.3(b) still-warming-up flag,
        and the TSB-lag footnote — each omitted when it has nothing to say. Order: values,
        then trust/caveat."""
        out: List[str] = []
        # History start (and the cutoff/caveat derived from it) is read ONCE here and
        # passed down — no helper below re-derives it.
        start = garmin.pmc_history_start(dbh=self._db)
        cutoff = garmin.warmup_cutoff(self._db, start)
        latest = self._pmc_latest_line(metrics, cutoff)
        if latest:
            out.append(latest)
        ramp = self._pmc_ramp_line(cutoff)
        if ramp:
            out.append(ramp)
        caveat = self._pmc_caveat_line(pmc_data_caveat(start, as_of))
        if caveat:
            out.append(caveat)
        # The footnote explains the TSB lag, so only a line actually showing TSB needs it.
        if latest and "TSB" in latest:
            out.append(PMC_TSB_LAG_NOTE)
        return out

    def _pmc_latest_line(
        self, metrics: List[Dict[str, Any]], warmup_cutoff: Optional[str]
    ) -> Optional[str]:
        """'- Fitness/Fatigue (PMC): CTL .. ATL .. TSB .. ATL:CTL ..' from the latest
        past-warm-up row carrying PMC values, or None."""
        for m in reversed(metrics):
            if warmup_cutoff and m['date'] < warmup_cutoff:
                continue
            ctl, atl, tsb = m.get('ctl'), m.get('atl'), m.get('tsb')
            if ctl is None and atl is None and tsb is None:
                continue
            parts = []
            if ctl is not None:
                parts.append(f"CTL {ctl:.1f} (fitness)")
            if atl is not None:
                parts.append(f"ATL {atl:.1f} (fatigue)")
            if tsb is not None:
                parts.append(f"TSB {tsb:.1f} (form)")
            ratio = load_ratio(atl, ctl)
            if ratio is not None:
                parts.append(f"ATL:CTL {ratio:.2f} (relative overload)")
            return "- Fitness/Fatigue (PMC): " + ", ".join(parts)
        return None

    def _pmc_ramp_line(self, cutoff: Optional[str]) -> Optional[str]:
        """The single '- CTL ramp rate: +4.2/week (last 7 days)' line, computed from the
        FULL stored CTL series (never a short prompt window, so a small window can't drop
        it — §3.1/§5.2). None inside the warm-up window, at a <7-day span edge, or when
        the -7d baseline itself lands in the warm-up zone (pmc_ramp's straddle guard)."""
        all_metrics = self._db.get_metrics_cache()
        ctl_by_date = {m['date']: m.get('ctl') for m in all_metrics}
        latest = None
        for m in all_metrics:
            if m.get('ctl') is None:
                continue
            if cutoff and m['date'] < cutoff:
                continue
            latest = m['date']
        if latest is None:
            return None
        ramp = pmc_ramp(ctl_by_date, latest, warmup_cutoff=cutoff)
        if ramp is None:
            return None
        return f"- CTL ramp rate: {ramp:+.1f}/week (last 7 days)"

    def _pmc_caveat_line(self, cav: Optional[Dict[str, Any]]) -> Optional[str]:
        """The "still warming up" line for a `pmc_data_caveat` dict, None without one
        (DESIGN_pmc_fitness_fatigue.md §3.3b). With fewer days of history than the CTL window,
        the line says the values are suppressed. Otherwise it is a caveat on the values."""
        if not cav:
            return None
        ctl_days = config.pmc_ctl_days
        if cav["n_days"] < ctl_days:
            return (
                f"- PMC (CTL/ATL/TSB): suppressed — only {cav['n_days']} days of "
                f"history; values are leading-edge warm-up artifacts for the first "
                f"{ctl_days} days."
            )
        return (
            f"- PMC data caveat: CTL is based on {cav['n_days']} days of history "
            f"(a {ctl_days}-day average needs months to settle). If the athlete "
            f"trained regularly before {cav['history_start']}, true fitness is higher "
            f"than shown and low TSB / high ramp are partly warm-up artifacts; if "
            f"they did not, the low values are real."
        )

    def _pmc_prompt_context(
        self, as_of: Optional[str] = None
    ) -> Tuple[Optional[str], Optional[str]]:
        """(warmup_cutoff, extra_lines) for the generate/adapt metrics section: the single
        ramp line and the still-warming-up flag — a single line each beside the per-day
        mesocycle, never repeated per day (§5.2). History start is read ONCE and passed down."""
        start = garmin.pmc_history_start(dbh=self._db)
        cutoff = garmin.warmup_cutoff(self._db, start)
        lines: List[str] = []
        ramp = self._pmc_ramp_line(cutoff)
        if ramp:
            lines.append(ramp)
        caveat = self._pmc_caveat_line(pmc_data_caveat(start, as_of))
        if caveat:
            lines.append(caveat)
        return cutoff, ("\n".join(lines) if lines else None)

    def _mesocycle_reviews(
        self, macros: List[Optional[Dict[str, Any]]], today_str: str,
        width: int = zone_tables.PROMPT_WIDTH,
    ) -> List[str]:
        """The strategy prompt's mesocycles behind the athlete, oldest first under one line per goal
        (DESIGN_cycle_retrospective.md §7): finished ones from their records, the most recent in
        full detail too, and the ones under way from `macros` in full detail. A mesocycle shown
        in full is compared with the one before it in this list, across goals
        (DESIGN_intensity_distribution.md §4.1)."""
        finished = [
            {**record, 'focus': record['intent']}
            for record in self._db.get_retrospectives(level=MESOCYCLE)
        ]
        goal_of = {m['id']: m['objective_id'] for m in macros if m}
        under_way = [
            {**m, 'objective_id': goal_of[m['macrocycle_id']]}
            for m in plan_lineage(self._db, macros)
            if m['start_date'] <= today_str <= m['end_date']
        ]
        timeline = finished + under_way
        stood_for = {
            record['id']
            for plan in self._written_plan_records()
            for record in cycle_records.covered(self._db, plan)
        }
        goals = {g['id']: g for g in self._db.get_objectives()}
        benchmarks = self._db.get_benchmark_results()
        reports: List[str] = []
        goal_id = None
        for i, meso in enumerate(timeline):
            written = meso.get('body') is not None
            latest = bool(finished) and meso is finished[-1]
            if written and not latest and meso['id'] in stood_for:
                continue
            parts = []
            if not written or latest:
                parts.append(self._mesocycle_review(
                    meso, today_str, timeline[i - 1] if i else None, benchmarks, width
                ))
            if written and latest:
                parts.append("    The record written when it ended:")
                parts.append(self._indented_record(meso, "      ", width))
            elif written:
                parts.append(self._indented_record(meso, "  ", width))
            parts = [part for part in parts if part]
            if not parts:
                continue
            if meso['objective_id'] != goal_id:
                goal_id = meso['objective_id']
                reports.append(self._goal_line(goals[goal_id]))
            reports.extend(parts)
        return reports

    def _written_plan_records(self) -> List[Dict[str, Any]]:
        """The records of plans that have their lines, for every goal, oldest first."""
        return [
            record for record in self._db.get_retrospectives(level=PLAN)
            if record['body'] is not None
        ]

    def _plan_retrospectives_text(self) -> Optional[str]:
        """The records of past plans as the strategy prompt prints them, with no limit on
        their number (DESIGN_cycle_retrospective.md §7)."""
        records = self._written_plan_records()
        return "\n\n".join(cycle_records.record_text(r) for r in records) or None

    @staticmethod
    def _indented_record(record: Dict[str, Any], indent: str, width: int) -> str:
        return textwrap.indent(
            cycle_records.record_text(record, width - len(indent)), indent
        )

    @staticmethod
    def _goal_line(goal: Dict[str, Any]) -> str:
        """The line that names the goal the mesocycles under it were trained toward."""
        called_off = ", called off" if goal.get('status') == ARCHIVED else ""
        return f"Toward \"{goal['title']}\" (goal dated {goal['target_date']}{called_off}):"

    def _mesocycle_review(
        self, meso: Dict[str, Any], today_str: str,
        previous: Optional[Dict[str, Any]] = None,
        benchmarks: Optional[List[Dict[str, Any]]] = None,
        width: int = zone_tables.PROMPT_WIDTH,
    ) -> Optional[str]:
        """One mesocycle in full detail: its intensity report, then each week's planned
        load beside the load produced. None when it has not started. The retrospective
        writer reads the same text (DESIGN_cycle_retrospective.md §5). An ended week is
        planned from its written week (DESIGN_week_as_written.md §4)."""
        text = mesocycle_report(
            meso, today_str, self._db.get_completed_activities,
            previous=previous, benchmarks=benchmarks,
            fetch_workouts=lambda start, end: graded_workouts(self._db, start, end, today_str),
            width=width,
        )
        if not text:
            return None
        # Elapsed part only: a finished mesocycle ends where it ended, the current one at
        # today. Both sides of every week line are cut to the same span.
        elapsed_end = min(today_str, meso['end_date'])
        weeks = self._mesocycle_week_lines(
            meso, today_str, elapsed_end,
            graded_workouts(self._db, meso['start_date'], elapsed_end, today_str),
            indent="      ",
        )
        if weeks:
            text += "\n    Weekly load (what the plan asked -> what was produced)\n"
            text += "\n".join(weeks)
        return text

    def _build_prior_training_context(
        self, prior_macros: List[Optional[Dict[str, Any]]], today_str: str,
        width: int = zone_tables.PROMPT_WIDTH,
    ) -> Optional[str]:
        """The planned-versus-actual review for the strategy prompt, or None when there is nothing
        to report (DESIGN_backward_evaluation.md §6). Writes nothing.

        The mesocycles behind the athlete (`_mesocycle_reviews`): one shown in full has its
        planned focus beside its volume, its load, its time in zone against the mesocycle before
        and against the plan (DESIGN_intensity_distribution.md §4.1, §9, §9.2a), and each week's
        planned load beside the load produced. The cached reconstructions follow
        (DESIGN_backward_evaluation.md §10.2).
        """
        sections: List[str] = []

        # The whole review is pre-wrapped here, not at print time: the zone tables are
        # column-aligned and re-wrapping shreds them (DESIGN_intensity_distribution.md §6).
        # `width` defaults to the model's prompt width; callers rendering this for a
        # narrower surface (e.g. Telegram) pass their own to keep the tables intact there.

        # The current plan's mesocycle under way joins the prior plans': drift diagnosed only
        # one macrocycle late is history (gap 2 of DESIGN_intensity_distribution.md §3).
        reports = self._mesocycle_reviews(
            [*prior_macros, self._db.get_governing_macrocycle()], today_str, width=width,
        )
        if reports:
            sections.append(
                wrap_text(
                    "PLANNED vs ACTUAL (elapsed mesocycles — judge whether each mesocycle's intent "
                    "materialized). The mesocycle that finished most recently and the one "
                    "under way are shown in full: the planned focus beside what the "
                    "athlete's activities ACTUALLY measured, per sport and per zone, as a "
                    "per-week rate over the mesocycle's completed weeks, plus the change "
                    "against the mesocycle before it. Read the delta as the intensity-creep "
                    "check: weekly TSS can hold flat while easy volume quietly gives way "
                    "to tempo.\n"
                    "Two more comparisons decide WHOSE problem a divergence is. Against "
                    "'What the plan PRESCRIBED', a mesocycle that measures off its focus but "
                    "tracks its prescription was MIS-DESIGNED — reshape the mesocycles still "
                    "ahead; one that diverges from the prescription was mis-executed, "
                    "which the daily adaptation owns, so do not reward it by planning "
                    "the easier mesocycle it drifted toward. Against the weekly load lines, "
                    "a mesocycle whose weeks came in far under what was asked was not the "
                    "mesocycle that was planned: build the next one from the load the athlete "
                    "actually produced, not from the load they were prescribed.\n"
                    "An earlier mesocycle is given as a short record: its name, its dates and "
                    "how it ended, one line of totals, then For / Happened / Came out. That "
                    "record was written once, when the mesocycle ended, and is not rebuilt "
                    "here. A quoted \"Athlete:\" line is the athlete's own answer to \"how did "
                    "it go?\".", width
                )
                + "\n" + "\n".join(reports)
            )

        for cached in self._cached_reconstructions():
            recon_lines = self._reconstruction_lines(cached["reconstruction"])
            if not recon_lines:
                continue
            window = ""
            if cached.get("window_start") and cached.get("window_end"):
                window = f" ({cached['window_start']}..{cached['window_end']})"
            sections.append(wrap_text(
                f"INFERRED FROM PAST TRAINING{window} — {cached['label']}:\n"
                + "\n".join(recon_lines), width
            ))

        return "\n\n".join(sections) if sections else None

    def _cached_reconstructions(self) -> List[Dict[str, Any]]:
        """The cached analyses the strategy prompt replays, oldest window first, each with a
        `label`: `data bootstrap`'s, then `data reflect`'s latest when it begins past bootstrap's
        window (DESIGN_backward_evaluation.md §10.2). The staleness warning reads the same rows,
        so it never names a window the prompt did not read."""
        out: List[Dict[str, Any]] = []
        long_row = self._db.get_analysis_cache("long")
        long_end = (long_row or {}).get("window_end") or ""
        if long_row and long_row.get("reconstruction"):
            out.append({**long_row, "label": "full history reconstruction"})
        short_row = self._db.get_analysis_cache("short")
        short_start = (short_row or {}).get("window_start") or ""
        # Replay reflect only where it covers ground bootstrap never saw. Gating on its
        # START (not its end) rejects a window that merely reaches further while re-reading
        # weeks bootstrap already read — two accounts of one body of evidence (§10.2).
        if short_row and short_row.get("reconstruction") and short_start > long_end:
            out.append({**short_row, "label": "most recent reflection"})
        return out

    @staticmethod
    def _reconstruction_lines(recon: Dict[str, Any]) -> List[str]:
        """One cached reconstruction as prompt lines: its summary, the inferred macrocycle and
        mesocycles, and the physiological insights (DESIGN_backward_evaluation.md §10)."""
        lines: List[str] = []
        if recon.get("macrocycle_summary"):
            lines.append(f"Summary: {recon['macrocycle_summary']}")
        im = recon.get("inferred_macrocycle") or {}
        if im.get("overall_focus"):
            span = ""
            if im.get("start_date") and im.get("end_date"):
                span = f" ({im['start_date']}..{im['end_date']})"
            lines.append(f"Reconstructed macrocycle focus{span}: {im['overall_focus']}")
        for meso in (recon.get("inferred_mesocycles") or []):
            name = meso.get("name", "Phase")
            m_span = ""
            if meso.get("start_date") and meso.get("end_date"):
                m_span = f" ({meso['start_date']}..{meso['end_date']})"
            detail = []
            if meso.get("focus_detected"):
                detail.append(f"focus \"{meso['focus_detected']}\"")
            if meso.get("average_weekly_tss") is not None:
                detail.append(f"~{float(meso['average_weekly_tss']):.0f} TSS/wk")
            if meso.get("estimated_consistency"):
                detail.append(f"{meso['estimated_consistency']} consistency")
            detail_txt = f": {', '.join(detail)}" if detail else ""
            lines.append(f"- {name}{m_span}{detail_txt}")
        for ins in (recon.get("physiological_insights") or []):
            lines.append(f"- {ins}")
        return lines
