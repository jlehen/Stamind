import io
import os
import sys
from datetime import date, datetime, time
from unittest.mock import MagicMock, patch


# One easy step that fills any run or ride, so a stubbed week planner's session passes the
# steps check (DESIGN_endurance_steps.md §4) and is not asked for again.
EASY_STEPS = [{"phase": "steady", "seconds": "remainder", "zone": 2, "effort": "easy"}]


def _m(minutes):
    """Minutes as seconds — zone fixtures are written in minutes, stored in seconds."""
    return minutes * 60.0


def _hr(sport, mins, coverage=0.95, judged="same"):
    # `judged=None` is the unjudgeable row: every session that week was under the
    # `min_activity_minutes` floor, so the recording can't be graded (§11).
    from stamind.analytics.intensity import ZoneRow
    jc = coverage if judged == "same" else judged
    return ZoneRow(sport, "hr", tuple(_m(v) for v in mins), coverage, jc)


def _pwr(sport, mins, coverage=0.9, judged="same"):
    from stamind.analytics.intensity import ZoneRow
    jc = coverage if judged == "same" else judged
    return ZoneRow(sport, "power", tuple(_m(v) for v in mins), coverage, jc)


def _zweek(mon, rows=(), seconds=None, label="Base 1", in_progress=False, judged="same"):
    # `judged` is the duration over sessions that cleared the floor (§11); it defaults to
    # the whole of `seconds`, the ordinary case where every session is a real workout.
    return {
        "week_commencing": mon, "meso_label": label, "meso_source": "plan",
        "in_progress": in_progress, "actual_load": 0.0, "planned_load": None,
        "zone_rows": list(rows), "sport_seconds": dict(seconds or {}),
        "judged_sport_seconds": dict(
            (seconds or {}) if judged == "same" else (judged or {})
        ),
    }


def clock_at(day: str):
    """The patcher `pin_clock` starts, unstarted — for a test that moves the clock
    part-way through, rather than freezing it for the whole case."""
    as_date = date.fromisoformat(day)
    return patch(
        "stamind.clock.now",
        return_value=datetime.combine(as_date, time(12)).astimezone(),
    )


def pin_clock(testcase, day: str) -> None:
    """Freezes the clock at `day` for the life of one test.

    Patches `stamind.clock.now`, the one instant every "what day is it" computation
    reads (DESIGN_user_timezone.md §1), so a module that imports `today_str` or
    `today_date` by value is pinned too. This was a hand-written list of those import
    sites and had drifted to 6 of the 24 that exist, letting real time reach fixtures
    through the other 18.
    """
    patcher = clock_at(day)
    patcher.start()
    testcase.addCleanup(patcher.stop)


def started_from(testcase, where: str) -> None:
    """Runs one test as if its command was started from the "terminal" or from the
    athlete's "chat".

    Whether the athlete watches a run turns on it (DESIGN_change_heads_up.md §6), and the
    environment the suite runs in must not decide it for a test."""
    patcher = patch.dict(os.environ)
    patcher.start()
    testcase.addCleanup(patcher.stop)
    os.environ.pop("STAMIND_FRONTEND", None)
    if where == "chat":
        os.environ["STAMIND_FRONTEND"] = "json"


# Delete children before parents to satisfy foreign-key constraints. `workouts` is
# append-only and guarded by two triggers, so the reset drops them and puts them back
# (DESIGN_workout_revisions.md §14).
_ALL_TABLES = [
    "workouts",
    "workout_changes",
    "workout_calendar_state",
    "prescribed_sets",
    "strength_checks",
    "session_notes",
    "page_files",
    "retrospectives",
    "plan_feedback",
    "mesocycles",
    "macrocycles",
    "completed_activities",
    "athlete_metrics_cache",
    "athlete_baselines",
    "coach_learnings",
    "analysis_cache",
    "sync_state",
    "daily_signals",
    "constraints",
    "benchmark_results",
    "objectives",
    "settings",
    "athlete_queue",
]


def clear_all_tables(db) -> None:
    from stamind.db.schema import WORKOUTS_APPEND_ONLY_TRIGGERS
    with db._get_connection() as conn:
        conn.execute("DROP TRIGGER IF EXISTS workouts_no_update")
        conn.execute("DROP TRIGGER IF EXISTS workouts_no_delete")
        try:
            for table in _ALL_TABLES:
                conn.execute(f"DELETE FROM {table}")
        finally:
            for statement in WORKOUTS_APPEND_ONLY_TRIGGERS:
                conn.execute(statement)
            conn.commit()


