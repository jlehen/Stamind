"""`strength write`: replace a gym session with one the athlete typed or pasted
(DESIGN_typed_strength_session.md).

Never imports `cli/queue.py` (the queue imports this kind; `queue_kind.py` docstring) and keeps
`openrouter` and `strength.planner` deferred inside the functions that call them
(ARCHITECTURE.md §14).
"""
import argparse
import itertools
from typing import Any, Dict, List, Optional, Sequence, Tuple

from stamind import clock, runtime
from stamind.chat.routing import COACH_RUN
from stamind.cli.bot import hand_off
from stamind.cli.bot.extraction import (
    CAPTURE_ROLE, NEVER_FILL_RULE, capture_call, dated_context, use_fast_model, valid_date,
)
from stamind.clock import days_between, fmt_day, parse_date, today_str
from stamind.output import notice
from stamind.prompt import Choice, athlete_watching
from stamind.queue_kind import QUESTION, STALE, YES, YES_NO, Kind, queue_replacing
from stamind.sports import canonical_sport
from stamind.strength import history, planner_checks, prescription, sets, vocabulary
from stamind.text import cmd, wrap_text

KIND = "typed_session"
LABEL = "strength_write"
STRENGTH = canonical_sport("strength_training")
FILL = 2
FILL_LABEL = "Yes, and let the coach pick the missing loads"
REASON = "On request: the athlete wrote this session."
BRIEF_TAIL = "The coach keeps it as written unless the metrics call for a change."
CLOSED_LINE = (
    "I left that session as it is: it changed, or its day went by, since you wrote this. "
    "Send it again if you still want it."
)
CHAT_NO_HINT = " If that was a message for your coach, send it again without the “3x5” numbers."

READ_PROMPT = (
    CAPTURE_ROLE
    + "## TASK\n\n"
    "{dated}\n\n"
    "The athlete typed or pasted a gym session. Read it into structured lines and nothing else.\n"
    "- Match each exercise to one key from EXERCISES STAMIND KNOWS, spelled exactly as written\n"
    "  there. Prefer the plainest key that fits over a variant the athlete did not mention.\n"
    "  Write a chain (keys joined with `>`) only when the message explicitly says the movements\n"
    "  are done as one set with no rest. \"Superset\" or \"alternate\" stays separate lines plus\n"
    "  a note.\n"
    "- Put any exercise name the list has nothing like in \"unknown\" (the athlete's words) and\n"
    "  leave it out of \"exercises\".\n"
    "- Put any line missing its sets or reps in \"incomplete\" (the athlete's words) and leave\n"
    "  it out of \"exercises\".\n"
    "- Keep a rep range (\"3x4-6\") as reps_low=4, reps_high=6. For a fixed count, set reps_high\n"
    "  equal to reps_low, never null. For seconds (\"3x45 s\") set \"unit\": \"s\" and put the\n"
    "  seconds in reps_low and reps_high; for metres (\"3x40 m\") set \"unit\": \"m\" and put the\n"
    "  metres there. Omit \"unit\" for ordinary reps.\n"
    "- Keep every ramp or load step as its own entry in the order typed. Set \"load_kg\" to null\n"
    "  when no load was typed for that line.\n"
    "- Copy what a line says about how to do that exercise ('2 RIR', '3 s down') into its\n"
    "  \"cue\", in the athlete's words, or omit it when none.\n"
    "- Set \"optional\" to true on a line the athlete calls optional ('optional', 'if time'),\n"
    "  or omit it. Optional is about the whole exercise: set it on every entry of that exercise,\n"
    "  warm-up entries included. A mark on some of its entries only does nothing.\n"
    "- Set \"date\" to YYYY-MM-DD when the message names a day (\"today\", \"tomorrow\",\n"
    "  \"Thursday\"), or null when it names none.\n"
    "- Copy anything the message says about the session beyond the lines (such as \"superset\n"
    "  the row and the split squats\") into \"notes\" in the athlete's own words, or null.\n"
    + NEVER_FILL_RULE
    + "\n## EXERCISES STAMIND KNOWS\n"
    "{names}\n\n"
    "## RESPONSE FORMAT\n\n"
    "You MUST respond with a JSON object containing:\n"
    "{{\n"
    '  "date": "YYYY-MM-DD or null",\n'
    '  "exercises": [\n'
    '    {{"exercise": "SQUAT/BELT_SQUAT", "sets": 3, "reps_low": 5, "reps_high": 5,\n'
    '     "load_kg": 140}},\n'
    '    {{"exercise": "SQUAT/BODY_WEIGHT_WALL_SQUAT", "sets": 2, "reps_low": 30,\n'
    '     "reps_high": 45, "unit": "s", "load_kg": null, "cue": "effort or execution cue"}},\n'
    '    {{"exercise": "ROW/FACE_PULL", "sets": 2, "reps_low": 12, "reps_high": 15,\n'
    '     "load_kg": 20, "optional": true}}\n'
    '  ],\n'
    '  "unknown": ["athlete words for any unmatched exercise"],\n'
    '  "incomplete": ["athlete words for any line missing sets or reps"],\n'
    '  "notes": "session notes in the athlete\'s own words, or null"\n'
    "}}\n"
)


