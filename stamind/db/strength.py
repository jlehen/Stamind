"""The sets of strength activities, read from Garmin (DESIGN_strength_tracking.md §5),
and what the strength planner prescribed for a planned session (§9).

Every instant is stored as the athlete queue stores its own (`db/queue.py::queue_stamp`),
UTC to the microsecond, because the freeze time is part of a queued subject (§7).
"""
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from stamind.db.queue import queue_stamp

# The raw Garmin type a strength activity is recorded under (§3). The sport table folds
# `fitness` and `indoor_cardio` into strength too; the sets are read for this type only.
STRENGTH_TYPE = "strength_training"

ACTIVE = "active"
REST = "rest"

# Who named a set (§5). GARMIN is a person's pick in Garmin Connect or on the watch
# face; ATHLETE is an answer they gave Stamind; WATCH is the watch's own guess.
# Only the two a person left reach the strength history and the naming answers
# (§5, §8), which is what `NAMED_BY_PERSON` is for — it is built from them rather
# than spelling the same two strings twice.
GARMIN = "garmin"
ATHLETE = "athlete"
WATCH = "watch"
NAMED_BY_PERSON = (GARMIN, ATHLETE)

# The activity a gym log hangs off until Garmin's own activity for that day turns up
# (DESIGN_gym_logger.md §5). One per day, so ingesting a day twice replaces its log.
LOG_PREFIX = "log:"
LOGGED_NAME = "Logged gym session"

# When the strength history last changed, in the settings table: code writes it, the
# athlete never edits it, and the strength planner reads it as its evidence (§5, §9).
HISTORY_STAMP_KEY = "strength_history_changed_at"


def logged_sets(payload: str) -> List[Dict[str, Any]]:
    """A gym log's sets as lifted sets, each with `card`, the position of the planned line
    its card stood for (DESIGN_strength_planned_vs_done.md §8), `warmup` from the entry's `w`
    (None on a log sent before the page wrote it) and `note`, its entry's note
    (DESIGN_strength_progress.md §6). `parse_log` checked the message before it was stored,
    so it is read here as it is."""
    lifted: List[Dict[str, Any]] = []
    for entry in json.loads(payload)["x"]:
        warmups = entry.get("w")
        for at, (reps, load_kg, _seconds) in enumerate(entry["sets"]):
            lifted.append({
                "exercise": entry["n"].strip(), "reps": reps,
                "load_kg": None if load_kg is None else float(load_kg),
                "duration_sec": None, "named_by": ATHLETE, "card": entry.get("p"),
                "warmup": None if warmups is None else at in warmups,
                "note": (entry.get("note") or "").strip(),
            })
    return lifted


def _person_marks() -> str:
    """The `?` placeholders for NAMED_BY_PERSON, so the two never fall out of step."""
    return ",".join("?" * len(NAMED_BY_PERSON))


