"""Reconstruct visible market price levels from replayed market events."""

import json
from dataclasses import dataclass
from decimal import Decimal

from .events import MarketEvent
from .markets import BOARDS, SNAPSHOTS
from .reader import Item, SessionStart

type Level = tuple[Decimal, Decimal]


def _apply(side: dict[Decimal, Decimal], changes: list[dict[str, Decimal]]) -> None:
    for change in changes:
        price = change["price"]
        size = change["size"]
        if price == 0:
            continue
        if size == 0:
            side.pop(price, None)
        else:
            side[price] = size


@dataclass(frozen=True, slots=True)
class Depth:
    """Immutable levels ordered from best price outwards."""

    bids: tuple[Level, ...]
    asks: tuple[Level, ...]

    @property
    def best_bid(self) -> Level | None:
        """Return highest priced bid and size."""
        return next(iter(self.bids), None)

    @property
    def best_ask(self) -> Level | None:
        """Return lowest priced ask and size."""
        return next(iter(self.asks), None)


class OrderBook:
    """Consume every replay item, including non-board messages for gap detection."""

    def __init__(self) -> None:
        """Start without a snapshot."""
        self._session: str | None = None
        self._expected = 0
        self._ticks = 0
        self._bids: dict[Decimal, Decimal] = {}
        self._asks: dict[Decimal, Decimal] = {}
        self._ready = False

    def _reset(self) -> None:
        self._ready = False
        self._bids.clear()
        self._asks.clear()

    def _continuous(self, item: MarketEvent) -> bool:
        return (
            self._session == item.session_id
            and self._expected == item.sequence
            and self._ticks <= item.monotonic_ns
        )

    def update(self, item: Item) -> None:
        """Apply snapshots or contiguous updates and invalidate on any local discontinuity."""
        if isinstance(item, SessionStart):
            self._reset()
            self._session = item.session_id
            self._ticks = self._expected = 0
            return
        if not self._continuous(item):
            self._reset()
        self._session = item.session_id
        self._expected = item.sequence + 1
        self._ticks = item.monotonic_ns
        self._board(item)

    def _board(self, item: MarketEvent) -> None:
        if item.channel in SNAPSHOTS:
            self._reset()
            self._update_levels(item)
        elif self._ready and item.channel in BOARDS:
            self._update_levels(item)

    def _update_levels(self, item: MarketEvent) -> None:
        self._ready = False
        envelope = json.loads(item.payload, parse_float=Decimal, parse_int=Decimal)
        message = envelope["params"]["message"]
        _apply(self._bids, message["bids"])
        _apply(self._asks, message["asks"])
        self._ready = True

    def depth(self, limit: int | None = None) -> Depth | None:
        """Return None until a valid snapshot arrives, including during partial replay."""
        if not self._ready:
            return None
        return Depth(
            tuple(sorted(self._bids.items(), reverse=True)[:limit]),
            tuple(sorted(self._asks.items())[:limit]),
        )
