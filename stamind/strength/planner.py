"""The strength planner (DESIGN_strength_tracking.md §9): selects sessions, calls the model,
and folds answers into proposals. `planner_prompt.py` holds the prompt; `planner_checks.py`
checks replies."""
import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from stamind import runtime
from stamind.config import config
from stamind.openrouter import openrouter_client
from stamind.sports import canonical_sport
from stamind.strength import history, prescription
from stamind.strength.planner_checks import (
    Answer, clean_session, jumps, mark_taper_light, refused_section, same_rows,
)
from stamind.strength.planner_prompt import (
    FILL_LOADS_BRIEF, Session, system_prompt, user_content,
)
from stamind.text import cyan
from stamind.output import step

STRENGTH = canonical_sport("strength_training")
LABEL = "strength_planner"

# A call that fails is tried once more; what a second failure costs depends on whether a
# session was to be written (§9).
MAX_ATTEMPTS = 2

# What this call reads of the profile. An edit to it is new evidence (§9, "An edit to the
# profile"); the two `settings` rows hold its fingerprint and when an edit was first seen.
PROFILE_KEYS = ("preferences", "chronic_injuries", "equipment", "weekly_schedule")
PROFILE_SEEN_KEY = "strength_profile_seen"
PROFILE_EDITED_KEY = "strength_profile_edited_at"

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
    # Each weighed `(date, sport_type)` and the history stamp read; written on apply (§9).
    checked: List[Tuple[str, str]] = field(default_factory=list)
    stamp: str = ""
    # Dates whose other sessions adapt must hold, named here without the week planner (§9).
    held_dates: List[str] = field(default_factory=list)
    # What the preview and morning briefing say when the kilograms were not rechecked.
    notice: Optional[str] = None
    # Entries the checks dropped, one line each, for the preview.
    dropped: List[str] = field(default_factory=list)


def proposal_fields(pass_: Optional["StrengthPass"]) -> Dict[str, Any]:
    """What a proposal carries about the strength pass, as keyword arguments, for the
    three commands that build one. `record_checks` below reads them back."""
    return {
        "strength_checks": tuple(pass_.checked) if pass_ else (),
        "strength_stamp": pass_.stamp if pass_ else "",
        "strength_notice": pass_.notice if pass_ else None,
        "strength_dropped": tuple(pass_.dropped) if pass_ else (),
    }


def record_checks(db: Any, proposal: Any) -> None:
    """Stamps each weighed session on apply or no-change (never on propose) with the history
    stamp read during the pass (§9)."""
    stamp = getattr(proposal, "strength_stamp", "")
    if not stamp:
        return
    for day, sport_type in getattr(proposal, "strength_checks", ()):
        session = db.get_workout(day, sport_type)
        if session and not session.get("removed"):
            db.record_strength_check(session["id"], stamp)


class StrengthPlannerFailed(Exception):
    """The call failed twice with a session to write in the proposal. A strength day with a
    brief and no exercises is worse than yesterday's schedule, so the proposal fails (§9)."""


# --- which sessions this call is about ---

def _brief_now(session: Dict[str, Any]) -> str:
    """A standing strength session's brief: what stands above the seam. A session written
    before phase 2 has old prose naming sets and reps there, so only its title line is
    kept — the exercise lines below replace the rest (§9)."""
    if session.get("prescribed_sets"):
        return prescription.brief_of(session.get("description"))
    return prescription.title_line(session.get("description")) or f"[{session['title']}]"


