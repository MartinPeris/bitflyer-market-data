"""Deterministic playback paced independently from virtual time."""

import argparse
import json
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from math import isfinite
from pathlib import Path
from time import monotonic_ns, sleep

from .reader import Item, SessionStart, read


@dataclass
class VirtualClock:
    """Accumulate nonnegative intra-session deltas. Skip offline time."""

    elapsed_ns: int = 0
    previous: int | None = None

    def advance(self, item: Item) -> int:
        """Advance to a message, or reset the origin at a session boundary."""
        if isinstance(item, SessionStart):
            self.previous = None
        else:
            if self.previous is not None:
                self.elapsed_ns += max(0, item.monotonic_ns - self.previous)
            self.previous = item.monotonic_ns
        return self.elapsed_ns


@dataclass(frozen=True)
class Pace:
    """Control wall-clock pacing with an optional manual step function."""

    speed: float = 0
    step: Callable[[], object] | None = None
    now: Callable[[], int] = monotonic_ns
    wait: Callable[[float], None] = sleep

    def __post_init__(self) -> None:
        """Reject invalid speed factors."""
        if not isfinite(self.speed) or self.speed < 0:
            message = "Speed must be finite and nonnegative"
            raise ValueError(message)

    def pause(self, start: int, elapsed: int) -> None:
        """Schedule against absolute deadlines to avoid accumulating processing lag."""
        if self.step:
            self.step()
        elif self.speed:
            delay = elapsed / self.speed - (self.now() - start)
            if delay > 0:
                self.wait(delay / 1e9)


def replay(
    items: Iterable[Item], pace: Pace = Pace(), clock: VirtualClock | None = None
) -> Iterator[tuple[int, Item]]:
    """Yield elapsed virtual nanoseconds and the original stream item."""
    virtual = clock or VirtualClock()
    origin = pace.now()
    for item in items:
        elapsed = virtual.advance(item)
        pace.pause(origin, elapsed)
        yield elapsed, item


def main() -> None:
    """Write newline-delimited JSON preserving the exact UTF-8 message text."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("--start-ns", type=int, default=0)
    parser.add_argument("--end-ns", type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--speed", type=float, default=0)
    mode.add_argument("--step", action="store_true")
    args = parser.parse_args()
    items = read(args.base, start_ns=args.start_ns, end_ns=args.end_ns)
    pace = Pace(args.speed, input if args.step else None)
    for elapsed, item in replay(items, pace):
        data = asdict(item)
        if "payload" in data:
            data["payload"] = data["payload"].decode()
        sys.stdout.write(json.dumps({"elapsed_ns": elapsed, **data}) + "\n")
        sys.stdout.flush()
