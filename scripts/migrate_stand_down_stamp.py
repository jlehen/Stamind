#!/usr/bin/env python3
"""One-off migration: each `stand-down` change names the goal it called off.

Reinstating a goal now brings back the voids of the goal's own `stand-down` change: the one
whose `workout_changes.macrocycle_id` is one of the goal's plan versions
(DESIGN_backward_evaluation.md §14.3). A change written before that carries no
`macrocycle_id`, so until this script has run, reinstating a goal called off earlier
restores nothing.

The older code voided only sessions tagged with the goal's plan versions, so the tag on any
void of such a change names the goal. The script copies it onto the change. It does nothing
to a change that already has one, so a second run changes nothing.

It operates on the instance named by `STAMIND_CONFIG`, or on the default config when that
variable is unset (ARCHITECTURE.md §9). Run it once per athlete, from the repository root,
after the code lands and before any goal is reinstated:

    venv/bin/python scripts/migrate_stand_down_stamp.py
    STAMIND_CONFIG=piupiu/config_piupiu.yaml venv/bin/python scripts/migrate_stand_down_stamp.py
"""
import os
import sqlite3
import sys

# Run as `venv/bin/python scripts/<this>` from the repo root: sys.path[0] is scripts/,
# so the package root has to be put on the path explicitly.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from stamind.config import CONFIG_PATH, config


def stamp(db_path: str) -> int:
    """Stamps every unstamped `stand-down` change with its voids' tag. Returns how many."""
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            return conn.execute(
                "UPDATE workout_changes SET macrocycle_id = ("
                "  SELECT MAX(w.macrocycle_id) FROM workouts w "
                "  WHERE w.change_id = workout_changes.id"
                ") WHERE kind = 'stand-down' AND macrocycle_id IS NULL"
            ).rowcount
    finally:
        conn.close()


def main() -> int:
    print(f"Instance: {CONFIG_PATH}")
    db_path = config.db_path
    if not os.path.exists(db_path):
        print(f"No database at {db_path}. Nothing to migrate.")
        return 0
    print(f"Stamped {stamp(db_path)} stand-down change(s) in {db_path}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
