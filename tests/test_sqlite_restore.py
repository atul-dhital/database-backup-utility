"""Full SQLite restore checks. Run with python -m unittest discover -s tests -p test_sqlite_restore.py."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from connectors.sqlite import SQLiteConnector


def create_db(path, value):
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE orders (item TEXT)")
        db.execute("INSERT INTO orders VALUES (?)", (value,))
        db.commit()


class RestoreTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.live = Path(folder.name) / "live.db"
        self.snapshot = Path(folder.name) / "backup #1 %.db"
        create_db(self.live, "current")

    def assert_rejected(self, error):
        original = self.live.read_bytes()
        with self.assertRaises(error):
            SQLiteConnector(self.live).restore(self.snapshot)
        self.assertEqual(self.live.read_bytes(), original)

        fresh = self.live.with_name("fresh.db")
        with self.assertRaises(error):
            SQLiteConnector(fresh).restore(self.snapshot)
        self.assertFalse(fresh.exists())

    def test_missing_source_is_not_created(self):
        self.assert_rejected(FileNotFoundError)
        self.assertFalse(self.snapshot.exists())

    def test_zero_byte_source(self):
        self.snapshot.touch()
        self.assert_rejected(ValueError)

    def test_non_database(self):
        self.snapshot.write_bytes(b"not a SQLite database")
        self.assert_rejected(sqlite3.DatabaseError)

    def test_readable_but_inconsistent_database(self):
        create_db(self.snapshot, "old")
        # Claim one free page in the SQLite header while the free list is empty.
        with self.snapshot.open("r+b") as file:
            file.seek(36)
            file.write((1).to_bytes(4, "big"))
        with closing(sqlite3.connect(self.snapshot)) as db:
            self.assertEqual(db.execute("SELECT * FROM orders").fetchall(), [("old",)])
        self.assert_rejected(sqlite3.DatabaseError)

    def test_same_file(self):
        with self.assertRaisesRegex(ValueError, "must be different"):
            SQLiteConnector(self.live).restore(self.live)

    def test_valid_backup_with_uri_characters(self):
        create_db(self.snapshot, "old")
        original = self.snapshot.read_bytes()
        SQLiteConnector(self.live).restore(self.snapshot)
        self.assertEqual(self.snapshot.read_bytes(), original)
        with closing(sqlite3.connect(self.live)) as db:
            self.assertEqual(db.execute("SELECT * FROM orders").fetchall(), [("old",)])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
