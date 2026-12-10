"""`plan show` and `plan keep`: the plan as it stands, and dismissing a staleness notice."""
import argparse
from typing import List

from stamind import plan_versions, runtime
from stamind.analytics.load import planned_load
from stamind.markdown_cli import render_markdown
from stamind.text import (
    bold, cmd, cyan, default_wrap_width, format_labeled_paragraph, gray, green, magenta, red,
    wrap_text, yellow,
)
from stamind.output import notice
from stamind.clock import fmt_date, local_day
from stamind.cli import staleness
from stamind.cli.common import (
    deload_line, print_feedback_notes, print_hanging, print_indented, print_mesocycle_head,
    print_mesocycle_rule, print_no_plan_yet, print_plan_goal, print_retrospective, print_segments,
    strength_line,
)
from stamind.cli.windows import resolve_goal
from stamind.db.objectives import GOAL_UPCOMING, goal_state
from stamind.db.retrospectives import MESOCYCLE, PLAN


def _print_plan_feedback(macrocycle: dict, width: int) -> None:
    """The notes attached to the shown plan version (DESIGN_plan_feedback.md §8)."""
    notes = runtime.db.list_plan_feedback(macrocycle['id'])
    if not notes:
        return
    state = (
        "consumed by the successor version"
        if macrocycle.get('status') == 'superseded'
        else "pending — feeds the next " + cmd('plan generate')
    )
    print(bold("Athlete Feedback") + f" ({gray(state)}):")
    print_feedback_notes(notes, width, indent="  ")
    print()


def _print_constraint_entry(e: dict, width: int) -> None:
    """One constraint line under a "Constraints considered" heading.

    Snapshots are historical JSON, so tolerate three shapes: the current one (a `rest`
    flag), the pre-rev-6 constraint (binding/sport/type), and the original lifeevent
    (event_type/impact_description). Read whichever is present.
    """
    if 'rest' in e:
        enforcement = "no training" if e.get('rest') else "advisory"
    else:
        enforcement = e.get('binding') or ''
    label = e.get('type') or e.get('event_type') or ''
    sport = e.get('sport')
    tags = " ".join(
        t for t in (
            label,
            enforcement,
            (f"[{sport}]" if sport else ""),
        ) if t
    )
    pad = print_hanging(
        f"  - [Constraint ID: {e.get('id')}] ", e.get('title', ''), width, cyan
    )
    print_segments(
        pad,
        [
            tags,
            f"{cyan(fmt_date(e.get('start_date')))} -> "
            f"{cyan(fmt_date(e.get('end_date')))}",
        ],
        width,
    )
    detail = e.get('description') or e.get('impact_description')
    if detail:
        print_indented(detail, pad, width, gray)


def _print_considered_inputs(macrocycle: dict) -> None:
    """Prints the goals, constraints and threshold anchors the plan was generated from."""
    goals, events, all_events, thresholds = plan_versions.input_snapshots(macrocycle)
    if goals is None and events is None and thresholds is None:
        print(gray("Inputs considered: not recorded (plan predates input snapshots)."))
        print()
        return

    goals, events = goals or [], events or []
    width = default_wrap_width()

    print(bold("Goals considered:"))
    if goals:
        for g in goals:
            sport = (g.get('sport_type') or '').upper()
            pad = print_hanging(
                f"  - [Goal ID: {g.get('id')}] ", g.get('title', ''), width, cyan
            )
            print_segments(
                pad,
                [
                    magenta(sport),
                    cyan(fmt_date(g.get('target_date'))),
                ],
                width,
            )
            if g.get('description'):
                print_indented(g['description'], pad, width, gray)
    else:
        print(f"  {gray('None')}")

    # `events` is only the replan=1 subset; `all_events` is every constraint the prompt
    # actually saw. Split the latter so an active advisory one is never silently dropped
    # from the render just because it didn't trigger a replan (DESIGN_constraints.md §7).
    tactical = [e for e in all_events if not e.get('replan')] if all_events is not None else None

    print(bold("Constraints considered (plan-shaping):"))
    if events:
        for e in events:
            _print_constraint_entry(e, width)
    else:
        print(f"  {gray('None')}")

    if tactical is not None:
        print(bold("Also active (tactical — did not trigger replan):"))
        if tactical:
            for e in tactical:
                _print_constraint_entry(e, width)
        else:
            print(f"  {gray('None')}")

    # The effective threshold anchors the plan prescribed against; drift past
    # `coach.threshold_replan_pct` is what makes it stale (ARCHITECTURE §5, macrocycles).
    if thresholds is not None:
        print(bold("Thresholds considered:"))
        if thresholds:
            for key in sorted(thresholds):
                print(f"  - {key}: {cyan(f'{thresholds[key]:g}')}")
        else:
            print(f"  {gray('None recorded')}")
    print()


