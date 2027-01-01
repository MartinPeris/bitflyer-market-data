"""Causal market features computed from a single pass over capture order."""

from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import TypeGuard

from .book import Depth, OrderBook
from .events import MarketEvent
from .markets import PRODUCT_BY_CHANNEL
from .query import SECOND, ZERO, Trade, trades
from .reader import Item


@dataclass(frozen=True, slots=True)
class Observation:
    """A two-sided quote and trailing flow, using only data received so far."""

    product: str
    session_id: str
    epoch: int
    sequence: int
    received_ns: int
    monotonic_ns: int
    bid: Decimal
    ask: Decimal
    spread: Decimal
    imbalance: Decimal
    microprice: Decimal
    volume: Decimal
    buy_ratio: Decimal | None
    vwap: Decimal | None
    trades_per_second: Decimal
    buy_to_ask_depth: Decimal


@dataclass
class _Window:
    duration: int
    entries: deque[tuple[int, Trade]] = field(default_factory=deque)
    volume: Decimal = ZERO
    value: Decimal = ZERO
    buys: Decimal = ZERO
    sells: Decimal = ZERO

    def _change(self, trade: Trade, size: Decimal) -> None:
        self.volume += size
        self.value += size * trade.price
        if trade.side == "BUY":
            self.buys += size
        elif trade.side == "SELL":
            self.sells += size

    def update(self, event: MarketEvent) -> None:
        while self.entries and self.entries[0][0] <= event.monotonic_ns - self.duration:
            _, old = self.entries.popleft()
            self._change(old, -old.size)
        for trade in trades(event):
            self.entries.append((event.monotonic_ns, trade))
            self._change(trade, trade.size)

    def quote(self, event: MarketEvent, depth: Depth, epoch: int) -> Observation:
        bid, bid_size = depth.bids[0]
        ask, ask_size = depth.asks[0]
        bids = sum((size for _, size in depth.bids), ZERO)
        asks = sum((size for _, size in depth.asks), ZERO)
        known = self.buys + self.sells
        return Observation(
            PRODUCT_BY_CHANNEL[event.channel],
            event.session_id,
            epoch,
            event.sequence,
            event.received_ns,
            event.monotonic_ns,
            bid,
            ask,
            ask - bid,
            (bids - asks) / (bids + asks),
            (bid * ask_size + ask * bid_size) / (ask_size + bid_size),
            self.volume,
            self.buys / known if known else None,
            self.value / self.volume if self.volume else None,
            Decimal(len(self.entries) * SECOND) / self.duration,
            self.buys / asks,
        )


def _gap(previous: MarketEvent | None, event: MarketEvent) -> bool:
    return (
        previous is None
        or previous.session_id != event.session_id
        or previous.sequence + 1 != event.sequence
        or previous.monotonic_ns > event.monotonic_ns
    )


def _valid(depth: Depth | None) -> TypeGuard[Depth]:
    return bool(depth and depth.bids and depth.asks and depth.bids[0][0] < depth.asks[0][0])


def _messages(items: Iterable[Item]) -> Iterator[MarketEvent]:
    for item in items:
        if isinstance(item, MarketEvent):
            yield item


def _validate(window_ns: int, levels: int) -> None:
    if min(window_ns, levels) <= 0:
        message = "Window and depth must be positive"
        raise ValueError(message)


def observations(
    items: Iterable[Item], *, window_ns: int = 5 * SECOND, levels: int = 5
) -> Iterator[Observation]:
    """Yield after a complete trailing window and a valid snapshot since the last gap."""
    _validate(window_ns, levels)
    previous = None
    epoch = 0
    book = OrderBook()
    for event in _messages(items):
        if _gap(previous, event):
            epoch += 1
            start = event.monotonic_ns
            flow = _Window(window_ns)
        previous = event
        book.update(event)
        flow.update(event)
        if event.monotonic_ns - start >= window_ns:
            depth = book.depth(levels)
            if _valid(depth):
                yield flow.quote(event, depth, epoch)
