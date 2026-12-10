"""The "Goals & plan" page's snapshot: the mesocycles and the goals in companion words,
packed into the button's address like the calendar's (DESIGN_calendar_miniapp.md §3.7), and
the content of the plan file in the bucket (DESIGN_miniapp_storage.md §4).

`plan_url` is what the bot calls, with the same list of days the calendar is built from.
"""
from datetime import datetime
from typing import Any, Dict, Optional

from stamind.calendar_days import Calendar
from stamind.cli.render.calendar_page import VERSION, meso_entry, pack
from stamind.cli.render.plan_lines import simple_goal_line
from stamind.db.objectives import GOAL_COMPLETED, goal_state

# The page the Pages deploy publishes beside the calendar (§3.7).
PAGE_URL = "https://jlehen.github.io/Stamind/miniapp/plan.html"

# How many packed bytes the address may carry: the whole keyboard shares Telegram's 9.9 KB
# with the calendar's 5 KB and the gym button (§8).
BUDGET_BYTES = 2 * 1024


def snapshot(cal: Calendar, at: datetime) -> Dict[str, Any]:
    """The mesocycles with their summary and their strength aim as `a`, `build` when the plan
    gave none (DESIGN_strength_season.md §6), and the goals with their description; a
    completed goal is marked `k` (§3.7)."""
    meso = []
    for m in cal.mesocycles:
        row = meso_entry(m)
        row["a"] = m.get("strength_aim") or "build"
        if (m.get("summary") or "").strip():
            row["m"] = m["summary"].strip()
        meso.append(row)
    goals = []
    for g in cal.goals:
        row = {"t": simple_goal_line(g, cal.today), "d": str(g["target_date"])}
        if (g.get("description") or "").strip():
            row["x"] = g["description"].strip()
        if goal_state(g, cal.today) == GOAL_COMPLETED:
            row["k"] = 1
        goals.append(row)
    return {"v": VERSION, "at": at.strftime("%Y-%m-%dT%H:%M"), "today": cal.today,
            "meso": meso, "goals": goals}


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


def plan_file(cal: Calendar, at: datetime,
              docs: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """The plan file: the button's data, where each mesocycle also carries as `f` its whole
    long text (DESIGN_miniapp_storage.md §4, §7.2), plus the athlete's `science/` documents
    when present (DESIGN_science_page.md §4.2)."""
    payload = snapshot(cal, at)
    for row, m in zip(payload["meso"], cal.mesocycles):
        focus = (m.get("focus") or "").strip()
        if focus:
            row["f"] = focus
    if docs:
        payload["docs"] = [{"name": name, "body": body} for name, body in sorted(docs.items())]
    return payload
