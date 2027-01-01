"""Record a public bitFlyer market until interrupted or a requested message count is reached."""

import argparse
import logging
import signal
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from time import sleep

from websockets.exceptions import WebSocketException

from .archive import readonly
from .feed import stream
from .health import Status
from .journal import append, begin, finish
from .markets import DEFAULT_PRODUCT, add_market_options, channels, database_path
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
        with closing(stream(session, self.status.product)) as events:
            while self.count != self.limit:
                event = next(events)
                if self.files:
                    self.files.write(event)
                    self.status.update(self.files.base, event.channel, event.received_ns)
                else:
                    append(self.database, event)
                self.count += 1
                self.delay = 1


def _check_product(database: sqlite3.Connection, files: Segments | None, product: str) -> None:
    expected = channels(product)
    if files and files.index:
        with closing(readonly(files.base)) as first:
            _check_product(first, None, product)
    existing = database.execute("SELECT channel FROM events ORDER BY rowid LIMIT 1").fetchone()
    if existing and existing[0] not in expected:
        message = f"Journal contains {existing[0]}, cannot append {product}"
        raise ValueError(message)


def record(
    database: sqlite3.Connection,
    limit: int | None,
    files: Segments | None = None,
    *,
    product: str = DEFAULT_PRODUCT,
) -> None:
    """Reconnect after network failures. Never retry storage failures silently."""
    _check_product(database, files, product)
    progress = _Progress(limit, database, files, status=Status(product=product))
    while progress.count != progress.limit:
        progress.report("connecting")
        session = begin(progress.current)
        LOGGER.info("Starting %s session %s", product, session)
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
    add_market_options(parser)
    parser.add_argument("--limit", type=int, help="Stop after N market messages")
    parser.add_argument("--max-bytes", type=int, default=1024**3)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    logging.basicConfig(level=logging.INFO)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    with Segments(database_path(args.product, args.database), args.max_bytes) as files:
        record(files.db, args.limit, files, product=args.product)
