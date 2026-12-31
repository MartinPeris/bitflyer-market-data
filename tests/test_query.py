"""Query a real journal with batched trades."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from bitflyer_market_data.events import MarketEvent
from bitflyer_market_data.feed import CHANNELS
from bitflyer_market_data.journal import append, begin, journal
from bitflyer_market_data.query import SECOND, MarketData

from .test_book import SNAPSHOT

BATCH = MarketEvent(
    "first",
    1,
    SECOND,
    CHANNELS[2],
    b"""{"params":{"message":[
{"id":1,"exec_date":"x","price":101,"side":"BUY","size":0.3},
{"id":2,"exec_date":"y","price":100,"side":"SELL","size":0.1}]}}""",
    SECOND,
)


def test_query(tmp_path: Path) -> None:
    """Keep individual trades and exact volume with no lookahead."""
    path = tmp_path / "base"
    with journal(path) as db:
        session = begin(db)
        for item in (SNAPSHOT, BATCH):
            append(db, replace(item, session_id=session))
    _verify(path)


def _verify(path: Path) -> None:
    data = MarketData(path)
    (candle,) = data.candles()
    assert (candle.opened, candle.close, candle.count) == (Decimal(101), Decimal(100), 2)
    assert candle.volume == data.volume() == Decimal("0.4")
    assert MarketData(path, end_ns=SECOND).volume() == Decimal(0)
    assert data.order_book_at(0) is not None
    with pytest.raises(ValueError, match="positive"):
        list(data.candles(0))
