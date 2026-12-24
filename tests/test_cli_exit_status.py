import sqlite3
from contextlib import closing

from click.testing import CliRunner

from cli import cli


def test_missing_sqlite_backup_source_exits_nonzero(tmp_path):
    result = CliRunner().invoke(cli, [
        "backup", "--db-type", "sqlite", "--path", str(tmp_path / "missing.db"),
        "--output", str(tmp_path / "backups"),
    ])
    assert result.exit_code == 1
    assert "Backup failed" in result.output
    assert not (tmp_path / "backups").exists()


def test_missing_restore_input_exits_nonzero(tmp_path):
    destination = tmp_path / "restored.db"
    result = CliRunner().invoke(cli, [
        "restore", "--db-type", "sqlite", "--path", str(destination),
        "--backup-file", str(tmp_path / "missing.bak"),
    ])
    assert result.exit_code == 1
    assert "backup file not found" in result.output.lower()
    assert not destination.exists()


def test_unsupported_selective_restore_exits_nonzero(tmp_path):
    snapshot = tmp_path / "snapshot.sql"
    snapshot.write_text("-- synthetic fixture\n")
    result = CliRunner().invoke(cli, [
        "restore", "--db-type", "postgres", "--backup-file", str(snapshot),
        "--only", "records",
    ])
    assert result.exit_code == 1
    assert "Selective restore is not supported for postgres" in result.output


def test_corrupt_sqlite_input_exits_nonzero(tmp_path):
    snapshot = tmp_path / "snapshot.bak"
    snapshot.write_bytes(b"not a SQLite database")
    destination = tmp_path / "restored.db"
    result = CliRunner().invoke(cli, [
        "restore", "--db-type", "sqlite", "--path", str(destination),
        "--backup-file", str(snapshot),
    ])
    assert result.exit_code == 1
    assert "Restore failed" in result.output
    assert not destination.exists()


def test_sqlite_backup_and_restore_exit_zero(tmp_path):
    source = tmp_path / "source.db"
    backups = tmp_path / "backups"
    destination = tmp_path / "restored.db"
    with closing(sqlite3.connect(source)) as db, db:
        db.executescript("CREATE TABLE records (name TEXT); INSERT INTO records VALUES ('Ada');")
    runner = CliRunner()
    backup = runner.invoke(cli, [
        "backup", "--db-type", "sqlite", "--path", str(source),
        "--output", str(backups), "--no-compress",
    ])
    assert backup.exit_code == 0, backup.output
    restore = runner.invoke(cli, [
        "restore", "--db-type", "sqlite", "--path", str(destination),
        "--backup-file", str(backups / "source.db.bak"),
    ])
    assert restore.exit_code == 0, restore.output
    with closing(sqlite3.connect(destination)) as db:
        assert db.execute("SELECT name FROM records").fetchall() == [("Ada",)]
