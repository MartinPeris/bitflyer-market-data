"""Durable SQLite journal with explicit connection boundaries."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from time import time_ns
from uuid import uuid4

from .events import MarketEvent


@contextmanager
def journal(path: Path) -> Iterator[sqlite3.Connection]:
    """Create or reopen the journal without truncating earlier recordings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, autocommit=True)) as database:
        database.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                started_ns INTEGER NOT NULL,
                ended_ns INTEGER,
                reason TEXT
            ) STRICT;
            CREATE TABLE IF NOT EXISTS events (
                session_id TEXT NOT NULL REFERENCES sessions(session_id),
                sequence INTEGER NOT NULL,
                received_ns INTEGER NOT NULL,
                monotonic_ns INTEGER NOT NULL,
                channel TEXT NOT NULL,
                payload BLOB NOT NULL,
                PRIMARY KEY(session_id, sequence)
            ) STRICT;
        """)
        yield database


def begin(database: sqlite3.Connection) -> str:
    """Assign a new sequence space to each connection attempt."""
    session = uuid4().hex
    database.execute(
        "INSERT INTO sessions(session_id, started_ns) VALUES (?, ?)", (session, time_ns())
    )
    return session


def append(database: sqlite3.Connection, event: MarketEvent) -> None:
    """Commit one intact WebSocket message before consuming the next."""
    database.execute(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)",
        (
            event.session_id,
            event.sequence,
            event.received_ns,
            event.monotonic_ns,
            event.channel,
            event.payload,
        ),
    )


def finish(database: sqlite3.Connection, session: str, reason: str) -> None:
    """Mark the end of a session, leaving interrupted writes visibly unfinished."""
    database.execute(
        "UPDATE sessions SET ended_ns=?, reason=? WHERE session_id=?",
        (time_ns(), reason, session),
    )