def _fmt_duration(minutes: float) -> str:
    """'8h20' / '45min' for the total duration of a mesocycle's workouts."""
    if minutes >= 60:
        return f"{int(minutes // 60)}h{int(minutes % 60):02d}"
    return f"{int(minutes)}min"


def _plan_workouts(macrocycle: dict, mesocycles: List[dict]) -> List[dict]:
    """The sessions scheduled in the plan's dates, rest days aside, as they stood at this
    version's end: now while it is active, else when it was superseded
    (DESIGN_plan_rollback.md §7)."""
    if not mesocycles:
        return []
    versions, _ = runtime.db.get_slot_history(
        min(m['start_date'] for m in mesocycles), max(m['end_date'] for m in mesocycles)
    )
    end = macrocycle.get('superseded_at')
    newest = {}
    # Oldest first, so the newest revision of each slot wins.
    for v in versions:
        if end is not None and v['change_created_at'] > end:
            continue
        newest[(v['date'], v['sport_canonical'])] = v
    return sorted(
        (v for v in newest.values() if not v['void'] and v['sport_canonical'] != 'rest'),
        key=lambda v: v['date'],
    )


def _print_mesocycle_workouts(
    meso: dict, workouts: List[dict], pad: str, width: int, detail: bool
) -> None:
    """Summarises (and with `detail`, lists) the workouts falling inside a mesocycle."""
    inside = [w for w in workouts if meso['start_date'] <= w['date'] <= meso['end_date']]
    if not inside:
        print(pad + gray("no workouts scheduled"))
        return
    minutes = sum(w.get('duration_minutes') or 0 for w in inside)
    load = sum(planned_load(w) for w in inside)
    print(pad + gray(
        f"{len(inside)} workout{'s' if len(inside) != 1 else ''} · "
        f"{_fmt_duration(minutes)} · load {load:.0f}"
    ))
    if not detail:
        return
    for w in inside:
        print_hanging(
            f"{pad}  {cyan(fmt_date(w['date']))} ",
            f"[{w['sport_type']}] {w.get('title') or ''} "
            f"({w.get('duration_minutes') or 0:.0f}min · load {planned_load(w):.0f})",
            width, gray,
        )


def run_plan_show(args: argparse.Namespace) -> None:
    """Displays the training macrocycle(s) and mesocycles periodization timeline."""
    # --macrocycle alone shows that plan under its own goal.
    version_id = getattr(args, 'macrocycle_id', None)
    if args.goal_id is None and version_id is not None:
        macrocycle = runtime.db.get_macrocycle(version_id)
        if macrocycle:
            args.goal_id = macrocycle['objective_id']
    if getattr(args, 'all', False):
        if args.goal_id is not None or getattr(args, 'macrocycle_id', None) is not None:
            notice("Error: --all cannot be combined with --goal or --macrocycle.", red)
            return
        goals = sorted(runtime.db.get_objectives(), key=lambda g: str(g['target_date']))
        planned = [(g, runtime.db.get_macrocycle_for_objective(g['id'])) for g in goals]
        planned = [(g, m) for g, m in planned if m]
        if not planned:
            notice("No goal has a periodization plan yet.")
            print(green(f"Run {cmd('plan generate')} to create one."))
            return
        for goal, macrocycle in planned:
            print_plan(goal, macrocycle, args)
        return

    next_goal = resolve_goal(args.goal_id)
    if not next_goal:
        return

    version_id = getattr(args, 'macrocycle_id', None)
    if version_id is not None:
        macrocycle = runtime.db.get_macrocycle(version_id)
        if not macrocycle or macrocycle.get('objective_id') != next_goal['id']:
            notice(
                f"Plan version {version_id} does not belong to goal '{next_goal['title']}'.", red,
            )
            print(green(f"Run {cmd('plan versions')} to list this goal's plan versions."))
            return
    else:
        macrocycle = runtime.db.get_macrocycle_for_objective(next_goal['id'])
    if not macrocycle:
        print_no_plan_yet(next_goal)
        return

    print_plan(next_goal, macrocycle, args)


