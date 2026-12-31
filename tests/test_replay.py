"""Verify virtual timing with no wall-clock sleeping."""

import json
from unittest.mock import patch

import pytest

from bitflyer_market_data.events import MarketEvent
from bitflyer_market_data.reader import Item, SessionStart
from bitflyer_market_data.replay import Pace, VirtualClock, main, replay

ITEMS: list[Item] = [
    SessionStart("first", 100),
    MarketEvent("first", 0, 4, "a", b"{}", 1),
    MarketEvent("first", 1, 3, "b", b"{}", 1_000_000_001),
    SessionStart("next", 200),
    MarketEvent("next", 0, 5, "a", b"{}", 3),
]


@pytest.mark.parametrize("speed", [1, 2, 10])
def test_scaled(speed: int) -> None:
    """Every speed produces the same sequence and virtual times."""
    waits: list[float] = []
    pace = Pace(speed, now=lambda: 0, wait=waits.append)
    timeline = list(replay(ITEMS[:3], pace, VirtualClock()))
    assert timeline == list(replay(ITEMS[:3]))
    assert waits == [1 / speed]


def test_step() -> None:
    """Stepping includes session markers and never sleeps."""
    steps: list[int] = []
    timeline = list(replay(ITEMS, Pace(step=lambda: steps.append(1))))
    assert timeline == list(replay(ITEMS))
    assert len(steps) == len(ITEMS)
    assert [t for t, _ in timeline] == [0, 0, 10**9, 10**9, 10**9]


def test_cli(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve raw message text and session metadata in CLI output."""
    with (
        patch("sys.argv", ["replay", "sample"]),
        patch("bitflyer_market_data.replay.read", return_value=ITEMS),
    ):
        main()
    lines = capsys.readouterr().out.splitlines()
    assert json.loads(lines[0])["session_id"] == "first"
    assert json.loads(lines[1])["payload"] == "{}"
    with pytest.raises(ValueError, match="Speed"):
        Pace(-1)
