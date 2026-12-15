"""Every button the bot draws and every tap it decodes: the reply keyboard and what each
label runs (DESIGN_bot_simple_frontend.md §5.1), the inline rows over a command (a
SM-BUTTONS offer, a prompt's choices, a queued item's answers, DESIGN_athlete_queue.md
§6.2), the `/start` and `/help` cards and the command menu. The companion card teaches the
keyboard label by label: edit a label and its sentence together. Each decoder rejects the
other callback namespaces (`callbacks.py` says why).
"""
import datetime
from typing import Any, List, Optional, Tuple

from stamind.athlete_queue import QUEUE_LATER_CHOICES
from stamind.chat.routing import TODAY_ARGV
from stamind.chat.telegram_api import PAGE_CELL
from stamind.clock import day_str, parse_date
from stamind.sports import canonical_sport
from stamind.types import Workout

# The Progress label: command button unpublished; published uses `PUBLISHED_PROGRESS_LABEL`
# as a bucket-only page cell (DESIGN_page_navigation.md §3.6).
PROGRESS_LABEL = "📈 Progress"
TALK_LABEL = "💬 Talk to me"
PUBLISHED_TALK_LABEL = "💬 Talk"

# Reply-keyboard label → fixed argv; None arms free-text capture (§5.1/§5.2).
# Buttons never reach beyond this table; the unpublished keyboard renders it two per row,
# in order, with the calendar cell in the second place and "Goals & plan" in the fourth.
SIMPLE_KEYBOARD = [
    ("📅 Today", TODAY_ARGV),
    (PROGRESS_LABEL, ["progress", "--chart"]),
    (TALK_LABEL, None),
]

# The keyboard renders the unpublished table two labels per row, in order.
KEYBOARD_LABELS_PER_ROW = 2


# The calendar page's button: a (label, url) cell in the place "🗓 My week" had
# (DESIGN_calendar_miniapp.md §6).
CALENDAR_LABEL = "🗓 Calendar"
CALENDAR_SLOT = 1

# The "Goals & plan" page's button, in the place "🎯 Goals" and "🧭 My plan" had
# (DESIGN_calendar_miniapp.md §3.7), and the compact icon cells used where published.
PLAN_LABEL = "🎯 Goals & plan"
PLAN_SLOT = 3
PUBLISHED_PLAN_LABEL = "🎯"
PUBLISHED_PROGRESS_LABEL = "📈"


def simple_keyboard_rows(
    gym: Any = None,
    calendar: Any = None,
    plan: Any = None,
    progress: Any = None,
    published: bool = False,
) -> List[List[Any]]:
    """The §5.1 reply keyboard's labels in the rows the bot attaches. Unpublished: `gym`,
    a label or (label, url) pair, takes the first row alone (DESIGN_gym_logger.md §6), and
    `calendar` and `plan` sit in their slots (DESIGN_calendar_miniapp.md §6, §3.7). Where
    `published`, `gym` (when due) and `calendar` share the top row, and Today, Talk, 🎯 and
    📈 share the bottom row (DESIGN_page_navigation.md §3.6)."""
    if published:
        top = [cell for cell in (gym, calendar) if cell is not None]
        bottom: List[Any] = [SIMPLE_KEYBOARD[0][0], PUBLISHED_TALK_LABEL]
        if plan is not None:
            bottom.append(plan)
        if progress is not None:
            bottom.append(progress)
        return ([top] if top else []) + [bottom]
    cells: List[Any] = [label for label, _ in SIMPLE_KEYBOARD]
    if calendar is not None:
        cells.insert(CALENDAR_SLOT, calendar)
    if plan is not None:
        cells.insert(PLAN_SLOT, plan)
    rows: List[List[Any]] = [cells[i:i + KEYBOARD_LABELS_PER_ROW]
                             for i in range(0, len(cells), KEYBOARD_LABELS_PER_ROW)]
    if gym is None:
        return rows
    return [[gym]] + rows


# --- The gym button (DESIGN_gym_logger.md §6) ---

# The sport a gym session is filed under, and how far ahead the button looks: today and
# the six days after it.
GYM_SPORT = "strength_training"
GYM_WINDOW_DAYS = 7


