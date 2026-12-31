"""Exercise live cursors on disk with no external feeds."""

import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from bitflyer_market_data.feature_cli import main
from bitflyer_market_data.journal import begin
from bitflyer_market_data.reader import SessionStart
from bitflyer_market_data.segments import Segments, segment
from bitflyer_market_data.subscription import Subscription

from .test_book import SNAPSHOT
from .test_query import BATCH


def test_rotate(tmp_path: Path) -> None:
    """Drain, cross the boundary and wait for a not-yet-initialized file."""
    base = tmp_path / "data"
    with Segments(base, 1) as files:
        session = begin(files.db)
        files.write(replace(SNAPSHOT, session_id=session))
        cursor = Subscription(base)
        event = replace(BATCH, session_id=session)
        files.write(event)
        assert cursor.poll() == []
        items = cursor.poll()
        assert isinstance(items[0], SessionStart)
        assert items[1] == event
        files.db.execute("CREATE TABLE sealed(version INTEGER)")
    _check_wait(cursor, base)


def _check_wait(cursor: Subscription, base: Path) -> None:
    assert cursor.poll() == []
    assert cursor.poll() == []
    segment(base, 2).touch()
    assert cursor.poll() == []


def test_follow(tmp_path: Path) -> None:
    """Independent subscribers receive committed rows without duplicates."""
    base = tmp_path / "base"
    with Segments(base, 1024**3) as files:
        session = begin(files.db)
        event = replace(SNAPSHOT, session_id=session)
        cursor = Subscription(base)

        def write(_: float) -> None:
            files.write(event)
            files.write(replace(BATCH, session_id=session))

        with patch("bitflyer_market_data.subscription.sleep", side_effect=write):
            stream = cursor.follow()
            next(stream)
            assert next(stream) == event
            assert next(stream).session_id == session
        assert cursor.poll() == []


@pytest.mark.parametrize("flags", [[], ["--follow"]])
def test_cli(flags: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    """Historical and live exports share a schema."""
    with (
        patch("sys.argv", ["features", "base", "--window", "1", *flags]),
        patch("bitflyer_market_data.feature_cli.Subscription") as sub,
        patch("bitflyer_market_data.feature_cli.read", return_value=[SNAPSHOT, BATCH]),
    ):
        sub.return_value.follow.return_value = [SNAPSHOT, BATCH]
        main()
    assert json.loads(capsys.readouterr().out)["buy_ratio"] == "0.75"
