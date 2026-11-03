"""The one row-fetching path behind the progress timeline (DESIGN_progress_timeline.md
§5/§6). `sm progress`, in the terminal and in the chat, calls `build_timeline_payload`,
so every surface fetches the same rows and assembles the same §6.0 payload.

Payload assembly itself lives in `analytics/timeline.py` (pure, row-in);
this module is only the thin db-reads-plus-config-plumbing wrapper around it, kept
separate so the pure functions stay db-free and testable.
"""
from typing import Any, Dict

from stamind import garmin
from stamind.config import config
from stamind.db.objectives import ARCHIVED
from stamind.analytics.timeline import assemble_timeline
from stamind.analytics.written_week import graded_workouts
from stamind.clock import today_str


def build_timeline_payload(dbh) -> Dict[str, Any]:
    """Reads every row the timeline needs from `dbh` and returns the assembled §6.0
    payload (unclipped — the renderer windows it). `dbh` is passed explicitly so it
    resolves against the same handle the rest of the command used."""
    today = today_str()
    activities = dbh.get_completed_activities()
    # A week that has ended is planned from its written week (DESIGN_week_as_written.md §4).
    workouts = graded_workouts(dbh, None, None, today)
    metrics_rows = dbh.get_metrics_cache()

    # Everything the athlete has not called off: a goal already raced still belongs on the
    # timeline, and "completed" is now the date's verdict, not a stored one (§12).
    objectives = [o for o in dbh.get_objectives() if o["status"] != ARCHIVED]
    objectives.sort(key=lambda o: str(o["target_date"]))

    mesocycles = dbh.get_mesocycle_timeline()
    cache = dbh.get_analysis_cache("long")
    inferred = (
        (cache.get("reconstruction") or {}).get("inferred_mesocycles", [])
        if cache else []
    )

    warmup_cutoff = garmin.warmup_cutoff(dbh)

    return assemble_timeline(
        activities, workouts, metrics_rows, mesocycles, inferred, objectives,
        today, config.pmc_ctl_days, config.pmc_atl_days, warmup_cutoff,
    )
