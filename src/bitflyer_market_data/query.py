"""Receipt-time queries over mixed journal and archive series."""

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from itertools import groupby
from pathlib import Path

from .book import Depth, OrderBook
from .events import MarketEvent
from .markets import EXECUTIONS
from .reader import Item, read

SECOND = 10**9
ZERO = Decimal(0)


@dataclass(frozen=True, slots=True)
class Trade:
    """One public execution, retaining the exchange timestamp verbatim."""

    session_id: str
    received_ns: int
    identifier: int
    exchange_time: str
    side: str
    price: Decimal
    size: Decimal


def trades(event: MarketEvent) -> Iterator[Trade]:
    """Expand executions in the original batch order."""
    if event.channel not in EXECUTIONS:
        return
    envelope = json.loads(event.payload, parse_float=Decimal)
    for row in envelope["params"]["message"]:
        yield Trade(
            event.session_id,
            event.received_ns,
            row["id"],
            row["exec_date"],
            row["side"],
            Decimal(row["price"]),
            Decimal(row["size"]),
        )


@dataclass(frozen=True, slots=True)
class Candle:
    """One occupied UTC bucket or partial bucket at a session boundary."""

    session_id: str
    start_ns: int
    opened: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    count: int


def _aggregate(key: tuple[str, int], group: Iterator[Trade]) -> Candle:
    first = next(group)
    high = low = close = first.price
    volume = first.size
    count = 1
    for trade in group:
        high = max(high, trade.price)
        low = min(low, trade.price)
        close = trade.price
        volume += trade.size
        count += 1
    return Candle(*key, first.price, high, low, close, volume, count)


def candles(data: Iterable[Trade], interval_ns: int) -> Iterator[Candle]:
    """Aggregate contiguous trades without inventing prices for missing intervals."""
    if interval_ns <= 0:
        message = "Interval must be positive"
        raise ValueError(message)

    def bucket(trade: Trade) -> tuple[str, int]:
        return trade.session_id, trade.received_ns // interval_ns * interval_ns

    for key, group in groupby(data, bucket):
        yield _aggregate(key, group)


@dataclass(frozen=True)
class MarketData:
    """A historical view bounded by UTC receipt times [start_ns, end_ns)."""

    base: Path
    start_ns: int = 0
    end_ns: int | None = None

    def events(self) -> Iterator[Item]:
        """Read session markers and complete messages."""
        return read(self.base, start_ns=self.start_ns, end_ns=self.end_ns)

    def executions(self) -> Iterator[Trade]:
        """Stream all trades in this view."""
        for item in self.events():
            if isinstance(item, MarketEvent):
                yield from trades(item)

    def candles(self, interval_ns: int = 60 * SECOND) -> Iterator[Candle]:
        """Group trades by session and UTC bucket."""
        return candles(self.executions(), interval_ns)

    def volume(self) -> Decimal:
        """Sum executed base-asset quantity."""
        return sum((trade.size for trade in self.executions()), ZERO)

    def order_book_at(self, at_ns: int, levels: int = 5) -> Depth | None:
        """Warm up from history through the inclusive timestamp, independent of view bounds."""
        book = OrderBook()
        for item in read(self.base, end_ns=at_ns + 1):
            book.update(item)
        return book.depth(levels)
