# tests/test_postgres_connector.py
import os
import subprocess
import pytest
from connectors.postgres import PostgresConnector

PG_HOST = os.environ.get("POSTGRES_TEST_HOST", "127.0.0.1")
PG_PORT = int(os.environ.get("POSTGRES_TEST_PORT", 5432))
PG_USER = os.environ.get("POSTGRES_TEST_USER", "postgres")
PG_PASSWORD = os.environ.get("POSTGRES_TEST_PASSWORD", "")
TEST_DB = "pytest_postgres_test"


def _run_sql(sql, database="postgres"):
    env = os.environ.copy()
    env["PGPASSWORD"] = PG_PASSWORD
    subprocess.run(
        ["psql", "-h", PG_HOST, "-p", str(PG_PORT), "-U", PG_USER, "-d", database,
         "--no-password", "-q", "-c", sql],
        env=env, check=True, capture_output=True, text=True
    )


@pytest.fixture
def postgres_db():
    _run_sql(f"DROP DATABASE IF EXISTS {TEST_DB};")
    _run_sql(f"CREATE DATABASE {TEST_DB};")
    yield
    _run_sql(f"DROP DATABASE IF EXISTS {TEST_DB};")


def test_backup_and_restore_roundtrip(tmp_path, postgres_db):
    """A PostgreSQL backup should be restorable and contain the exact same data."""
    _run_sql(
        "CREATE TABLE users (id SERIAL PRIMARY KEY, name TEXT); "
        "INSERT INTO users (name) VALUES ('Ahmed'), ('Sara');",
        database=TEST_DB
    )

    connector = PostgresConnector(PG_HOST, PG_PORT, PG_USER, PG_PASSWORD, TEST_DB)
    backup_path = str(tmp_path / "backup.sql")
    connector.backup(backup_path)

    _run_sql("DROP TABLE users;", database=TEST_DB)

    connector.restore(backup_path)

    env = os.environ.copy()
    env["PGPASSWORD"] = PG_PASSWORD
    result = subprocess.run(
        ["psql", "-h", PG_HOST, "-p", str(PG_PORT), "-U", PG_USER, "-d", TEST_DB,
         "--no-password", "-t", "-c", "SELECT name FROM users ORDER BY name;"],
        env=env, capture_output=True, text=True, check=True
    )
    names = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    assert names == ["Ahmed", "Sara"]


def test_connection_succeeds_for_running_server():
    connector = PostgresConnector(PG_HOST, PG_PORT, PG_USER, PG_PASSWORD, "postgres")
    assert connector.test_connection() is True


def test_connection_fails_for_wrong_port():
    connector = PostgresConnector(PG_HOST, 1, PG_USER, PG_PASSWORD, "postgres")
    assert connector.test_connection() is False
