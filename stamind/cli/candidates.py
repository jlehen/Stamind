"""Turning the candidates a free-text note produced into rows — the questions asked
before anything is stored.

Two inboxes read the same message for the same two candidate kinds: `workout adapt -m`,
where extraction rides the coaching call, and `bot capture note`, where it is the whole
job (DESIGN_bot_simple_frontend.md §12.3). A terminal asks on the spot, through the
confirms below, the signal ladder included (§12.10). A run started from the chat queues
each question and ends, and a tap answers it (DESIGN_waiting_proposal.md §6.3). Nothing
here writes before a `yes`: the service's `capture_message_*` do, in both cases.

A third question is queued the same way: which of the day's sessions the note is about,
when the week planner could not tell (DESIGN_session_notes.md §3).
"""
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from stamind import clock, runtime, signals
from stamind.cli.bot import hand_off
from stamind.clock import today_str
from stamind.config import config
from stamind.db.queue import queue_stamp
from stamind.queue_kind import QUESTION, Kind, queue

# The answers of a queued question, as its item stores them (DESIGN_athlete_queue.md §3).
YES = "yes"
NO = "no"
# A constraint question also asks whether she can train when her words do not say
# (DESIGN_constraints.md §8, 2026-11-04). `trains` is the sentence a yes adds to the
# description.
CANNOT_TRAIN = {'label': "yes, no training", 'trains': "The athlete cannot train during it."}
CAN_TRAIN = {'label': "yes, I can train", 'trains': "The athlete can train during it."}
DONT_ADD = "no, don't add it"
NOT_ABOUT_A_SESSION = "not about a session"
# What a "no" prints, on a terminal and in the chat alike.
CONSTRAINT_NOT_NOTED = "Okay — I won't note that one."
SIGNAL_NOT_LOGGED = "Okay — I won't log that one."


def _span(candidate: Dict[str, Any], start_key: str, default_date: str) -> Tuple[str, str]:
    """A candidate's window, defaulted and ordered the way the service will store it."""
    start = candidate.get(start_key) or default_date
    end = candidate.get("end_date") or start
    return (start, start) if end < start else (start, end)


def _stated_value(candidate: Dict[str, Any]) -> Optional[float]:
    """The number the note stated, or None. A bool is not a measurement, and neither is
    anything the model invented outside the numeric types (DESIGN_signal_extraction.md §3)."""
    value = candidate.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def open_ended(candidate: Dict[str, Any]) -> bool:
    """A preference with no time bound — "never two workouts in a day" — which the extraction
    marks rather than dates. It has no home in the constraints table
    (DESIGN_bot_simple_frontend.md §12.3, 2026-09-16)."""
    return bool(candidate.get('open_ended')) and bool((candidate.get('title') or '').strip())


def _dated(candidates: Sequence[Dict[str, Any]], date_str: str) -> List[Dict[str, Any]]:
    """The constraint candidates worth asking about: titled, and not a preference for good.
    One the athlete gave no end date gets `coach.long_constraint_days`, both days counted,
    from its start or from the day of the note when it started before. The end date and the
    day count are written on it here because every later step reads them off the candidate
    (DESIGN_constraint_ending.md §4.2)."""
    dated = []
    for candidate in candidates:
        if not (candidate.get('title') or '').strip() or open_ended(candidate):
            continue
        if candidate.get('end_unknown') and not candidate.get('end_date'):
            start = candidate.get('start_date') or date_str
            days = config.long_constraint_days
            end = clock.shift(max(start, date_str), days - 1)
            candidate = {**candidate, 'start_date': start, 'end_date': end, 'no_end_days': days}
        dated.append(candidate)
    return dated


def tell_open_ended(candidates: Sequence[Dict[str, Any]], text: str) -> None:
    """Says where a preference for good belongs, quoting `text`, the note as written, so it
    can be passed on. It is never stored."""
    preferences = [
        candidate['title'].strip() for candidate in candidates if open_ended(candidate)
    ]
    if preferences:
        runtime.render.constraints_open_ended(preferences, text)


