# SQLite implementation of DBConnector using SQLite's native backup API.
from contextlib import closing
from pathlib import Path
import sqlite3

from connectors.base import DBConnector


def _copy_database(source_path, destination_path, *, create_parent=False):
    """Copy an existing SQLite database without opening the source for writes."""
    source = Path(source_path)
    destination = Path(destination_path)
    if not source.is_file():
        raise FileNotFoundError(f"SQLite source is not an existing file: {source}")
    if source.resolve() == destination.resolve() or (
        destination.exists() and source.samefile(destination)
    ):
        raise ValueError("SQLite source and destination must be different files")

    # Opening read-only also prevents sqlite3.connect from silently creating
    # an empty database if the source disappears after the existence check.
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
        # Force SQLite to read the schema before creating or opening the target.
        src.execute("PRAGMA schema_version").fetchone()
        if create_parent:
            destination.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(destination)) as dst:
            with dst:
                src.backup(dst)


class SQLiteConnector(DBConnector):
    def __init__(self, path):
        self.path = path

    def test_connection(self) -> bool:
        try:
            path = Path(self.path)
            if not path.is_file():
                return False
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
                conn.execute("PRAGMA schema_version").fetchone()
            return True
        except (OSError, sqlite3.Error, TypeError, ValueError):
            return False

    def backup(self, output_path: str) -> str:
        _copy_database(self.path, output_path, create_parent=True)
        return output_path

    def restore(self, backup_path: str) -> None:
        _copy_database(backup_path, self.path)
