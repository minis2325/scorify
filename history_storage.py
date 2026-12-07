from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import os
import sqlite3
from pathlib import Path


HISTORY_RETENTION_DAYS = 30
DB_PATH = Path(
    os.environ.get(
        "SCORIFY_HISTORY_DB",
        str(Path(__file__).with_name("evaluation_history.sqlite3")),
    )
)


@contextmanager
def _connect():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_history_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS evaluation_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                type TEXT NOT NULL,
                mode TEXT NOT NULL,
                score REAL NOT NULL,
                cost REAL NOT NULL,
                word_count INTEGER NOT NULL,
                filename TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS evaluation_history_session_id_id
            ON evaluation_history (session_id, id DESC)
            """
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS evaluation_history_timestamp
            ON evaluation_history (timestamp)
            """
        )
        _delete_expired_entries(connection)


def _delete_expired_entries(connection):
    cutoff = (
        datetime.now(timezone.utc) - timedelta(days=HISTORY_RETENTION_DAYS)
    ).isoformat()
    connection.execute(
        "DELETE FROM evaluation_history WHERE timestamp < ?",
        (cutoff,),
    )


def add_entry(session_id, entry, history_limit):
    with _connect() as connection:
        _delete_expired_entries(connection)
        connection.execute(
            """
            INSERT INTO evaluation_history
                (session_id, timestamp, type, mode, score, cost, word_count, filename)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                entry["timestamp"],
                entry["type"],
                entry["mode"],
                entry["score"],
                entry["cost"],
                entry["word_count"],
                entry["filename"],
            ),
        )
        connection.execute(
            """
            DELETE FROM evaluation_history
            WHERE session_id = ?
              AND id NOT IN (
                  SELECT id FROM evaluation_history
                  WHERE session_id = ?
                  ORDER BY id DESC
                  LIMIT ?
              )
            """,
            (session_id, session_id, history_limit),
        )


def get_history(session_id):
    with _connect() as connection:
        _delete_expired_entries(connection)
        rows = connection.execute(
            """
            SELECT timestamp, type, mode, score, cost, word_count, filename
            FROM evaluation_history
            WHERE session_id = ?
            ORDER BY id DESC
            """,
            (session_id,),
        ).fetchall()

    entries = [
        {
            "timestamp": row[0],
            "type": row[1],
            "mode": row[2],
            "score": row[3],
            "cost": row[4],
            "word_count": row[5],
            "filename": row[6],
        }
        for row in rows
    ]
    return {
        "entries": entries,
        "total_spend": sum(entry["cost"] for entry in entries),
    }
