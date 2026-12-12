"""What the coach proposes, before the athlete has accepted it.

Frozen records that carry the facts they were computed from, so the consumer renders
rather than recomputes and the preview and apply cannot disagree
(DESIGN_constraint_honoring.md §3); `revisions.py` fills them in. Also the trip to JSON and
back for a proposal saved until the athlete answers (DESIGN_waiting_proposal.md §3,
DESIGN_long_runs_beside_chat.md §4), and `sessions_replaced`, the count both questions name.
"""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, TypedDict

from stamind.types import Objective

# The week planner's answer for a note about a session of a day that does not say which of
# several (DESIGN_session_notes.md §3).
NOTE_SESSION_UNCLEAR = "unclear"


@dataclass(frozen=True)
class RevisionPair:
    """One proposed session and the planned session it stands in for.

    `original` is the session being replaced — the same-sport session for an in-place
    change, or the displaced one for a sport swap. None when nothing was planned that day.
    """
    proposal: Dict[str, Any]
    original: Optional[Dict[str, Any]]
    is_swap: bool


@dataclass(frozen=True)
class RevisionProposal:
    """An in-place rewrite of the sessions in a window, before it is accepted; applied by
    `workout_revision_apply`. `range_start`/`range_end` are the window the week planner
    evaluated: apply ends overridden sessions across it, so callers render these, never their
    own request."""
    reason: str
    workouts: List[Dict[str, Any]]
    range_start: str
    range_end: str
    # The change kind apply records: "adapt", or "tweak" for one day changed on request
    # (DESIGN_workout_tweak.md §3.3).
    kind: str = "adapt"
    pairs: Tuple[RevisionPair, ...] = ()
    removals: Tuple[Dict[str, Any], ...] = ()
    # Candidate constraints extracted from the athlete's note, raw and unconfirmed
    # (DESIGN_constraints.md §8).
    new_constraints: Tuple[Dict[str, Any], ...] = ()
    # Candidate daily signals extracted from the same note, raw and unconfirmed
    # (DESIGN_signal_extraction.md §2).
    new_signals: Tuple[Dict[str, Any], ...] = ()
    # Which session the same note is about, as the week planner read it: its day, which is
    # the evaluated day or the one before, and its sport or `NOTE_SESSION_UNCLEAR`. Both
    # None for a note about something else (DESIGN_session_notes.md §3).
    note_date: Optional[str] = None
    note_session: Optional[str] = None
    # Constraints this pass had authority over every remaining day of, so apply stamps
    # exactly the set decided at proposal time (DESIGN_constraint_honoring.md §3). See
    # `coach/honoring.py`.
    covered_constraint_ids: Tuple[int, ...] = ()
    # `(date, canonical sport)` the week planner named only to hold — no revision, but the
    # displacement rule must still count them as spoken for
    # (DESIGN_workout_revisions.md §9.1).
    held: Tuple[Tuple[str, str], ...] = ()
    # What the strength planner weighed, and the stamp and constraints it read.
    # The rows are written when this proposal is applied or recorded as no change, never
    # when it is proposed (DESIGN_strength_tracking.md §9).
    strength_checks: Tuple[Tuple[str, str], ...] = ()
    strength_stamp: str = ""
    strength_constraints: Tuple[Tuple[str, str], ...] = ()
    # The one sentence the athlete is told when the kilograms were not rechecked, and the
    # entries the output checks dropped — both shown in the preview (§9).
    strength_notice: Optional[str] = None
    strength_dropped: Tuple[str, ...] = ()
    # The picture the run took of its inputs, which the morning push compares with a fresh
    # one to tell what is new. None on a tweak and on a tap's proposal
    # (DESIGN_quiet_morning.md §3).
    seen: Optional[Dict[str, Any]] = None
    # Whether the week planner itself changed a session, as against the strength planner
    # moving the kilograms alone: only the first waits for the athlete's answer
    # (DESIGN_waiting_proposal.md §7).
    week_planner_changed: bool = False
    # The range's sessions as they stood when the week planner answered, which the short list
    # compares day by day with what the proposal writes (DESIGN_short_messages.md §3, D18).
    before: Tuple[Dict[str, Any], ...] = ()


# What `workout_revision_apply` reads off a proposal, and so what a saved one keeps. What
# only drew the preview is left out, and so is `seen`: a tap writes no picture
# (DESIGN_waiting_proposal.md §3, DESIGN_quiet_morning.md §5).
SAVED_REVISION_FIELDS = (
    "reason", "workouts", "range_start", "range_end", "kind", "held",
    "covered_constraint_ids", "strength_checks", "strength_stamp", "strength_constraints",
)


def revision_to_json(proposal: RevisionProposal) -> Dict[str, Any]:
    """What a tap on a saved proposal writes, in a shape JSON can hold."""
    return {field: getattr(proposal, field) for field in SAVED_REVISION_FIELDS}


def revision_from_json(saved: Dict[str, Any]) -> RevisionProposal:
    """The proposal a tap applies, read back from `revision_to_json`'s shape."""
    fields = {field: saved[field] for field in SAVED_REVISION_FIELDS}
    fields["strength_constraints"] = tuple(tuple(pair) for pair in fields["strength_constraints"])
    return RevisionProposal(**fields)