def gym_window_end(today: str) -> str:
    """The last day the gym button looks at, given today (both YYYY-MM-DD)."""
    return day_str(parse_date(today) + datetime.timedelta(days=GYM_WINDOW_DAYS - 1))


GYM_GONE_LINE = "🏋️ The gym button is gone: no gym session in the next seven days."


def gym_day(day: str, today: str) -> str:
    """"today" on the day itself, and the weekday's name otherwise (§6)."""
    if day == today:
        return "today"
    return parse_date(day).strftime("%A")


def gym_label(day: str, today: str) -> str:
    """What the button says for a session on `day` (§6)."""
    return f"🏋️ Log {gym_day(day, today)}'s gym"


def gym_moved_line(workout: Optional[Workout], today: str) -> str:
    """The line that brings a fresh keyboard when the gym button the chat holds no longer
    opens the session it should; `workout` is the session it opens now, if any (§6)."""
    if workout is None:
        return GYM_GONE_LINE
    day = gym_day(str(workout.get("date") or ""), today)
    return f"🏋️ The gym button now opens {day}'s session: {workout.get('title')}."


def gym_button(workouts: List[Workout], today: str) -> Optional[Tuple[str, Workout]]:
    """The gym button's label and the session it carries, or None when there is nothing to
    log (§6).

    The earliest strength session with prescribed sets, dated from today to six days out.
    `workouts` are live sessions; a cancelled one never reaches here."""
    end = gym_window_end(today)
    for workout in sorted(workouts, key=lambda w: str(w.get("date") or "")):
        day = str(workout.get("date") or "")
        if day < today or day > end:
            continue
        if canonical_sport(str(workout.get("sport_type") or "")) != GYM_SPORT:
            continue
        if not workout.get("prescribed_sets"):
            continue
        return gym_label(day, today), workout
    return None


# --- What /start and /help say, and Telegram's own command menu ---
# The cards name the buttons SIMPLE_KEYBOARD draws, which is why they sit in this file
# rather than beside the handler that sends them (DESIGN_bot_simple_frontend.md §5).

SIMPLE_WELCOME = (
    "Hi! I'm your training coach 🏃\n\n"
    "Use the buttons below:\n"
    "📅 Today — today's session\n"
    "🗓 Calendar — your weeks at a glance, and how each one went\n"
    "📈 Progress — how your weeks and mesocycles went\n"
    "🎯 Goals & plan — what you're training for, and the road there\n"
    "💬 Talk to me — anything I should know (tired, busy, sore…)\n\n"
    "Or just write to me in your own words."
)

PUBLISHED_SIMPLE_WELCOME = (
    "Hi! I'm your training coach 🏃\n\n"
    "Use the buttons below:\n"
    "🗓 Calendar — your weeks at a glance, and how each one went\n"
    "📅 Today — today's session\n"
    "💬 Talk — anything I should know (tired, busy, sore…)\n"
    "🎯 — your goals and training plan\n"
    "📈 — how your weeks and mesocycles went\n\n"
    "Or just write to me in your own words."
)

# The two lanes, taught rather than discovered (§12.3). The surface has exactly two
# teachers — this card and the per-message router echoes — and both say the same thing:
# what you want remembered is recorded here, after a question; what is about how you are
# doing goes to the coach in your own words. No line promises verbatim delivery on a tap,
# because no tap delivers it.
_SIMPLE_HELP_TAIL = (
    "\n\nWhen you write to me, one of two things happens:\n"
    "• Something to remember — a constraint, a rough night, a new goal, a change of date, "
    "a test result — I write it down and ask you first.\n"
    "• Something about how you're doing, what's in the way, or a session you'd like "
    "changed — that goes to your coach in your own words, and your week comes back "
    "adjusted.\n\n"
    "Write out a gym session with its sets (like 3x5) and I read it as your session, "
    "asking before replacing the written one."
)
SIMPLE_HELP = SIMPLE_WELCOME + _SIMPLE_HELP_TAIL
PUBLISHED_SIMPLE_HELP = PUBLISHED_SIMPLE_WELCOME + _SIMPLE_HELP_TAIL

# The Telegram command menu lists only what the athlete needs; every CLI command still
# works when typed with a leading slash.
SIMPLE_MENU_COMMANDS = [
    ("cancel", "Stop what's running"),
    ("help", "What can I ask?"),
]


