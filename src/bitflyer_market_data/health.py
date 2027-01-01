"""Publish recorder status and check it without scanning the journal."""

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from shutil import disk_usage
from time import time_ns

from .markets import DEFAULT_PRODUCT, EXECUTIONS, add_market_options, channels, database_path

SECOND = 1_000_000_000


def status_path(base: Path) -> Path:
    """Locate the status snapshot next to the first segment."""
    return base.with_name(base.name + ".health.json")


@dataclass
class Status:
    """Process counters and freshness of the current connection."""

    started: int = field(default_factory=time_ns)
    product: str = DEFAULT_PRODUCT
    state: str = "connecting"
    retries: int = 0
    written: int = 0
    counts: dict[str, int] = field(default_factory=dict)
    received: dict[str, int] = field(default_factory=dict)

    def publish(self, base: Path) -> None:
        """Replace the last complete report atomically."""
        path = status_path(base)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self)), encoding="utf8")
        tmp.replace(path)

    def update(self, base: Path, channel: str, received: int) -> None:
        """Sample write times at most once a second on a busy connection."""
        self.counts[channel] = self.counts.get(channel, 0) + 1
        self.received[channel] = received
        now = time_ns()
        if self.state != "connected" or now - self.written >= SECOND:
            self.state = "connected"
            self.written = now
            self.publish(base)


@dataclass(frozen=True)
class Limits:
    """Thresholds in seconds, with zero disabling execution freshness checks."""

    grace: int = 60
    stale: int = 90
    executions: int = 0

    def warnings(self, status: Status, now: int) -> list[str]:
        """Flag lost connections and channels."""
        if status.state in {"retrying", "stopped"}:
            return [status.state]
        if now - status.started < self.grace * SECOND:
            return []
        return [name for name in channels(status.product) if self._stale(name, status, now)]

    def _stale(self, name: str, status: Status, now: int) -> bool:
        limit = self.executions if name in EXECUTIONS else self.stale
        return limit > 0 and now - status.received.get(name, 0) > limit * SECOND


def main() -> int:
    """Print JSON and exit nonzero for unhealthy or unavailable recordings."""
    parser = argparse.ArgumentParser(description=__doc__)
    add_market_options(parser)
    parser.add_argument("--grace", type=int, default=60)
    parser.add_argument("--stale", type=int, default=90)
    parser.add_argument("--executions", type=int, default=0)
    parser.add_argument("--min-free", type=int, default=1024**3)
    args = parser.parse_args()
    database = database_path(args.product, args.database)
    status = Status(**json.loads(status_path(database).read_text(encoding="utf8")))
    warnings = Limits(args.grace, args.stale, args.executions).warnings(status, time_ns())
    free = disk_usage(database.parent).free
    if free < args.min_free:
        warnings.append("low_disk")
    sys.stdout.write(
        json.dumps(asdict(status) | {"free_bytes": free, "warnings": warnings}) + "\n"
    )
    return int(bool(warnings))