def rebind_test_db(test_db) -> None:
    """Points the database handle at `test_db`, and the Calendar at a mock.

    Call after replacing the Database instance (setUpClass), not only at import: a
    module imported later in the run would otherwise keep the handle it captured.

    One assignment is enough because `runtime.db` is the only handle left — this used to
    walk a list of eight modules that each bound `db` by value at import, and none of them
    does any more. Assigning shadows `runtime`'s accessor rather than reading it, which
    matters: reading it would build the real Database against the production file.

    Writing workouts now reaches Google Calendar on its own — the change handle
    reconciles the lineages it touched (DESIGN_workout_revisions.md §8) — so isolating
    a test from the real database means isolating it from the real calendar too. The
    default mock is installed only when nothing is bound yet, so an active `@patch` on
    `stamind.runtime.calendar_syncer` still owns the handle for its test.
    """
    from stamind import runtime
    from stamind.clock import reset_cache as forget_timezone
    # The athlete timezone is resolved once per process from the settings table, so a
    # handle swap has to drop it or the new database's setting is never read.
    forget_timezone()
    if "calendar_syncer" not in vars(runtime):
        runtime.calendar_syncer = MagicMock()
    from stamind.gcal.reconcile import reconcile
    test_db.calendar_hook = reconcile
    runtime.db = test_db


def unstamp_schema(db) -> None:
    """Makes `db` look un-migrated, so the next _init_db() runs the migrations.

    `_init_db` skips its work when the database is already stamped at the current
    SCHEMA_VERSION. A test that hand-installs a legacy table has produced exactly the
    state a real pre-stamp database is in — no version row — so clearing the stamp is
    what makes the fixture faithful rather than a way around the check.
    """
    with db._get_connection() as conn:
        conn.execute("DROP TABLE IF EXISTS schema_version")
        conn.commit()


_UNBOUND = object()   # "nothing was bound yet", as opposed to "bound to None"


def restore_db_handles(testcase) -> None:
    """Puts the process-wide db handles back the way they were once `testcase` ends.

    Call it *before* binding, in a module that must not leave its own Database behind for
    whatever runs next. Saving it is the whole difficulty: `runtime.db` resolves through a
    module `__getattr__`, so simply reading it in order to remember it BUILDS the real
    Database against the production file — which `tests/__init__.py`'s guard then refuses.
    Two test modules each wrote that by hand and each hit it, but only when run on their
    own: inside the full suite an earlier module had already bound a handle, so the read
    found one cached and the bug stayed invisible. Hence one copy, here, next to
    `rebind_test_db`, which dodges the same trap for the same reason.

    A handle nothing had built is restored to *absent*, not to some value: leaving a
    concrete singleton where the lazy accessor used to be would hand the next module a
    stale database instead of one it can still bind.
    """
    from stamind import runtime

    saved = [(runtime, vars(runtime).get("db", _UNBOUND))]

    def _restore():
        for module, previous in saved:
            if previous is _UNBOUND:
                vars(module).pop("db", None)
            else:
                module.db = previous
    testcase.addCleanup(_restore)


def bind_test_db(db_path: str, fresh: bool = True):
    """Builds an isolated Database at `db_path` and binds it everywhere."""
    from stamind.db import Database

    if fresh and os.path.exists(db_path):
        os.remove(db_path)
    test_db = Database(db_path=db_path)
    rebind_test_db(test_db)
    return test_db


def skip_strength_planner(testcase) -> None:
    """Stubs the strength planner out for a test that is not about it.

    It is a second LLM call, made by every proposal that holds a strength session
    (DESIGN_strength_tracking.md §9), so a test that mocks only the week planner's client
    would reach the network through it. Returning None is what the pass itself does when
    there is nothing new to write from, so the proposal is the one the test expects.
    """
    patcher = patch("stamind.strength.planner.run", return_value=None)
    patcher.start()
    testcase.addCleanup(patcher.stop)


def run_cli(args: list, input_value: str = "n"):
    """Invoke stamind_cli.main() and capture stdout/stderr."""
    import stamind_cli
    from stamind import runtime

    # The renderer is a cached singleton, so a test that patches STAMIND_RENDER after
    # one was built would otherwise get the wrong voice — silently, in the direction
    # that still passes (DESIGN_render_persona.md §6). Each run builds its own, exactly
    # as a real CLI process does.
    runtime.reset("render")

    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    with patch.object(sys, "argv", ["stamind_cli.py"] + args):
        with (
            patch("sys.stdout", stdout_buf),
            patch("sys.stderr", stderr_buf),
            patch("builtins.input", return_value=input_value),
        ):
            try:
                stamind_cli.main()
                exit_code = 0
            except SystemExit as e:
                exit_code = e.code
    return exit_code, stdout_buf.getvalue(), stderr_buf.getvalue()


def listing_row(stdout: str, title: str) -> str:
    """The single table row a `workout list` or `workout generate` preview drew for one
    session, found by its Session cell."""
    matches = [
        line for line in stdout.splitlines()
        if title in (cell.strip() for cell in line.split("|"))
    ]
    assert len(matches) == 1, f"expected one row for {title!r}, got {matches}"
    return matches[0]


