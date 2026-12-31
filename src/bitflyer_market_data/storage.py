"""Monitor disk use and archive newly sealed SQLite segments."""

import argparse
import json
import sys
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from shutil import disk_usage
from time import sleep

from .archive import export, readonly
from .segments import sealed
from .series import sources


@dataclass
class Report:
    """Storage measured in bytes, including SQLite sidecars."""

    journal_bytes: int = 0
    archive_bytes: int = 0
    free_bytes: int = 0
    pending: int = 0
    exported: int = 0
    low_space: bool = False


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def _process(source: Path, report: Report, reserve: int) -> None:
    archive = source.with_name(source.name + ".parquet")
    report.journal_bytes += sum(
        _size(Path(str(source) + suffix)) for suffix in ("", "-wal", "-shm")
    )
    if archive.exists():
        report.archive_bytes += _size(archive)
        return
    with closing(readonly(source)) as db:
        if not sealed(db):
            return
    if disk_usage(source.parent).free < reserve + 2 * _size(source):
        report.pending += 1
        return
    report.archive_bytes += export(source).stat().st_size
    report.exported += 1


def maintain(base: Path, reserve: int = 2**30) -> Report:
    """Archive once per sealed segment while reserving headroom for capture."""
    report = Report()
    for path in sources(base):
        if path.suffix == ".parquet":
            report.archive_bytes += _size(path)
        else:
            _process(path, report, reserve)
    report.free_bytes = disk_usage(base.parent).free
    report.low_space = report.free_bytes < reserve or report.pending > 0
    return report


def main() -> int:
    """Print a report once or periodically when --every is specified."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("--every", type=int, default=0)
    parser.add_argument("--reserve", type=int, default=2**30)
    args = parser.parse_args()
    if min(args.every, args.reserve) < 0:
        parser.error("Intervals and reserves cannot be negative")
    while True:
        report = maintain(args.base, args.reserve)
        sys.stdout.write(json.dumps(asdict(report)) + "\n")
        sys.stdout.flush()
        if not args.every:
            return int(report.low_space)
        sleep(args.every)