def coach_reaches(start: str, today: str) -> bool:
    """Whether a `workout adapt` run today could act on a constraint that starts on `start`:
    it stops at the end of the mesocycle under way (DESIGN_mesocycle_boundary.md §2)."""
    mesocycle = runtime.db.get_active_mesocycle(today)
    return bool(mesocycle) and start <= mesocycle['end_date']


def _store_constraint(candidate: Dict[str, Any], date_str: str) -> Optional[int]:
    """Stores one confirmed constraint and says so. Returns its id, or None when the
    service kept nothing."""
    cid, shaping = runtime.coach_service.capture_message_constraint(candidate, date_str)
    if cid is None:
        return None
    start, end = _span(candidate, 'start_date', date_str)
    runtime.render.constraint_captured(cid, candidate['title'].strip(), start, end, date_str)
    if shaping:
        # The escalation this names is the operator's typed work: in companion chat the
        # same fact is said without commands, and the question whether to adjust the week
        # follows (DESIGN_chat_questions.md §4).
        runtime.render.constraint_plan_shaping(cid, shaping)
    return cid


def _store_signal(candidate: Dict[str, Any], date_str: str, metric: str) -> bool:
    """Logs one confirmed signal under `metric`, the category the athlete settled on, and
    says so. False when no row was written."""
    rows = runtime.coach_service.capture_message_signal(candidate, date_str, metric)
    if not rows:
        runtime.render.signal_not_logged(metric)
        return False
    start, end = _span(candidate, 'date', date_str)
    runtime.render.signal_logged(metric, len(rows), start, end, date_str)
    return True


def _categories(candidate: Dict[str, Any]) -> Tuple[str, Optional[str], bool]:
    """(the category the model named, a category in use that is close to it or None,
    whether the named one is new) — DESIGN_signal_extraction.md §6. An unusable name comes
    back empty."""
    metric = signals.normalize_metric(candidate.get('metric'))
    if not metric:
        return "", None, False
    known = runtime.coach_service.known_signal_metrics()
    if metric in known:
        return metric, None, False
    return metric, signals.nearest_known(metric, known), True


# --- a terminal: asked on the spot ---

def confirm_new_constraints(
    candidates: Sequence[Dict[str, Any]], date_str: str, text: str = ""
) -> List[int]:
    """Asks about each constraint the note produced and stores the confirmed ones
    (DESIGN_constraints.md §8 two-confirmation flow, step 1).

    Returns the ids created. Declining discards the extraction — on the adapt path the
    note has already informed that run's adaptation regardless, since the same LLM call
    produced both."""
    captured: List[int] = []
    for candidate in _dated(candidates, date_str):
        start, end = _span(candidate, 'start_date', date_str)
        if not runtime.prompt.confirm(runtime.render.constraint_candidate_question(
            candidate['title'].strip(), start, end, date_str,
            no_end_days=candidate.get('no_end_days'),
        )):
            print(CONSTRAINT_NOT_NOTED)
            continue
        cid = _store_constraint(candidate, date_str)
        if cid is not None:
            captured.append(cid)
    tell_open_ended(candidates, text)
    return captured


def confirm_new_signals(candidates: Sequence[Dict[str, Any]], date_str: str) -> int:
    """Asks about each daily signal the note produced, then writes the confirmed ones
    (DESIGN_signal_extraction.md §2). Returns how many were logged.

    A category close to one already in use is offered as a ladder of two y/N questions —
    the existing category first, the coined one second — so the reflexive `y` lands on
    reuse and coining a category takes a deliberate second answer (§6). Declining both
    logs nothing.
    """
    logged = 0
    for candidate in candidates:
        metric, near, new = _categories(candidate)
        if not metric:
            continue
        start, end = _span(candidate, 'date', date_str)
        value = _stated_value(candidate)

        def _ask(name: str, new_category: bool) -> bool:
            return runtime.prompt.confirm(runtime.render.signal_candidate_question(
                name, value, start, end, date_str, new_category=new_category,
            ))

        chosen = None
        if near and _ask(near, False):
            chosen = near
        elif _ask(metric, new):
            chosen = metric

        if not chosen:
            print(SIGNAL_NOT_LOGGED)
            continue
        logged += _store_signal(candidate, date_str, chosen)
    return logged


