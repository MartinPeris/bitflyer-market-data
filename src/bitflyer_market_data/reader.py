"""Historical event stream with explicit connection boundaries."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .archive import Row
from .events import MarketEvent
from .series import records


@dataclass(frozen=True, slots=True)
class SessionStart:
    """Original connection metadata before its first matching message."""

    session_id: str
    started_ns: int


type Item = SessionStart | MarketEvent


def _required[T](value: T | None) -> T:
    if value is None:
        message = "Incomplete market event"
        raise ValueError(message)
    return value


def _event(row: Row) -> MarketEvent:
    return MarketEvent(
        row.session_id,
        _required(row.sequence),
        _required(row.received_ns),
        _required(row.channel),
        _required(row.payload),
        _required(row.monotonic_ns),
    )


def _messages(base: Path) -> Iterator[tuple[int, MarketEvent]]:
    for row in records(base):
        if row.sequence is not None:
            yield row.started_ns, _event(row)


def read(base: Path, *, start_ns: int = 0, end_ns: int | None = None) -> Iterator[Item]:
    """Select receipt times in [start_ns,end_ns) without sorting by wall time."""
    previous = None
    stop = 2**63 if end_ns is None else end_ns
    for started, event in _messages(base):
        if start_ns <= event.received_ns < stop:
            if previous != event.session_id:
                yield SessionStart(event.session_id, started)
                previous = event.session_id
            yield event
