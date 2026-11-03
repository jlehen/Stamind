"""Handlers for the `constraint` command (DESIGN_constraints.md). A constraint is anything
the athlete asks the coach to work around, at any horizon: hard availability,
capacity/intensity caps, soft preferences, or big disruptions. It replaces `lifeevent` and
gives `workout adapt --message` a typed home to land in.

Plan-invalidation is never an authoring-time category: after `add`/`edit`,
`cli/constraints_plan.py` proposes a human-confirmed replan when the constraint is big enough
(§7).
"""
import argparse
import sys
from stamind import runtime
from stamind.text import bold, cmd, cyan, dim, format_labeled_paragraph, gray, green, red
from stamind.output import notice
from stamind.clock import fmt_date, local_day, shift, today_str as _today_str
from stamind.cli.selectors import add_selector_args, parse_single_date
from stamind.cli.windows import has_selector, resolve_window
from stamind.cli.common import constraint_line
from stamind.coach import honoring
import stamind.cli.constraints_plan as _plan


def _needs_a_pass(c: dict) -> bool:
    """`coach/honoring.py`'s tier question, at the four places this file renders it."""
    return honoring.needs_a_pass(runtime.db, c, _today_str())


def _resolve_dates(args: argparse.Namespace) -> tuple:
    """--start defaults to today; --end defaults to --start (single day)."""
    start = args.start or _today_str()
    end = args.end or start
    if end < start:
        notice(f"End date ({fmt_date(end)}) is before start date ({fmt_date(start)}).", red)
        sys.exit(1)
    return start, end


def run_constraint_add(args: argparse.Namespace) -> None:
    """Authors a constraint over a day or range (DESIGN_constraints.md §4)."""
    title = args.title
    start, end = _resolve_dates(args)

    cid = runtime.db.add_constraint(
        title=title, start_date=start, end_date=end,
        rest=1 if args.rest else 0,
        description=args.desc, replan=1 if args.replan is True else 0,
        source='manual',
    )
    constraint = runtime.db.get_constraint(cid)
    if constraint:
        print(constraint_line(constraint, _needs_a_pass(constraint)))
    print(green("Constraint added successfully."))
    _plan.maybe_replan(cid, title, args.replan)
    runtime.render.constraint_honor_hint(cid)


def run_constraint_edit(args: argparse.Namespace) -> None:
    """Adjusts scope / rest / text / replan of an existing constraint."""
    constraint = runtime.db.get_constraint(args.id)
    if not constraint:
        notice(f"Constraint with ID {args.id} not found.", red)
        sys.exit(1)

    kwargs = {}
    if args.title is not None:
        kwargs['title'] = args.title
    if args.start is not None:
        kwargs['start_date'] = args.start
        if args.end is None and constraint['start_date'] == constraint['end_date']:
            kwargs['end_date'] = args.start
    if args.end is not None:
        kwargs['end_date'] = args.end
    if args.rest is not None:
        kwargs['rest'] = 1 if args.rest else 0
    if args.desc is not None:
        kwargs['description'] = args.desc or None

    if not kwargs and args.replan is None:
        notice("No fields to update. Provide at least one field to change.")
        return

    if 'start_date' in kwargs or 'end_date' in kwargs:
        new_start = kwargs.get('start_date', constraint['start_date'])
        new_end = kwargs.get('end_date', constraint['end_date'])
        if new_end < new_start:
            notice(
                f"End date ({fmt_date(new_end)}) is before start date ({fmt_date(new_start)}).",
                red,
            )
            sys.exit(1)

    # An explicit --replan/--no-replan lands in the same write, so the echo below shows
    # the final state; `maybe_replan` still owns the regen flow and the undecided case.
    if args.replan is not None:
        kwargs['replan'] = 1 if args.replan else 0

    runtime.db.update_constraint(args.id, **kwargs)
    # The window moved, or the constraint itself changed — and for an advisory constraint
    # the prose IS the enforcement mechanism (DESIGN_constraints.md §5), so new words are a
    # new constraint a previous honoring says nothing about (§8). `replan` alone does not
    # clear: it escalates the tier, it does not restate what to work around.
    if any(k in kwargs for k in ('start_date', 'end_date', 'rest', 'title', 'description')):
        runtime.db.clear_honored(args.id)

    updated = runtime.db.get_constraint(args.id)
    if updated:
        print(constraint_line(updated, _needs_a_pass(updated)))
    print(green("Constraint updated successfully."))

    title = kwargs.get('title', constraint['title'])
    _plan.maybe_replan(args.id, title, args.replan)
    runtime.render.constraint_honor_hint(args.id)


