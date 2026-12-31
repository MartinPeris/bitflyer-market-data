"""Exercise price level replacement and invalidation during replay."""

from dataclasses import replace
from decimal import Decimal

from bitflyer_market_data.book import Depth, OrderBook
from bitflyer_market_data.events import MarketEvent
from bitflyer_market_data.feed import CHANNELS
from bitflyer_market_data.reader import SessionStart
from bitflyer_market_data.replay import replay

SNAPSHOT = MarketEvent(
    "first",
    0,
    0,
    CHANNELS[1],
    b"""{"params":{"message":{
"bids":[{"price":99,"size":2},{"price":100,"size":0.12}],
"asks":[{"price":105,"size":3},{"price":102,"size":1}]}}}""",
)
DELTA = MarketEvent(
    "first",
    1,
    1,
    CHANNELS[0],
    b"""{"params":{"message":{
"bids":[{"price":100,"size":0},{"price":99,"size":0.1}],
"asks":[{"price":101,"size":1},{"price":0,"size":1}]}}}""",
)
EMPTY = replace(SNAPSHOT, sequence=2, payload=b'{"params":{"message":{"bids":[],"asks":[]}}}')


def test_replay() -> None:
    """Apply absolute sizes, remove levels and fully replace snapshots."""
    book = OrderBook()
    depths = []
    for _, item in replay([SessionStart("first", 0), SNAPSHOT, DELTA, EMPTY]):
        book.update(item)
        depths.append(book.depth())
    before, after, empty = depths[1:]
    assert before is not None
    assert after is not None
    _check_levels(before, after)
    assert empty == Depth((), ())


def _check_levels(before: Depth, after: Depth) -> None:
    assert before.best_bid == (Decimal(100), Decimal("0.12"))
    assert before.best_ask == (Decimal(102), Decimal(1))
    assert after.bids == ((Decimal(99), Decimal("0.1")),)
    assert after.asks == (
        (Decimal(101), Decimal(1)),
        (Decimal(102), Decimal(1)),
        (Decimal(105), Decimal(3)),
    )


def test_gap() -> None:
    """A range beginning with a delta has no book until its first snapshot."""
    book = OrderBook()
    book.update(DELTA)
    assert book.depth() is None
    book.update(SNAPSHOT)
    assert book.depth(1) == Depth(
        ((Decimal(100), Decimal("0.12")),), ((Decimal(102), Decimal(1)),)
    )
    book.update(replace(DELTA, sequence=3, channel=CHANNELS[2]))
    assert book.depth() is None
    book.update(EMPTY)
    book.update(SessionStart("second", 4))
    assert book.depth() is None


def test_interleaved() -> None:
    """Track non-board sequence numbers and invalidate on clock regression."""
    book = OrderBook()
    book.update(SNAPSHOT)
    book.update(replace(DELTA, channel=CHANNELS[3], monotonic_ns=10))
    assert book.depth() is not None
    book.update(replace(DELTA, sequence=2, monotonic_ns=9))
    assert book.depth() is None
