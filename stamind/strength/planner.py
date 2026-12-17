"""The strength planner (DESIGN_strength_tracking.md §9): calls the model about the sessions
`planner_sessions.py` selects, and folds answers into proposals. `planner_prompt.py` holds the
prompt; `planner_checks.py` checks replies."""
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

from stamind import runtime
from stamind.openrouter import openrouter_client
from stamind.strength import history, planner_sessions, prescription
from stamind.strength.planner_checks import (
    Answer, clean_session, full_list_wanted, jumps, mark_taper_light, refused_section,
    same_rows,
)
from stamind.strength.planner_prompt import (
    FILL_LOADS_BRIEF, Session, constraints_for, keys_in, system_prompt, user_content,
)
from stamind.text import cyan, wrap_text
from stamind.output import step

LABEL = "strength_planner"

# A call that fails is tried once more; what a second failure costs depends on whether a
# session was to be written (§9).
MAX_ATTEMPTS = 2

NOT_RECHECKED = (
    "I could not recheck {days} kilograms this morning. They stand as written, and I will "
    "look again tomorrow."
)


@dataclass
class StrengthPass:
    """What the strength planner did to a proposal, for the caller to fold in (§9)."""
    # Sessions to add: a kept session whose kilograms moved that the week planner omitted.
    added: List[Dict[str, Any]] = field(default_factory=list)
    # One sentence per changed session; the proposal's reason when nothing else changed.
    reasons: List[str] = field(default_factory=list)
    # Each weighed `(date, sport_type)`, history stamp and day constraints read (§9).
    checked: List[Tuple[str, str]] = field(default_factory=list)
    stamp: str = ""
    constraints: Dict[str, str] = field(default_factory=dict)
    # The date of each row in `added`; `_hold_around` holds their other sessions unless the
    # week planner wrote for the date (§9).
    held_dates: List[str] = field(default_factory=list)
    notice: Optional[str] = None
    dropped: List[str] = field(default_factory=list)


def proposal_fields(pass_: Optional["StrengthPass"]) -> Dict[str, Any]:
    """Proposal keyword arguments for the strength pass, read back by `record_checks`."""
    return {
        "strength_checks": tuple(pass_.checked) if pass_ else (),
        "strength_stamp": pass_.stamp if pass_ else "",
        "strength_constraints": tuple(sorted(pass_.constraints.items())) if pass_ else (),
        "strength_notice": pass_.notice if pass_ else None,
        "strength_dropped": tuple(pass_.dropped) if pass_ else (),
    }


def record_checks(db: Any, proposal: Any) -> None:
    """Stamps each weighed session on apply or no-change (never on propose) with the history
    stamp and day constraints read during the pass (§9)."""
    checks = getattr(proposal, "strength_checks", ())
    if not checks:
        return
    stamp = getattr(proposal, "strength_stamp", "")
    constraints = dict(getattr(proposal, "strength_constraints", ()))
    for day, sport_type in checks:
        session = db.get_workout(day, sport_type)
        if session and not session.get("removed"):
            db.record_strength_check(session["id"], stamp, constraints.get(day, ""))


class StrengthPlannerFailed(Exception):
    """The call failed twice with a session to write in the proposal, so the proposal fails (§9)."""


def _day_name(day: str) -> str:
    return f"{date.fromisoformat(day):%A}'s"


def _notice_for(days: Sequence[str]) -> str:
    named = [_day_name(day) for day in sorted(set(days))]
    if len(named) == 1:
        listed = named[0]
    else:
        listed = ", ".join(named[:-1]) + " and " + named[-1]
    return NOT_RECHECKED.format(days=listed)


