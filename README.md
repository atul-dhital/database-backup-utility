# Database Backup Utility

A production-style CLI tool for backing up and restoring databases — built around a clean connector architecture that makes adding new database engines a matter of implementing one interface, not rewriting the tool.

Supports **SQLite**, **MySQL**, **PostgreSQL**, and **MongoDB**, with automatic **compression**, **structured logging**, **scheduled backups**, **selective table/collection restore**, **Slack notifications**, and backup and restore support across all four engines.

**Project page:** https://roadmap.sh/projects/database-backup-utility

## Try a SQLite restore in one command

From the repository root, run this with Python 3. No package installation, database server or credentials are required.

```sh
python3 demo_sqlite.py
```

```text
PASS | SQLite integrity OK | 2 original orders | 34500 paisa
```

The [demo](demo_sqlite.py) creates two fictional orders in a temporary directory, takes a snapshot with the SQLite connector, then changes the original prices. It restores to a fresh database and verifies both the original rows and SQLite integrity before cleaning up. It never opens your existing database. This checks the connector's full restore path only.

For connector-level file-safety regression tests, without installing packages or running database servers:

```sh
python -m unittest discover -s tests -p test_sqlite_file_safety.py -v
```

The SQLite connector rejects missing/non-database sources before opening a target, opens source files read-only, and rejects source/destination aliases. The restore target can still be overwritten with the contents of a valid backup; use a separate destination when verifying a snapshot. These checks do not cover compression or server-backed restore paths.

## Table of contents

