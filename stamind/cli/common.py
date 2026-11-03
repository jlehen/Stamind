"""Shared helpers used across the CLI command modules.

The companion-voice line builders used to live here too; they moved to `cli/render/`
with the rest of that voice (DESIGN_render_persona.md §7). The strength comparison's
companion lines stayed, because `bot strength_ingest` prints them and a command module never
imports `cli/render/`.
"""
import textwrap
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from stamind import cycle_records, runtime
from stamind.config import config
from stamind.text import (
    blue, bold, capitalized, cmd, cyan, gray, green, magenta, render_table, visible_len,
    wrap_text, yellow,
)
from stamind.output import notice
from stamind.clock import (
    days_between, fmt_date, fmt_day, local_day, today_date, today_str as _today_str,
)
from stamind.strength import comparison, prescription, sets, vocabulary


def print_strength_notes(proposal) -> None:
    """What the strength planner could not do, under every preview that shows its work
    (DESIGN_strength_tracking.md §9).

    Two things: the exercises its output checks dropped, each naming the day and the name
    Stamind does not know, and the one sentence for a morning it could not recheck the
    kilograms at all. Shared by `workout generate`'s preview, `workout adapt`'s and the
    companion's, which is why it lives here rather than in whichever one printed it first.
    """
    for line in getattr(proposal, 'strength_dropped', ()):
        notice(line)
    if getattr(proposal, 'strength_notice', None):
        print(wrap_text(proposal.strength_notice))


def _mark(row: comparison.Row) -> str:
    """One exercise's mark in the table: '✓', 'swapped 2/3', 'lighter 0/2' (§2)."""
    counts = f" {row.counted}/{row.planned}"
    if row.mark == comparison.DONE:
        return green("✓")
    if row.mark == comparison.SWAPPED and row.counted >= row.planned:
        return "swapped"
    if row.mark == comparison.SWAPPED:
        return "swapped" + counts
    if row.mark == comparison.LIGHTER:
        return yellow("lighter" + counts)
    if row.mark == comparison.SHORT:
        return yellow("sets" + counts)
    if row.mark == comparison.NOT_DONE:
        return yellow("not done")
    if row.mark == comparison.OPTIONAL:
        return gray("optional" + counts)
    return gray("not planned")


def strength_table(w: Dict[str, Any], act: Dict[str, Any]) -> List[str]:
    """A past strength session's planned lines against the sets lifted, under its activity
    line: one row per exercise, then the totals (DESIGN_strength_planned_vs_done.md §2).
    Empty when the session has no planned lines or the sets are not read. Shared by
    `workout list -vv` and `workout compare`."""
    compared = comparison.compare_session(w, act)
    if compared is None:
        return []
    rows = [
        [vocabulary.words(row.exercise), prescription.spec(row.lines),
         sets.done_text(row.sets, row.exercise), _mark(row)]
        for row in compared.rows
    ]
    if compared.unnamed:
        rows.append([f"{sets.position_list(compared.unnamed)} unnamed", "", "", ""])
    lines = render_table(["Exercise", "Planned", "Done", ""], rows).splitlines()
    lines.append(comparison.totals_line(compared, comparison.carries_gym_log(act)))
    if act.get("discarded"):
        lines.append(sets.DISCARDED_LINE)
    return lines


def _difference_line(row: comparison.Row) -> Optional[str]:
    """One exercise that did not go as planned, in companion words; None for one that did,
    and for an optional one with nothing lifted (DESIGN_strength_planned_vs_done.md §2)."""
    words = vocabulary.words(row.exercise)
    name = capitalized(words)
    done = sets.done_text(row.sets, row.exercise)
    counts = f"{row.counted} of {row.planned} sets"
    if row.mark == comparison.SWAPPED:
        instead = next(one["exercise"] for one in row.sets if one["exercise"] != row.exercise)
        head = f"{capitalized(vocabulary.words(instead))} instead of {words}"
        if row.counted >= row.planned:
            return f"✅ {head}"
        return f"❌ {head}, {counts}"
    if row.mark == comparison.LIGHTER:
        return f"❌ {name}, lighter: {done} (planned {prescription.spec(row.lines)})"
    if row.mark == comparison.SHORT:
        return f"❌ {name}, {counts}: {done}"
    if row.mark == comparison.NOT_DONE:
        return f"❌ {name}, not done"
    if row.mark == comparison.NOT_PLANNED:
        return f"➕ {name} {done}"
    if row.mark != comparison.OPTIONAL or not row.sets:
        return None
    if not row.swapped:
        return f"➕ {name} {done} (optional)"
    instead = next(one["exercise"] for one in row.sets if one["exercise"] != row.exercise)
    done = sets.done_text(row.sets, instead)
    return f"➕ {capitalized(vocabulary.words(instead))} instead of {words} {done} (optional)"


