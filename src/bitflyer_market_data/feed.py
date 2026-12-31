"""Read bitFlyer's public JSON-RPC channels without credentials."""

import json
from collections.abc import Generator
from time import monotonic_ns, time_ns

from websockets.sync.client import connect

from .events import MarketEvent

ENDPOINT = "wss://ws.lightstream.bitflyer.com/json-rpc"
CHANNELS = tuple(
    f"lightning_{name}_BTC_JPY" for name in ("board", "board_snapshot", "executions", "ticker")
)


def _channel(raw: bytes, pending: set[str]) -> str | None:
    match json.loads(raw):
        case {"result": True, "id": str(identifier)} if identifier in pending:
            pending.remove(identifier)
            return None
        case {"method": "channelMessage", "params": {"channel": str(name), "message": _}} if (
            name in CHANNELS
        ):
            return name
        case _:
            message = f"Unexpected bitFlyer response: {raw[:180]!r}"
            raise ValueError(message)


def _check_deadline(pending: set[str], deadline: int) -> None:
    if pending and monotonic_ns() > deadline:
        raise TimeoutError


def stream(session: str) -> Generator[MarketEvent]:
    """Yield one connection's messages, including updates before the first snapshot."""
    with connect(ENDPOINT, max_size=16 * 1024 * 1024, close_timeout=2) as socket:
        pending = set(CHANNELS)
        for channel in CHANNELS:
            socket.send(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "method": "subscribe",
                        "params": {"channel": channel},
                        "id": channel,
                    }
                )
            )
        sequence = 0
        deadline = monotonic_ns() + 30_000_000_000
        while True:
            _check_deadline(pending, deadline)
            raw = socket.recv(timeout=30, decode=False)
            received, ticks = time_ns(), monotonic_ns()
            name = _channel(raw, pending)
            if name is not None:
                yield MarketEvent(session, sequence, received, name, raw, ticks)
                sequence += 1
