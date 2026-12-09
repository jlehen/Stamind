"""What a constraint just added or edited means for the plan and for the schedule.

`maybe_replan` derives the constraint's magnitude against the active plan and, past a
conservative threshold, proposes a human-confirmed replan (DESIGN_constraints.md §7).
`point_at_honor` names where a constraint lands when daily adapt cannot reach it
(DESIGN_constraint_honoring.md §4). Nothing here regenerates a plan without a `y`.
"""
import argparse
from typing import Optional
from stamind import runtime
from stamind.text import cmd, dim, green
from stamind.output import notice
from stamind.clock import fmt_date, fmt_span, today_str as _today_str
from stamind.cli.selectors import IdRange
from stamind.cli.windows import goal_range_for_window
from stamind.coach import honoring
import stamind.cli.plans.generate as _generate


def point_at_honor(constraint_id: int) -> None:
    """Names the mesocycle a constraint lands in when it is past daily adapt's reach, and
    says what would build it into the schedule now (DESIGN_constraint_honoring.md §4).

    Reached through `runtime.render.constraint_honor_hint`, which draws nothing in
    companion chat: every route named below is operator work
    (DESIGN_bot_simple_frontend.md §12.9).

    Its own function called AFTER `maybe_replan`, not a branch appended to it: that
    function returns early on a magnitude below the threshold, which is exactly the case
    this message exists for, so anything at its foot would be dead code here.
    """
    constraint = runtime.db.get_constraint(constraint_id)
    if not constraint:
        return
    # The one owner of "does the plan not reflect this yet?" — plan-shaping tier, nothing
    # scheduled in the window, and the rest of §2's terms, decided in one place.
    if not honoring.needs_a_pass(runtime.db, constraint, _today_str()):
        return
    active_meso = runtime.db.get_active_mesocycle(_today_str())
    if not active_meso or constraint['end_date'] <= active_meso['end_date']:
        return

    # The days out of reach are the ones past the current mesocycle, so it is the mesocycle
    # holding the constraint's END that names them. Asked of its START instead, a
    # constraint straddling the boundary names the current mesocycle — the one adapt reaches
    # today. The strict reader: a mesocycle that does not contain the date is not the answer.
    landing = runtime.db.get_covering_mesocycle(constraint['end_date'])
    if not landing:
        _report_past_plan_end(constraint)
        return

    # Generation runs from today to the end of the mesocycle it is given, so the mesocycle
    # holding the last day is the one to name — it covers every mesocycle before it too,
    # which is what makes one run enough for a straddling constraint.
    build = cmd(f"workout generate -m {landing['id']}")

    # Straddling the boundary: adapt honors the near days from this mesocycle and the rest
    # only once its window rolls on, so no single run ever sees the whole of it.
    if constraint['start_date'] <= active_meso['end_date']:
        notice(
            f"Straddles the end of {active_meso['name']} "
            f"({fmt_date(active_meso['end_date'])}): daily adapt honors the days up to "
            f"there, {landing['name']} holds the rest, "
            "and no one run sees both.",
        )
        notice(
            f"Build the whole of it in with {build} — that rebuilds the sessions from today "
            f"through {fmt_date(landing['end_date'])}.",
        )
        return

    notice(
        f"Lands in {landing['name']} "
        f"({fmt_span(landing['start_date'], landing['end_date'], sep=' — ')}), "
        "outside daily adapt's reach.",
    )
    # Adapt at date D reaches from D to the end of D's mesocycle, so it sees this constraint
    # once its window rolls onto the landing mesocycle — i.e. on that mesocycle's first day.
    notice(
        f"Leave it — adapt reaches it on {fmt_date(landing['start_date'])} — or build it "
        f"in now with {build}, which rebuilds the sessions from today through that "
        "mesocycle's end.",
    )