def simple_comparison_lines(compared: comparison.Comparison, by_sets: bool) -> List[str]:
    """A strength session against its planned lines, in companion words: the totals, the
    exercises done as planned on one line, then each one that differed
    (DESIGN_strength_planned_vs_done.md §2). The words hold a colon, so the exercises done as
    planned are joined with semicolons (DESIGN_exercise_table.md §4). Shared by the calendar's
    day sheet and `bot strength_ingest`."""
    lines = [comparison.totals_line(compared, by_sets)]
    as_planned = [vocabulary.words(row.exercise) for row in compared.rows
                  if row.mark == comparison.DONE]
    if as_planned:
        lines.append("✅ " + capitalized("; ".join(as_planned)))
    for row in compared.rows:
        line = _difference_line(row)
        if line:
            lines.append(line)
    if compared.unnamed:
        lines.append(f"➕ {capitalized(sets.position_list(compared.unnamed))} unnamed")
    return lines


def ensure_recent_data(
    end_date: Optional[str] = None, no_pull: bool = False, force_pull: bool = False
) -> None:
    """Ensures Garmin data covering the recent metrics window is present and fresh,
    auto-pulling small/recent gaps and surfacing large backfills as a command. Warns
    if today's metrics are still unavailable afterward. `force_pull` bypasses the
    refresh-minutes throttle."""
    if no_pull:
        return
    end_date = end_date or _today_str()
    history_days = config.metrics_lookback_days
    start_date = (
        datetime.strptime(end_date, "%Y-%m-%d").date() - timedelta(days=history_days - 1)
    ).strftime("%Y-%m-%d")
    runtime.garmin.ensure_data(start_date, end_date, force=force_pull)

    today = _today_str()
    if end_date == today:
        rows = runtime.db.get_metrics_cache(start_date=today, end_date=today)
        present = bool(rows) and not (
            rows[0].get('rhr') is None and rows[0].get('hrv') is None
            and rows[0].get('sleep_score') is None and rows[0].get('stress') is None
        )
        if not present:
            notice(
                f"Note: Garmin metrics for today ({fmt_date(today)}) are not available yet.",
            )


def constraint_line(c: Dict[str, Any], needs_a_pass: bool = False) -> str:
    """One-line rendering of a constraint, for `constraint list`/`show`/`add` and `status`.

    Here rather than in `cli/constraints.py` because `status` also draws it, and its own
    hand-rolled copy had already drifted (DESIGN_constraint_honoring.md §4).

    `needs_a_pass` is `coach/honoring.py`'s answer, passed in rather than re-derived: this
    stays a renderer, and the one place that decides which tier owns a constraint stays the
    one place. Deciding it here is how the tag came to contradict the sweep (§8).
    """
    tags = ("no training" if c.get('rest') else "advisory") + (
        " · plan-shaping" if c.get('replan') else ""
    )
    if c.get('honored_at'):
        tags += " · honored"
    elif needs_a_pass:
        tags += " · not yet in the schedule"
    return (
        f"ID: {c['id']} | {yellow(c['title'])}: "
        f"{cyan(fmt_date(c['start_date']))} to {cyan(fmt_date(c['end_date']))} | {tags}"
    )


def report_unhonored(constraints: List[Dict[str, Any]]) -> None:
    """Names the constraints a rollback just un-honored (§8).

    The restored plan predates those honorings, so it cannot reflect them. Said after the
    fact, not before the `y`: the cost of the flag being cleared is one nudge and a cheap
    re-pass, which is not worth complicating a confirm over.
    """
    if not constraints:
        return
    names = ", ".join(f"[{c['id']}] {c['title']}" for c in constraints)
    notice(
        f"{len(constraints)} constraint(s) the restored plan predates are no longer "
        f"marked honored: {names}. Run " + cmd("workout generate") + " to build them "
        "back in.",
    )


def print_plan_cascade(objective_id: int) -> None:
    """The blast radius `goal rm --purge` and `plan rm` both print before asking — one
    renderer, so two copies cannot drift into disagreeing about one cascade
    (DESIGN_cli_noargs.md §b1)."""
    versions = runtime.db.get_macrocycle_versions(objective_id)
    mesocycles = sum(
        len(runtime.db.get_mesocycles_for_macrocycle(m['id'])) for m in versions
    )
    notes = sum(len(runtime.db.list_plan_feedback(m['id'])) for m in versions)
    orphaned = runtime.db.count_future_workouts_for_macrocycles(
        [m['id'] for m in versions], _today_str()
    )
    print(f"  - {len(versions)} periodization plan version(s)")
    print(f"  - {mesocycles} mesocycle(s)")
    print(f"  - {notes} plan feedback note(s)")
    # They go with their plan (DESIGN_cycle_retrospective.md §6).
    print(f"  - {len(runtime.db.get_retrospectives(objective_id))} retrospective record(s)")
    if orphaned:
        notice(
            f"  and leaves {orphaned} upcoming session(s) with no plan to explain "
            "them.",
        )


