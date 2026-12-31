"""Record BTC/JPY until interrupted or a requested message count is reached."""

import argparse
import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import sleep

from websockets.exceptions import WebSocketException

from .feed import stream
from .journal import append, begin, finish, journal

LOGGER = logging.getLogger(__name__)


@dataclass
class _Progress:
    limit: int | None
    count: int = 0
    delay: int = 1

    def capture(self, database: sqlite3.Connection, session: str) -> None:
        with closing(stream(session)) as events:
            while self.count != self.limit:
                append(database, next(events))
                self.count += 1
                self.delay = 1


def record(database: sqlite3.Connection, limit: int | None) -> None:
    """Reconnect after network failures. Never retry storage failures silently."""
    progress = _Progress(limit)
    while progress.count != limit:
        session = begin(database)
        LOGGER.info("Starting BTC_JPY session %s", session)
        try:
            progress.capture(database, session)
        except (OSError, WebSocketException) as error:
            finish(database, session, type(error).__name__)
            LOGGER.warning("Feed interrupted (%s), retrying in %ds", error, progress.delay)
            sleep(progress.delay)
            progress.delay = min(progress.delay * 2, 60)
        except KeyboardInterrupt:
            finish(database, session, "interrupt")
            return
        else:
            finish(database, session, "limit")


def main() -> None:
    """Run the public recorder from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/BTC_JPY.sqlite3"))
    parser.add_argument("--limit", type=int, help="Stop after N market messages")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    logging.basicConfig(level=logging.INFO)
    with journal(args.database) as database:
        record(database, args.limit)
