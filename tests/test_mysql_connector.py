# tests/test_mysql_connector.py
import os
import subprocess
import pytest
from connectors.mysql import MySQLConnector

MYSQL_HOST = os.environ.get("MYSQL_TEST_HOST", "127.0.0.1")
MYSQL_PORT = int(os.environ.get("MYSQL_TEST_PORT", 3306))
MYSQL_USER = os.environ.get("MYSQL_TEST_USER", "root")
MYSQL_PASSWORD = os.environ.get("MYSQL_TEST_PASSWORD", "")
TEST_DB = "pytest_mysql_test"


def _run_sql(sql):
    env = os.environ.copy()
    env["MYSQL_PWD"] = MYSQL_PASSWORD
    subprocess.run(
        ["mysql", "-h", MYSQL_HOST, "-P", str(MYSQL_PORT), "-u", MYSQL_USER, "-e", sql],
        env=env, check=True, capture_output=True, text=True
    )


@pytest.fixture
def mysql_db():
    _run_sql(f"DROP DATABASE IF EXISTS {TEST_DB}; CREATE DATABASE {TEST_DB};")
    yield
    _run_sql(f"DROP DATABASE IF EXISTS {TEST_DB};")


def test_backup_and_restore_roundtrip(tmp_path, mysql_db):
    """A MySQL backup should be restorable and contain the exact same data."""
    _run_sql(
        f"USE {TEST_DB}; "
        "CREATE TABLE users (id INT PRIMARY KEY AUTO_INCREMENT, name VARCHAR(50)); "
        "INSERT INTO users (name) VALUES ('Ahmed'), ('Sara');"
    )

    connector = MySQLConnector(MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, TEST_DB)
    backup_path = str(tmp_path / "backup.sql")
    connector.backup(backup_path)

    _run_sql(f"DROP TABLE {TEST_DB}.users;")

    connector.restore(backup_path)

    env = os.environ.copy()
    env["MYSQL_PWD"] = MYSQL_PASSWORD
    result = subprocess.run(
        ["mysql", "-h", MYSQL_HOST, "-P", str(MYSQL_PORT), "-u", MYSQL_USER,
         "-N", "-e", f"SELECT name FROM {TEST_DB}.users ORDER BY name;"],
        env=env, capture_output=True, text=True, check=True
    )
    names = result.stdout.split()
    assert names == ["Ahmed", "Sara"]


def test_connection_succeeds_for_running_server(mysql_db):
    connector = MySQLConnector(MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, TEST_DB)
    assert connector.test_connection() is True


def test_connection_fails_for_wrong_port():
    connector = MySQLConnector(MYSQL_HOST, 1, MYSQL_USER, MYSQL_PASSWORD, TEST_DB)
    assert connector.test_connection() is False
