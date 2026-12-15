"""The "Goals & plan" page's snapshot: the mesocycles and goals in companion words, packed into
the button's address (DESIGN_calendar_miniapp.md §3.7), and the plan file in the bucket
(DESIGN_miniapp_storage.md §4). The bot calls `plan_url` with the calendar's list of days.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional

from stamind.calendar_days import Calendar
from stamind.cli.render.calendar_page import VERSION, meso_entry, pack, window_mesocycles
from stamind.cli.render.plan_lines import simple_called_off_goal_line, simple_goal_line
from stamind.db.objectives import GOAL_COMPLETED, goal_state

# The page the Pages deploy publishes beside the calendar (§3.7).
PAGE_URL = "https://jlehen.github.io/Stamind/miniapp/plan.html"

# How many packed bytes the address may carry: the whole keyboard shares Telegram's 9.9 KB
# with the calendar's 5 KB and the gym button (§8).
BUDGET_BYTES = 2 * 1024


def _meso_rows(mesocycles: List[Dict[str, Any]], with_focus: bool = False) -> List[Dict[str, Any]]:
    rows = []
    for m in mesocycles:
        row = meso_entry(m)
        row["a"] = m.get("strength_aim") or "build"
        if (m.get("summary") or "").strip():
            row["m"] = m["summary"].strip()
        if with_focus and (m.get("focus") or "").strip():
            row["f"] = m["focus"].strip()
        rows.append(row)
    return rows


def _goal_rows(cal: Calendar, with_strategy: bool = False) -> List[Dict[str, Any]]:
    entries = []
    for g in cal.goals:
        row: Dict[str, Any] = {"t": simple_goal_line(g, cal.today), "d": str(g["target_date"])}
        if goal_state(g, cal.today) == GOAL_COMPLETED:
            row["k"] = 1
        entries.append((g, row))
    for g, ended_date in cal.called_off_goals:
        entries.append((g, {"t": simple_called_off_goal_line(g, ended_date),
                            "d": ended_date, "c": 1}))
    goals: List[Dict[str, Any]] = []
    for g, row in entries:
        desc = (g.get("description") or "").strip()
        if desc:
            row["x"] = desc
        if with_strategy:
            macro = cal.macrocycles.get(g["id"])
            strategy = (macro.get("strategy") or "").strip() if macro else ""
            if strategy:
                row["s"] = strategy
        goals.append(row)
    goals.sort(key=lambda row: row["d"])
    return goals


def snapshot(cal: Calendar, at: datetime) -> Dict[str, Any]:
    """The window mesocycles with their summary and strength aim (`a`), `mo` when earlier
    mesocycles exist, and the goals with their description (`k` reached, `c` called off)
    (§3.7, DESIGN_strength_season.md §6, DESIGN_keep_past_plans.md §4.1–§4.2)."""
    mesos, offset = window_mesocycles(cal)
    payload: Dict[str, Any] = {
        "v": VERSION, "at": at.strftime("%Y-%m-%dT%H:%M"), "today": cal.today,
        "meso": _meso_rows(mesos), "goals": _goal_rows(cal, with_strategy=False),
    }
    if offset > 0:
        payload["mo"] = offset
    return payload


def plan_url(cal: Calendar, at: datetime, storage: str = "") -> str:
    """The page's address with the snapshot after `#c=`. Past the budget the summaries and
    descriptions go (§3.7). `storage` is what the files add to it, and comes out of the
    budget (DESIGN_miniapp_storage.md §8)."""
    payload = snapshot(cal, at)
    packed = pack(payload)
    if len(packed) > BUDGET_BYTES - len(storage):
        for row in payload["meso"] + payload["goals"]:
            row.pop("m", None)
            row.pop("x", None)
        packed = pack(payload)
    return f"{PAGE_URL}#c={packed}{storage}"


def published_plan_url(storage: str) -> str:
    """The published button's address: no snapshot, only the bucket params `storage`
    carries so the page reads the plan file from storage (DESIGN_page_navigation.md §3.6)."""
    return f"{PAGE_URL}#{storage.lstrip('&')}"


def plan_file(cal: Calendar, at: datetime,
              docs: Optional[Dict[str, str]] = None,
              calendar_last: Optional[str] = None) -> Dict[str, Any]:
    """The plan file: the full mesocycle timeline, each mesocycle carrying its whole long text
    as `f` (DESIGN_miniapp_storage.md §4, §7.2, DESIGN_keep_past_plans.md §4.1), the goals
    (called-off included) with each goal's macrocycle strategy as `s`
    (DESIGN_plan_markdown.md §4.1), the athlete's `science/` documents when present
    (DESIGN_science_page.md §4.2), and the calendar's last reachable month as `last`
    (DESIGN_page_navigation.md §4)."""
    payload: Dict[str, Any] = {
        "v": VERSION, "at": at.strftime("%Y-%m-%dT%H:%M"), "today": cal.today,
        "meso": _meso_rows(cal.mesocycles, with_focus=True),
        "goals": _goal_rows(cal, with_strategy=True),
    }
    if calendar_last:
        payload["last"] = calendar_last
    if docs:
        payload["docs"] = [{"name": name, "body": body} for name, body in sorted(docs.items())]
    return payload
