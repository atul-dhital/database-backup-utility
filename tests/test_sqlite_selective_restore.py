"""Regression checks for atomic selective SQLite restores."""
from restore.manager import restore_sqlite_tables

import sqlite3
from contextlib import closing
from pathlib import Path
import tempfile
import unittest

class SelectiveSQLiteRestoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = self.root / "target.db"
        self.backup = self.root / "backup.db"

    def create(self, path, sql):
        with closing(sqlite3.connect(path)) as db:
            db.executescript(sql)
            db.commit()

    def read(self, path, sql):
        with closing(sqlite3.connect(path)) as db:
            return db.execute(sql).fetchall()

    def test_later_table_error_preserves_empty_table_restore_and_index(self):
        self.create(self.target, """
            CREATE TABLE a (id INTEGER PRIMARY KEY, value TEXT);
            INSERT INTO a VALUES (1, 'original a');
            CREATE INDEX a_value_idx ON a(value);
            CREATE VIEW b AS SELECT 42 AS value;
        """)
        self.create(self.backup, """
            CREATE TABLE a (id INTEGER PRIMARY KEY, value TEXT);
            CREATE TABLE b (value INTEGER);
        """)
        with self.assertRaises(sqlite3.OperationalError):
            restore_sqlite_tables(str(self.target), str(self.backup), ["a", "b"])
        self.assertEqual(self.read(self.target, "SELECT * FROM a"), [(1, "original a")])
        self.assertEqual(self.read(self.target, "SELECT name FROM sqlite_master WHERE name='a_value_idx'"), [("a_value_idx",)])
        self.assertEqual(self.read(self.target, "SELECT * FROM b"), [(42,)])

    def test_insert_error_preserves_original_table_contents(self):
        if sqlite3.sqlite_version_info < (3, 31, 0):
            self.skipTest("generated columns require SQLite 3.31")
        self.create(self.target, """
            CREATE TABLE items (base INTEGER);
            INSERT INTO items VALUES (7);
        """)
        self.create(self.backup, """
            CREATE TABLE items (base INTEGER, doubled INTEGER GENERATED ALWAYS AS (base * 2) STORED);
            INSERT INTO items(base) VALUES (4);
        """)
        # The selective restore cannot copy generated columns via SELECT *.
        # If insertion fails, the previous schema and contents must survive.
        with self.assertRaises(sqlite3.DatabaseError):
            restore_sqlite_tables(str(self.target), str(self.backup), ["items"])
        self.assertEqual(self.read(self.target, "SELECT * FROM items"), [(7,)])
        self.assertEqual(self.read(self.target, "PRAGMA table_info(items)")[0][1], "base")

    def test_success_replaces_only_selected_tables_and_retains_constraints(self):
        self.create(self.target, """
            CREATE TABLE a (id INTEGER PRIMARY KEY);
            INSERT INTO a VALUES (1);
            CREATE TABLE b (id INTEGER PRIMARY KEY);
            INSERT INTO b VALUES (2);
            CREATE TABLE untouched (value TEXT);
            INSERT INTO untouched VALUES ('keep');
        """)
        self.create(self.backup, """
            CREATE TABLE a (id INTEGER PRIMARY KEY);
            CREATE TABLE b (id INTEGER PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO b VALUES (3, 'restored');
        """)
        restore_sqlite_tables(str(self.target), str(self.backup), ["a", "b"])
        self.assertEqual(self.read(self.target, "SELECT * FROM a"), [])
        self.assertEqual(self.read(self.target, "SELECT * FROM b"), [(3, "restored")])
        self.assertEqual(self.read(self.target, "SELECT * FROM untouched"), [("keep",)])
        with closing(sqlite3.connect(self.target)) as db:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO b VALUES (3, 'duplicate')")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO b VALUES (4, NULL)")


if __name__ == "__main__":
    unittest.main()
