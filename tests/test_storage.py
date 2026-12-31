"""Verify automatic export without deleting or touching active journals."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from bitflyer_market_data.journal import begin
from bitflyer_market_data.segments import Segments
from bitflyer_market_data.storage import main, maintain

from .test_book import SNAPSHOT


def test_storage(tmp_path: Path) -> None:
    """Block exports under pressure and resume when space is available."""
    base = tmp_path / "data"
    with Segments(base, 1) as files:
        session = begin(files.db)
        files.write(replace(SNAPSHOT, session_id=session))
        files.write(replace(SNAPSHOT, session_id=session, sequence=1))
        blocked = maintain(base, 2**60)
        assert blocked.low_space
        assert blocked.pending == 1
        _check(base)


def _check(base: Path) -> None:
    report = maintain(base, 0)
    assert report.exported == 1
    assert report.journal_bytes > 0
    assert maintain(base, 0).exported == 0
    assert maintain(base.with_suffix(".parquet"), 0).archive_bytes == report.archive_bytes


def test_cli(tmp_path: Path) -> None:
    """One-shot, repeating and invalid calls."""
    base = tmp_path / "data"
    with Segments(base, 1), patch("sys.argv", ["storage", str(base), "--reserve", "0"]):
        assert main() == 0
    with (
        patch("sys.argv", ["storage", str(base), "--every", "10"]),
        patch("bitflyer_market_data.storage.sleep", side_effect=InterruptedError),
        pytest.raises(InterruptedError),
    ):
        main()
    with (
        patch("sys.argv", ["storage", str(base), "--reserve", "-1"]),
        pytest.raises(SystemExit),
    ):
        main()
