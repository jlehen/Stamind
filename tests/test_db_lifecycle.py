"""Schema stamping, transactions, and the invariants that used to live at the CLI."""
import hashlib
import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone

from tests.helpers import bind_test_db, clear_all_tables, unstamp_schema
from tests import test_db_path

TEST_DB_PATH = test_db_path("test_db_lifecycle.db")

from stamind.db import Database
from stamind.db.schema import SCHEMA_VERSION

test_db = bind_test_db(TEST_DB_PATH)


class TestSchemaStamping(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.path = os.path.join(self.dir, "stamp.db")

    def test_a_fresh_database_is_stamped_at_the_current_version(self):
        db = Database(db_path=self.path)
        with db._get_connection() as conn:
            version = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
        self.assertEqual(version, SCHEMA_VERSION)

    def test_a_stamped_database_skips_the_migrations(self):
        """The 630-line DDL script used to run on every process start — for `--help`, and
        against the athlete's real file."""
        Database(db_path=self.path)

        # sqlite3's own tracer sees every statement the connection runs.
        statements = []
        real_connect = sqlite3.connect

        def tracing_connect(*a, **k):
            conn = real_connect(*a, **k)
            conn.set_trace_callback(statements.append)
            return conn

        sqlite3.connect = tracing_connect
        try:
            Database(db_path=self.path)
        finally:
            sqlite3.connect = real_connect

        # `schema_version` itself is created before it can be read; everything else
        # belongs to the migration code that should not have run.
        ddl = [
            s for s in statements
            if ("CREATE TABLE" in s or "ALTER TABLE" in s) and "schema_version" not in s
        ]
        self.assertEqual(ddl, [], f"re-ran schema work on an up-to-date database: {ddl}")

    def test_changing_the_schema_forces_a_version_bump(self):
        """`date_type` shipped without bumping SCHEMA_VERSION past the value the previous
        commit had already used, so every stamped database skipped the ALTER and crashed on
        the first goal edit. Fresh databases — every other test — were unaffected.

        If this fails because you added or removed a column: bump SCHEMA_VERSION and put
        the new pair below.
        """
        db = Database(db_path=self.path)
        with db._get_connection() as conn:
            tables = sorted(
                r[0] for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            )
            columns = [
                f"{t}.{r[1]}"
                for t in tables
                for r in conn.execute(f"PRAGMA table_info({t})")
            ]
        fingerprint = hashlib.sha256("\n".join(columns).encode()).hexdigest()[:16]

        self.assertEqual(
            (SCHEMA_VERSION, fingerprint), (36, "6c87e1d6afd6f3d6"),
            "the schema changed without a matching SCHEMA_VERSION bump — existing "
            "databases would skip the migration",
        )

    def test_version_36_deletes_the_rows_of_the_two_removed_strength_kinds(self):
        """A database stamped 35 may hold a `sets_final` or `set_names` row, which no queue
        walk can read any more; every other row stays."""
        db = Database(db_path=self.path)
        now = datetime(2026, 12, 11, 8, 0, tzinfo=timezone.utc)
        for kind in ("sets_final", "set_names", "proposal"):
            db.queue_item(kind, "s", {"answers": []}, now)
        with db._get_connection() as conn:
            conn.execute("DELETE FROM schema_version WHERE version = 36")
            conn.commit()
        Database(db_path=self.path)
        with db._get_connection() as conn:
            kinds = [r[0] for r in conn.execute("SELECT kind FROM athlete_queue")]
        self.assertEqual(kinds, ["proposal"])

    def test_clearing_the_stamp_reruns_them(self):
        db = Database(db_path=self.path)
        with db._get_connection() as conn:
            conn.execute("DROP TABLE workouts")
            conn.commit()
        unstamp_schema(db)

        Database(db_path=self.path)

        with db._get_connection() as conn:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )}
        self.assertIn("workouts", tables)

class TestTransaction(unittest.TestCase):
    def setUp(self):
        clear_all_tables(test_db)

    def test_writes_inside_one_transaction_share_a_connection(self):
        opened = []
        real_connect = sqlite3.connect

        def counting_connect(*a, **k):
            opened.append(a[0] if a else k.get("database"))
            return real_connect(*a, **k)

        sqlite3.connect = counting_connect
        try:
            with test_db.transaction():
                for day in range(1, 6):
                    test_db.save_metric_cache(
                        date=f"2026-06-0{day}", rhr=50, hrv=70, sleep_score=80, stress=20
                    )
        finally:
            sqlite3.connect = real_connect

        self.assertEqual(len(opened), 1, f"expected one connection, opened {len(opened)}")
        self.assertEqual(len(test_db.get_metrics_cache()), 5)

    def test_a_failure_rolls_the_whole_unit_back(self):
        """Plan regeneration archives, supersedes, inserts and pushes; a crash part-way
        used to leave archived workouts with no active plan."""
        with self.assertRaises(RuntimeError):
            with test_db.transaction():
                test_db.save_metric_cache(
                    date="2026-07-01", rhr=50, hrv=70, sleep_score=80, stress=20
                )
                raise RuntimeError("interrupted midway")

        self.assertEqual(test_db.get_metrics_cache(), [])

    def test_nesting_joins_the_outer_transaction(self):
        """A method that opens a transaction stays safe to call from inside one."""
        with test_db.transaction():
            test_db.save_metric_cache(
                date="2026-07-02", rhr=50, hrv=70, sleep_score=80, stress=20
            )
            with test_db.transaction():
                test_db.save_metric_cache(
                    date="2026-07-03", rhr=51, hrv=71, sleep_score=81, stress=21
                )
        self.assertEqual(len(test_db.get_metrics_cache()), 2)


if __name__ == "__main__":
    unittest.main()