# What a tap on a row a newer one replaced gets back (§12.3).
UI_STALE_TAP = "That offer expired — just send it again."

# What a tap gets while another command runs in the chat; its buttons stay alive for a retry.
BUSY_TAP = "One moment — still finishing the last thing. Tap again shortly."

def keyboard_action(text: str) -> Optional[Tuple[str, Optional[List[str]]]]:
    """What a simple-keyboard tap maps to: ("run", argv), ("capture", None), or None
    when the text isn't a keyboard label."""
    stripped = (text or "").strip()
    if stripped == PUBLISHED_TALK_LABEL:
        return ("capture", None)
    for label, argv in SIMPLE_KEYBOARD:
        if stripped == label:
            return ("run", list(argv)) if argv else ("capture", None)
    return None


def ui_callback_data(token: str, path: str) -> str:
    """callback_data for a SM-BUTTONS button, ``"ui:{token}:{path}"``: the token voids rows
    a newer push replaced, the path indexes the stored payload ("2", "2.1")."""
    return f"ui:{token}:{path}"


def decode_ui_callback(data: str) -> Optional[Tuple[str, str]]:
    """Splits ``"ui:{token}:{path}"`` back into (token, path), or None if it isn't a
    ui-namespace callback or is malformed."""
    parts = (data or "").split(":", 2)
    if len(parts) != 3 or parts[0] != "ui" or not parts[1] or not parts[2]:
        return None
    return parts[1], parts[2]


def queue_callback_data(item_id: Any, action: str) -> str:
    """callback_data for a queued item's button, ``"q:{item id}:{action}"``; the action is an
    answer's position, which keeps it inside Telegram's 64 bytes (DESIGN_athlete_queue.md
    §6.2)."""
    return f"q:{item_id}:{action}"


def decode_queue_callback(data: str) -> Optional[Tuple[str, str]]:
    """Splits ``"q:{item id}:{action}"`` back into its parts, or None when it is not one.
    Each part becomes a word of `bot queue`'s argv, so each is held to its shape. A button
    drawn before the bot restarted on 2026-10-10 carries a fourth part, the start of its
    round or nothing, which is read past whatever it holds (§13.7)."""
    parts = (data or "").split(":")
    if len(parts) not in (3, 4) or parts[0] != "q":
        return None
    item_id, action = parts[1], parts[2]
    if not (item_id.isdigit() and action.isalnum()):
        return None
    return item_id, action


def resolve_ui_action(buttons: List[Any], path: str) -> Optional[dict]:
    """The button dict a callback path names: "2" is buttons[2], "2.1" entry 1 of its
    menu. None when the path doesn't resolve (malformed, stale, or hostile data)."""
    steps = path.split(".")
    if len(steps) > 2:
        return None
    try:
        node = buttons[int(steps[0])]
        if len(steps) == 2:
            node = (node.get("menu") or [])[int(steps[1])]
    except (ValueError, IndexError, AttributeError, TypeError):
        return None
    return node if isinstance(node, dict) else None


# Telegram divides a row's width between its buttons, so a fourth one shrinks all four
# past reading. The morning push is exactly that case once the runway button joins its
# three session buttons (DESIGN_runway_nudge.md §6), and the wrap puts it on its own line.
UI_BUTTONS_PER_ROW = 3


def ui_button_rows(buttons: List[dict], token: str) -> List[List[Tuple[str, str]]]:
    """Top-level SM-BUTTONS layout: across, like the §4.1 mock, wrapping every
    `UI_BUTTONS_PER_ROW`. Positions stay flat — a callback path indexes the payload, not
    the row it landed on."""
    cells = [(b.get("label", ""), ui_callback_data(token, str(i)))
             for i, b in enumerate(buttons)]
    return [cells[i:i + UI_BUTTONS_PER_ROW]
            for i in range(0, len(cells), UI_BUTTONS_PER_ROW)] or [[]]


def ui_menu_rows(menu: List[dict], token: str, parent: str) -> List[List[Tuple[str, str]]]:
    """A tapped `menu` button's sub-choices: one per row, like a choose prompt."""
    return [[(b.get("label", ""), ui_callback_data(token, f"{parent}.{i}"))]
            for i, b in enumerate(menu)]


