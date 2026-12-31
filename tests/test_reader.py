"""Compare capture order across storage formats."""

from pathlib import Path
from unittest.mock import patch

import pytest

from bitflyer_market_data.archive import Row, export
from bitflyer_market_data.events import MarketEvent
from bitflyer_market_data.journal import begin, finish
from bitflyer_market_data.reader import Item, SessionStart, read
from bitflyer_market_data.segments import Segments
from bitflyer_market_data.series import sources


@pytest.fixture
def series(tmp_path: Path) -> Path:
    """Include retries, ties, backwards wall time and mixed channels."""
    base = tmp_path / "base"
    with Segments(base, 1) as files:
        finish(files.db, begin(files.db), "timeout")
        for _ in range(2):
            session = begin(files.db)
            for i, stamp in enumerate([12, 12, 20, 11]):
                files.write(MarketEvent(session, i, stamp, str(i), b"{}", i))
            finish(files.db, session, "limit")
        files.db.execute("CREATE TABLE sealed(version INTEGER)")
    for part in list(sources(base)):
        export(part)
    return base


def _labels(items: list[Item]) -> list[str]:
    return ["start" if isinstance(item, SessionStart) else item.channel for item in items]


def test_parity(series: Path) -> None:
    """Twin archives cannot double the number of events."""
    items = list(read(series))
    assert items == list(read(series.with_suffix(".parquet")))
    assert _labels(items) == ["start", "0", "1", "2", "3"] * 2
    assert _labels(list(read(series, start_ns=11, end_ns=12))) == ["start", "3"] * 2
    assert list(read(series, start_ns=21)) == []


def test_invalid() -> None:
    """A malformed archive record must not be coerced to a valid message."""
    bad = Row("a", 0, None, None, 0, None, None, None, None)
    with (
        patch("bitflyer_market_data.reader.records", return_value=[bad]),
        pytest.raises(ValueError, match="Incomplete"),
    ):
        list(read(Path("base")))
