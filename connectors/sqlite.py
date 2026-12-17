# connectors/sqlite.py
# SQLite implementation of DBConnector.
from contextlib import closing
import os
from pathlib import Path
import sqlite3

from connectors.base import DBConnector

class SQLiteConnector(DBConnector):
    def __init__(self, path):
        self.path = path

    def test_connection(self) -> bool:
        return os.path.exists(self.path)

    def backup(self, output_path: str) -> str:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        source_conn = sqlite3.connect(self.path)
        dest_conn = sqlite3.connect(output_path)
        with dest_conn:
            source_conn.backup(dest_conn)
        source_conn.close()
        dest_conn.close()

        return output_path

    def restore(self, backup_path: str) -> None:
        """Validate a stable snapshot before opening the restore destination."""
        snapshot = Path(backup_path)
        if not snapshot.is_file():
            raise ValueError("SQLite backup must be an existing file")
        if os.path.exists(self.path) and snapshot.samefile(self.path):
            raise ValueError("SQLite backup and restore destination must differ")

        # mode=ro prevents sqlite3 from silently creating a missing backup.
        uri = snapshot.absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as source:
            # Keep the same read snapshot for validation and the backup API.
            source.execute("BEGIN")
            if source.execute("PRAGMA page_count").fetchone()[0] == 0:
                raise ValueError("SQLite backup has no pages")
            if source.execute("PRAGMA integrity_check(1)").fetchall() != [("ok",)]:
                raise sqlite3.DatabaseError("SQLite backup failed integrity_check")

            with closing(sqlite3.connect(self.path)) as destination:
                source.backup(destination)