# --- the chat: queued, and answered with a tap (DESIGN_waiting_proposal.md §6.3) ---

def _asks_training(payload: Dict[str, Any]) -> bool:
    return any(answer['label'] == CAN_TRAIN['label'] for answer in payload['answers'])


def _constraint_wording(item: Dict[str, Any]) -> str:
    payload = item['payload']
    start, end = _span(payload['candidate'], 'start_date', payload['date'])
    return runtime.render.constraint_candidate_question(
        payload['candidate']['title'].strip(), start, end, today_str(),
        ask_training=_asks_training(payload),
        no_end_days=payload['candidate'].get('no_end_days'),
    )


def _constraint_stale(item: Dict[str, Any]) -> bool:
    """Its last day is behind: nothing is left to work around."""
    payload = item['payload']
    return _span(payload['candidate'], 'start_date', payload['date'])[1] < today_str()


def _apply_constraint(item: Dict[str, Any], index: int, text: Optional[str]) -> None:
    """"Yes" stores the constraint. The question whether to adjust the week follows it only
    where the item asks for one and the coach can reach the constraint's first day
    (DESIGN_chat_questions.md §4)."""
    payload = item['payload']
    answer = payload['answers'][index]
    if answer['label'] in (NO, DONT_ADD):
        print(CONSTRAINT_NOT_NOTED)
        return
    candidate = dict(payload['candidate'])
    said = (candidate.get('description') or '').strip().rstrip('.')
    if 'trains' in answer and said:
        candidate['description'] = f"{said}. {answer['trains']}"
    elif 'trains' in answer:
        candidate['description'] = answer['trains']
    if _store_constraint(candidate, payload['date']) is None:
        return
    start, _end = _span(payload['candidate'], 'start_date', payload['date'])
    if payload['offer'] and coach_reaches(start, today_str()):
        hand_off.ask_to_adjust_week("constraint", item['queued_at'])


def _signal_wording(item: Dict[str, Any]) -> str:
    payload = item['payload']
    start, end = _span(payload['candidate'], 'date', payload['date'])
    value = _stated_value(payload['candidate'])
    if payload['near']:
        return runtime.render.signal_candidate_choice(
            payload['near'], payload['metric'], value, start, end, today_str()
        )
    return runtime.render.signal_candidate_question(
        payload['metric'], value, start, end, today_str(), new_category=payload['new'],
    )


def _out_of_look_back(day: str) -> bool:
    """Whether `day` is further back than the days the coach's prompts look back over."""
    earliest = clock.today_date() - timedelta(days=max(config.metrics_lookback_days, 1) - 1)
    return datetime.strptime(day, "%Y-%m-%d").date() < earliest


def _signal_stale(item: Dict[str, Any]) -> bool:
    """Its last day is further back than the days of metrics the coach reads."""
    payload = item['payload']
    return _out_of_look_back(_span(payload['candidate'], 'date', payload['date'])[1])


def _apply_signal(item: Dict[str, Any], index: int, text: Optional[str]) -> None:
    """An answer that names a category logs the signal under it; "No" logs nothing."""
    payload = item['payload']
    metric = payload['answers'][index].get('metric')
    if not metric:
        print(SIGNAL_NOT_LOGGED)
        return
    if _store_signal(payload['candidate'], payload['date'], metric) and payload['offer']:
        hand_off.ask_to_adjust_week("signal", item['queued_at'])


# Both are confirmations, drawn bare, and have no drop: "No" already settles them
# (DESIGN_chat_questions.md §2).
CONSTRAINT_KIND = Kind(
    name="constraint", shape=QUESTION,
    wording=_constraint_wording, companion_wording=_constraint_wording,
    is_stale=_constraint_stale, apply=_apply_constraint, bare=True, confirmation=True,
)
SIGNAL_KIND = Kind(
    name="signal", shape=QUESTION,
    wording=_signal_wording, companion_wording=_signal_wording,
    is_stale=_signal_stale, apply=_apply_signal, bare=True, confirmation=True,
)


def keep_note(session: Dict[str, Any], day: str, text: str) -> None:
    """Keeps the athlete's words with a session, given by its id and title, and says so
    (DESIGN_session_notes.md §3)."""
    runtime.db.add_session_note(session['id'], text)
    runtime.render.session_note_kept(session, day)


