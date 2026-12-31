"""Opt-in local WebSocket burst and recovery test for Linux."""

import json
import os
import resource
import statistics
import sys
from multiprocessing import get_context
from pathlib import Path
from threading import Thread
from time import monotonic, monotonic_ns, sleep
from unittest.mock import patch

from websockets.sync.server import ServerConnection, serve

from bitflyer_market_data.audit import audit
from bitflyer_market_data.events import MarketEvent
from bitflyer_market_data.feed import CHANNELS
from bitflyer_market_data.recorder import main
from bitflyer_market_data.segments import Segments
from bitflyer_market_data.series import records

BURST = int(os.environ.get("BURST", "2000"))
TOTAL = BURST * 3


def _worker(path: Path, url: str) -> None:
    latencies: list[int] = []
    write = Segments.write

    def timed(files: Segments, event: MarketEvent) -> None:
        start = monotonic_ns()
        write(files, event)
        latencies.append(monotonic_ns() - start)

    with (
        patch("bitflyer_market_data.feed.ENDPOINT", url),
        patch("sys.argv", ["record", "--database", str(path), "--max-bytes", "1048576"]),
        patch.object(Segments, "write", timed),
    ):
        main()
    sys.stdout.write(
        f"p95 append ms {statistics.quantiles(latencies, n=100)[94] / 1e6:.3f} "
        f"peak KiB {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}\n"
    )


def _message(index: int) -> bytes:
    return json.dumps(
        {
            "method": "channelMessage",
            "params": {
                "channel": CHANNELS[1],
                "message": {"bids": [], "asks": [], "id": index, "pad": "x" * 512},
            },
        }
    ).encode()


class _Exchange:
    """Serve deterministic bursts."""

    offset = 0

    def send(self, socket: ServerConnection) -> None:
        """Acknowledge subscriptions before each burst."""
        for _ in CHANNELS:
            request = json.loads(socket.recv())
            socket.send(json.dumps({"id": request["id"], "result": True}))
        for _ in range(BURST):
            socket.send(_message(self.offset))
            self.offset += 1
        if self.offset > BURST:
            next(iter(socket), None)


def _count(path: Path) -> int:
    return sum(1 for _ in records(path)) if path.exists() else 0


def _run(path: Path, url: str, target: int) -> None:
    worker = get_context("spawn").Process(target=_worker, args=(path, url))
    worker.start()
    try:
        deadline = monotonic() + 120
        while monotonic() < deadline:
            sleep(0.2)
            if _count(path) >= target:
                break
    finally:
        worker.terminate()
        worker.join(timeout=10)
    assert worker.exitcode == 0


def test_bursts(tmp_path: Path) -> None:
    """Close a feed, restart the recorder and compare every payload."""
    path = tmp_path / "capture"
    start = monotonic()
    with serve(_Exchange().send, "127.0.0.1", 0) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"ws://127.0.0.1:{server.socket.getsockname()[1]}"
        _run(path, url, BURST * 2)
        _run(path, url, TOTAL)
        server.shutdown()
    elapsed = monotonic() - start
    size = sum(p.stat().st_size for p in tmp_path.iterdir())
    sys.stdout.write(
        f"{TOTAL} events in {elapsed:.2f}s, {TOTAL / elapsed:.1f}/s, {size} bytes\n"
    )
    assert [item.kind for item in audit(records(path))] == ["reconnect", "reconnect"]
    for row, i in zip(records(path), range(TOTAL), strict=True):
        assert row.payload == _message(i)
