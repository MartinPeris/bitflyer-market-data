"""Check deterministic Parquet publication and recovery."""

from pathlib import Path
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from bitflyer_market_data.archive import archived, export, main, rows
from bitflyer_market_data.events import MarketEvent
from bitflyer_market_data.journal import begin, finish
from bitflyer_market_data.segments import Segments


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """Seal an empty session followed by multiple record batches."""
    path = tmp_path / "capture"
    with Segments(path, 1024**3) as files:
        finish(files.db, begin(files.db), "timeout")
        session = begin(files.db)
        for index in range(260):
            files.write(MarketEvent(session, index, index, "test", b"raw", index))
        files.db.execute("CREATE TABLE sealed(version INTEGER)")
    return path


def test_export(source: Path) -> None:
    """Repeat exports verify existing output."""
    with patch("sys.argv", ["export", str(source)]):
        main()
    path = export(source)
    assert list(archived(path)) == list(rows(source))
    with (
        Segments(source.parent / "other", 1) as files,
        pytest.raises(ValueError, match="active"),
    ):
        export(files.base)


def test_interrupt(source: Path) -> None:
    """Failing writes cannot publish partial output."""
    with (
        patch("bitflyer_market_data.archive._verify", side_effect=OSError),
        pytest.raises(OSError, match=r"^$"),
    ):
        export(source)
    assert not list(source.parent.glob("*.parquet"))
    path = export(source)
    with (
        patch(
            "bitflyer_market_data.archive.rows",
            return_value=[next(rows(source))._replace(reason="wrong")],
        ),
        pytest.raises(ValueError, match="verification"),
    ):
        export(source)
    pq.write_table(pa.table({"bad": [1]}), path)
    with pytest.raises(ValueError, match="schema"):
        export(source)
