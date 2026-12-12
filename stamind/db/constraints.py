from datetime import datetime, timezone
from typing import Any, List, Optional
from stamind.types import Constraint


class ConstraintsMixin:
    """Constraints CRUD (DESIGN_constraints.md §5). Code reads only the dates, `rest` (the one
    enforced edge, §6) and `replan`; `title` and `description` are prose for the athlete and
    the model."""

    def add_constraint(
        self, title: str, start_date: str, end_date: str,
        rest: int = 0, description: Optional[str] = None,
        replan: int = 0, source: str = "manual"
    ) -> int:
        """Adds a new constraint and returns its ID."""
        created = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO constraints
                    (start_date, end_date, rest, title,
                     description, replan, source, created)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (start_date, end_date, int(rest), title,
                  description, int(replan), source, created))
            conn.commit()
            return int(cursor.lastrowid)

    def get_constraints(
        self, start: Optional[str] = None, end: Optional[str] = None
    ) -> List[Constraint]:
        """The constraints overlapping the inclusive window, oldest first; a None bound is open
        (`plan generate` passes no `end`)."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if start is None and end is None:
                cursor.execute("SELECT * FROM constraints ORDER BY start_date ASC")
            elif start is None:
                cursor.execute(
                    "SELECT * FROM constraints WHERE start_date <= ? ORDER BY start_date ASC",
                    (end,)
                )
            elif end is None:
                cursor.execute(
                    "SELECT * FROM constraints WHERE end_date >= ? ORDER BY start_date ASC",
                    (start,)
                )
            else:
                cursor.execute(
                    "SELECT * FROM constraints WHERE start_date <= ? AND end_date >= ? "
                    "ORDER BY start_date ASC",
                    (end, start)
                )
            return [dict(row) for row in cursor.fetchall()]  # type: ignore

    # No `get_unhonored_constraints` here on purpose. "Does the schedule reflect this yet, and
    # is the window tier the right answer?" is a four-term rule that also has to ask
    # whether the window holds any sessions, and this layer cannot import `coach`. It has
    # one owner, `coach/honoring.py::needs_a_pass`; a SQL half-copy of it here is how the
    # display paths came to disagree (DESIGN_constraint_honoring.md §4).

    def clear_honored_after(
        self, changed_at: str, from_date: str
    ) -> List[Constraint]:
        """Clears `honored_at` on the constraints ending from `from_date` on that were honored
        after `changed_at`, the `created_at` of the change being undone, and returns them
        (DESIGN_constraint_honoring.md §2, DESIGN_workout_revisions.md §10)."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM constraints WHERE honored_at > ? AND end_date >= ? "
                "ORDER BY start_date ASC",
                (changed_at, from_date)
            )
            cleared = [dict(row) for row in cursor.fetchall()]
            cursor.execute(
                "UPDATE constraints SET honored_at = NULL "
                "WHERE honored_at > ? AND end_date >= ?",
                (changed_at, from_date)
            )
            conn.commit()
            return cleared  # type: ignore

    def mark_honored(self, constraint_id: int) -> None:
        """Records that a coach pass covered this constraint's remaining window (§8)."""
        with self._get_connection() as conn:
            conn.cursor().execute(
                "UPDATE constraints SET honored_at = ? WHERE id = ?",
                (datetime.now(timezone.utc).isoformat(), constraint_id)
            )
            conn.commit()

    def clear_honored(self, constraint_id: int) -> None:
        """Re-arms the sweep: the window moved or the constraint changed (§8)."""
        with self._get_connection() as conn:
            conn.cursor().execute(
                "UPDATE constraints SET honored_at = NULL WHERE id = ?", (constraint_id,)
            )
            conn.commit()

    def get_constraint(self, constraint_id: int) -> Optional[Constraint]:
        """Fetches a constraint by its unique ID."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM constraints WHERE id = ?", (constraint_id,))
            row = cursor.fetchone()
            return dict(row) if row else None  # type: ignore

    def update_constraint(self, constraint_id: int, **kwargs: Any) -> None:
        """Updates constraint properties in the database."""
        if not kwargs:
            return
        fields = ", ".join([f"{k} = ?" for k in kwargs.keys()])
        values = list(kwargs.values()) + [constraint_id]
        with self._get_connection() as conn:
            conn.cursor().execute(
                f"UPDATE constraints SET {fields} WHERE id = ?", values
            )
            conn.commit()

    def delete_constraint(self, constraint_id: int) -> None:
        """Deletes a constraint by ID."""
        with self._get_connection() as conn:
            conn.cursor().execute(
                "DELETE FROM constraints WHERE id = ?", (constraint_id,)
            )
            conn.commit()