def queue_button_rows(req: dict) -> List[List[Tuple[str, str]]]:
    """A queued item's buttons, laid out like the morning row they arrive under (§6.1), and
    its page button on a row of its own under them (DESIGN_short_messages.md §5)."""
    cells = [
        (b.get("label", ""), queue_callback_data(req.get("id"), b.get("action", "")))
        for b in req.get("buttons") or [] if isinstance(b, dict)
    ]
    rows = [cells[i:i + UI_BUTTONS_PER_ROW] for i in range(0, len(cells), UI_BUTTONS_PER_ROW)]
    return rows + page_rows(req.get("page"))


def typed_tap(answer: Any) -> Optional[Tuple[str, str]]:
    """`bot route`'s pick read as a tap, held to a button's shape: the item and the action,
    or None when there is no pick (DESIGN_athlete_queue.md §14.2)."""
    if not isinstance(answer, dict):
        return None
    return decode_queue_callback(queue_callback_data(answer.get("item"), answer.get("action")))


def page_rows(page: Any) -> List[List[Tuple[str, str]]]:
    """A page button on a row of its own, or no row (DESIGN_short_messages.md §5)."""
    if not isinstance(page, dict) or not page.get("url"):
        return []
    return [[(page.get("label", ""), PAGE_CELL + page["url"])]]


def queue_later_rows(item_id: str) -> List[List[Tuple[str, str]]]:
    """What "Not now" swaps in: the later choices that have a chat button, built from the
    tap itself (DESIGN_athlete_queue.md §6.4)."""
    return [[(button, queue_callback_data(item_id, code))
             for code, _words, button in QUEUE_LATER_CHOICES if button]]


def answers_kept(rows: List[List[Tuple[str, str]]]) -> List[List[Tuple[str, str]]]:
    """A keyboard's rows without its SM-BUTTONS offer. A queued item's answers, and a page
    button, stay under the text when the offer drawn beside them is tapped or has expired
    (DESIGN_waiting_proposal.md §5, DESIGN_short_messages.md §5)."""
    kept = [[cell for cell in row if not cell[1].startswith("ui:")] for row in rows]
    return [row for row in kept if row]


def pages_kept(rows: List[List[Tuple[str, str]]]) -> List[List[Tuple[str, str]]]:
    """A keyboard's page buttons: they stay under their message for good, whatever is tapped
    beside them (DESIGN_short_messages.md §5)."""
    kept = [[cell for cell in row if cell[1].startswith(PAGE_CELL)] for row in rows]
    return [row for row in kept if row]


def tapped_label(rows: List[List[Tuple[str, str]]], data: str) -> Optional[str]:
    """The label of the button a tap came from, for the "→ …" line left under the item."""
    for row in rows:
        for label, callback in row:
            if callback == data:
                return label
    return None


def prompt_buttons(req: dict, nonce: str) -> List[List[Tuple[str, str]]]:
    """A prompt's inline rows of ``(label, "{nonce}:{prompt_id}:{answer}")``; the nonce
    voids taps on a replaced session. A choice answers its position, to stay inside
    Telegram's 64 bytes (DESIGN_exercise_table.md §7); a text prompt has no buttons."""
    pid = req.get("id", "")
    ptype = req.get("type")
    if ptype == "confirm":
        yes = "⚠️ Confirm" if req.get("danger") else "✅ Yes"
        return [[(yes, f"{nonce}:{pid}:y"), ("✖️ No", f"{nonce}:{pid}:n")]]
    if ptype == "choose":
        return [[(c["label"], f"{nonce}:{pid}:{position}")]
                for position, c in enumerate(req.get("choices", []))]
    return []


def decode_callback(data: str) -> Optional[Tuple[str, str, str]]:
    """Splits ``"{nonce}:{prompt_id}:{answer}"`` back into its parts, or None if malformed."""
    parts = (data or "").split(":", 2)
    if len(parts) != 3:
        return None
    return parts[0], parts[1], parts[2]


def tapped_choice(req: dict, answer: str) -> Optional[dict]:
    """The choice of a choose prompt a tap's position names, or None when it names none."""
    choices = req.get("choices", [])
    if not answer.isdecimal() or int(answer) >= len(choices):
        return None
    return choices[int(answer)]
