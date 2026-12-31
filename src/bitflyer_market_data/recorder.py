"""Record BTC/JPY until interrupted or a requested message count is reached."""

import argparse
import logging
import signal
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from time import sleep

from websockets.exceptions import WebSocketException

from .feed import stream
from .health import Status
from .journal import append, begin, finish
from .segments import Segments

LOGGER = logging.getLogger(__name__)


@dataclass
class _Progress:
    limit: int | None
    database: sqlite3.Connection
    files: Segments | None
    count: int = 0
    delay: int = 1
    status: Status = field(default_factory=Status)

    def report(self, state: str) -> None:
        self.status.state = state
        if self.files:
            self.status.publish(self.files.base)

    @property
    def current(self) -> sqlite3.Connection:
        return self.files.db if self.files else self.database

    def retry(self, error: Exception) -> None:
        self.status.retries += 1
        self.status.received.clear()
        self.report("retrying")
        LOGGER.warning("Feed interrupted (%s), retrying in %ds", error, self.delay)
        try:
            sleep(self.delay)
        except KeyboardInterrupt:
            self.limit = self.count
        self.delay = min(self.delay * 2, 60)

    def capture(self, session: str) -> None:
        with closing(stream(session)) as events:
            while self.count != self.limit:
                event = next(events)
                if self.files:
                    self.files.write(event)
                    self.status.update(self.files.base, event.channel, event.received_ns)
                else:
                    append(self.database, event)
                self.count += 1
                self.delay = 1


def record(
    database: sqlite3.Connection, limit: int | None, files: Segments | None = None
) -> None:
    """Reconnect after network failures. Never retry storage failures silently."""
    progress = _Progress(limit, database, files)
    while progress.count != progress.limit:
        progress.report("connecting")
        session = begin(progress.current)
        LOGGER.info("Starting BTC_JPY session %s", session)
        try:
            progress.capture(session)
        except (OSError, WebSocketException) as error:
            finish(progress.current, session, type(error).__name__)
            progress.retry(error)
        except KeyboardInterrupt:
            finish(progress.current, session, "interrupt")
            break
        else:
            finish(progress.current, session, "limit")
    progress.report("stopped")


def main() -> None:
    """Run the public recorder from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/BTC_JPY.sqlite3"))
    parser.add_argument("--limit", type=int, help="Stop after N market messages")
    parser.add_argument("--max-bytes", type=int, default=1024**3)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    logging.basicConfig(level=logging.INFO)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with Segments(args.database, args.max_bytes) as files:
        record(files.db, args.limit, files)