class StrengthMixin:
    """Exercise sets hanging off a Garmin activity, and the three columns that say whether
    they were read, frozen or discarded."""

    def strength_activities(
        self, since: str, before: Optional[str] = None, date: Optional[str] = None,
        unread: bool = False,
    ) -> List[Dict[str, Any]]:
        """Raw strength activities dated from `since` (and before `before`, or on `date`),
        oldest first; `unread` keeps those whose sets were never read (§6)."""
        sql = "SELECT * FROM completed_activities WHERE activity_type = ? AND date >= ?"
        params: List[Any] = [STRENGTH_TYPE, since]
        if before is not None:
            sql += " AND date < ?"
            params.append(before)
        if date is not None:
            sql += " AND date = ?"
            params.append(date)
        if unread:
            sql += " AND sets_read_at IS NULL"
        with self._get_connection() as conn:
            rows = conn.execute(sql + " ORDER BY date, start_time", params).fetchall()
            return [dict(row) for row in rows]

    def attach_lifted(self, activities: Sequence[Dict[str, Any]]) -> None:
        """Puts on each strength activity whose sets are read what was lifted, as `lifted`,
        and `gym_log` ({"revision_id", "payload"}, or None). A logged activity's sets come
        from the log's cards, anything else's from its active rows with no card, no warm-up
        tag and no note (DESIGN_strength_planned_vs_done.md §8,
        DESIGN_strength_progress.md §6)."""
        read = {a["activity_id"]: a for a in activities
                if a["activity_type"] == STRENGTH_TYPE and a.get("sets_read_at")}
        if not read:
            return
        marks = ",".join("?" * len(read))
        with self._get_connection() as conn:
            logs = conn.execute(
                f"SELECT * FROM gym_logs WHERE activity_id IN ({marks})", list(read)
            ).fetchall()
            rows = conn.execute(
                "SELECT activity_id, exercise, reps, load_kg, duration_sec, named_by "
                f"FROM exercise_sets WHERE set_type = ? AND activity_id IN ({marks}) "
                "ORDER BY activity_id, seq",
                [ACTIVE, *read],
            ).fetchall()
        for activity in read.values():
            activity["lifted"] = []
            activity["gym_log"] = None
        for row in rows:
            lifted = {key: row[key] for key in row.keys() if key != "activity_id"}
            read[row["activity_id"]]["lifted"].append(
                dict(lifted, card=None, warmup=None, note=""))
        for log in logs:
            activity = read[log["activity_id"]]
            activity["lifted"] = logged_sets(log["payload"])
            activity["gym_log"] = {"revision_id": log["revision_id"],
                                   "payload": log["payload"]}

    def bump_strength_history(self) -> None:
        """Records that the strength history now shows something different, which is the
        new evidence a kept session's kilograms may change on (§9)."""
        self.set_setting(HISTORY_STAMP_KEY, datetime.now(timezone.utc).isoformat())

    def strength_history_stamp(self) -> str:
        """When the strength history last changed; "" when nothing ever changed it."""
        return self.get_setting(HISTORY_STAMP_KEY) or ""

    def store_exercise_sets(
        self, activity_id: str, sets: Sequence[Dict[str, Any]], read_at: datetime,
        final_at: Optional[datetime],
    ) -> None:
        """Replaces an activity's sets with what Garmin returned and stamps the read, and
        the freeze when `final_at` is given (§6)."""
        if sets:
            self.bump_strength_history()
        with self.transaction() as conn:
            conn.execute("DELETE FROM exercise_sets WHERE activity_id = ?", (activity_id,))
            conn.executemany(
                "INSERT INTO exercise_sets (activity_id, seq, set_type, exercise, garmin_name, "
                "reps, load_kg, duration_sec, named_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (activity_id, s["seq"], s["set_type"], s.get("exercise"),
                     s.get("garmin_name"), s.get("reps"), s.get("load_kg"),
                     s.get("duration_sec"), s.get("named_by"))
                    for s in sets
                ],
            )
            conn.execute(
                "UPDATE completed_activities SET sets_read_at = ?, sets_final_at = ? "
                "WHERE activity_id = ?",
                (queue_stamp(read_at), queue_stamp(final_at) if final_at else None,
                 activity_id),
            )

    def get_exercise_sets(self, activity_id: str) -> List[Dict[str, Any]]:
        """An activity's sets in the order Garmin recorded them, rest entries included."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM exercise_sets WHERE activity_id = ? ORDER BY seq",
                (activity_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def freeze_exercise_sets(self, activity_id: str, at: datetime) -> None:
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE completed_activities SET sets_final_at = ? WHERE activity_id = ?",
                (queue_stamp(at), activity_id),
            )
            conn.commit()
        self.bump_strength_history()

    def name_exercise_sets(
        self, activity_id: str, seqs: Sequence[int], exercise: Optional[str]
    ) -> None:
        """Names the sets at `seqs` as a person's answer, or clears their name with None
        (§7). Nothing else sets `named_by = athlete`."""
        named_by = ATHLETE if exercise else None
        with self._get_connection() as conn:
            conn.executemany(
                "UPDATE exercise_sets SET exercise = ?, named_by = ? "
                "WHERE activity_id = ? AND seq = ?",
                [(exercise, named_by, activity_id, seq) for seq in seqs],
            )
            conn.commit()
        self.bump_strength_history()

    def confirm_watch_names(self, activity_id: str) -> int:
        """Makes the watch's guesses still standing in an activity the athlete's own, which
        is what "yes, final" and `strength reset` say about them (§6). Returns how many."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "UPDATE exercise_sets SET named_by = ? "
                "WHERE activity_id = ? AND named_by = ?",
                (ATHLETE, activity_id, WATCH),
            )
            conn.commit()
            confirmed = cursor.rowcount
        if confirmed:
            self.bump_strength_history()
        return confirmed

    def set_activity_discarded(self, activity_id: str, discarded: bool) -> None:
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE completed_activities SET discarded = ? WHERE activity_id = ?",
                (1 if discarded else 0, activity_id),
            )
            conn.commit()
        self.bump_strength_history()

    def activity_exercises_by_day(self) -> List[Dict[str, Any]]:
        """Every active set of every activity that was not discarded, newest day first:
        `{date, exercise}` rows, what the recent-exercises answers count (§7). A name only
        the watch guessed is not one of them, so a wrong guess never becomes an answer."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT a.date, s.exercise FROM exercise_sets s "
                "JOIN completed_activities a ON a.activity_id = s.activity_id "
                "WHERE s.set_type = ? AND a.discarded = 0 "
                f"AND (s.named_by IS NULL OR s.named_by IN ({_person_marks()})) "
                "ORDER BY a.date DESC, s.seq",
                (ACTIVE,) + NAMED_BY_PERSON,
            ).fetchall()
            return [dict(row) for row in rows]

    def strength_set_rows(
        self, since: str, before: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Every active set of every strength activity from `since` on that was not
        discarded, newest day first — what the strength history is built from (§8).

        A set carries its activity's day, start time, length and RPE, so a day the watch
        split into two activities keeps them apart. A name only the watch guessed comes back
        as no name: the history shows names a person gave.
        """
        sql = (
            "SELECT a.date, a.start_time, a.activity_id, a.rpe, "
            "  a.duration_sec AS activity_duration_sec, s.seq, s.reps, s.load_kg, "
            "  s.duration_sec, "
            f"  CASE WHEN s.named_by IN ({_person_marks()}) THEN s.exercise END AS exercise "
            "FROM exercise_sets s "
            "JOIN completed_activities a ON a.activity_id = s.activity_id "
            "WHERE s.set_type = ? AND a.discarded = 0 AND a.activity_type = ? AND a.date >= ?"
        )
        params: List[Any] = list(NAMED_BY_PERSON) + [ACTIVE, STRENGTH_TYPE, since]
        if before is not None:
            sql += " AND a.date < ?"
            params.append(before)
        with self._get_connection() as conn:
            rows = conn.execute(
                sql + " ORDER BY a.date DESC, a.start_time, s.seq", params
            ).fetchall()
            return [dict(row) for row in rows]

    # --- the gym log the Mini App sent (DESIGN_gym_logger.md §5) ---

    def upsert_logged_activity(
        self, date: str, start_time: Optional[str], duration_sec: Optional[float]
    ) -> str:
        """Creates or replaces the placeholder activity a day's gym log hangs off, and
        returns its id (DESIGN_gym_logger.md §5)."""
        activity_id = LOG_PREFIX + date
        with self._get_connection() as conn:
            conn.execute(
                "INSERT INTO completed_activities "
                "  (activity_id, date, start_time, activity_name, activity_type, "
                "   duration_sec, discarded) "
                "VALUES (?, ?, ?, ?, ?, ?, 0) "
                "ON CONFLICT(activity_id) DO UPDATE SET "
                "  date = excluded.date, start_time = excluded.start_time, "
                "  activity_name = excluded.activity_name, "
                "  activity_type = excluded.activity_type, "
                "  duration_sec = excluded.duration_sec, discarded = 0",
                (activity_id, date, start_time, LOGGED_NAME, STRENGTH_TYPE, duration_sec),
            )
            conn.commit()
        return activity_id

    def save_gym_log(
        self, activity_id: str, revision_id: Optional[int], payload: str
    ) -> None:
        """Keeps the raw log beside the sets it was turned into (§5)."""
        with self._get_connection() as conn:
            conn.execute(
                "INSERT INTO gym_logs (activity_id, revision_id, received_at, payload) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(activity_id) DO UPDATE SET "
                "  revision_id = excluded.revision_id, "
                "  received_at = excluded.received_at, payload = excluded.payload",
                (activity_id, revision_id,
                 datetime.now(timezone.utc).isoformat(), payload),
            )
            conn.commit()

    def gym_log_for_day(self, date: str) -> Optional[Dict[str, Any]]:
        """The placeholder activity holding that day's gym log, or None when the day has
        no log (§5)."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT a.* FROM completed_activities a "
                "JOIN gym_logs g ON g.activity_id = a.activity_id "
                "WHERE a.activity_id = ?",
                (LOG_PREFIX + date,),
            ).fetchone()
            return dict(row) if row else None

    def gym_log_revisions(self, since: str, until: str) -> Dict[str, int]:
        """Per day from `since` to `until`, the revision its gym log was written against;
        a log with none is left out (DESIGN_strength_progress.md §5)."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT a.date, g.revision_id FROM gym_logs g "
                "JOIN completed_activities a ON a.activity_id = g.activity_id "
                "WHERE a.date >= ? AND a.date <= ? AND g.revision_id IS NOT NULL",
                (since, until),
            ).fetchall()
            return {row["date"]: row["revision_id"] for row in rows}

    def garmin_activity_with_log(self, date: str) -> Optional[Dict[str, Any]]:
        """Garmin's activity of that day once a pull handed it the gym log, or None while
        the log still hangs off its placeholder, and on a day without one (§5)."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT a.* FROM completed_activities a "
                "JOIN gym_logs g ON g.activity_id = a.activity_id "
                "WHERE a.date = ? AND a.activity_id != ?",
                (date, LOG_PREFIX + date),
            ).fetchone()
            return dict(row) if row else None

    def move_gym_log(self, placeholder_id: str, activity_id: str) -> None:
        """Hands the placeholder's sets and its raw log to the Garmin activity of the same
        day, deletes the placeholder, and stamps the activity read and frozen (§5)."""
        now = queue_stamp(datetime.now(timezone.utc))
        with self.transaction() as conn:
            conn.execute("DELETE FROM exercise_sets WHERE activity_id = ?", (activity_id,))
            conn.execute("DELETE FROM gym_logs WHERE activity_id = ?", (activity_id,))
            conn.execute("UPDATE exercise_sets SET activity_id = ? WHERE activity_id = ?",
                         (activity_id, placeholder_id))
            conn.execute("UPDATE gym_logs SET activity_id = ? WHERE activity_id = ?",
                         (activity_id, placeholder_id))
            conn.execute(
                "UPDATE completed_activities SET sets_read_at = ?, sets_final_at = ? "
                "WHERE activity_id = ?",
                (now, now, activity_id),
            )
            conn.execute("DELETE FROM completed_activities WHERE activity_id = ?",
                         (placeholder_id,))
        self.bump_strength_history()

    # --- what the strength planner prescribed (§9) ---

    def prescribed_sets_for_revisions(
        self, revision_ids: Sequence[int]
    ) -> Dict[int, List[Dict[str, Any]]]:
        """The prescribed exercises of several revisions at once, keyed by revision.

        The same read hydration does, with a connection of its own rather than one it was
        handed (`db/workouts.py::_prescribed_set_rows`)."""
        if not revision_ids:
            return {}
        with self._get_connection() as conn:
            return self._prescribed_set_rows(conn, revision_ids)

    def get_strength_check(self, lineage_id: int) -> Optional[str]:
        """The stamp this session's kilograms were last weighed against, or None."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT checked_against FROM strength_checks WHERE lineage_id = ?",
                (lineage_id,),
            ).fetchone()
            return row["checked_against"] if row else None

    def strength_checks_for(self, lineage_ids: Sequence[int]) -> Dict[int, str]:
        """Those stamps for several sessions at once."""
        if not lineage_ids:
            return {}
        placeholders = ",".join("?" * len(lineage_ids))
        with self._get_connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM strength_checks WHERE lineage_id IN ({placeholders})",
                tuple(lineage_ids),
            ).fetchall()
            return {row["lineage_id"]: row["checked_against"] for row in rows}

    def strength_constraints_for(self, lineage_ids: Sequence[int]) -> Dict[int, str]:
        """The active-constraints text each session was last weighed under (§9)."""
        if not lineage_ids:
            return {}
        placeholders = ",".join("?" * len(lineage_ids))
        with self._get_connection() as conn:
            rows = conn.execute(
                f"SELECT lineage_id, constraints_seen FROM strength_checks "
                f"WHERE lineage_id IN ({placeholders})",
                tuple(lineage_ids),
            ).fetchall()
            return {row["lineage_id"]: row["constraints_seen"] or "" for row in rows}

    def record_strength_check(
        self, lineage_id: int, stamp: str, constraints_seen: str = ""
    ) -> None:
        """Remembers that this session's kilograms were written or checked against
        `stamp` and `constraints_seen` — what the strength planner read, not the clock
        (§9)."""
        with self._get_connection() as conn:
            conn.execute(
                "INSERT INTO strength_checks (lineage_id, checked_against, constraints_seen) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(lineage_id) DO UPDATE SET "
                "  checked_against = excluded.checked_against, "
                "  constraints_seen = excluded.constraints_seen",
                (lineage_id, stamp, constraints_seen),
            )
            conn.commit()