def _report_past_plan_end(constraint: dict) -> None:
    """No mesocycle holds the constraint's last day. Whether anything can be done now turns
    on its FIRST day: a plan covering part of the window can still be built around it,
    one covering none of it cannot."""
    if runtime.db.get_covering_mesocycle(constraint['start_date']):
        notice(
            f"Runs to {fmt_date(constraint['end_date'])}, past the end of your plan. "
            + cmd("workout generate") + " builds the days your plan covers around it; "
            "run " + cmd("plan generate")
            + " to extend the periodization over the rest.",
        )
        return
    notice(
        f"Starts {fmt_date(constraint['start_date'])}, past the end of the plan — no mesocycle "
        "governs it yet, so nothing can schedule around it.",
    )
    notice("Extend the periodization with " + cmd("plan generate") + " first.")


def maybe_replan(constraint_id: int, title: str, replan_flag: Optional[bool]) -> None:
    """Handles the §7 plan-invalidation decision after an add/edit.

    `replan_flag` pre-answers the proposal: True (--replan) escalates and enters the
    regen flow; False (--no-replan) declines. When it is None, the constraint's magnitude
    against the active plan decides whether to *ask*; only a human `y` sets replan = 1 and
    regenerates."""
    if replan_flag is False:
        runtime.db.update_constraint(constraint_id, replan=0)
        return

    constraint = runtime.db.get_constraint(constraint_id)
    if not constraint:
        return

    if replan_flag is True:
        runtime.db.update_constraint(constraint_id, replan=1)
        _run_replan_flow(title, constraint)
        return

    # Undecided: derive magnitude and, if plan-shaping, propose.
    try:
        impact = runtime.coach_service.constraint_plan_impact(constraint)
    except Exception:
        return
    if not runtime.coach_service.constraint_is_plan_shaping(constraint, impact):
        return
    # "Replan around it?" presupposes a plan holding those days. With no goal spanning
    # them there is nothing a `y` could rebuild, so the question is not asked (§7).
    if _replan_targets(constraint) is None:
        return

    # The renderer states the magnitude and hands back the question to ask — or None,
    # where escalating is not the reader's to do: `plan generate` is operator work, so
    # companion chat says how big it is and leaves the tier alone
    # (DESIGN_bot_simple_frontend.md §12.9).
    question = runtime.render.constraint_replan_offer(impact)
    if question is None:
        return
    if runtime.prompt.confirm(question):
        runtime.db.update_constraint(constraint_id, replan=1)
        _run_replan_flow(title, constraint)
    else:
        runtime.db.update_constraint(constraint_id, replan=0)
        print(dim("Left out of the plan; still honored by daily 'workout adapt'."))


def _replan_targets(constraint: dict) -> Optional[IdRange]:
    """The goals a replan of this constraint would rebuild — the ones whose own span holds
    the disrupted days (DESIGN_constraints.md §7). None when no goal's span does."""
    return goal_range_for_window(constraint['start_date'], constraint['end_date'])


def _report_nothing_to_replan(constraint: dict) -> None:
    """Says why an escalation rebuilt nothing, rather than letting it pick a goal at
    random. The tier still stands: it fingerprints the next plan generated (§7)."""
    if constraint['end_date'] < _today_str():
        notice(
            f"Those days ended {fmt_date(constraint['end_date'])} — training already "
            "behind you cannot be planned around, so nothing was regenerated.",
        )
    else:
        notice(
            "No goal's plan covers "
            f"{fmt_span(constraint['start_date'], constraint['end_date'], sep=' — ')}, "
            "so there is no periodization to rebuild around it.",
        )
        notice("Add a goal past those days, then run " + cmd("plan generate") + ".")
    print(dim("Still recorded as plan-shaping: it feeds the next plan you generate."))


def _run_replan_flow(title: str, constraint: dict) -> None:
    """Escalates a constraint to plan-shaping and runs the existing plan-generate confirm
    flow (each step of which still confirms before applying).

    It rebuilds the goals whose own span holds the disrupted days, so a window straddling
    a race replans both of the plans it breaks — one strategy call, preview and `y` each
    (DESIGN_constraints.md §7)."""
    targets = _replan_targets(constraint)
    if targets is None:
        _report_nothing_to_replan(constraint)
        return
    print(green(
        f"Marked '{title}' as plan-shaping. Regenerating the periodization around it..."
    ))
    ns = argparse.Namespace(
        no_pull=False, force_pull=False, auto=False, goal_range=targets,
        force=False, fresh=False,
    )
    _generate.run_plan_generate(ns)
