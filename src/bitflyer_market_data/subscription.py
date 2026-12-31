"""Follow committed messages without holding SQLite read locks between polls."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from time import sleep

from .archive import readonly
from .events import MarketEvent
from .reader import Item, SessionStart
from .segments import sealed, segment
from .series import sources

_BATCH = 128


def _ready(db: sqlite3.Connection) -> bool:
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='events'").fetchone())


class Subscription:
    """A private cursor starting after the latest committed message."""

    def __init__(self, base: Path) -> None:
        """Attach to the live SQLite series."""
        self.base = base
        self.index = len(list(sources(base))) - 1
        self.session: str | None = None
        with closing(readonly(segment(base, self.index))) as db:
            self.cursor = db.execute("SELECT coalesce(max(rowid),0) FROM events").fetchone()[0]

    def poll(self) -> list[Item]:
        """Fetch a bounded batch. Drain a sealed segment before advancing."""
        path = segment(self.base, self.index)
        if not path.exists():
            return []
        with closing(readonly(path)) as db:
            if not _ready(db):
                return []
            done = sealed(db)
            batch = self._read(db)
        if done and not batch:
            self.index += 1
            self.cursor = 0
        return batch

    def _read(self, db: sqlite3.Connection) -> list[Item]:
        batch: list[Item] = []
        for offset, started, session, sequence, received, ticks, channel, payload in db.execute(
            """
            SELECT e.rowid,s.started_ns,e.session_id,e.sequence,e.received_ns,
                   e.monotonic_ns,e.channel,e.payload
            FROM events e JOIN sessions s USING(session_id)
            WHERE e.rowid>? ORDER BY e.rowid LIMIT ?
        """,
            (self.cursor, _BATCH),
        ):
            if session != self.session:
                self.session = session
                batch.append(SessionStart(session, started))
            batch.append(MarketEvent(session, sequence, received, channel, payload, ticks))
            self.cursor = offset
        return batch

    def follow(self, interval: float = 0.1) -> Iterator[Item]:
        """Wait only when caught up."""
        while True:
            batch = self.poll()
            if batch:
                yield from batch
            else:
                sleep(interval)
