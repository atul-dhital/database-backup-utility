# restore/manager.py
# Selective restore: recover specific tables (MySQL, SQLite) or collections
# (MongoDB) from a backup instead of restoring the entire database.
# Kept separate from the DBConnector interface since it's an optional
# capability, not every engine's restore() supports it the same way.

import os
import re
import sqlite3
import subprocess

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_]+$")


def _validate_identifiers(names):
    for name in names:
        if not _IDENTIFIER_RE.match(name):
            raise ValueError(f"Invalid table/collection name: {name!r}")


def restore_mysql_tables(host, port, user, password, database, dump_path, tables):
    """Extract and apply only the given tables' statements from a full mysqldump file."""
    _validate_identifiers(tables)

    with open(dump_path, "r", encoding="utf-8") as f:
        content = f.read()

    statements = []
    for table in tables:
        # Bound the capture at this table's own UNLOCK TABLES line, not the next
        # table header — the trailing housekeeping SET statements at the end of a
        # full dump reference session variables (@OLD_TIME_ZONE etc.) that are only
        # set once at the very top of the file, so including them here would fail.
        pattern = re.compile(
            r"--\n-- Table structure for table `" + re.escape(table) + r"`\n--\n"
            r"(.*?UNLOCK TABLES;\n)",
            re.DOTALL
        )
        match = pattern.search(content)
        if not match:
            raise ValueError(f"Table '{table}' not found in backup file {dump_path}")
        statements.append(match.group(0))

    sql = "\n".join(statements)

    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    result = subprocess.run(
        ["mysql", "-h", host, "-P", str(port), "-u", user, database],
        input=sql,
        env=env,
        capture_output=True,
        text=True
    )
    if result.returncode != 0:
        raise RuntimeError(f"mysql selective restore failed: {result.stderr}")


def restore_mongo_collections(host, port, database, dump_dir, collections):
    """Restore only specific collections from a mongodump directory via --nsInclude."""
    _validate_identifiers(collections)

    db_dump_path = os.path.join(dump_dir, database)
    if not os.path.isdir(db_dump_path):
        raise ValueError(f"No dump found for database '{database}' in {dump_dir}")

    for collection in collections:
        bson_file = os.path.join(db_dump_path, f"{collection}.bson")
        if not os.path.exists(bson_file):
            raise ValueError(f"Collection '{collection}' not found in backup at {bson_file}")

    cmd = ["mongorestore", f"--host={host}", f"--port={port}", "--drop"]
    for collection in collections:
        cmd.append(f"--nsInclude={database}.{collection}")
    cmd.append(dump_dir)

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"mongorestore failed: {result.stderr}")


def restore_sqlite_tables(path, backup_db_path, tables):
    """Restore only specific tables from a SQLite backup file into the live database."""
    _validate_identifiers(tables)

    dest_conn = sqlite3.connect(path)
    try:
        dest_conn.execute("ATTACH DATABASE ? AS backup_db", (backup_db_path,))

        available = {
            row[0] for row in dest_conn.execute(
                "SELECT name FROM backup_db.sqlite_master WHERE type='table'"
            ).fetchall()
        }
        missing = [t for t in tables if t not in available]
        if missing:
            raise ValueError(f"Table(s) not found in backup file {backup_db_path}: {', '.join(missing)}")

        # Read everything needed from the attached backup database FIRST, before
        # touching the live schema, and detach before any DDL. Recreating a
        # same-named table in main while a table of that name is still attached
        # under backup_db is unreliable in SQLite — attached-table lookups can
        # start failing with "no such table" once main's schema changes mid-transaction.
        table_data = {}
        for table in tables:
            schema_sql = dest_conn.execute(
                "SELECT sql FROM backup_db.sqlite_master WHERE type='table' AND name = ?",
                (table,)
            ).fetchone()[0]
            rows = dest_conn.execute(f'SELECT * FROM backup_db."{table}"').fetchall()
            table_data[table] = (schema_sql, rows)

        dest_conn.execute("DETACH DATABASE backup_db")

        # sqlite3 only starts an implicit transaction for DML. Begin before
        # any DROP/CREATE so a later failure rolls back every schema and row
        # change, including empty tables that never execute an INSERT.
        with dest_conn:
            dest_conn.execute("BEGIN IMMEDIATE")
            for table, (schema_sql, rows) in table_data.items():
                # Recreate the table from its original CREATE TABLE statement rather
                # than "CREATE TABLE ... AS SELECT", which infers loose column types
                # and silently drops the PRIMARY KEY and other constraints.
                dest_conn.execute(f'DROP TABLE IF EXISTS "{table}"')
                dest_conn.execute(schema_sql)
                if rows:
                    placeholders = ",".join("?" * len(rows[0]))
                    dest_conn.executemany(f'INSERT INTO "{table}" VALUES ({placeholders})', rows)
    finally:
        dest_conn.close()
