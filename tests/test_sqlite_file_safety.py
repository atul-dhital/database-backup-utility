"""Local SQLite regression tests; run with Python's standard library only."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from connectors.sqlite import SQLiteConnector


class SQLiteFileSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / ("source # नेपाली ?.db" if os.name != "nt" else "source # नेपाली.db")
        with closing(sqlite3.connect(self.source)) as db:
            db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, amount INTEGER)")
            db.execute("INSERT INTO orders VALUES (1, 12500)")
            db.commit()

    def rows(self, path):
        with closing(sqlite3.connect(path)) as db:
            return db.execute("SELECT * FROM orders").fetchall()

    def test_read_only_source_uri_handles_special_characters(self):
        copy = self.root / "nested" / "snapshot.db"
        connector = SQLiteConnector(self.source)
        self.assertTrue(connector.test_connection())
        connector.backup(str(copy))
        self.assertEqual(self.rows(copy), [(1, 12500)])
        restored = self.root / "restored.db"
        SQLiteConnector(restored).restore(copy)
        self.assertEqual(self.rows(restored), [(1, 12500)])

    def test_missing_backup_does_not_create_source_or_target(self):
        missing = self.root / "missing.db"
        target = self.root / "target.db"
        with self.assertRaises(FileNotFoundError):
            SQLiteConnector(target).restore(missing)
        self.assertFalse(missing.exists())
        self.assertFalse(target.exists())

    def test_missing_backup_preserves_existing_target(self):
        with self.assertRaises(FileNotFoundError):
            SQLiteConnector(self.source).restore(self.root / "missing.db")
        self.assertEqual(self.rows(self.source), [(1, 12500)])

    def test_invalid_database_does_not_create_target(self):
        invalid = self.root / "invalid.db"
        invalid.write_text("not a database")
        target = self.root / "target.db"
        self.assertFalse(SQLiteConnector(invalid).test_connection())
        self.assertFalse(SQLiteConnector(self.root).test_connection())
        with self.assertRaises(sqlite3.DatabaseError):
            SQLiteConnector(invalid).backup(str(target))
        self.assertFalse(target.exists())

    def test_invalid_backup_preserves_existing_target(self):
        invalid = self.root / "invalid.db"
        invalid.write_text("not a database")
        with self.assertRaises(sqlite3.DatabaseError):
            SQLiteConnector(self.source).restore(invalid)
        self.assertEqual(self.rows(self.source), [(1, 12500)])

    def test_same_path_rejected_without_changing_data(self):
        with self.assertRaises(ValueError):
            SQLiteConnector(self.source).backup(str(self.source))
        with self.assertRaises(ValueError):
            SQLiteConnector(self.source).restore(self.source)
        self.assertEqual(self.rows(self.source), [(1, 12500)])

    def test_hard_link_alias_rejected(self):
        alias = self.root / "alias.db"
        try:
            os.link(self.source, alias)
        except (OSError, NotImplementedError):
            self.skipTest("hard links unavailable on this filesystem")
        with self.assertRaises(ValueError):
            SQLiteConnector(self.source).backup(str(alias))
        self.assertEqual(self.rows(self.source), [(1, 12500)])

    def test_backup_to_current_directory(self):
        before = Path.cwd()
        try:
            os.chdir(self.root)
            SQLiteConnector(self.source).backup("snapshot.db")
        finally:
            os.chdir(before)
        self.assertEqual(self.rows(self.root / "snapshot.db"), [(1, 12500)])


if __name__ == "__main__":
    unittest.main()