def _note_wording(item: Dict[str, Any]) -> str:
    payload = item['payload']
    return runtime.render.session_note_question(payload['text'], payload['date'], today_str())


def _note_stale(item: Dict[str, Any]) -> bool:
    """Its day is out of every prompt's look back: nobody would read the note."""
    return _out_of_look_back(item['payload']['date'])


def _apply_note(item: Dict[str, Any], index: int, text: Optional[str]) -> None:
    """An answer that names a session keeps the words with it; the last one keeps nothing."""
    payload = item['payload']
    answer = payload['answers'][index]
    if 'session' not in answer:
        print("Okay — I won't keep it with a session.")
        return
    session = {'id': answer['session'], 'title': answer['label']}
    keep_note(session, payload['date'], payload['text'])


# Asks which of a day's sessions a note is about, when the week planner could not tell. A
# confirmation, like the two above.
NOTE_KIND = Kind(
    name="session_note", shape=QUESTION,
    wording=_note_wording, companion_wording=_note_wording,
    is_stale=_note_stale, apply=_apply_note, bare=True, confirmation=True,
)


def queue_note_question(sessions: Sequence[Dict[str, Any]], day: str, text: str) -> None:
    """Queues "which session is this about?" with one answer per session of `day` and one
    for none of them."""
    queue(NOTE_KIND.name, f"{queue_stamp(clock.command_start())}:note", {
        'text': text, 'date': day,
        'answers': [{'label': w['title'], 'session': w['id']} for w in sessions]
        + [{'label': NOT_ABOUT_A_SESSION}],
    })


def _signal_answers(metric: str, near: Optional[str]) -> List[Dict[str, Any]]:
    """Two answers, or three when a category in use is close: that one first, so the
    reflexive tap lands on reuse (DESIGN_signal_extraction.md §6)."""
    if not near:
        return [{'label': YES, 'metric': metric}, {'label': NO}]
    return [
        {'label': signals.metric_words(near), 'metric': near},
        {'label': f"{signals.metric_words(metric)} (new)", 'metric': metric},
        {'label': NO},
    ]


def _constraint_answers(candidate: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Yes and no, or two yeses when her words do not say whether she can train. Either
    way a yes adds the sentence that says it."""
    if candidate.get('can_train') is True:
        return [{'label': YES, 'trains': CAN_TRAIN['trains']}, {'label': NO}]
    if candidate.get('can_train') is False:
        return [{'label': YES, 'trains': CANNOT_TRAIN['trains']}, {'label': NO}]
    return [CANNOT_TRAIN, CAN_TRAIN, {'label': DONT_ADD}]


def queue_candidates(
    constraints: Sequence[Dict[str, Any]], signal_rows: Sequence[Dict[str, Any]],
    date_str: str, text: str, offer: bool,
) -> List[Dict[str, Any]]:
    """Queues one question per constraint, then one per signal, in the order a terminal
    asks them, and returns the items. `offer` says a "Yes" is followed by the question
    whether to adjust the week, which a run of the coach has no use for
    (DESIGN_chat_questions.md §4). A preference for good is the caller's to tell.

    An item's subject is the start of this run and the candidate's place in the model's
    list, so the same words sent again ask again."""
    run = queue_stamp(clock.command_start())
    ids: List[Optional[int]] = []
    for place, candidate in enumerate(_dated(constraints, date_str)):
        ids.append(queue(CONSTRAINT_KIND.name, f"{run}:{place}", {
            'candidate': candidate, 'date': date_str, 'offer': offer,
            'answers': _constraint_answers(candidate),
        }))
    for place, candidate in enumerate(signal_rows):
        metric, near, new = _categories(candidate)
        if not metric:
            continue
        ids.append(queue(SIGNAL_KIND.name, f"{run}:{place}", {
            'candidate': candidate, 'date': date_str, 'offer': offer,
            'metric': metric, 'near': near, 'new': new,
            'answers': _signal_answers(metric, near),
        }))
    return [runtime.db.get_queue_item(item_id) for item_id in ids if item_id is not None]