def run_constraint_list(args: argparse.Namespace) -> None:
    """Lists constraints from the start of the current mesocycle onward — the training mesocycle
    being planned — plus everything upcoming (open-ended). --all drops the lower bound and
    shows every constraint, past included; a selector (-d/-m/-M/-g) sets the window
    explicitly (§4). With no active mesocycle to anchor on (no plan yet), every constraint
    is shown."""
    if getattr(args, 'all', False):
        start = end = None
    elif has_selector(args):
        start, end = resolve_window(args)
    else:
        # Anchor on the current training mesocycle; with no plan yet, there is nothing to
        # anchor on, so show everything (a fresh user has only a handful of constraints).
        active_meso = runtime.db.get_active_mesocycle(_today_str())
        start = active_meso['start_date'] if active_meso else None
        end = None
    constraints = runtime.db.get_constraints(start, end)

    print(bold(cyan("=== ATHLETE CONSTRAINTS ===")))
    if not constraints:
        print(dim("(none)"))
        return
    for c in constraints:
        print(constraint_line(c, _needs_a_pass(c)))
        if args.verbose and c.get('description'):
            print(format_labeled_paragraph("  Details:", c['description']))


def run_constraint_show(args: argparse.Namespace) -> None:
    """Displays a constraint in detail, including whether it is plan-shaping (§7)."""
    constraint = runtime.db.get_constraint(args.id)
    if not constraint:
        notice(f"Constraint with ID {args.id} not found.", red)
        return
    needs_a_pass = _needs_a_pass(constraint)
    print(constraint_line(constraint, needs_a_pass))
    if constraint.get('description'):
        print(format_labeled_paragraph("  Details:", constraint['description']))
    src = constraint.get('source')
    if src:
        print(gray(f"  Source: {src}"))
    if constraint.get('replan'):
        print(green("  Plan-shaping: built into the plan (replan)."))
    else:
        print(dim("  Plan-shaping: no — honored by daily 'workout adapt' only."))
    # What `honored_at` means, stated the way §8 states it: a coach pass had this in scope
    # with authority over every day of it still ahead. Not "the plan definitely changed".
    # Labelled "Coach pass", not "Honored": the line above already uses that word for the
    # plan-shaping tier, and this axis is a weaker claim than either — a pass had it in
    # scope, which is not the same as the plan having changed.
    if constraint.get('honored_at'):
        print(gray(f"  Coach pass: covered it on "
                   f"{fmt_date(local_day(constraint['honored_at']))}."))
    elif needs_a_pass:
        notice("  Coach pass: none yet — run "
               + cmd("workout generate") + " to build it into the schedule.")


def run_constraint_rm(args: argparse.Namespace) -> None:
    """Ends a constraint under way on yesterday, keeping its past; deletes one that has not
    started. `--purge` always deletes (DESIGN_constraint_ending.md §6.2)."""
    constraint = runtime.db.get_constraint(args.id)
    if not constraint:
        notice(f"No constraint with ID {args.id}.")
        return
    today = _today_str()
    if args.purge or constraint['start_date'] >= today:
        runtime.db.delete_constraint(args.id)
        # The §5.5 picker's leaves land here too, and read as prose there.
        runtime.render.constraint_removed(args.id)
        return
    if constraint['end_date'] < today:
        runtime.render.constraint_already_ended(args.id, constraint['end_date'])
        return
    yesterday = shift(today, -1)
    runtime.db.update_constraint(args.id, end_date=yesterday)
    runtime.render.constraint_ended(
        args.id, constraint['title'], yesterday, constraint['end_date']
    )


def run_constraint_wipe(args: argparse.Namespace) -> None:
    """Wipes all constraints after confirmation."""
    if not args.yes:
        if not runtime.prompt.confirm(
            "Are you sure you want to wipe all constraints?", danger=True
        ):
            print("Wipe cancelled.")
            return
    runtime.db.wipe_constraints()
    print(green("All constraints wiped successfully."))


