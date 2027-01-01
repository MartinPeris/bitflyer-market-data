"""Audit capture continuity without modifying recordings."""

import argparse
import json
import sys
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from itertools import groupby
from pathlib import Path

from .archive import Row
from .markets import SNAPSHOTS
from .series import records


@dataclass(frozen=True)
class Finding:
    """A local fault or an interval with uncertain coverage."""

    session: str
    kind: str
    start: int
    end: int
    severity: str = "warning"


@dataclass
class _State:
    expected: int = 0
    ticks: int = 0
    missing_book: int | None = 0

    def inspect(self, row: Row) -> Iterator[Finding]:
        if row.sequence is None:
            return
        for fault in self.faults(row.sequence, int(row.monotonic_ns or 0)):
            self.missing_book = row.sequence
            yield Finding(row.session_id, fault, row.sequence, row.sequence, "error")
        if row.channel in SNAPSHOTS:
            yield from self.interval(row.session_id, row.sequence)
            self.missing_book = None

    def faults(self, sequence: int, ticks: int) -> Iterator[str]:
        if sequence != self.expected:
            yield "missing_sequence" if sequence > self.expected else "duplicate_or_reordered"
        if ticks < self.ticks:
            yield "clock_regression"
        self.ticks = ticks
        self.expected = sequence + 1

    def interval(self, session: str, end: int) -> Iterator[Finding]:
        if self.missing_book is not None and end > self.missing_book:
            yield Finding(session, "no_snapshot", self.missing_book, end)


def _session(session: str, group: Iterator[Row]) -> Iterator[Finding]:
    state = _State()
    for row in group:
        yield from state.inspect(row)
    yield from state.interval(session, state.expected)
    if row.ended_ns is None:
        yield Finding(session, "unfinished", state.expected, state.expected)


def audit(data: Iterable[Row]) -> Iterator[Finding]:
    """Report defects and session transitions in capture order."""
    for index, (session, group) in enumerate(groupby(data, key=lambda row: row.session_id)):
        if index:
            yield Finding(session, "reconnect", 0, 0)
        yield from _session(session, group)


def main() -> int:
    """Emit text or JSON and return one on confirmed faults."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    findings = list(audit(records(args.base)))
    if args.json:
        sys.stdout.write(json.dumps([asdict(item) for item in findings]) + "\n")
    else:
        sys.stdout.write(f"{len(findings)} findings\n")
        for item in findings:
            sys.stdout.write(f"{item}\n")
    return int(any(item.severity == "error" for item in findings))