def _day_label(day: str, today: str) -> str:
    """'Monday' within the coming seven days, else 'Mon 14 Dec'."""
    if 0 <= days_between(today, day) < 7:
        return parse_date(day).strftime("%A")
    return fmt_day(day)


def _short_name(key: str) -> str:
    """Exercise name without its category: 'belt squat', or the chain's arrow words (§7.8)."""
    text = vocabulary.words(key)
    return text if vocabulary.CHAIN_JOINER in key else text.rpartition(": ")[2]


def _is_bodyweight(key: str) -> bool:
    """Whether every movement in `key` (one exercise or a chain) needs no load gear (§2)."""
    parts = [vocabulary.get(part) for part in vocabulary.parts(key)]
    return bool(parts) and all(known is not None and known.bodyweight for known in parts)


def _strength_workout(day: str) -> Optional[Dict[str, Any]]:
    workout = runtime.db.get_workout(day, STRENGTH)
    if workout is None or workout.get("removed"):
        return None
    return workout


def _session_done(day: str) -> bool:
    """Whether `day`'s strength session already has a matching stored activity (§2)."""
    activities = runtime.db.get_completed_activities(start_date=day, end_date=day)
    if not activities:
        return False
    return runtime.coach_service._today_workout_completed(day, activities, sport=STRENGTH)


def _live_if_standing(day: str, revision_id: Optional[int]) -> Optional[Dict[str, Any]]:
    """The live strength session when the read-back still stands, else None: its day is not
    over, `revision_id` is still live, and the session is not done (§4)."""
    if day < today_str():
        return None
    workout = _strength_workout(day)
    if workout is None or workout["revision_id"] != revision_id or _session_done(day):
        return None
    return workout


def _parse_reply(data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str], str]:
    """Checks returned exercises via `clean_exercise` and collects 'Not written:' lines (§2–§3)."""
    def strings(raw: Any) -> List[str]:
        if not isinstance(raw, list):
            return []
        return [str(x).strip() for x in raw if x is not None and str(x).strip()]

    rows: List[Dict[str, Any]] = []
    unreadable: List[str] = []
    raw_exercises = data.get("exercises")
    for entry in raw_exercises if isinstance(raw_exercises, list) else []:
        cleaned = planner_checks.clean_exercise(entry)
        if cleaned is None:
            said = entry.get("exercise") if isinstance(entry, dict) else entry
            unreadable.append(str(said or entry).strip() or "?")
            continue
        rows.append(cleaned)
    not_written = [
        *(f"Not written: “{n}”, no exercise I know by that name."
          for n in strings(data.get("unknown"))),
        *(f"Not written: “{n}”: say how many sets and reps."
          for n in strings(data.get("incomplete"))),
        *(f"Not written: “{n}”: I could not read it." for n in unreadable),
    ]
    raw_notes = data.get("notes")
    return rows, not_written, raw_notes.strip() if isinstance(raw_notes, str) else ""