def print_retrospective(
    label: str, record: Dict[str, Any], pad: str, width: int, show_id: bool = False
) -> None:
    """One retrospective record: a heading that says how the record ended, then what it
    holds, indented under it. That is the numbers in gray, its lines, the athlete's words
    and the sentence that was said to them; a blank record says so
    (DESIGN_cycle_retrospective.md §8). `show_id` adds the ID that `plan retro redo` takes.
    Shared by `plan show -vv`, `plan retrospective` and `plan retro redo`."""
    heading = f"{bold(label)} ({cycle_records.ENDED_LABELS[record['ended_by']]})"
    if show_id:
        heading += f" [Retrospective ID: {record['id']}]"
    print(f"{pad}{heading}:")
    pad += "  "
    if record['body'] is None:
        print(pad + gray("not written yet"))
        return
    numbers, *lines = cycle_records.record_lines(record)
    if record['athlete_line']:
        lines.append(f"Said to the athlete: \"{record['athlete_line']}\"")
    print_indented(numbers, pad, width, gray)
    for line in lines:
        print_indented(line, pad, width)


# --- The plan's hanging-indent block (DESIGN_plan_feedback.md §4, §8) ---
# `plan show` and `plan retrospective` draw a mesocycle as a head line with its prose and
# metadata aligned under it; `plan diff` draws a changed field the same way. Here rather
# than in any of them, because whichever defined it first would own the others' layout.

def print_hanging(head: str, text: str, width: int, color_fn=None) -> str:
    """Prints ``text`` after ``head``, wrapped with continuation lines aligned under it.

    Returns the indent string so the caller can align the mesocycle's follow-up lines
    (dates, progress bar, prose) to the same column. A narrow client gets a plain
    2-space indent instead, since aligning under a long head leaves no usable width."""
    pad_len = visible_len(head)
    if width - pad_len < 24:
        pad_len = 2
    pad = " " * pad_len
    lines = textwrap.wrap(text or "", width=max(20, width - pad_len)) or [""]
    for i, line in enumerate(lines):
        print((head if i == 0 else pad) + (color_fn(line) if color_fn else line))
    return pad


def print_indented(text: str, pad: str, width: int, color_fn=None) -> None:
    """Prints wrapped prose at an existing mesocycle's indent."""
    for line in textwrap.wrap(text, width=max(20, width - len(pad))):
        print(pad + (color_fn(line) if color_fn else line))


def print_segments(pad: str, segments: list, width: int) -> None:
    """Prints already-coloured metadata segments joined by ' · ', breaking onto a new
    indented line rather than letting the terminal wrap them mid-word."""
    avail = max(20, width - len(pad))
    line = ""
    for seg in segments:
        if not seg:
            continue
        candidate = f"{line} · {seg}" if line else seg
        if line and visible_len(candidate) > avail:
            print(pad + line)
            line = seg
        else:
            line = candidate
    if line:
        print(pad + line)


def print_plan_goal(goal: dict, width: int) -> None:
    """The goal a plan is for, under the plan's header: its ID and title, then its sport
    and its date."""
    pad = print_hanging(
        f"{bold('Planned for')} [Goal ID: {goal['id']}]: ", goal['title'], width, cyan,
    )
    print_segments(
        pad, [magenta(goal['sport_type'].upper()), cyan(fmt_date(goal['target_date']))], width,
    )


def print_no_plan_yet(goal: dict) -> None:
    """Empty-state notice when a goal has no active macrocycle strategy yet."""
    notice(f"No active macrocycle strategy found for goal '{goal['title']}'.")
    print(green(f"Run {cmd('plan generate')} to create one."))


def deload_span(mesocycle: Dict[str, Any]) -> str:
    """'🔋 Deload Mon 2 Nov to Sun 8 Nov', the one string the terminal and the chat print for
    a mesocycle's deload (DESIGN_deload_weeks.md §11.2)."""
    return f"🔋 Deload {fmt_day(mesocycle['deload_start'])} to {fmt_day(mesocycle['end_date'])}"


def deload_line(mesocycle: Dict[str, Any]) -> str:
    """`deload_span` with its length: a first day written too early shows as a long deload."""
    days = days_between(mesocycle['deload_start'], mesocycle['end_date']) + 1
    return f"{deload_span(mesocycle)} ({days} day{'s' if days != 1 else ''})"


def strength_line(mesocycle: Dict[str, Any]) -> str:
    """'Strength: holds' (DESIGN_strength_season.md §6)."""
    return f"Strength: {mesocycle['strength_aim']}s"


