"""Cover damaged and rotated recordings."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from bitflyer_market_data.archive import Row, export
from bitflyer_market_data.audit import audit, main
from bitflyer_market_data.events import MarketEvent
from bitflyer_market_data.feed import CHANNELS
from bitflyer_market_data.journal import begin, finish
from bitflyer_market_data.segments import Segments, segment
from bitflyer_market_data.series import records, sources


def test_damage() -> None:
    """Detect clock reversal, gaps and duplicates separately."""
    first = Row("a", 0, None, None, 0, 1, 2, CHANNELS[1], b"{}")
    damaged = first._replace(sequence=2, monotonic_ns=1, channel=CHANNELS[0])
    data = [first, damaged, damaged, first._replace(session_id="b", sequence=None)]
    assert [item.kind for item in audit(data)] == [
        "missing_sequence",
        "clock_regression",
        "duplicate_or_reordered",
        "no_snapshot",
        "unfinished",
        "reconnect",
        "unfinished",
    ]


def test_segments(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Treat a rotated session as one while checking both formats."""
    path = tmp_path / "base"
    with Segments(path, 1) as files:
        session = begin(files.db)
        for i in range(2):
            files.write(MarketEvent(session, i, i, CHANNELS[i], b"{}"))
        finish(files.db, session, "limit")
        files.db.execute("CREATE TABLE sealed(version INTEGER)")
    _verify(path, capsys)


def _verify(path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    archive = export(path)
    export(segment(path, 1))
    assert list(records(archive)) == list(records(path))
    with patch("sys.argv", ["audit", str(archive), "--json"]):
        assert main() == 0
    assert json.loads(capsys.readouterr().out)[0]["kind"] == "no_snapshot"
    with patch("sys.argv", ["audit", str(path)]):
        assert main() == 0


def test_missing(tmp_path: Path) -> None:
    """Never silently skip a missing segment."""
    base = tmp_path / "journal"
    with pytest.raises(FileNotFoundError):
        list(sources(base))
    segment(base, 1).touch()
    with pytest.raises(ValueError, match="Missing"):
        list(sources(base))
