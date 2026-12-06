"""`data backup`: the snapshot holds the WAL, and every instance file reaches the bucket."""
import gzip
import io
import os
import sqlite3
import stat
import tarfile
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from stamind.cli.data import backup
from stamind.config import config


def _wal_db(path: str) -> sqlite3.Connection:
    """A WAL database whose one row is committed but not checkpointed into the file."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA wal_autocheckpoint = 0")
    conn.execute("CREATE TABLE t (x)")
    conn.execute("INSERT INTO t VALUES (42)")
    conn.commit()
    return conn


def _rows(data: bytes) -> list:
    """The rows of a snapshot written to disk, as a restore would."""
    with tempfile.TemporaryDirectory() as where:
        path = os.path.join(where, "restored.db")
        with open(path, "wb") as f:
            f.write(data)
        conn = sqlite3.connect(path)
        try:
            return conn.execute("SELECT x FROM t").fetchall()
        finally:
            conn.close()


def _tar_members(data: bytes) -> dict[str, tuple[tarfile.TarInfo, bytes]]:
    """Every entry of a `.tar.gz` archive keyed by member name."""
    out: dict[str, tuple[tarfile.TarInfo, bytes]] = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for info in tar.getmembers():
            body = b""
            if info.isfile():
                extracted = tar.extractfile(info)
                assert extracted is not None
                body = extracted.read()
            out[info.name] = (info, body)
    return out


class DataBackupTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.dir.name, "stamind.db")
        self.writer = _wal_db(self.db)
        self.config_file = os.path.join(self.dir.name, "config_x.yaml")
        with open(self.config_file, "wb") as f:
            f.write(b"google: {}\n")
        self.sa_file = os.path.join(self.dir.name, "service_account.json")
        with open(self.sa_file, "wb") as f:
            f.write(b'{"type":"service_account"}\n')

    def tearDown(self):
        self.writer.close()
        self.dir.cleanup()

    def test_snapshot_holds_the_wal(self):
        self.assertEqual(_rows(backup.snapshot(self.db)), [(42,)])

    def test_uploads_database_config_service_account_and_directories(self):
        garmin_dir = os.path.join(self.dir.name, ".garminconnect")
        os.mkdir(garmin_dir, 0o700)
        token_path = os.path.join(garmin_dir, "garmin_tokens.json")
        with open(token_path, "wb") as f:
            f.write(b'{"oauth":"secret"}\n')
        os.chmod(token_path, 0o600)

        science_dir = os.path.join(self.dir.name, "science")
        os.makedirs(os.path.join(science_dir, "refs"))
        os.makedirs(os.path.join(science_dir, ".git"))
        with open(os.path.join(science_dir, "guide.md"), "wb") as f:
            f.write(b"# Guide\n")
        with open(os.path.join(science_dir, "refs", "note.md"), "wb") as f:
            f.write(b"note\n")
        with open(os.path.join(science_dir, "refs", ".git"), "wb") as f:
            f.write(b"gitdir: ../../.git/modules/refs\n")
        with open(os.path.join(science_dir, ".git", "HEAD"), "wb") as f:
            f.write(b"ref: refs/heads/master\n")

        remote = MagicMock()
        cfg = {
            "google": {"backup_bucket": "b"},
            "data_dir": self.dir.name,
            "database": self.db,
            "user_profile": {"name": "Sam"},
        }
        with patch.dict(config.data, cfg, clear=True), \
                patch.object(backup, "CONFIG_PATH", self.config_file), \
                patch.object(backup._bucket, "Bucket", return_value=remote) as made:
            backup.run_data_backup(None)

        made.assert_called_once_with("b", "Sam")
        uploads = {c.args[0]: c.args[1] for c in remote.upload.call_args_list}
        self.assertEqual(
            set(uploads),
            {"stamind.db.gz", "config_x.yaml", "service_account.json",
             "garminconnect.tar.gz", "science.tar.gz"},
        )
        self.assertEqual(uploads["config_x.yaml"], b"google: {}\n")
        self.assertEqual(uploads["service_account.json"], b'{"type":"service_account"}\n')
        self.assertEqual(_rows(gzip.decompress(uploads["stamind.db.gz"])), [(42,)])

        garmin_members = _tar_members(uploads["garminconnect.tar.gz"])
        self.assertEqual(
            set(garmin_members), {".garminconnect", ".garminconnect/garmin_tokens.json"}
        )
        self.assertEqual(stat.S_IMODE(garmin_members[".garminconnect"][0].mode), 0o700)
        self.assertEqual(
            stat.S_IMODE(garmin_members[".garminconnect/garmin_tokens.json"][0].mode), 0o600
        )
        self.assertEqual(
            garmin_members[".garminconnect/garmin_tokens.json"][1], b'{"oauth":"secret"}\n'
        )

        science_members = _tar_members(uploads["science.tar.gz"])
        self.assertEqual(
            set(science_members),
            {"science", "science/guide.md", "science/refs", "science/refs/note.md"},
        )
        self.assertEqual(science_members["science/guide.md"][1], b"# Guide\n")
        self.assertEqual(science_members["science/refs/note.md"][1], b"note\n")

    def test_skips_missing_dir_and_archives_git_only_dir(self):
        os.makedirs(os.path.join(self.dir.name, "science", ".git"))
        with open(os.path.join(self.dir.name, "science", ".git", "HEAD"), "wb") as f:
            f.write(b"ref: refs/heads/master\n")

        remote = MagicMock()
        cfg = {
            "google": {"backup_bucket": "b"},
            "data_dir": self.dir.name,
            "database": self.db,
            "user_profile": {"name": "Sam"},
        }
        with patch.dict(config.data, cfg, clear=True), \
                patch.object(backup, "CONFIG_PATH", self.config_file), \
                patch.object(backup._bucket, "Bucket", return_value=remote):
            backup.run_data_backup(None)

        uploads = {c.args[0]: c.args[1] for c in remote.upload.call_args_list}
        self.assertEqual(
            list(uploads),
            ["stamind.db.gz", "config_x.yaml", "service_account.json", "science.tar.gz"],
        )
        self.assertEqual(set(_tar_members(uploads["science.tar.gz"])), {"science"})

    def test_follows_symlinks_and_trailing_slash(self):
        outside = os.path.join(self.dir.name, "outside.md")
        with open(outside, "wb") as f:
            f.write(b"linked-body")

        real_science = os.path.join(self.dir.name, "shared_science")
        os.mkdir(real_science)
        with open(os.path.join(real_science, "a.md"), "wb") as f:
            f.write(b"shared")
        os.symlink(outside, os.path.join(real_science, "linked.md"))
        os.symlink(real_science, os.path.join(self.dir.name, "science_alt"))

        remote = MagicMock()
        cfg = {
            "google": {"backup_bucket": "b"},
            "science_dir": "science_alt/",
            "data_dir": self.dir.name,
            "database": self.db,
            "user_profile": {"name": "Sam"},
        }
        with patch.dict(config.data, cfg, clear=True), \
                patch.object(backup, "CONFIG_PATH", self.config_file), \
                patch.object(backup._bucket, "Bucket", return_value=remote):
            backup.run_data_backup(None)

        uploads = {c.args[0]: c.args[1] for c in remote.upload.call_args_list}
        science_members = _tar_members(uploads["science.tar.gz"])
        self.assertEqual(
            set(science_members), {"science_alt", "science_alt/a.md", "science_alt/linked.md"}
        )
        self.assertTrue(science_members["science_alt"][0].isdir())
        self.assertEqual(science_members["science_alt/a.md"][1], b"shared")
        self.assertTrue(science_members["science_alt/linked.md"][0].isfile())
        self.assertEqual(science_members["science_alt/linked.md"][1], b"linked-body")

    def test_pages_bucket_is_refused(self):
        with patch.dict(config.data, {"google": {"backup_bucket": "b", "storage_bucket": "b"}},
                        clear=True), \
                patch.object(backup._bucket, "Bucket") as made:
            with self.assertRaises(SystemExit):
                backup.run_data_backup(None)
        made.assert_not_called()

    def test_failed_upload_exits_non_zero_and_names_the_file(self):
        remote = MagicMock()
        remote.upload.side_effect = RuntimeError
        cfg = {
            "google": {"backup_bucket": "b"},
            "database": self.db,
            "data_dir": self.dir.name,
            "user_profile": {},
        }
        with patch.dict(config.data, cfg, clear=True), \
                patch.object(backup, "CONFIG_PATH", self.config_file), \
                patch.object(backup._bucket, "Bucket", return_value=remote):
            with self.assertRaises(SystemExit) as raised:
                backup.run_data_backup(None)
        self.assertIn("stamind.db.gz", raised.exception.code)
        remote.upload.assert_called_once()


if __name__ == "__main__":
    unittest.main()