def _fill_from_history(rows: List[Dict[str, Any]]) -> Tuple[Dict[str, str], List[str]]:
    """Fills missing loads from `history.last_lifted` in place, skipping bodyweight exercises
    and any exercise with a typed load on another line (§2)."""
    has_typed = {row["exercise"] for row in rows if row.get("load_kg") is not None}
    lifted = history.last_lifted()
    filled_from: Dict[str, str] = {}
    missing: List[str] = []
    for row in rows:
        exercise = row["exercise"]
        if row.get("load_kg") is not None or exercise in has_typed or _is_bodyweight(exercise):
            continue
        if exercise in lifted:
            on_day, kg = lifted[exercise]
            row["load_kg"] = kg
            filled_from[exercise] = on_day
            continue
        if exercise not in missing:
            missing.append(exercise)
    return filled_from, missing


def _read_back(
    day: str, today: str, workout: Dict[str, Any], rows: Sequence[Dict[str, Any]],
    notes: str, filled_from: Dict[str, str], not_written: Sequence[str],
    missing: Sequence[str],
) -> str:
    """Builds the read-back shown before writing (§1, §2, §4)."""
    poss = f"{_day_label(day, today)}'s"
    lines = [f"{poss} gym session, as you wrote it:"]
    keys = [ex for ex, _ in itertools.groupby(row["exercise"] for row in rows)]
    for key, line in zip(keys, prescription.exercise_lines(rows)):
        if key in filled_from:
            line += f" (your last sets, {fmt_day(filled_from[key])})"
        lines.append(line)
    if notes:
        lines.append(f"“{notes}”")
    lines.extend(not_written)
    lines.extend(_no_load_line(ex) for ex in missing)
    count = len({row["exercise"] for row in workout.get("prescribed_sets") or []})
    if count == 1:
        suffix = " (1 exercise)"
    elif count:
        suffix = f" ({count} exercises)"
    else:
        suffix = ""
    lines.append(f"This replaces “{workout['title']}”{suffix}.")
    lines.append(f"Shall I make this {poss} session?")
    return "\n".join(lines)


def _write_revision(
    workout: Dict[str, Any], rows: Sequence[Dict[str, Any]], notes: str,
    change_note: Optional[str] = None,
) -> int:
    """Appends one `tweak` revision holding `rows` and returns its live revision id (§4)."""
    day = workout["date"]
    light = any(row.get("light") for row in workout.get("prescribed_sets") or [])
    written_rows = [{**row, "light": light} for row in rows]
    names = ", ".join(dict.fromkeys(_short_name(row["exercise"]) for row in written_rows))
    brief = f"{prescription.ATHLETE_WRITTEN_MARKER} {names}. {BRIEF_TAIL}"
    note = change_note or f"{_day_label(day, today_str())}'s gym session is now: {names}."
    with runtime.db.workout_change(
        kind="tweak", summary=note, macrocycle_id=workout.get("macrocycle_id"), note=note,
    ) as change:
        appended = change.append(
            date=day, sport_type=workout["sport_type"], title=workout["title"],
            short_name=workout.get("short_name"), summary=f"Your own session: {names}.",
            description=prescription.render_description(brief, written_rows, notes),
            duration_minutes=workout.get("duration_minutes"),
            rpe=workout.get("rpe"), tss=workout.get("tss"),
            reason=REASON, prescribed_sets=written_rows,
        )
    return appended if appended is not None else workout["revision_id"]


