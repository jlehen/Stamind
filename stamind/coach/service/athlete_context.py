"""What the coach knows before it is asked anything in particular.

The threshold anchors in force, the profile they overlay, the science documents, the
plan's strategy and mesocycle text and the learnings, which `_coach_context` gathers into
one `CoachContext`. Also what happens to a learning a call proposes, and the three nudges
that fire when the coach works without something it should have.
"""
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple, Dict

from stamind import learning_doubts, runtime
from stamind.clock import days_between, local_day
from stamind.config import config
from stamind.types import Objective
from stamind.text import cmd
from stamind.output import notice
import stamind.coach.formatting as _formatting
from stamind.coach.formatting import mesocycle_text


@dataclass(frozen=True)
class CoachContext:
    """The seven shared inputs, as one value so no call site can omit one. Per-command inputs
    (the target date, the note, the window) stay arguments."""
    objectives: List[Dict[str, Any]]
    constraints: List[Dict[str, Any]]
    guidelines: str
    profile: Optional[Dict[str, Any]]
    strategy: str
    meso_text: str
    learnings: str


# What the strategy and mesocycle sections say when no plan governs the window. The
# prompt still gets both sections, so the model is told there is nothing rather than
# left to infer it from an absence (DESIGN_mesocycle_progress.md §2).
NO_STRATEGY = (
    "Not established yet. Establish an endurance-focused training strategy based on goals."
)
NO_MESOCYCLES = "  - Not established yet."


