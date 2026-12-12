from datetime import datetime, timezone
from typing import (
    Any,
    Dict,
    List,
    Optional,
    Sequence,
    Set,
    Tuple,
)

from stamind.types import Workout


class WorkoutHistoryMixin:
    """What happened to a session: its revisions, the changes that wrote them, the Calendar
    event its lineage holds (DESIGN_workout_revisions.md §5, DESIGN_calendar_lineage.md), and
    the athlete's notes on it (DESIGN_session_notes.md). A bare §N is DESIGN_workout_revisions.md.
    """

    def get_lineage_head(self, lineage_id: int) -> Optional[Workout]:
        """A lineage's newest revision, hydrated, even once another session covers its slot, and
        then with `superseded` True: what the Calendar reconcile reads, so a covered void keeps
        its marker (DESIGN_plan_change_continuity.md §5.2). None for an unknown lineage."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT w.*, (w.id = (SELECT MAX(w2.id) FROM workouts w2 "
                "  WHERE w2.date = w.date AND w2.sport_canonical = w.sport_canonical)) "
                "  AS slot_live "
                "FROM workouts w WHERE w.lineage_id = ? ORDER BY w.id DESC LIMIT 1",
                (lineage_id,),
            ).fetchone()
            if not row:
                return None
            raw = dict(row)
            slot_live = bool(raw.pop("slot_live"))
            hydrated = self._hydrate(conn, [raw])
            if not hydrated:
                return None
            return {**hydrated[0], "superseded": not slot_live}  # type: ignore[return-value]

    def get_lineage_revisions(self, lineage_id: int) -> List[Dict[str, Any]]:
        """One session's revisions oldest first, each with its change: the Calendar event's
        history (DESIGN_calendar_lineage.md §4)."""
        with self._get_connection() as conn:
            return self._lineage_revisions(conn, [lineage_id]).get(lineage_id, [])

    def get_slot_history(
        self, start: Optional[str] = None, end: Optional[str] = None
    ) -> Tuple[List[Dict[str, Any]], Dict[int, Dict[str, Any]]]:
        """Every revision dated in the window (all without one), oldest first, with its change's
        `kind` and `change_created_at`, and by lineage each one's live non-void revision: what
        the written week (DESIGN_week_as_written.md §3, §9) and `plan show`
        (DESIGN_plan_rollback.md §7) read."""
        window = (start or "0000-00-00", end or "9999-99-99")
        with self._get_connection() as conn:
            versions = [
                dict(row) for row in conn.execute(
                    "SELECT w.*, c.kind AS kind, c.created_at AS change_created_at "
                    "FROM workouts w JOIN workout_changes c ON c.id = w.change_id "
                    "WHERE w.date >= ? AND w.date <= ? ORDER BY w.id ASC",
                    window,
                )
            ]
            now = {
                row["lineage_id"]: dict(row) for row in conn.execute(
                    "SELECT * FROM live_workouts WHERE void = 0 AND lineage_id IN ("
                    "  SELECT lineage_id FROM workouts WHERE date >= ? AND date <= ?"
                    ") ORDER BY id ASC",
                    window,
                )
            }
        return versions, now

    def get_change(self, change_id: int) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM workout_changes WHERE id = ?", (change_id,)
            ).fetchone()
            return dict(row) if row else None

    def get_workout_changes(
        self, from_date: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Every change newest first, the list `workout batches` renders (§10), one that wrote
        nothing flagged `held`, one not yet told `waiting` (DESIGN_change_heads_up.md §8); with
        `from_date`, `restorable` counts its revisions dated from then on."""
        waiting = {c["id"] for c in self.waiting_changes()}
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT c.id, c.created_at, c.kind, c.summary, c.note, "
                "       COUNT(w.id) AS workouts, MIN(w.date) AS first_date, "
                "       MAX(w.date) AS last_date, "
                "       GROUP_CONCAT(DISTINCT w.macrocycle_id) AS macro_ids "
                "FROM workout_changes c LEFT JOIN workouts w ON w.change_id = c.id "
                "GROUP BY c.id ORDER BY c.id DESC"
            ).fetchall()
            changes = []
            for row in rows:
                raw_ids = row["macro_ids"] or ""
                changes.append({
                    "id": row["id"],
                    "created_at": row["created_at"],
                    "kind": row["kind"],
                    "summary": row["summary"],
                    "note": row["note"],
                    "workouts": row["workouts"],
                    "first_date": row["first_date"],
                    "last_date": row["last_date"],
                    "macrocycle_ids": sorted(
                        int(i) for i in raw_ids.split(",") if i.strip()
                    ),
                    "held": row["workouts"] == 0,
                    "waiting": row["id"] in waiting,
                })
            if from_date is None:
                return changes
            counts = {
                r["change_id"]: r["n"] for r in conn.execute(
                    "SELECT change_id, COUNT(*) AS n FROM workouts WHERE date >= ? "
                    "GROUP BY change_id", (from_date,)
                )
            }
            for change in changes:
                change["restorable"] = counts.get(change["id"], 0)
            return changes

    def newest_change_with_sessions(
        self, exclude_kind: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """The newest change that wrote at least one revision, or None: the one a terminal
        run offers to replace (DESIGN_change_heads_up.md §5). `exclude_kind` leaves one kind
        out: the morning push's picture skips `adapt`, the week planner's own writes
        (DESIGN_quiet_morning.md §3)."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT c.* FROM workout_changes c "
                "WHERE EXISTS (SELECT 1 FROM workouts w WHERE w.change_id = c.id) "
                "AND (? IS NULL OR c.kind != ?) "
                "ORDER BY c.id DESC LIMIT 1",
                (exclude_kind, exclude_kind),
            ).fetchone()
            return dict(row) if row else None

    def newest_adapt(self) -> Optional[Dict[str, Any]]:
        """The newest `adapt` change, held or applied, or None: what the hand-off question
        reads to tell whether the coach looked after a goal or constraint edit from the
        chat (DESIGN_chat_questions.md §4)."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM workout_changes WHERE kind = 'adapt' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            return dict(row) if row else None

    def change_date_span(self, change_id: int) -> Optional[Tuple[str, str]]:
        """The first and last day a change wrote, or None when it wrote none — the days a
        later run has to reach for the replace question to be worth asking
        (DESIGN_change_heads_up.md §5)."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT MIN(date) AS first, MAX(date) AS last FROM workouts "
                "WHERE change_id = ?", (change_id,)
            ).fetchone()
        if row is None or row["first"] is None:
            return None
        return row["first"], row["last"]

    def change_sports(self, change_id: int) -> Set[str]:
        """The canonical sports of every session a change wrote, removed ones included: a
        strength-only run offers to replace only a change that wrote strength alone
        (DESIGN_change_heads_up.md §5)."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT sport_canonical FROM workouts WHERE change_id = ?",
                (change_id,),
            ).fetchall()
        return {row["sport_canonical"] for row in rows}

    def wrote_between(self, after_change_id: int, start: str, end: str) -> bool:
        """Whether a change newer than `after_change_id` wrote a session dated `start` to
        `end`: what puts saved weeks out of date (DESIGN_long_runs_beside_chat.md §4)."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM workouts WHERE change_id > ? AND date BETWEEN ? AND ? LIMIT 1",
                (after_change_id, start, end),
            ).fetchone()
        return row is not None

    def change_writes_day(self, change_id: int, day: str) -> bool:
        """Whether a change wrote a session dated `day` — what makes it a change to today,
        which cannot wait for tomorrow's morning (DESIGN_change_heads_up.md §4)."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM workouts WHERE change_id = ? AND date = ? LIMIT 1",
                (change_id, day),
            ).fetchone()
        return row is not None

    def change_has_live_revisions(self, change_id: int) -> bool:
        """Whether anything this change wrote is still the live revision of its slot —
        that is, whether the change still stands (DESIGN_plan_change_continuity.md §6.4).

        A rollback brings a change back by writing copies of its rows, so a live copy
        counts too, and so does a copy of a copy (DESIGN_change_heads_up.md §6)."""
        with self._get_connection() as conn:
            row = conn.execute(
                "WITH RECURSIVE copies(id) AS ("
                "  SELECT id FROM workouts WHERE change_id = ? "
                "  UNION "
                "  SELECT w.id FROM workouts w JOIN copies c ON w.restored_from = c.id"
                ") "
                "SELECT 1 FROM live_workouts WHERE id IN (SELECT id FROM copies) LIMIT 1",
                (change_id,),
            ).fetchone()
            return row is not None

    def waiting_changes(self) -> List[Dict[str, Any]]:
        """The changes waiting to be told, oldest first: each has a line for the athlete,
        no `told_at`, and still stands (DESIGN_change_heads_up.md §6)."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM workout_changes "
                "WHERE note IS NOT NULL AND note != '' AND told_at IS NULL "
                "ORDER BY id ASC"
            ).fetchall()
        return [dict(row) for row in rows if self.change_has_live_revisions(row["id"])]

    def changes_with_lines(self) -> List[Dict[str, Any]]:
        """Every change with a line for the athlete, told or not, oldest first
        (DESIGN_change_heads_up.md §6)."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM workout_changes "
                "WHERE note IS NOT NULL AND note != '' "
                "ORDER BY id ASC"
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_changes_told(self, change_ids: Sequence[int]) -> None:
        """Records that the athlete was told about these changes (DESIGN_change_heads_up.md §6)."""
        if not change_ids:
            return
        told_at = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute(
                "UPDATE workout_changes SET told_at = ? "
                f"WHERE told_at IS NULL AND id IN ({','.join('?' * len(change_ids))})",
                [told_at, *change_ids],
            )
            conn.commit()

    def first_schedule_write_after(self, instant: str) -> Optional[int]:
        """The first `generate` or `rollback` change written after `instant`, a UTC ISO
        time, if any: where `plan rollback` starts its undo, so an adapt, a tweak, a reprint
        or a goal called off before it is kept (DESIGN_plan_rollback.md §4)."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT MIN(id) AS c FROM workout_changes "
                "WHERE created_at > ? AND kind IN ('generate', 'rollback')", (instant,)
            ).fetchone()
            return int(row["c"]) if row and row["c"] is not None else None

    def stood_down_sessions(
        self, macrocycle_ids: Sequence[int], from_date: str
    ) -> List[Dict[str, Any]]:
        """What reinstating a goal copies back (§10): the revision each still-live void of a
        `stand-down` change stamped with one of `macrocycle_ids` ended, dated from `from_date`,
        plus `stood_down_at`, the change's timestamp, which constraints are un-honored against."""
        if not macrocycle_ids:
            return []
        with self._get_connection() as conn:
            voids = conn.execute(
                "SELECT w.id AS void_id, w.lineage_id AS lineage_id, "
                "       c.created_at AS stood_down_at "
                "FROM live_workouts w JOIN workout_changes c ON c.id = w.change_id "
                "WHERE w.void = 1 AND c.kind = 'stand-down' AND w.date >= ? "
                f"AND c.macrocycle_id IN ({','.join('?' * len(macrocycle_ids))}) "
                "ORDER BY w.lineage_id ASC",
                [from_date] + list(macrocycle_ids),
            ).fetchall()
            sessions = []
            for void in voids:
                ended = conn.execute(
                    "SELECT * FROM workouts WHERE lineage_id = ? AND id < ? "
                    "ORDER BY id DESC LIMIT 1",
                    (void["lineage_id"], void["void_id"]),
                ).fetchone()
                if ended is None or ended["date"] < from_date:
                    continue
                sessions.append(dict(ended, stood_down_at=void["stood_down_at"]))
            return sessions

    def claimed_calendar_event_ids(self) -> Set[str]:
        """Every Calendar event a lineage still owns, read from `workout_calendar_state`, not the
        live rows, which miss a covered void's marker (DESIGN_plan_change_continuity.md §5.2,
        §5.6)."""
        with self._get_connection() as conn:
            return {
                row["google_event_id"] for row in conn.execute(
                    "SELECT google_event_id FROM workout_calendar_state "
                    "WHERE google_event_id IS NOT NULL"
                )
            }

    def get_calendar_state(self, lineage_id: int) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM workout_calendar_state WHERE lineage_id = ?",
                (lineage_id,),
            ).fetchone()
            return dict(row) if row else None

    def mark_workout_pushed(
        self, lineage_id: int, google_event_id: str, signature: str,
        adherence_signature: Optional[str] = None,
    ) -> None:
        """Records a Calendar push by lineage: the event id, the pushed content's signature and
        the verdict mark's, None when it carried none. The only writer of both, so the only
        thing that makes a session `synced` (stamind.workout_state; §8)."""
        with self._get_connection() as conn:
            conn.execute(
                "INSERT INTO workout_calendar_state (lineage_id, google_event_id, "
                "  pushed_signature, adherence_pushed_signature) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(lineage_id) DO UPDATE SET "
                "  google_event_id = excluded.google_event_id, "
                "  pushed_signature = excluded.pushed_signature, "
                "  adherence_pushed_signature = excluded.adherence_pushed_signature",
                (lineage_id, google_event_id, signature, adherence_signature),
            )
            conn.commit()

    def clear_calendar_state(self, lineage_id: int) -> None:
        """Forgets a session's Calendar event, after the event itself has been deleted."""
        with self._get_connection() as conn:
            conn.execute(
                "DELETE FROM workout_calendar_state WHERE lineage_id = ?", (lineage_id,)
            )
            conn.commit()

    def add_session_note(self, lineage_id: int, text: str) -> None:
        """Keeps the athlete's words with a session, exactly as typed
        (DESIGN_session_notes.md §2)."""
        with self._get_connection() as conn:
            conn.execute(
                "INSERT INTO session_notes (lineage_id, sent_at, text) VALUES (?, ?, ?)",
                (lineage_id, datetime.now(timezone.utc).isoformat(), text),
            )
            conn.commit()