def _write_if_standing(
    day: str, revision_id: int, rows: Sequence[Dict[str, Any]], notes: str,
) -> Optional[int]:
    """Checks under the week lock that the read-back still stands, then writes (§4)."""
    with runtime.db.week_lock():
        workout = _live_if_standing(day, revision_id)
        if workout is None:
            return None
        return _write_revision(workout, rows, notes)


def _left_line(day: str) -> str:
    base = f"Okay, I left {_day_label(day, today_str())}'s session as it is."
    return base + CHAT_NO_HINT if athlete_watching() else base


def _done_line(day: str, today: str) -> str:
    return f"Done. {_day_label(day, today)}'s gym session is the one you wrote."


def _no_load_line(exercise: str) -> str:
    return f"No load for {_short_name(exercise)}: I have none on record."


def _fill_missing_loads(
    day: str, expected_rev: Optional[int], rows: Sequence[Dict[str, Any]], notes: str,
    missing: Sequence[str],
) -> None:
    """Asks `planner.fill_loads` for missing loads under the week lock and writes a second
    `tweak` change for any loads returned (§4)."""
    from stamind.strength import planner

    with runtime.db.week_lock():
        workout = _live_if_standing(day, expected_rev)
        if workout is None:
            print(wrap_text(CLOSED_LINE))
            return
        today = today_str()
        loads = planner.fill_loads(
            workout, rows, today, runtime.coach_service._effective_profile(),
            runtime.db.get_constraints(day, day),
        )
        filled = {ex: loads[ex] for ex in missing if ex in loads}
        still_missing = [ex for ex in missing if ex not in loads]
        if filled:
            updated = [
                {**row, "load_kg": filled.get(row["exercise"], row.get("load_kg"))}
                for row in rows
            ]
            picked = ", ".join(
                f"{_short_name(ex)} {sets.fmt_kg(kg)} kg" for ex, kg in filled.items()
            )
            line = f"Picked loads for {_day_label(day, today)}'s gym session: {picked}."
            _write_revision(workout, updated, notes, change_note=line)
            print(wrap_text(line))
        for exercise in still_missing:
            print(wrap_text(
                f"I could not get a load for {_short_name(exercise)}. Its kg box is empty."
            ))


def fill_queued_loads(item: Dict[str, Any]) -> None:
    """`GOES_ON` target for the third answer of `typed_session` (§4)."""
    payload = item["payload"]
    _fill_missing_loads(
        payload["date"], payload.get("written_revision_id"),
        payload["rows"], payload["notes"], payload["missing"],
    )


def _nothing_written(line: str, text: str, day: Optional[str] = None) -> None:
    """Reports why nothing is offered; in chat, queues 'Shall I pass it to your coach?' (§4)."""
    if athlete_watching():
        sep = "\n\n" if "\n" in line else " "
        hand_off.queue_hand_off(f"{line}{sep}{hand_off.PASS_IT_ASK}", text, day=day)
        return
    notice(line)


def _read_message(text: str, today: str, llm_model: Optional[str]) -> Optional[dict]:
    """Runs the reading call on the fast model unless `--llm-model` pinned one (§3).

    Resets the client model afterwards so a terminal `planner.fill_loads` (or the next REPL
    command) uses the thinking model.
    """
    from stamind.openrouter import openrouter_client

    pinned_fast = use_fast_model(argparse.Namespace(llm_model=llm_model))
    prompt = READ_PROMPT.format(dated=dated_context(today), names="\n".join(vocabulary.keys()))
    try:
        return capture_call(prompt, text, LABEL)
    finally:
        if pinned_fast:
            openrouter_client.reset_model()