def _moved_from(
    entry: Dict[str, Any], live_by_slot: Dict[Tuple[str, str], Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """The strength session an entry carries to a new slot, or None when it carries none.

    A move writes the session at its destination under the lineage of the one it replaces
    (DESIGN_workout_revisions.md §4, §11), so it is the same session and keeps its
    kilograms.
    """
    named = entry.get("replaces_slot") or entry.get("replaces")
    if not named:
        return None
    if isinstance(named, dict):
        named = (named.get("date"), named.get("sport_type"))
    source = live_by_slot.get((named[0], canonical_sport(named[1] or "")))
    if source is None or canonical_sport(source["sport_type"]) != STRENGTH:
        return None
    return source


def _collect(
    entries: Sequence[Dict[str, Any]], live_sessions: Sequence[Dict[str, Any]],
    span_start: str, span_end: str, held: Sequence[Tuple[str, str]] = (),
) -> Tuple[List[Session], List[Session]]:
    """Splits strength sessions in the span into `(to_write, to_check)` (§9, §11.2).

    `held` marks slots kept on dates the proposal otherwise rewrites; unmentioned sessions
    on other mentioned dates are being removed and stay out.
    """
    live_by_slot = {
        (w["date"], canonical_sport(w["sport_type"])): w for w in live_sessions
        if not w.get("removed")
    }
    live_by_date = {
        day: w for (day, sport), w in live_by_slot.items() if sport == STRENGTH
    }
    to_write: List[Session] = []
    to_check: List[Session] = []
    answered: Set[str] = set()

    for entry in entries:
        if canonical_sport(entry.get("sport_type", "")) != STRENGTH:
            continue
        day = entry.get("date", "")
        if not (span_start <= day <= span_end):
            continue
        answered.add(day)
        kept = bool(entry.get("keep"))
        # The sets follow the lineage (§9). A session that arrives on a date carrying the
        # lineage of the one it replaces is the same session, so its kilograms come from
        # the slot it left, not from whatever stood where it landed. Both `workout
        # generate` and `workout adapt` say so with `replaces`.
        came_from = _moved_from(entry, live_by_slot)
        live = came_from or live_by_date.get(day)
        rows = list(live["prescribed_sets"]) if live else []
        brief = (
            _brief_now(live) if kept and live
            else prescription.collapse_brief(entry.get("description"))
        )
        # DESIGN_typed_strength_session.md §5: leave a kept typed session alone.
        if kept and live and brief.startswith(prescription.ATHLETE_WRITTEN_MARKER):
            continue
        session = Session(
            date=day, sport_type=entry.get("sport_type", "strength_training"),
            title=entry.get("title") or (live or {}).get("title") or "Strength",
            duration=entry.get("duration_minutes"), brief=brief, entry=entry, live=live,
            rows=rows, to_write=not rows,
        )
        (to_check if rows else to_write).append(session)

    # A standing session no answer named: the week planner kept it by saying nothing.
    mentioned = {
        entry.get("date", "") for entry in entries
        if span_start <= entry.get("date", "") <= span_end
    }
    held_here = {day for day, sport in held if canonical_sport(sport) == STRENGTH}
    for day, live in sorted(live_by_date.items()):
        if day in answered or not (span_start <= day <= span_end):
            continue
        if day in mentioned and day not in held_here:
            continue
        brief = _brief_now(live)
        if brief.startswith(prescription.ATHLETE_WRITTEN_MARKER):
            continue
        rows = list(live["prescribed_sets"])
        session = Session(
            date=day, sport_type=live["sport_type"], title=live["title"],
            duration=live.get("duration_minutes"), brief=brief, entry=None,
            live=live, rows=rows, to_write=not rows,
        )
        (to_check if rows else to_write).append(session)
    return to_write, to_check


def _weighed_before(session: Session, stamp: str, checks: Dict[int, str]) -> bool:
    """Whether this session's kilograms were already weighed against the evidence standing
    now — the rule that keeps a "keep" from being asked again the next morning with a fresh
    draw of randomness (§9)."""
    lineage_id = session.lineage_id
    return lineage_id is not None and checks.get(lineage_id, "") >= stamp


def _evidence(to_check: Sequence[Session]) -> Tuple[str, Dict[int, str]]:
    """The strength history's stamp, and what each session to check was last weighed
    against (§9). Marks the sessions weighed before the profile was last edited."""
    edited_at = _profile_edited_at()
    stamp = runtime.db.strength_history_stamp()
    checks = runtime.db.strength_checks_for(
        [s.lineage_id for s in to_check if s.lineage_id is not None]
    )
    for session in to_check:
        weighed = checks.get(session.lineage_id, "") if session.lineage_id else ""
        session.profile_edited = weighed < edited_at
    return stamp, checks


def _profile_edited_at() -> str:
    """When an edit to what this call reads of the profile was first seen, or "". A new
    edit bumps the strength history; the first fingerprint is only stored (§9)."""
    profile = config.user_profile
    seen = json.dumps({key: profile.get(key) for key in PROFILE_KEYS}, sort_keys=True,
                      default=str)
    fingerprint = hashlib.sha256(seen.encode("utf-8")).hexdigest()
    stored = runtime.db.get_setting(PROFILE_SEEN_KEY)
    if stored == fingerprint:
        return runtime.db.get_setting(PROFILE_EDITED_KEY) or ""
    runtime.db.set_setting(PROFILE_SEEN_KEY, fingerprint)
    if stored is None:
        return ""
    runtime.db.bump_strength_history()
    edited_at = runtime.db.strength_history_stamp()
    runtime.db.set_setting(PROFILE_EDITED_KEY, edited_at)
    return edited_at


def has_work(
    live_sessions: Sequence[Dict[str, Any]], span_start: str, span_end: str
) -> bool:
    """Whether a run in which the week planner changes nothing would still call the
    strength planner: a strength session in the span with no sets, or one whose kilograms
    were weighed before the strength history last changed (§9). The morning push asks this
    before it asks the week planner (DESIGN_quiet_morning.md §3)."""
    to_write, to_check = _collect([], live_sessions, span_start, span_end)
    if to_write:
        return True
    stamp, checks = _evidence(to_check)
    return any(not _weighed_before(s, stamp, checks) for s in to_check)


def _day_name(day: str) -> str:
    return f"{date.fromisoformat(day):%A}'s"


def _notice_for(days: Sequence[str]) -> str:
    named = [_day_name(day) for day in sorted(set(days))]
    if len(named) == 1:
        listed = named[0]
    else:
        listed = ", ".join(named[:-1]) + " and " + named[-1]
    return NOT_RECHECKED.format(days=listed)


# --- the pass ---

def run(
    entries: List[Dict[str, Any]], live_sessions: Sequence[Dict[str, Any]],
    span_start: str, span_end: str, today: str,
    profile: Optional[Dict[str, Any]], constraints: Sequence[Dict[str, Any]],
    reason_key: str, held: Sequence[Tuple[str, str]] = (), write_again: bool = False,
) -> Optional[StrengthPass]:
    """Mutates `entries` with strength sessions (kept moved ones return in `added`), or
    returns None when nothing is new; `write_again` serves `--strength-only`/`--fresh` (§9).
    Raises `StrengthPlannerFailed` if a session to write fails twice."""
    to_write, to_check = _collect(entries, live_sessions, span_start, span_end, held)
    if not to_write and not to_check:
        return None
    for session in to_check:
        session.asked_again = write_again
    stamp, checks = _evidence(to_check)
    fresh_evidence = [s for s in to_check if not _weighed_before(s, stamp, checks)]
    written_by_the_week_planner = any(
        s.entry is not None and not s.entry.get("keep") for s in to_write + to_check
    )
    if (not to_write and not fresh_evidence and not written_by_the_week_planner
            and not write_again):
        return None

    system = system_prompt()
    mesocycles = _mesocycles_for(to_write + to_check)
    user = user_content(
        to_write, to_check, history.build(today), today, profile, constraints, mesocycles
    )
    step(f"Querying OpenRouter to write {len(to_write)} strength session(s) and check "
         f"{len(to_check)}...", cyan)

    asked = _ask(system, user, to_write, _wait_notice(to_write, to_check),
                 history.last_lifted())
    if asked is None:
        return _all_kept(to_check)
    answers, dropped = asked
    mark_taper_light(answers, mesocycles)
    return _fold_in(answers, dropped, to_write, to_check, stamp, checks, reason_key)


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
        asked = _ask(system_prompt(), user, [session], "Picking the missing loads", {})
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
    """What the chat reads while the call runs: "Writing 2 strength sessions and checking
    1" (DESIGN_output_verbosity.md §8.2)."""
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
    system: str, user: str, to_write: Sequence[Session], notice: str,
    lifted: Dict[str, Tuple[str, float]],
) -> Optional[Tuple[Dict[str, Answer], List[str]]]:
    """The call, tried once more when it fails or comes back unusable — a session to write
    left unanswered, or one whose every exercise failed a check, is a failed call (§9).

    A load far above what the athlete last lifted is refused: asked again with the reason,
    then held at the load lifted (§9, "Checking the output").

    None when it failed twice with only sessions to check, which is a "keep" for all of
    them; it raises instead when a session was to be written.
    """
    last: Optional[Exception] = None
    refused = None
    for _attempt in range(MAX_ATTEMPTS):
        dropped: List[str] = []
        try:
            reply = _complete(system, user, notice)
        except Exception as e:
            last = e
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
        found = jumps(answers, lifted)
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
    """A failed call with only sessions to check is a "keep" for all of them: their sets
    stand, the week planner's changes are applied, and the athlete is told (§9). No check
    row is written, so the next adapt asks again."""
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
    to_check: Sequence[Session], stamp: str, checks: Dict[int, str], reason_key: str,
) -> StrengthPass:
    result = StrengthPass(stamp=stamp, dropped=dropped)
    for session in to_write:
        answer = answers[session.date]
        _write(session, answer.rows, answer.notes, result, reason_key,
               summary=answer.summary)
    for session in to_check:
        answer = answers.get(session.date)
        # New evidence, a new brief, a new duration or the athlete asking: without one of
        # those a kept session could come back at 142.5 where it stood at 145, for no reason
        # anyone can defend.
        weighed_already = (
            _weighed_before(session, stamp, checks) and not session.moved_on
            and not session.asked_again
        )
        if (answer is None or answer.keep or not answer.rows
                or weighed_already or same_rows(answer.rows, session.rows)):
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
    """Puts one written session into the proposal. A session the week planner never
    mentioned needs a row of its own, and its date's other sessions have to be held or
    adapt would remove Thursday's intervals over a kilogram (§9)."""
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