def add_constraint_parser(subparsers):
    # constraint command & subparsers (DESIGN_constraints.md). Everything the athlete asks
    # the coach to work around, at any horizon; supersedes `lifeevent`.
    constraint_parser = subparsers.add_parser(
        "constraint",
        help="Author/list constraints the coach works around (availability, caps, "
             "preferences, disruptions)",
        description=(
            "Manage constraints — anything you ask the coach to work around, at any "
            "horizon ('no run Thursday', 'only 45 min today', 'easy ride with a friend "
            "Saturday', 'knee flare, no running ~2 weeks'). A constraint is advisory prose "
            "the coach honors by judgement — say what you mean in the title and the LLM "
            "works around it. The one exception is --rest, which deterministically forces a "
            "full no-training window (surgery, no-gym travel), placing an explicit rest day "
            "without asking the LLM. Whether a constraint reshapes the plan is derived from "
            "its magnitude and human-confirmed, not picked up front."
        ),
    )
    constraint_subparsers = constraint_parser.add_subparsers(
        dest="subcommand", help="Constraint sub-commands"
    )

    def _add_rest_flag(p, edit=False):
        # --rest is the single deterministic edge: a full no-training window. On `edit`,
        # the pair lets you toggle a constraint back to advisory (--no-rest); on `add`,
        # absence just means advisory (the default), so only --rest is offered.
        if edit:
            grp = p.add_mutually_exclusive_group()
            grp.add_argument("--rest", dest="rest", action="store_const", const=True,
                             help="Force a full no-training window (deterministic rest)")
            grp.add_argument("--no-rest", dest="rest", action="store_const", const=False,
                             help="Make it advisory instead (clear the rest flag)")
            p.set_defaults(rest=None)
        else:
            p.add_argument("--rest", action="store_true",
                           help="Force a full no-training window (deterministic rest, no "
                                "LLM); omit for an advisory constraint the coach works around")

    def _add_replan_flags(p):
        grp = p.add_mutually_exclusive_group()
        grp.add_argument("--replan", dest="replan", action="store_const", const=True,
                         help="Escalate to plan-shaping and regenerate around it")
        grp.add_argument("--no-replan", dest="replan", action="store_const", const=False,
                         help="Keep out of the plan (honored by daily adapt only)")
        p.set_defaults(replan=None)

    # constraint add
    date_fmt = "YYYY-MM-DD, 'today', or an offset like +2d"
    cons_add = constraint_subparsers.add_parser(
        "add", help="Author a constraint over a day or range"
    )
    cons_add.set_defaults(func=run_constraint_add)
    cons_add.add_argument("title", help="The constraint, stated short "
                          "(e.g. 'no run Thursday')")
    cons_add.add_argument("--start", type=parse_single_date,
                          help=f"Start date ({date_fmt}; default: today)")
    cons_add.add_argument("--end", type=parse_single_date,
                          help=f"End date ({date_fmt}; default: --start)")
    cons_add.add_argument("--desc", "--description", dest="desc",
                          help="Optional richer context for the coach")
    _add_rest_flag(cons_add)
    _add_replan_flags(cons_add)

    # constraint edit
    cons_edit = constraint_subparsers.add_parser(
        "edit", help="Adjust scope / rest / text / replan"
    )
    cons_edit.set_defaults(func=run_constraint_edit)
    cons_edit.add_argument("id", type=int, help="Constraint ID to edit")
    cons_edit.add_argument("--title", help="New constraint title")
    cons_edit.add_argument("--start", type=parse_single_date,
                           help=f"New start date ({date_fmt}; moves --end too on a single-day "
                                "constraint)")
    cons_edit.add_argument("--end", type=parse_single_date,
                           help=f"New end date ({date_fmt})")
    cons_edit.add_argument("--desc", "--description", dest="desc",
                           help="New richer context ('' to clear)")
    _add_rest_flag(cons_edit, edit=True)
    _add_replan_flags(cons_edit)

    # constraint list
    cons_list = constraint_subparsers.add_parser(
        "list",
        help="List constraints from the current mesocycle onward",
        description=(
            "List constraints the coach works around. By default, shows everything from the "
            "start of the current mesocycle onward, plus "
            "all upcoming constraints. With no active mesocycle to anchor on (no plan yet), "
            "shows every constraint. Use --all to include past constraints too, or "
            "-d/-m/-M/-g to set the window explicitly."
        ),
    )
    cons_list.set_defaults(func=run_constraint_list)
    cons_list.add_argument("-v", "--verbose", action="store_true",
                           help="Show details for each constraint")
    cons_list.add_argument("-a", "--all", action="store_true",
                           help="Show every constraint, past ones included (drop the "
                                "mesocycle lower bound)")
    # No default window here: with no selector at all the handler anchors on the current
    # mesocycle, which is not a date the parser could name (DESIGN_constraints.md §4).
    add_selector_args(cons_list, meso=True, macro=True, goal=True, direction="forward")

    # constraint show
    cons_show = constraint_subparsers.add_parser(
        "show", help="Show one constraint in detail (incl. plan-shaping)"
    )
    cons_show.set_defaults(func=run_constraint_show)
    cons_show.add_argument("id", type=int, help="Constraint ID to display")

    # constraint rm
    cons_rm = constraint_subparsers.add_parser(
        "rm", help="End a constraint under way on yesterday, or delete one not started"
    )
    cons_rm.set_defaults(func=run_constraint_rm)
    cons_rm.add_argument("id", type=int, help="Constraint ID to remove")
    cons_rm.add_argument("--purge", action="store_true",
                         help="Delete the constraint for good, its past days included")

    # constraint wipe
    cons_wipe = constraint_subparsers.add_parser(
        "wipe", advanced=True, help="Wipe all constraints")
    cons_wipe.set_defaults(func=run_constraint_wipe)
    cons_wipe.add_argument("-y", "--yes", action="store_true",
                           help="Skip confirmation prompt")

    return constraint_parser