def save_workout(
    db, date, sport_type, title, description="",
    duration_minutes=None, rpe=None, tss=None,
    modification_reason=None, adaptation_summary=None,
    adapted_at=None, macrocycle_id=None,
    benchmark_type=None, clear_benchmark=False,
    removed=False, removed_reason=None,
    original_description=None, original_date=None,
    original_duration_minutes=None, original_tss=None, original_rpe=None,
    planned_zone_currency=None, planned_zone_sec=None,
    google_event_id=None, pushed_signature="",
    kind=None, prescribed_sets=None,
):
    """Writes one session through the change handle, the way a command would.

    A fixture builder, not an app path: most tests need a plan to exist before they
    exercise something else, and this keeps that setup one line long. It speaks the old
    `save_workout` argument list, because that is what those fixtures say, and translates
    it onto the revision model (DESIGN_workout_revisions.md §6):

    * `kind` defaults to what the arguments imply — `adapt` when a reason or a batch
      summary says the session was revised, else `generate`.
    * `original_*` describe a session that has since been walked down, so they are written
      as a real FIRST revision under `generate`, and the arguments proper as the revision
      after it. That is how the lineage derives them now.
    * `removed=True` appends a void under a `tweak`: the athlete asked for the session to
      go (DESIGN_workout_tweak.md §3.3).
    * `google_event_id` lands in `workout_calendar_state`, keyed by the lineage (§8). The
      signature defaults to one that matches nothing, so the session reads `[STALE]` —
      what an event handle with no recorded push always meant.

    Returns the session's lineage id — the id `workout list` prints.
    """
    if kind is None:
        if adapted_at or adaptation_summary or modification_reason:
            kind = 'adapt'
        else:
            kind = 'generate'

    originals = {
        'description': original_description,
        'duration_minutes': original_duration_minutes,
        'tss': original_tss,
        'rpe': original_rpe,
    }
    lineage = None
    if original_date or any(v is not None for v in originals.values()):
        with db.workout_change(kind='generate') as change:
            change.append(
                date=original_date or date, sport_type=sport_type, title=title,
                description=originals['description'] or description,
                duration_minutes=(
                    originals['duration_minutes']
                    if originals['duration_minutes'] is not None else duration_minutes
                ),
                rpe=originals['rpe'] if originals['rpe'] is not None else rpe,
                tss=originals['tss'] if originals['tss'] is not None else tss,
                macrocycle_id=macrocycle_id,
            )
        seeded = db.get_workout(original_date or date, sport_type)
        lineage = seeded['id'] if seeded else None

    with db.workout_change(kind=kind, summary=adaptation_summary) as change:
        change.append(
            date=date, sport_type=sport_type, title=title, description=description,
            duration_minutes=duration_minutes, rpe=rpe, tss=tss,
            reason=modification_reason, benchmark_type=benchmark_type,
            clear_benchmark=clear_benchmark, macrocycle_id=macrocycle_id,
            planned_zone_currency=planned_zone_currency,
            planned_zone_sec=planned_zone_sec, prescribed_sets=prescribed_sets,
            lineage_id=lineage if original_date and original_date != date else None,
        )
    if google_event_id:
        seeded = db.get_workout(date, sport_type)
        db.mark_workout_pushed(seeded['id'], google_event_id, pushed_signature)
    if removed:
        with db.workout_change(kind='tweak') as change:
            change.void(date=date, sport_type=sport_type, reason=removed_reason)
    saved = db.get_workout(date, sport_type)
    return saved['id'] if saved else None


def add_learning(db, text, sports="general", confidence="tentative"):
    """Adds one learning at `confidence` and returns its id.

    A fixture builder, not an app path: the app adds a learning only through the reflect
    merge (`apply_learning_deltas`), which needs the weeks cited. This seeds as many
    supporting weeks as the level needs, so a recompute keeps it."""
    from datetime import timedelta, timezone
    from stamind.clock import local_day
    from stamind.config import config
    from stamind.learning_confidence import normalize_sports

    now = datetime.now(timezone.utc).isoformat()
    thresholds = config.learning_confidence_thresholds
    need = {
        "established": thresholds.get("established", 5),
        "moderate": thresholds.get("moderate", 3),
    }.get(confidence, 1)
    day = date.fromisoformat(local_day(now))
    weeks = [(day - timedelta(weeks=i)).isoformat() for i in range(need)]
    with db._get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO coach_learnings (text, sports, confidence, created_at, "
            "updated_at, last_reinforced_at) VALUES (?, ?, ?, ?, ?, ?)",
            (text, normalize_sports(sports), confidence, now, now, now),
        )
        lid = cursor.lastrowid
        db._add_evidence_weeks(cursor, lid, weeks, +1, "reflect", now)
        return lid
