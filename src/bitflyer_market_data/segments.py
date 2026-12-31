"""Rotate journals at SQLite page boundaries without changing feed sessions."""

import sqlite3
from contextlib import ExitStack
from pathlib import Path

from .events import MarketEvent
from .journal import append, journal


def segment(base: Path, index: int) -> Path:
    """Keep the original journal as segment zero."""
    return base if not index else base.with_name(f"{base.name}.{index:08d}")


def sealed(db: sqlite3.Connection) -> bool:
    """Check for a durable seal, including on legacy databases."""
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='sealed'").fetchone())


class Segments(ExitStack):
    """Own a single writable segment and resume interrupted rotations."""

    def __init__(self, base: Path, max_bytes: int) -> None:
        """Locate the first writable segment in a single-writer series."""
        super().__init__()
        self.base = base
        self.max_bytes = max_bytes
        self.index = 0
        self.db = self._open()
        while sealed(self.db):
            self._advance()

    def _open(self) -> sqlite3.Connection:
        return self.enter_context(journal(segment(self.base, self.index)))

    def _advance(self) -> None:
        self.close()
        self.index += 1
        self.db = self._open()

    def write(self, event: MarketEvent) -> None:
        """Rotate before a new event once the previous file reaches its target."""
        size = self.db.execute(
            "SELECT page_count * page_size FROM pragma_page_count(), pragma_page_size()"
        ).fetchone()[0]
        if (
            size >= self.max_bytes
            and self.db.execute("SELECT 1 FROM events LIMIT 1").fetchone()
        ):
            self._rotate(event.session_id)
        append(self.db, event)

    def _rotate(self, session: str) -> None:
        started = self.db.execute(
            "SELECT started_ns FROM sessions WHERE session_id=?", (session,)
        ).fetchone()[0]

        self.db.execute("CREATE TABLE sealed (version INTEGER)")
        self._advance()
        self.db.execute(
            "INSERT INTO sessions(session_id,started_ns) VALUES (?,?)", (session, started)
        )
