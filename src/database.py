"""SQLite persistence for reconciliation runs and auditable exception updates."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pandas as pd


def _connect(database_path: str | Path) -> sqlite3.Connection:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database(database_path: str | Path) -> None:
    with _connect(database_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS reconciliation_runs (
                run_id TEXT PRIMARY KEY,
                executed_at TEXT NOT NULL,
                bank_count INTEGER NOT NULL,
                company_count INTEGER NOT NULL,
                summary TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                event_at TEXT NOT NULL,
                transaction_id TEXT NOT NULL,
                detected_issue TEXT NOT NULL,
                previous_status TEXT NOT NULL,
                updated_status TEXT NOT NULL,
                resolution_notes TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS exception_resolutions (
                run_id TEXT NOT NULL,
                exception_id TEXT NOT NULL,
                resolution_status TEXT NOT NULL,
                resolution_notes TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (run_id, exception_id)
            );
            """
        )


def save_run(
    database_path: str | Path,
    results: pd.DataFrame,
    bank_count: int,
    company_count: int,
) -> str:
    run_id = str(uuid4())
    executed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    summary = results["status"].value_counts().to_json()
    with _connect(database_path) as connection:
        connection.execute(
            "INSERT INTO reconciliation_runs VALUES (?, ?, ?, ?, ?)",
            (run_id, executed_at, bank_count, company_count, summary),
        )
        events = [
            (
                run_id, executed_at, str(row["transaction_id"]), str(row["status"]),
                "", str(row["status"]), "",
            )
            for _, row in results.iterrows()
        ]
        connection.executemany(
            """INSERT INTO audit_events
            (run_id, event_at, transaction_id, detected_issue, previous_status,
             updated_status, resolution_notes) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            events,
        )
    return run_id


def update_resolution(
    database_path: str | Path,
    run_id: str,
    exception_id: str,
    transaction_id: str,
    issue: str,
    previous_status: str,
    updated_status: str,
    notes: str,
) -> None:
    event_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _connect(database_path) as connection:
        connection.execute(
            """INSERT INTO exception_resolutions
            (run_id, exception_id, resolution_status, resolution_notes, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(run_id, exception_id) DO UPDATE SET
                resolution_status=excluded.resolution_status,
                resolution_notes=excluded.resolution_notes,
                updated_at=excluded.updated_at""",
            (run_id, exception_id, updated_status, notes, event_at),
        )
        connection.execute(
            """INSERT INTO audit_events
            (run_id, event_at, transaction_id, detected_issue, previous_status,
             updated_status, resolution_notes) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (run_id, event_at, transaction_id, issue, previous_status, updated_status, notes),
        )


def get_resolutions(database_path: str | Path, run_id: str) -> pd.DataFrame:
    with _connect(database_path) as connection:
        return pd.read_sql_query(
            "SELECT exception_id, resolution_status, resolution_notes "
            "FROM exception_resolutions WHERE run_id = ?",
            connection,
            params=(run_id,),
        )


def get_audit_history(database_path: str | Path, limit: int = 500) -> pd.DataFrame:
    with _connect(database_path) as connection:
        return pd.read_sql_query(
            """SELECT event_at AS timestamp, transaction_id, detected_issue,
                      previous_status, updated_status, resolution_notes
               FROM audit_events ORDER BY event_id DESC LIMIT ?""",
            connection,
            params=(limit,),
        )
