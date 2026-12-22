# SQLite implementation of DBConnector using SQLite's native backup API.
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
import sqlite3

from connectors.base import DBConnector


def _copy_database(
    source_path,
    destination_path,
    *,
    create_parent=False,
    validate_restore=False,
    configure_validation: Callable[[sqlite3.Connection], None] | None = None,
):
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
        if validate_restore:
            if configure_validation is not None:
                configure_validation(src)
            # Keep validation and copying on the same read snapshot.
            src.execute("BEGIN")
            if src.execute("PRAGMA page_count").fetchone()[0] == 0:
                raise ValueError("SQLite backup has no pages")
            if src.execute("PRAGMA integrity_check(1)").fetchall() != [("ok",)]:
                raise sqlite3.DatabaseError("SQLite backup failed integrity_check")
        else:
            # Force SQLite to read the schema before creating or opening the target.
            src.execute("PRAGMA schema_version").fetchone()
        if create_parent:
            destination.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(destination)) as dst:
            with dst:
                src.backup(dst)


class SQLiteConnector(DBConnector):
    def __init__(
        self,
        path,
        *,
        configure_validation: Callable[[sqlite3.Connection], None] | None = None,
    ):
        """Optionally register original application collations and SQL functions before restore validation.

        Use the same definitions used to build the original indexes. The callable
        runs on the read-only source connection before the restore transaction.
        """
        self.path = path
        self._configure_validation = configure_validation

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
        _copy_database(
            backup_path,
            self.path,
            validate_restore=True,
            configure_validation=self._configure_validation,
        )
