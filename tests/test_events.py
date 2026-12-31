"""Test recording metadata invariants."""

import pytest

from bitflyer_market_data.events import MarketEvent


def test_preserves_raw_message() -> None:
    """Keep identical payload bytes even for the first event."""
    event = MarketEvent("run", 0, 0, "board", b"{}")
    assert event.payload == b"{}"


@pytest.mark.parametrize(("session", "channel"), [("", "board"), ("run", "")])
def test_requires_source(session: str, channel: str) -> None:
    """Every message must have a source."""
    with pytest.raises(ValueError, match="Session"):
        MarketEvent(session, 0, 0, channel, b"{}")


@pytest.mark.parametrize(("sequence", "timestamp"), [(-1, 0), (0, -1)])
def test_requires_nonnegative_metadata(sequence: int, timestamp: int) -> None:
    """Reject invalid ordering metadata."""
    with pytest.raises(ValueError, match="nonnegative"):
        MarketEvent("run", sequence, timestamp, "board", b"{}")