def print_plan(next_goal: dict, macrocycle: dict, args: argparse.Namespace) -> None:
    """Renders one plan version: header, goal, the strategy's summary, the staleness report
    and the mesocycle timeline with each mesocycle's summary. `-v` puts the full strategy
    and focus in place of the summaries, and adds the feedback notes and snapshotted inputs.
    `-vv` adds the retrospective record of the plan under the strategy, and the record of
    each mesocycle under its focus."""
    mesocycles = runtime.db.get_mesocycles_for_macrocycle(macrocycle['id'])
    show_workouts = getattr(args, 'workouts', False)
    verbose = getattr(args, 'verbose', 0)
    workouts = _plan_workouts(macrocycle, mesocycles)
    retrospectives = runtime.db.get_retrospectives(next_goal['id']) if verbose > 1 else []

    is_superseded = macrocycle.get('status') == 'superseded'
    if is_superseded:
        superseded_at = macrocycle.get('superseded_at')
        header = (
            f"=== SUPERSEDED MACROCYCLE STRATEGY [Macrocycle ID: {macrocycle['id']}]"
            + (f" superseded {fmt_date(local_day(superseded_at))}" if superseded_at else "")
            + " ==="
        )
        print(bold(yellow("\n" + header)))
        notice(
            "This is a past version, kept for rollback. Run "
            + cmd(f"plan rollback --macrocycle {macrocycle['id']}") + " to restore it.",
        )
    else:
        print(bold(cyan(
            f"\n=== ACTIVE MACROCYCLE STRATEGY [Macrocycle ID: {macrocycle['id']}] ==="
        )))
    width = default_wrap_width()
    print_plan_goal(next_goal, width)
    # A plan older than the summary columns has none; -v still shows its strategy and focus.
    if verbose:
        rendered = render_markdown(macrocycle['strategy'] or "", width=width, indent="  ")
        if rendered:
            print(f"{bold('Macrocycle Strategy')}:\n{rendered}")
    elif macrocycle.get('summary'):
        print(format_labeled_paragraph(f"{bold('Macrocycle Strategy')}:", macrocycle['summary']))
    for record in retrospectives:
        if record['level'] != PLAN:
            continue
        print()
        print_retrospective("Plan Retrospective", record, "", width)
    print()
    if verbose:
        _print_plan_feedback(macrocycle, width)
        _print_considered_inputs(macrocycle)
    # Right under the inputs it contradicts, and only for the version in force of a goal
    # still ahead: a superseded one is out of date by definition, a finished one has
    # nothing left to replan (DESIGN_plan_staleness.md §9, §12).
    if not is_superseded and goal_state(next_goal) == GOAL_UPCOMING:
        change_reason = staleness.reason(macrocycle)
        if change_reason:
            staleness.report(change_reason, macrocycle)
    # A record is the mesocycle that starts on its first day (DESIGN_cycle_retrospective.md §3).
    recorded = {r['start_date']: r for r in retrospectives if r['level'] == MESOCYCLE}
    print(bold("Mesocycle Timeline:"))
    for m in mesocycles:
        pad = print_mesocycle_head(m, f"[Mesocycle ID: {m['id']}]", width)
        if m.get('deload_start'):
            print(pad + deload_line(m))
        if m.get('strength_aim'):
            print(pad + strength_line(m))
        _print_mesocycle_workouts(m, workouts, pad, width, show_workouts)
        if verbose:
            rendered = render_markdown(m['focus'] or "", width=width, indent=pad)
            if rendered:
                print(rendered)
        elif m.get('summary'):
            print_indented(m['summary'], pad, width)
        if m['start_date'] in recorded:
            print()
            print_retrospective("Retrospective", recorded[m['start_date']], pad, width)
        print_mesocycle_rule(pad, width)


def run_plan_keep(args: argparse.Namespace) -> None:
    """Records the current inputs against the active plan, without regenerating it: the
    "that was a wording tweak" answer, reachable without a strategy call
    (DESIGN_plan_staleness.md §9)."""
    goal = resolve_goal(getattr(args, 'goal_id', None))
    if not goal:
        return

    macrocycle = runtime.db.get_macrocycle_for_objective(goal['id'])
    if not macrocycle:
        print_no_plan_yet(goal)
        return

    change_reason = staleness.reason(macrocycle)
    if not change_reason:
        notice("This plan already reflects your current inputs — nothing to keep.")
        return

    print(f"\n{bold('Changed since this plan was generated')}: {change_reason}")
    staleness.print_diff(macrocycle)
    print(green(wrap_text(staleness.kept_line())))
    runtime.coach_service.stamp(macrocycle)
    print(gray(wrap_text(
        f"Your next {cmd('workout generate')} still picks the change up."
    )))
