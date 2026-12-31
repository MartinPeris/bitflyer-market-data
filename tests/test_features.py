"""Check causal window boundaries and invalidation."""

from dataclasses import replace
from decimal import Decimal

import pytest

from bitflyer_market_data.features import observations
from bitflyer_market_data.query import SECOND
from bitflyer_market_data.reader import SessionStart

from .test_book import DELTA, SNAPSHOT
from .test_query import BATCH


def test_window() -> None:
    """Use size-weighted flow and evict trades exactly at the lower bound."""
    after = replace(DELTA, sequence=2, monotonic_ns=2 * SECOND)
    first, last = observations(
        [SessionStart("first", 0), SNAPSHOT, BATCH, after], window_ns=SECOND
    )
    assert first.buy_ratio == Decimal("0.75")
    assert first.vwap == Decimal("100.75")
    assert first.spread == Decimal(2)
    assert (last.buy_ratio, last.vwap) == (None, None)


def test_reset() -> None:
    """Do not reuse the previous window after a gap or time jump."""
    gap = replace(BATCH, sequence=5, monotonic_ns=3 * SECOND)
    assert list(observations([SNAPSHOT, gap, BATCH], window_ns=SECOND)) == []
    with pytest.raises(ValueError, match="positive"):
        list(observations([], levels=0))


def test_unknown_side() -> None:
    """Exclude unknown sides from the ratio while counting all trades."""
    unknown = replace(BATCH, payload=BATCH.payload.replace(b"BUY", b"").replace(b"SELL", b""))
    (row,) = observations([SNAPSHOT, unknown], window_ns=SECOND)
    assert row.buy_ratio is None
    assert (
        list(
            observations(
                [unknown, replace(unknown, sequence=2, monotonic_ns=2 * SECOND)],
                window_ns=SECOND,
            )
        )
        == []
    )
