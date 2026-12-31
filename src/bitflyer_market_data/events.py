"""Raw messages shared by live and replay feeds."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MarketEvent:
    """A raw message ordered by local arrival sequence within a recording session."""

    session_id: str
    sequence: int
    received_ns: int
    channel: str
    payload: bytes
    monotonic_ns: int = 0

    def __post_init__(self) -> None:
        """Reject incomplete metadata before recording."""
        if not self.session_id or not self.channel:
            message = "Session and channel are required"
            raise ValueError(message)
        if self.sequence < 0 or self.received_ns < 0:
            message = "Sequence and reception timestamp must be nonnegative"
            raise ValueError(message)