def run(
    entries: List[Dict[str, Any]], live_sessions: Sequence[Dict[str, Any]],
    span_start: str, span_end: str, today: str,
    profile: Optional[Dict[str, Any]], constraints: Sequence[Dict[str, Any]],
    reason_key: str, held: Sequence[Tuple[str, str]] = (), write_again: bool = False,
    short_list: bool = False, nearest: Optional[Sequence[str]] = None,
) -> Optional[StrengthPass]:
    """Mutates `entries` with strength sessions (kept moved ones return in `added`), or
    returns None when nothing is new; `write_again` serves `--strength-only`/`--fresh` (§9);
    `short_list` serves `workout adapt` and `workout tweak` (DESIGN_exercise_table.md §7);
    `nearest` names the two nearest gym days when `workout tweak` narrowed the span.
    Raises `StrengthPlannerFailed` if a session to write fails twice."""
    to_write, to_check = planner_sessions.collect(
        entries, live_sessions, span_start, span_end, held
    )
    if not to_write and not to_check:
        return None
    for session in to_check:
        session.asked_again = write_again
    stamp, checks = planner_sessions.evidence(to_check, constraints)
    if not write_again:
        to_check = planner_sessions.limit(to_write, to_check, nearest)
    fresh_evidence = [
        s for s in to_check
        if not planner_sessions.weighed_before(s, stamp, checks) or s.constraints_changed
    ]
    written_by_the_week_planner = any(
        planner_sessions.written_this_run(s) for s in to_write + to_check
    )
    if (not to_write and not fresh_evidence and not written_by_the_week_planner
            and not write_again):
        return None

    mesocycles = _mesocycles_for(to_write + to_check)
    user = user_content(
        to_write, to_check, history.build(today), today, profile, constraints, mesocycles
    )
    step(f"Querying OpenRouter to write {len(to_write)} strength session(s) and check "
         f"{len(to_check)}...", cyan)

    keys: List[str] = []
    if short_list:
        keys = keys_in(user)
    asked = _ask(user, to_write, _wait_notice(to_write, to_check), history.last_lifted(),
                 keys, ceilings=history.note_ceilings(today))
    if asked is None:
        return _all_kept(to_check)
    answers, dropped = asked
    mark_taper_light(answers, mesocycles)
    return _fold_in(
        answers, dropped, to_write, to_check, stamp, checks, constraints, reason_key
    )


def fill_loads(
    workout: Dict[str, Any], rows: Sequence[Dict[str, Any]], today: str,
    profile: Optional[Dict[str, Any]], constraints: Sequence[Dict[str, Any]],
) -> Dict[str, float]:
    """Asks the strength planner about one typed session alone, returning the answer's last
    positive load per exercise, or {} on a second failure (DESIGN_typed_strength_session.md §4)."""
    day = workout["date"]
    session = Session(
        date=day, sport_type=workout["sport_type"], title=workout["title"],
        duration=workout.get("duration_minutes"), brief=FILL_LOADS_BRIEF,
        entry=None, live=workout, rows=list(rows), to_write=True,
    )
    mesocycles = _mesocycles_for([session])
    user = user_content(
        [session], [], history.build(today), today, profile, constraints, mesocycles
    )
    step(f"Querying OpenRouter to pick missing loads for {day}...", cyan)
    try:
        asked = _ask(user, [session], "Picking the missing loads", {})
    except StrengthPlannerFailed:
        return {}
    if asked is None:
        return {}
    answers, _dropped = asked
    last = {row["exercise"]: row.get("load_kg") for row in answers[day].rows}
    return {ex: kg for ex, kg in last.items() if kg is not None and kg > 0}


def _mesocycles_for(sessions: Sequence[Session]) -> Dict[str, Any]:
    """The mesocycle covering each date the call was asked about, one lookup per date."""
    return {
        day: runtime.db.get_covering_mesocycle(day)
        for day in sorted({session.date for session in sessions})
    }


def _wait_notice(to_write: Sequence[Session], to_check: Sequence[Session]) -> str:
    """What the chat reads while the call runs (DESIGN_output_verbosity.md §8.2)."""
    written = _strength_sessions(len(to_write))
    if to_write and to_check:
        return f"Writing {written} and checking {len(to_check)}"
    if to_write:
        return f"Writing {written}"
    return f"Checking {_strength_sessions(len(to_check))}"


def _strength_sessions(count: int) -> str:
    if count == 1:
        return "1 strength session"
    return f"{count} strength sessions"


def _ask(
    user: str, to_write: Sequence[Session], notice: str,
    lifted: Dict[str, Tuple[str, float]], short_list: Sequence[str] = (),
    ceilings: Optional[Dict[str, float]] = None,
) -> Optional[Tuple[Dict[str, Answer], List[str]]]:
    """Retries once on failure or a refused load jump; raises when `to_write` fails (§9).
    A reply to the short list that asks for more is asked again with the full list, which
    keeps attempts of its own (DESIGN_exercise_table.md §7)."""
    system = system_prompt(short_list)
    last: Optional[Exception] = None
    refused = None
    attempt = 0
    while attempt < MAX_ATTEMPTS:
        attempt += 1
        dropped: List[str] = []
        try:
            reply = _complete(system, user, notice)
        except Exception as e:
            last = e
            continue
        why = full_list_wanted(reply, short_list)
        if why:
            step(wrap_text(why))
            short_list, system, attempt = (), system_prompt(), 0
            continue
        if reply.get("need_full_list"):
            last = ValueError("asked for the full exercise list while holding it")
            continue
        answers = {
            str(raw.get("date")): clean_session(raw, dropped)
            for raw in reply.get("sessions") or []
            if isinstance(raw, dict)
        }
        blank = Answer([], False, "", "")
        missing = [s.date for s in to_write if not answers.get(s.date, blank).rows]
        if missing:
            last = ValueError(f"no usable exercises came back for {', '.join(missing)}")
            continue
        found = jumps(answers, lifted, ceilings)
        if not found:
            return answers, dropped
        refused = (answers, dropped, found)
        user += refused_section(found)
    if refused is not None:
        answers, dropped, found = refused
        dropped.extend(jump.hold() for jump in found)
        return answers, dropped
    if to_write:
        raise StrengthPlannerFailed(str(last))
    return None