class AthleteContextMixin:
    def effective_thresholds(self) -> Dict[str, float]:
        """The athlete's threshold anchors now: `max_hr` from config, overlaid with the latest
        logbook row per kind; every prompt and the staleness check read them
        (DESIGN_benchmark_workouts.md §3.3)."""
        thresholds: Dict[str, float] = {}
        max_hr = config.user_profile.get('max_hr')
        if max_hr is not None:
            thresholds['max_hr'] = float(max_hr)
        thresholds.update(self._db.latest_thresholds())
        return thresholds

    def _effective_profile(self) -> Dict[str, Any]:
        """`config.user_profile` with `effective_thresholds()` overlaid
        (DESIGN_benchmark_workouts.md §3.3)."""
        return {**config.user_profile, **self.effective_thresholds()}

    def _load_science_guidelines(self) -> str:
        return _formatting._load_science_guidelines(
            _formatting.SCIENCE_DIR, runtime.config.science_dir
        )

    def _coach_context(
        self,
        constraints: List[Dict[str, Any]],
        objectives: Optional[List[Objective]] = None,
        objective_id: Optional[int] = None,
        mesocycles: Optional[List[Dict[str, Any]]] = None,
    ) -> CoachContext:
        """The shared inputs every prompt builder needs, as one `CoachContext`.

        `constraints` is the caller's, since each command reads its own window. `mesocycles`,
        when given, supplies the strategy text from the mesocycles governing the window rather
        than from a goal's plan (DESIGN_cli_selectors.md §8).
        """
        if objectives is None:
            objectives = self._db.upcoming_objectives()
        strategy, meso_text = (
            self.strategy_text_for_mesocycles(mesocycles) if mesocycles is not None
            else self._get_active_strategy_and_meso_text(
                objectives, objective_id=objective_id
            )
        )
        return CoachContext(
            objectives=objectives,
            constraints=constraints,
            guidelines=self._load_science_guidelines(),
            profile=self._effective_profile(),
            strategy=strategy,
            meso_text=meso_text,
            learnings=self._get_learnings_text(),
        )

    def _get_active_strategy_and_meso_text(
        self, objectives: List[Objective], objective_id: Optional[int] = None
    ) -> Tuple[str, str]:
        strategy = None
        meso_text = ""

        next_goal = self._db.get_active_objective(objective_id)
        if not next_goal and objective_id is not None:
            next_goal = self._db.get_objective(objective_id)

        if next_goal and next_goal['id'] is not None:
            macrocycle = self._db.get_macrocycle_for_objective(next_goal['id'])
            if macrocycle:
                strategy = macrocycle['strategy']
                mesocycles = self._db.get_mesocycles_for_macrocycle(macrocycle['id'])
                for m in mesocycles:
                    meso_text += f"  - {mesocycle_text(m)}\n"
        if not strategy:
            strategy = NO_STRATEGY
            meso_text = NO_MESOCYCLES
        return strategy, meso_text

    def strategy_text_for_mesocycles(self, mesocycles: List[Dict[str, Any]]) -> Tuple[str, str]:
        """`(strategy, meso_text)` for a window's governing mesocycles. Each plan's mesocycles are
        listed in full, the covered ones marked: how a mesocycle is written depends on what
        follows it."""
        macro_ids: List[int] = []
        for b in mesocycles:
            if b['macrocycle_id'] not in macro_ids:
                macro_ids.append(b['macrocycle_id'])
        if not macro_ids:
            return NO_STRATEGY, NO_MESOCYCLES

        covered = {b['id'] for b in mesocycles}
        multi = len(macro_ids) > 1
        strategy_parts: List[str] = []
        meso_parts: List[str] = []
        for macro_id in macro_ids:
            macro = self._db.get_macrocycle(macro_id)
            if not macro:
                continue
            goal = self._db.get_objective(macro.get('objective_id'))
            label = (
                f"{goal['title']} ({goal['target_date']})" if goal else f"plan {macro_id}"
            )
            strategy_parts.append(
                f"For {label}:\n{macro['strategy']}" if multi else macro['strategy']
            )
            if multi:
                meso_parts.append(f"  Toward {label}:")
            for m in self._db.get_mesocycles_for_macrocycle(macro_id):
                mark = ">" if m['id'] in covered else "-"
                meso_parts.append(f"  {mark} {mesocycle_text(m)}")
        # "this window", not "this generation window": callers that pass `mesocycles=`
        # reach this same assembler and generate nothing.
        meso_parts.append(
            "  ('>' marks the mesocycles this window falls in; '-' mesocycles are "
            "context, outside it.)"
        )
        return "\n\n".join(strategy_parts), "\n".join(meso_parts) + "\n"

    def _get_learnings_text(self) -> str:
        """Renders active athlete observations as tagged lines for prompts. Each line is
        `[id|sports|confidence] text`. Dormant (decayed) and archived observations are
        omitted, so stale notes stop influencing planning until reaffirmed or restored."""
        learnings = [
            l for l in self._db.get_learnings()
            if not l.get("dormant") and not l.get("archived")
        ]
        if not learnings:
            return (
                "No observations yet. Over time, observe the athlete's responses to "
                "training volume and intensity."
            )
        return "\n".join(
            f"  [{l['id']}|{l.get('sports') or 'general'}|"
            f"{l.get('confidence') or 'tentative'}] {l['text']}"
            for l in learnings
        )

    def _apply_learning_updates(
        self, data: Dict[str, Any], available_weeks: List[str], source: str
    ) -> Dict[str, int]:
        """Applies the reply's evidence-cited learning deltas and returns the tally
        (DESIGN_evidence_based_confidence.md §6). `available_weeks` are the Mondays analysed, a
        week cited outside them dropped; `source` tags the evidence rows. Prints a notice when
        deltas were skipped (DESIGN_backward_evaluation.md §13)."""
        tally = self._db.apply_learning_deltas(
            data.get("learning_updates") or [],
            available_weeks=available_weeks,
            source=source,
        )
        if tally["skipped"]:
            noun = "update" if tally["skipped"] == 1 else "updates"
            notice(
                f"{tally['skipped']} coach-learning {noun} came back in a shape this app "
                f"cannot read and {'was' if tally['skipped'] == 1 else 'were'} discarded "
                f"({tally['applied']} applied). The full response is in the LLM exchange "
                "log; re-running with " + cmd("--force") + " asks the model again.",
            )
        return tally

    def _review_learning_proposals(self) -> None:
        """Ends every reflect and bootstrap: the staleness steps apply, then each pending
        demotion becomes a queued question, or is applied when the questions are switched off
        (DESIGN_learning_doubt_nudge.md §3.2, §3.4)."""
        self._db.apply_staleness_steps()
        learning_doubts.settle_doubts(self.learning_question)

    def learning_question(
        self, learning: Dict[str, Any], reasons: List[Dict[str, Any]]
    ) -> Tuple[str, Optional[str]]:
        """The coach's two sentences for a doubted learning's question: what the learning
        claims about the athlete's experience, and what the coach saw against it, None when
        reflect gave no reason (DESIGN_learning_doubt_nudge.md §4). Raises ValueError when
        the answer carries no statement."""
        result = self.engine._learning_question_logic(
            learning["text"], learning.get("sports") or "general",
            [row["reason"] for row in reasons],
        )
        statement = result.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            raise ValueError("the coach wrote no statement")
        saw = result.get("saw")
        if not reasons or not isinstance(saw, str) or not saw.strip():
            return statement.strip(), None
        return statement.strip(), saw.strip()

    def _maybe_nudge_no_threshold(self) -> None:
        """Prints a hint when no trainable threshold is on record (`max_hr` alone does not count).
        It nudges, never refuses (DESIGN_benchmark_workouts.md §3.4)."""
        recorded = {k for k in self.effective_thresholds() if k != 'max_hr'}
        if recorded:
            return
        notice(
            "No fitness thresholds on record — prescriptions will use RPE/HR feel until "
            "you record one (" + cmd("benchmark record …")
            + ") or complete the scheduled benchmark.",
        )

    def _maybe_nudge_bootstrap(self) -> None:
        """Prints a hint to run `data bootstrap` when no learning is active, or says the bootstrap
        that ran seeded none (DESIGN_backward_evaluation.md §13)."""
        if any(not l.get("dormant") and not l.get("archived") for l in self._db.get_learnings()):
            return
        # Only when the table is genuinely empty: learnings that exist but have all gone
        # dormant are a staleness story, not a bootstrap that came back with nothing.
        prior = self._db.get_sync_state("bootstrap")
        if prior and not self._db.get_learnings():
            ran_on = "?"
            if prior.get("last_pull_utc"):
                ran_on = local_day(prior["last_pull_utc"])
            notice(
                f"No coach learnings yet — bootstrap ran on {ran_on} but seeded none. "
                "Re-run " + cmd("data bootstrap --force") + " to ask the model again.",
            )
            return
        notice(
            "No coach learnings yet. Run " + cmd("data bootstrap")
            + " to reconstruct your training history and seed evidence-based observations.",
        )

    def _maybe_warn_stale_analysis(self, today_str: str) -> None:
        """Prints a warning when the cached analyses `plan generate` reads end more than
        `analysis_staleness_days` before today (DESIGN_backward_evaluation.md §5). It judges the
        rows the prompt reads, so the `data reflect` it points at clears it (§10.2 there)."""
        ends = [
            c["window_end"] for c in self._cached_reconstructions() if c.get("window_end")
        ]
        if not ends:
            return
        window_end = max(ends)
        lag = days_between(window_end, today_str)
        if lag <= config.analysis_staleness_days:
            return
        notice(
            f"The training history read into this plan ends {window_end} ({lag} days ago); "
            f"sessions since then did not shape it. Run " + cmd("data reflect")
            + " first to bring it up to date.",
        )
