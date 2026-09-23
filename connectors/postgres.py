# connectors/postgres.py
# PostgreSQL implementation of DBConnector.
# Wraps pg_dump/psql CLI tools via subprocess, same approach as MySQL:
# these are the tools DBAs already rely on, not a reimplementation.

import subprocess
import os
from connectors.base import DBConnector

class PostgresConnector(DBConnector):
    def __init__(self, host, port, user, password, database):
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.database = database

    def _env(self):
        """Pass password via environment variable, not command-line args,
        to avoid exposing it in process listings."""
        env = os.environ.copy()
        env["PGPASSWORD"] = self.password
        return env

    def test_connection(self) -> bool:
        try:
            result = subprocess.run(
                ["psql", "-h", self.host, "-p", str(self.port), "-U", self.user,
                 "-d", "postgres", "--no-password", "-c", "SELECT 1;"],
                env=self._env(),
                capture_output=True,
                text=True,
                timeout=10
            )
            return result.returncode == 0
        except FileNotFoundError:
            return False

    def backup(self, output_path: str) -> str:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        with open(output_path, "w", encoding="utf-8") as f_out:
            result = subprocess.run(
                ["pg_dump", "-h", self.host, "-p", str(self.port), "-U", self.user,
                 "--no-password", self.database],
                env=self._env(),
                stdout=f_out,
                stderr=subprocess.PIPE,
                text=True
            )

        if result.returncode != 0:
            raise RuntimeError(f"pg_dump failed: {result.stderr}")

        return output_path

    def restore(self, backup_path: str) -> None:
        with open(backup_path, "r", encoding="utf-8") as f_in:
            result = subprocess.run(
                ["psql", "-h", self.host, "-p", str(self.port), "-U", self.user,
                 "--no-password", "-q", self.database],
                env=self._env(),
                stdin=f_in,
                stderr=subprocess.PIPE,
                text=True
            )

        if result.returncode != 0:
            raise RuntimeError(f"psql restore failed: {result.stderr}")