def _complete(system: str, user: str, notice: str) -> Dict[str, Any]:
    return openrouter_client.complete(system, user, label=LABEL, wait_notice=notice)


def _all_kept(to_check: Sequence[Session]) -> StrengthPass:
    """A failed call with only sessions to check keeps them all, tells the athlete, and
    writes no check row, so the next adapt asks again (§9)."""
    result = StrengthPass(notice=_notice_for([s.date for s in to_check]))
    for session in to_check:
        _keep(session)
    return result


def _keep(session: Session) -> None:
    """A session whose kilograms stand. When the week planner revised it, its rows are
    copied under the new brief, so the description and the rows never disagree (§9)."""
    if session.entry is None:
        return
    session.entry["description"] = prescription.rebrief(
        session.live.get("description"), session.brief
    )
    session.entry["prescribed_sets"] = list(session.rows)
    # The short line goes with the sets it describes (DESIGN_short_messages.md §7).
    session.entry["summary"] = session.live.get("summary")


def _fold_in(
    answers: Dict[str, Answer], dropped: List[str], to_write: Sequence[Session],
    to_check: Sequence[Session], stamp: str, checks: Dict[int, str],
    constraints: Sequence[Dict[str, Any]], reason_key: str,
) -> StrengthPass:
    day_constraints = {
        s.date: constraints_for(s.date, constraints) for s in (*to_write, *to_check)
    }
    result = StrengthPass(stamp=stamp, constraints=day_constraints, dropped=dropped)
    for session in to_write:
        answer = answers[session.date]
        _write(session, answer.rows, answer.notes, result, reason_key,
               summary=answer.summary)
    for session in to_check:
        answer = answers.get(session.date)
        rewritten = bool(session.rewrite_ground)
        weighed_already = planner_sessions.weighed_before(session, stamp, checks) and not rewritten
        if (answer is None or answer.keep or not answer.rows or weighed_already
                or same_rows(answer.rows, session.rows, compare_cue=rewritten)):
            _keep(session)
            result.checked.append((session.date, session.sport_type))
            continue
        _write(session, answer.rows, answer.notes, result, reason_key,
               reason=answer.reason, summary=answer.summary, change=answer.change)
    return result


def _write(
    session: Session, rows: List[Dict[str, Any]], notes: str, result: StrengthPass,
    reason_key: str, reason: str = "", summary: str = "", change: str = "",
) -> None:
    """Puts one written session into the proposal. One the week planner wrote no row for
    gets a row of its own, and its date goes in `held_dates` for `_hold_around` (§9)."""
    description = prescription.render_description(session.brief, rows, notes)
    result.checked.append((session.date, session.sport_type))
    if reason:
        result.reasons.append(reason)
    if session.entry is not None:
        session.entry["description"] = description
        session.entry["prescribed_sets"] = rows
        session.entry["summary"] = summary or None
        session.entry.pop("keep", None)
        session.entry.pop("unmentioned", None)
        if reason:
            session.entry[reason_key] = reason
        # The week planner's line stands where it wrote one (DESIGN_short_messages.md §7).
        if change and not session.entry.get("change"):
            session.entry["change"] = change
        return
    live = session.live or {}
    result.added.append({
        "date": session.date,
        "sport_type": session.sport_type,
        "title": session.title,
        "short_name": live.get("short_name"),
        "summary": summary or None,
        "description": description,
        "duration_minutes": live.get("duration_minutes"),
        "rpe": live.get("rpe"),
        "tss": live.get("tss"),
        "benchmark_type": live.get("benchmark_type"),
        "macrocycle_id": live.get("macrocycle_id"),
        "prescribed_sets": rows,
        reason_key: reason or None,
        "change": change or None,
    })
    result.held_dates.append(session.date)