@dataclass(frozen=True)
class StandingLine:
    """One row of `workout generate`'s report on a session the athlete was already told about
    (DESIGN_plan_change_continuity.md §4.5). `outcome` (`kept`, `revised`, `moved` or
    `cancelled`) is what apply will do, not what the week planner answered; `becomes` is the
    new form, or the ISO date of a move."""
    date: str
    sport_type: str
    title: str
    duration_minutes: Optional[int]
    outcome: str
    becomes: str = ""
    reason: str = ""
    # False when no answer named this session at all, so the preview can say that the
    # week planner's silence is what kept it.
    mentioned: bool = True


@dataclass(frozen=True)
class GenerateProposal:
    """A `workout generate` result before anything is written. `workouts` carry the
    `macrocycle_id` of their date and `displaced` the live sessions it replaces, both decided
    here so the preview and apply agree; `gen_start`/`gen_end` bound the rewrite at both ends
    (DESIGN_cli_selectors.md §8)."""
    reasoning: str
    workouts: Tuple[Dict[str, Any], ...] = ()
    displaced: Tuple[Dict[str, Any], ...] = ()
    gen_start: str = ""
    gen_end: str = ""
    # As on `RevisionProposal` (DESIGN_constraint_honoring.md §3). Decided where
    # `gen_start`/`gen_end` are both in scope, so the proposal carries the resulting ids
    # rather than a range to re-check.
    covered_constraint_ids: Tuple[int, ...] = ()
    # `(date, sport_type, reason)` per slot this run ends. Decided here so the preview
    # reports the removals apply will actually make, including the ones no answer
    # explains (DESIGN_plan_change_continuity.md §5.5).
    voids: Tuple[Tuple[str, str, str], ...] = ()
    # The §4.5 report: one line per session the athlete was already told about.
    standing: Tuple[StandingLine, ...] = ()
    # The coach's one line to the athlete about the change as a whole, for the morning
    # push (§6.3). None when nothing they would notice changed.
    athlete_note: Optional[str] = None
    # The last day of the commitment window this run answered under, stamped on the
    # change so a void is judged by the window it was written under (§5.2).
    commitment_end: Optional[str] = None
    # As on `RevisionProposal` above (DESIGN_strength_tracking.md §9).
    strength_checks: Tuple[Tuple[str, str], ...] = ()
    strength_stamp: str = ""
    strength_constraints: Tuple[Tuple[str, str], ...] = ()
    strength_notice: Optional[str] = None
    strength_dropped: Tuple[str, ...] = ()


def sessions_replaced(proposal: GenerateProposal) -> int:
    """How many live sessions accepting the proposal replaces: `displaced` minus the kept
    sessions, which are always in `displaced`."""
    kept = sum(1 for w in proposal.workouts if w.get('keep'))
    return max(0, len(proposal.displaced) - kept)


# What `workout_generate_apply` reads off a proposal, and so what saved weeks keep
# (DESIGN_long_runs_beside_chat.md §4). What only drew the preview is left out.
SAVED_GENERATE_FIELDS = (
    "reasoning", "workouts", "gen_start", "gen_end", "voids", "covered_constraint_ids",
    "athlete_note", "commitment_end", "strength_checks", "strength_stamp",
    "strength_constraints",
)


def generate_to_json(proposal: GenerateProposal) -> Dict[str, Any]:
    """What a tap on saved weeks writes, in a shape JSON can hold."""
    return {field: getattr(proposal, field) for field in SAVED_GENERATE_FIELDS}


def generate_from_json(saved: Dict[str, Any]) -> GenerateProposal:
    """The weeks a tap writes, read back from `generate_to_json`'s shape: JSON keeps a
    tuple as a list, so the pairs come back as tuples."""
    fields = {field: saved[field] for field in SAVED_GENERATE_FIELDS}
    fields["workouts"] = tuple(fields["workouts"])
    fields["voids"] = tuple(tuple(void) for void in fields["voids"])
    fields["covered_constraint_ids"] = tuple(fields["covered_constraint_ids"])
    fields["strength_checks"] = tuple(tuple(check) for check in fields["strength_checks"])
    fields["strength_constraints"] = tuple(tuple(pair) for pair in fields["strength_constraints"])
    return GenerateProposal(**fields)


@dataclass(frozen=True)
class PlanFingerprints:
    """The inputs a strategy was generated against, hashed once at prompt time.

    Persisted verbatim by `plan_apply`. Re-deriving them at accept time is what let an
    edit between generate and accept be recorded as if the strategy had seen it.
    """
    goals_hash: str
    constraints_hash: str
    config_hash: Optional[str] = None
    config_snapshot: Optional[str] = None
    profile_snapshot: Optional[str] = None
    goals_snapshot: Optional[str] = None
    constraints_snapshot: Optional[str] = None
    all_constraints_snapshot: Optional[str] = None
    science_snapshot: Optional[str] = None


class PlanProposal(TypedDict):
    """What `plan generate` produced, before the athlete has accepted it.

    `goal` is the objective the plan belongs to — the requested one, or the next active
    goal when none was named. It is `None` only when there are no active goals at all.
    """
    strategy: str
    mesocycles: List[Dict[str, Any]]
    reused: bool
    goal: Optional[Objective]
    # The planned-vs-actual review the strategy was written against, laid out at the
    # caller's width — only when the caller asked to see it (`--show-llm-context`).
    prior_training_review: Optional[str]
    # Whether one fed the prompt at all, so a caller that is not showing it can still
    # name the flag that would.
    has_prior_training: bool
