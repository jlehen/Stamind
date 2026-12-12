"""The coach engine: the prompts, the model call, and the patch seam the tests use.

`prompt.py` (the shared system prompt), `planning.py` (`plan generate`), `analysis.py` (the
weekly history analysis), `retrospective.py` (the retrospective writer), and the week
planner's four: `sessions.py` (the sections both its prompts share, and `ask_week_planner`,
the call both go through), `notes.py` (the athlete's words, prompt text only), `generate.py`
(`workout generate`) and `adapt.py` (`workout adapt` and `workout tweak`). Every model call
reads `_eng.openrouter_client` when it runs, so one patch reaches all of them.
"""
from stamind.openrouter import openrouter_client

from stamind.coach.engine.prompt import PromptBuildMixin
from stamind.coach.engine.planning import PlanStrategyMixin
from stamind.coach.engine.generate import WorkoutGenerateMixin
from stamind.coach.engine.adapt import WorkoutAdaptMixin
from stamind.coach.engine.analysis import AnalysisLogicMixin
from stamind.coach.engine.retrospective import RetrospectiveWriterMixin


class CoachEngine(
    PromptBuildMixin, PlanStrategyMixin, WorkoutGenerateMixin, WorkoutAdaptMixin,
    AnalysisLogicMixin, RetrospectiveWriterMixin,
):
    """Pure business logic coach that builds prompts, computes hashes, and makes LLM calls."""
