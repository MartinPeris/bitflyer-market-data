"""Check health thresholds with a controlled clock."""

from pathlib import Path
from unittest.mock import patch

from bitflyer_market_data.feed import CHANNELS
from bitflyer_market_data.health import SECOND, Limits, Status, main


def test_freshness(tmp_path: Path) -> None:
    """Exempt quiet trades by default and detect recovery."""
    base = tmp_path / "capture"
    now = 500 * SECOND
    status = Status(started=0)
    assert not Limits().warnings(status, SECOND)
    with patch("bitflyer_market_data.health.time_ns", return_value=now):
        for name in CHANNELS:
            status.update(base, name, now)
    _verify(status, now)


def _verify(status: Status, now: int) -> None:
    status.received.pop(CHANNELS[2])
    assert not Limits().warnings(status, now)
    assert Limits(executions=10).warnings(status, now) == [CHANNELS[2]]
    assert CHANNELS[0] in Limits().warnings(status, now + 100 * SECOND)
    status.state = "retrying"
    assert Limits().warnings(status, now) == ["retrying"]


def test_pressure(tmp_path: Path) -> None:
    """Low disk overrides startup grace."""
    base = tmp_path / "journal"
    Status().publish(base)
    with (
        patch("sys.argv", ["health", "--database", str(base)]),
        patch("bitflyer_market_data.health.disk_usage") as usage,
    ):
        usage.return_value.free = 1
        assert main() == 1
        usage.return_value.free = 2**32
        assert main() == 0