- [Why this exists](#why-this-exists)
- [Features](#features)
- [Architecture](#architecture)
- [How a backup runs](#how-a-backup-runs)
- [How a restore runs](#how-a-restore-runs)
- [Installation](#installation)
- [Usage](#usage)
- [Tested against real failure](#tested-against-real-failure)
- [Running the tests](#running-the-tests)
- [Logging output](#logging-output)
- [Engineering decisions worth knowing](#engineering-decisions-worth-knowing)
- [Roadmap](#roadmap)
- [Tech stack](#tech-stack)
- [License](#license)

## Why this exists

Most backup scripts are a single function that calls `mysqldump` and hopes for the best. This project treats backup/restore as what it actually is in production systems: a reliability-critical operation that needs consistency guarantees, proper error handling, observability, and a design that scales to more database engines without becoming spaghetti.

## Features

- **Pluggable database support** — SQLite, MySQL, PostgreSQL, and MongoDB, all implemented via a shared `DBConnector` interface (`test_connection`, `backup`, `restore`). Adding a new engine means writing one new class — zero changes to existing code.
- **Consistency-safe backups** — SQLite uses the native SQLite backup API instead of a raw file copy, avoiding corruption on a live database. MySQL uses `mysqldump --single-transaction --set-gtid-purged=OFF` for a consistent snapshot that restores cleanly even under GTID replication. PostgreSQL uses `pg_dump`/`psql`. MongoDB uses `mongodump`/`mongorestore --drop` for a clean, exact restore.
- **Streaming, format-aware compression** — file-based backups (SQLite, MySQL, PostgreSQL) are gzip-compressed; folder-based backups (MongoDB's BSON dump directory) are zip-compressed automatically. Chunked I/O throughout, so large databases don't get fully loaded into memory.
- **Verified restore** — every connector has been stress-tested with a real disaster-recovery drill: create data, back it up, deliberately destroy it, restore, compare the restored records with the original fixture.
- **Selective restore** — restore specific tables (MySQL, SQLite) or collections (MongoDB) from a backup instead of the whole database, via `restore --only table1,table2`. SQLite selective restore recreates selected tables from their original `CREATE TABLE` statements rather than inferring loose types; target schema and row changes are committed together or rolled back on error. Standalone indexes, triggers, and generated-column insertion are not supported by this path.
- **Slack notifications** — optional `--slack-webhook` (or `SLACK_WEBHOOK_URL`) posts a success/failure message on every backup; a notification failure never fails the backup itself.
- **Scheduled backups** — a built-in recurring-backup command runs backups automatically on a configurable interval, no external tooling required (with cron/Task Scheduler documented as the production-grade alternative).
- **Structured logging** — every operation logs start time, status, duration, and errors to both console and a persistent audit log (`logs/backup_activity.log`).
- **Credential handling** — the MySQL and PostgreSQL connectors pass passwords to their child tools through environment variables. Passing a literal password to this utility with `--password` can still expose it in process listings and shell history.
- **Fails loudly, not silently** — one-shot `backup` and `restore` report operational errors and exit nonzero, so scripts can detect failures.
- **Automated test coverage** — a pytest suite covering backup/restore round-trips, disaster recovery, connection handling, and compression, for all four database engines and both file-based and folder-based backups.

## Architecture

```
db_backup_utility/
├── cli.py                  # Entry point — argument parsing and orchestration only
├── connectors/
│   ├── base.py              # Abstract DBConnector interface
│   ├── sqlite.py             # SQLite implementation
│   ├── mysql.py               # MySQL implementation (mysqldump/mysql via subprocess)
│   ├── postgres.py             # PostgreSQL implementation (pg_dump/psql via subprocess)
│   └── mongo.py                # MongoDB implementation (mongodump/mongorestore via subprocess)
├── backup/
│   └── compression.py       # gzip (files) / zip (folders) compress & decompress
├── restore/
│   └── manager.py           # Selective (table/collection-level) restore
├── notifications/
│   └── slack.py              # Slack webhook notifications
├── storage/
│   └── local.py              # Local disk storage abstraction
├── logging_utils/
│   └── logger.py             # Centralized structured logging
├── tests/
│   ├── test_sqlite_connector.py
│   ├── test_mysql_connector.py
│   ├── test_postgres_connector.py
│   ├── test_mongo_connector.py
│   └── test_compression.py
├── make_test_db.py          # Generates a sample SQLite DB for local testing
└── requirements.txt
```

**Core design principle:** `cli.py` contains zero database-specific logic. It parses arguments, resolves the correct connector through a factory function, and calls the same three methods regardless of database type. This is the Strategy pattern applied to backup operations — swap the implementation, keep the interface.

```mermaid
flowchart TB
    CLI["cli.py<br/>argument parsing + orchestration"]
    Factory["get_connector()<br/>factory function"]
    Base["DBConnector<br/>abstract interface<br/>(test_connection, backup, restore)"]
    SQLite["SQLiteConnector"]
    MySQL["MySQLConnector"]
    Postgres["PostgresConnector"]
    Mongo["MongoConnector"]
    Compress["compress_file / decompress_file"]
    Storage["LocalStorage"]
    Logger["get_logger"]
    Restore["restore/manager.py<br/>selective restore"]
    Slack["send_slack_notification"]

    CLI --> Factory
    Factory --> Base
    Base --> SQLite
    Base --> MySQL
    Base --> Postgres
    Base --> Mongo
    CLI --> Compress
    CLI --> Storage
    CLI --> Logger
    CLI --> Restore
    CLI --> Slack
```

## How a backup runs

```mermaid
flowchart LR
    A["backup command"] --> B{"test_connection"}
    B -- fails --> F["log error<br/>notify Slack (failure)<br/>exit"]
    B -- ok --> C["connector.backup()"]
    C --> D{"--compress?"}
    D -- yes --> E["gzip (files)<br/>zip (folders)"]
    D -- no --> G["save as-is"]
    E --> G
    G --> H["log success"]
    H --> I["notify Slack (success)"]
```

## How a restore runs

```mermaid
flowchart LR
    A["restore command"] --> B{"backup file exists?"}
    B -- no --> X["error, exit"]
    B -- yes --> C{"compressed?"}
    C -- yes --> D["decompress"]
    C -- no --> E{"--only flag?"}
    D --> E
    E -- yes --> F["restore/manager.py<br/>selective restore<br/>(specific tables/collections)"]
    E -- no --> G["connector.restore()<br/>full restore"]
    F --> H["clean up temp files"]
    G --> H
    H --> I["log + report result"]
```

## Installation

```bash
git clone https://github.com/atul-dhital/database-backup-utility.git
cd database-backup-utility
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

**External tooling required per database:**
- MySQL: `mysql` and `mysqldump` CLI tools on your system PATH
- PostgreSQL: `psql` and `pg_dump` CLI tools on your system PATH
- MongoDB: `mongod` (server) running, plus `mongodump`/`mongorestore` (MongoDB Database Tools) on your system PATH

## Usage

### Backup

```bash
# SQLite
python cli.py backup --db-type sqlite --path test.db --output ./backups

# MySQL
python cli.py backup --db-type mysql --host localhost --port 3306 --user root --password YOUR_PASSWORD --database testdb --output ./backups

# PostgreSQL
python cli.py backup --db-type postgres --host localhost --port 5432 --user postgres --password YOUR_PASSWORD --database testdb --output ./backups

# MongoDB
python cli.py backup --db-type mongo --host localhost --port 27017 --database testdb --output ./backups
```

Add `--no-compress` to skip compression. Add `--slack-webhook https://hooks.slack.com/services/...` (or set `SLACK_WEBHOOK_URL`) to get a success/failure notification.

### Restore

```bash
python cli.py restore --db-type sqlite --path test.db --backup-file ./backups/test.db.bak.gz
python cli.py restore --db-type mysql --host localhost --port 3306 --user root --password YOUR_PASSWORD --database testdb --backup-file ./backups/testdb.sql.gz
python cli.py restore --db-type postgres --host localhost --port 5432 --user postgres --password YOUR_PASSWORD --database testdb --backup-file ./backups/testdb.sql.gz
python cli.py restore --db-type mongo --host localhost --port 27017 --database testdb --backup-file ./backups/testdb.zip
```

### Selective restore

Restore only specific tables or collections instead of the whole database:

```bash
python cli.py restore --db-type mysql --user root --database testdb --backup-file ./backups/testdb.sql.gz --only users,orders
python cli.py restore --db-type mongo --database testdb --backup-file ./backups/testdb.zip --only users
python cli.py restore --db-type sqlite --path test.db --backup-file ./backups/test.db.bak.gz --only users
```

### Scheduled backups

```bash
python cli.py schedule-backup --db-type sqlite --path test.db --output ./backups --interval-minutes 60
```

Runs continuously, triggering a backup immediately and then on every interval, until stopped with `Ctrl+C`. For production use, running the `backup` command via cron (Linux/Mac) or Task Scheduler (Windows) is the more robust option, since it survives reboots without needing a persistent process.

### Help

```bash
python cli.py --help
python cli.py backup --help
python cli.py restore --help
python cli.py schedule-backup --help
```

## Tested against real failure

Every restore path in this project — SQLite, MySQL, PostgreSQL, and MongoDB — has been validated with an actual disaster-recovery drill against live servers, not mocks: create data, back it up, deliberately destroy the live database, restore, confirm the exact original data comes back, including MongoDB's original document IDs. Not "it ran without crashing" — actual verified data recovery, four times over, for four different database engines, including selective (single-table/collection) restore.

```mermaid
sequenceDiagram
    participant Operator
    participant CLI as cli.py
    participant DB as Live Database
    participant Backup as Backup File

    Operator->>CLI: backup
    CLI->>DB: read data
    CLI->>Backup: write compressed backup
    Operator->>DB: DROP TABLE / drop_database (simulated disaster)
    Operator->>CLI: restore --backup-file
    CLI->>Backup: decompress
    CLI->>DB: write data back
    Operator->>DB: verify data matches the original exactly
```

## Running the tests

```bash
pytest -v
```

```
tests/test_compression.py::test_compress_and_decompress_roundtrip PASSED
tests/test_compression.py::test_compress_removes_original_by_default PASSED
tests/test_mongo_connector.py::test_backup_and_restore_roundtrip PASSED
tests/test_mongo_connector.py::test_connection_succeeds_for_running_server PASSED
tests/test_mysql_connector.py::test_backup_and_restore_roundtrip PASSED
tests/test_mysql_connector.py::test_connection_succeeds_for_running_server PASSED
tests/test_mysql_connector.py::test_connection_fails_for_wrong_port PASSED
tests/test_postgres_connector.py::test_backup_and_restore_roundtrip PASSED
tests/test_postgres_connector.py::test_connection_succeeds_for_running_server PASSED
tests/test_postgres_connector.py::test_connection_fails_for_wrong_port PASSED
tests/test_sqlite_connector.py::test_backup_and_restore_roundtrip PASSED
tests/test_sqlite_connector.py::test_restore_recovers_dropped_data PASSED
tests/test_sqlite_connector.py::test_connection_fails_for_missing_file PASSED

============================= 13 passed in 5.12s ==============================
```

The MySQL and PostgreSQL tests connect to a real local server by default (`127.0.0.1:3306` / `127.0.0.1:5432`, matching each engine's standard port). Override the host/port/user/password with environment variables if your local setup differs:

```bash
MYSQL_TEST_PORT=3307 POSTGRES_TEST_PORT=5433 pytest -v
```

## Logging output

```
2026-08-15 09:02:41 | INFO | Backup started | db_type=sqlite
2026-08-15 09:02:41 | INFO | Backup completed | file=./backups/test.db.bak.gz | duration=0.04s
```

## Engineering decisions worth knowing

- **`mysqldump`/`pg_dump`/`mongodump` over custom exporters** — these are the tools DBAs rely on in production; reimplementing dump logic reinvents a problem that's already solved correctly.
- **SQLite's backup API over `shutil.copy`** — a raw file copy risks grabbing a file mid-write; the backup API guarantees a consistent snapshot even during concurrent writes.
- **Format-aware compression** — MongoDB's `mongodump` produces a directory of BSON files, not a single file, unlike SQLite/MySQL/PostgreSQL. Rather than special-casing this in the CLI, `compress_file()`/`decompress_file()` auto-detect files vs. folders and branch to gzip or zip accordingly — callers never need to know the difference.
- **Child-process environment** — using an environment variable for the child tool avoids placing the password in that child’s arguments. It does not hide a password passed in this utility’s own arguments, and access to process environments depends on OS permissions.
- **Connector interface over if/else branching** — new database engines plug in without touching existing, tested code paths. Confirmed in practice: the abstract base class caught a real bug during development when a required method was accidentally left out of a connector — Python refused to instantiate the class instead of failing silently later.
- **Shared `run_backup()` core logic** — the `backup` command and `schedule-backup` command both call the same underlying function rather than duplicating logic, so behavior can't silently drift between manual and scheduled runs.
- **`--set-gtid-purged=OFF` on MySQL dumps** — found during disaster-recovery testing against a real server with GTID mode on (the default in modern/cloud MySQL): the default `mysqldump` output embeds a `GTID_PURGED` statement that fails to restore on any server with its own GTID history — including the very server you just backed up from, after a table gets dropped and recreated. Turning it off makes the dump portable, which is the actual point of a backup.
- **Selective restore reads before it writes** — the SQLite selective-restore path pulls the needed rows out of the attached backup database into memory *before* touching the live schema, rather than mixing a same-named `CREATE TABLE` with a live cross-database `SELECT` in one transaction — the latter is unreliable in SQLite and will intermittently throw `no such table` on the very table you're trying to restore.
- **Selective restore preserves the real schema** — table recreation uses the original `CREATE TABLE` statement pulled from the backup's own schema, not `CREATE TABLE ... AS SELECT`, which silently infers loose column types and drops `PRIMARY KEY`/constraints.
- **Slack notifications never fail the backup** — `send_slack_notification()` catches its own network errors and returns `False` rather than raising, so a misconfigured or unreachable webhook can't turn a successful backup into a reported failure.

## Roadmap

- Cloud storage backends (S3 / GCS / Azure Blob)
- Incremental/differential backups (no uniform mechanism across SQLite/MySQL/MongoDB — needs a per-engine design: binlog-based for MySQL, oplog-based for Mongo)
- Authentication support for MongoDB (currently assumes a local, unauthenticated instance)

## Tech stack

Python 3.10+ · [Click](https://click.palletsprojects.com/) · `sqlite3` · `mysqldump`/`mysql` CLI · `pg_dump`/`psql` CLI · `mongodump`/`mongorestore` CLI · `pymongo` · `schedule` · `pytest` · `gzip`/`zip` · stdlib `urllib` (Slack webhooks)

## License

[MIT](LICENSE)

**Last Updated:** 2026-12-21
