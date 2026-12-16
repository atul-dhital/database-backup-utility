"""Run from the repository root with python demo_sqlite.py. No external services."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from connectors.sqlite import SQLiteConnector


def main():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        source, snapshot, restored = [root / f"{name}.db" for name in ("shop", "snapshot", "restored")]
        expected = [(1, "चिया", 12500), (2, "Coffee", 22000)]
        with closing(sqlite3.connect(source)) as db:
            db.execute("CREATE TABLE orders(id INTEGER PRIMARY KEY, item TEXT, paisa INTEGER)")
            db.executemany("INSERT INTO orders VALUES (?, ?, ?)", expected)
            db.commit()
            SQLiteConnector(str(source)).backup(str(snapshot))
            db.execute("UPDATE orders SET paisa = 0")
            db.commit()
        SQLiteConnector(str(restored)).restore(str(snapshot))
        with closing(sqlite3.connect(restored)) as db:
            check = db.execute("PRAGMA integrity_check").fetchall()
            rows = db.execute("SELECT * FROM orders ORDER BY id").fetchall()
            if check != [("ok",)] or rows != expected:
                raise RuntimeError("Restored snapshot failed verification")
        print("PASS | SQLite integrity OK | 2 original orders | 34500 paisa")


if __name__ == "__main__":
    main()