def write_session(
    text: str, auto: bool = False, llm_model: Optional[str] = None,
    date: Optional[str] = None,
) -> None:
    """Reads `text`, validates it, fills loads from history, and queues or confirms the write."""
    if not text:
        notice("Write the session after " + cmd("strength write") + ".")
        return
    today = today_str()
    data = _read_message(text, today, llm_model)
    if not isinstance(data, dict):
        _nothing_written("I could not read that session right now.", text)
        return
    if date is not None:
        day = date
    elif (raw_date := data.get("date")) is None or str(raw_date).strip() == "":
        day = today
    else:
        day = valid_date(raw_date)
        if day is None:
            _nothing_written(f"I could not read the day “{raw_date}”.", text)
            return
    rows, not_written, notes = _parse_reply(data)
    if not rows:
        if not_written:
            reason = "\n".join(not_written + ["No complete exercise line was left to write."])
        else:
            reason = "I could not read any exercise lines from that message."
        _nothing_written(reason, text)
        return
    if day < today:
        _nothing_written(f"{fmt_day(day)} is before today, so I left it as written.", text)
        return
    workout = _strength_workout(day)
    if workout is None:
        _nothing_written(f"{_day_label(day, today)} has no gym session to replace.", text, day=day)
        return
    if _session_done(day):
        _nothing_written(
            f"{_day_label(day, today)}'s gym session is already done, so I left it as written.",
            text, day=day,
        )
        return

    filled_from, missing = _fill_from_history(rows)
    readback = _read_back(day, today, workout, rows, notes, filled_from, not_written, missing)
    done = _done_line(day, today)
    if auto:
        for line in not_written:
            print(wrap_text(line))
        for ex in missing:
            print(wrap_text(_no_load_line(ex)))
        written = _write_if_standing(day, workout["revision_id"], rows, notes)
        print(wrap_text(CLOSED_LINE if written is None else done))
        return
    if athlete_watching():
        answers = list(YES_NO) + ([{"label": FILL_LABEL}] if missing else [])
        queue_replacing(KIND, {
            "date": day, "revision_id": workout["revision_id"], "rows": rows,
            "notes": notes, "missing": missing, "text": readback, "answers": answers,
        }, about=day)
        return
    if missing:
        picked = runtime.prompt.choose(
            wrap_text(readback),
            [Choice("yes", "Yes"), Choice("no", "No"), Choice("fill", FILL_LABEL)],
            default="no",
        )
    else:
        picked = "yes" if runtime.prompt.confirm(wrap_text(readback)) else "no"
    if picked == "no":
        print(wrap_text(_left_line(day)))
        return
    written_rev = _write_if_standing(day, workout["revision_id"], rows, notes)
    if written_rev is None:
        print(wrap_text(CLOSED_LINE))
        return
    print(wrap_text(done))
    if picked == "fill":
        _fill_missing_loads(day, written_rev, rows, notes, missing)


def _is_stale(item: Dict[str, Any]) -> bool:
    payload = item["payload"]
    return _live_if_standing(payload["date"], payload["revision_id"]) is None


def _apply(item: Dict[str, Any], index: int, text: Optional[str]) -> str:
    payload = item["payload"]
    day = payload["date"]
    if index not in (YES, FILL):
        return _left_line(day)
    written_rev = _write_if_standing(day, payload["revision_id"], payload["rows"], payload["notes"])
    if written_rev is None:
        # Close as stale so `athlete_queue.act` leaves it stale and `queue_commands` skips
        # `GOES_ON` when the third answer lost a race on the week lock.
        runtime.db.close_queue_item(item["id"], STALE, clock.now())
        return CLOSED_LINE
    # Mutating `payload` hands the written revision id to `GOES_ON` in the same process.
    payload["written_revision_id"] = written_rev
    return _done_line(day, today_str())


TYPED_SESSION_KIND = Kind(
    name=KIND, shape=QUESTION,
    wording=lambda item: item["payload"]["text"],
    companion_wording=lambda item: item["payload"]["text"],
    is_stale=_is_stale, apply=_apply,
    bare=True, confirmation=True,
    long_run=(FILL, COACH_RUN),
    closed_line=CLOSED_LINE,
)