def in_deload(mesocycle: Dict[str, Any], day: str) -> bool:
    """Whether `day` falls from the mesocycle's `deload_start` to its `end_date`."""
    start = mesocycle.get('deload_start')
    return bool(start) and start <= day <= mesocycle['end_date']


def deload_progress(mesocycle: Dict[str, Any], today: str) -> str:
    """'starts tomorrow', 'starts in 2 days' or 'day 3 of 7'."""
    start = mesocycle['deload_start']
    ahead = days_between(today, start)
    if ahead == 1:
        return "starts tomorrow"
    if ahead > 1:
        return f"starts in {ahead} days"
    return f"day {1 - ahead} of {days_between(start, mesocycle['end_date']) + 1}"


def deload_heads(workouts: List[Dict[str, Any]]) -> Dict[int, str]:
    """Each listed deload's line, by the position of the row it goes before: the first row
    inside that deload (DESIGN_deload_weeks.md §11.2). `workouts` runs in date order."""
    if not workouts:
        return {}
    mesocycles = runtime.db.get_mesocycle_timeline(workouts[0]['date'], workouts[-1]['date'])
    heads = {}
    for mesocycle in mesocycles:
        inside = [i for i, w in enumerate(workouts) if in_deload(mesocycle, w['date'])]
        if not inside:
            continue
        heads[inside[0]] = deload_span(mesocycle)
    return heads


def print_mesocycle_head(span: Dict[str, Any], id_label: str, width: int) -> str:
    """One entry of a mesocycle timeline, down to its progress bar: the status and the
    name, then the ID, the dates and the length, then the bar. `span` is a mesocycle or a
    retrospective record: anything with a name and two dates. Shared by `plan show` and
    `plan retrospective`. Returns the indent the entry's other lines align to."""
    today = today_date()
    start = datetime.strptime(span['start_date'], "%Y-%m-%d").date()
    end = datetime.strptime(span['end_date'], "%Y-%m-%d").date()
    total_days = max(1, (end - start).days + 1)

    # The bar shares its line with the day counter, so it has to shrink on a
    # narrow client rather than pushing the counter past the wrap width.
    bar_length = min(20, max(8, width - 30))
    is_active = start <= today <= end
    if end < today:
        status_str = gray("[DONE]  ")
        bar = gray("=" * bar_length)
        extra = ""
    elif is_active:
        status_str = green("[ACTIVE]")
        days_passed = max(1, min((today - start).days + 1, total_days))
        filled = max(0, min(round(bar_length * days_passed / total_days), bar_length))
        bar = green("=" * filled) + gray("." * (bar_length - filled))
        extra = green(f" Day {days_passed}/{total_days}")
    else:
        status_str = blue("[FUTURE]")
        bar = gray("." * bar_length)
        extra = ""

    if total_days < 7:
        duration_desc = f"{total_days} days"
    elif total_days % 7 == 0:
        duration_desc = f"{total_days // 7} weeks"
    else:
        duration_desc = f"{total_days / 7:.1f} weeks"

    prefix = green("|->") if is_active else "|--"
    pad = print_hanging(
        f"{prefix} {status_str} ", span['name'], width, green if is_active else None
    )
    print_segments(
        pad,
        [
            id_label,
            f"{cyan(fmt_date(span['start_date']))} -> {cyan(fmt_date(span['end_date']))}",
            duration_desc,
        ],
        width,
    )
    print(f"{pad}[{bar}]{extra}")
    return pad


def print_mesocycle_rule(pad: str, width: int) -> None:
    """The line that closes one entry of a mesocycle timeline."""
    print(pad + gray("-" * min(40, max(10, width - len(pad)))))


def print_feedback_notes(notes: List[dict], width: int, indent: str = "") -> None:
    """The log's one rendering — '[id] date · plan-level|<mesocycle> · text', oldest first —
    shared by the listing, `plan show` and `plan diff` (DESIGN_plan_feedback.md §4)."""
    for n in notes:
        filing = n.get('mesocycle_name') or 'plan-level'
        date = local_day(n['created_at'])
        print_hanging(
            f"{indent}{gray('[' + str(n['id']) + ']')} {cyan(fmt_date(date))} "
            f"· {magenta(filing)} · ",
            n['text'], width,
        )


def add_feedback_note(macro: dict, text: str, meso: Optional[dict] = None) -> None:
    """Appends one note to the plan's log and echoes it (DESIGN_plan_feedback.md §4).

    Here rather than in `cli/plans/feedback.py` because `plan generate --feedback` files a
    note too, and `plan feedback --replan` runs `plan generate`: each command file holding
    the other's helper is the import cycle AGENTS.md says to move the shared code out of.
    """
    note_id = runtime.db.add_plan_feedback(macro['id'], text, meso['id'] if meso else None)
    filing = f"filed: {meso['name']}" if meso else "plan-level"
    print(green(f"Noted [id {note_id}, {filing}]: ") + f"\"{text}\"")
