"""Export sealed journals to verified Parquet files."""

import argparse
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from itertools import batched
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

import pyarrow as pa
import pyarrow.parquet as pq

from .segments import sealed

BATCH = 256
FIELDS: dict[str, pa.DataType] = {
    "session_id": pa.string(),
    "started_ns": pa.int64(),
    "ended_ns": pa.int64(),
    "reason": pa.string(),
    "sequence": pa.int64(),
    "received_ns": pa.int64(),
    "monotonic_ns": pa.int64(),
    "channel": pa.string(),
    "payload": pa.binary(),
}
SCHEMA = pa.schema(
    FIELDS,
    metadata={b"bitflyer": b"1"},
)


class Row(NamedTuple):
    """One message or an empty session fragment."""

    session_id: str
    started_ns: int
    ended_ns: int | None
    reason: str | None
    sequence: int | None
    received_ns: int | None
    monotonic_ns: int | None
    channel: str | None
    payload: bytes | None


def readonly(path: Path) -> sqlite3.Connection:
    """Open an existing database without write access."""
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def rows(path: Path) -> Iterator[Row]:
    """Read records in physical capture order, including failed connections."""
    with closing(readonly(path)) as db:
        for item in db.execute("""
            SELECT s.session_id,started_ns,ended_ns,reason,sequence,received_ns,
                   monotonic_ns,channel,payload
            FROM sessions s LEFT JOIN events e ON e.session_id=s.session_id
            ORDER BY s.rowid,e.rowid
        """):
            yield Row(*item)


def archived(path: Path) -> Iterator[Row]:
    """Stream a versioned archive."""
    with pq.ParquetFile(path) as source:
        if not source.schema_arrow.equals(SCHEMA, check_metadata=True):
            message = "Unsupported archive schema"
            raise ValueError(message)
        for batch in source.iter_batches(batch_size=BATCH):
            for item in batch.to_pylist():
                yield Row(**item)


def _verify(source: Path, target: Path) -> None:
    for original, copy in zip(rows(source), archived(target), strict=True):
        if original != copy:
            message = "Archive verification failed"
            raise ValueError(message)


def export(source: Path) -> Path:
    """Publish only complete archives, preserving any existing verified output."""
    with closing(readonly(source)) as db:
        if not sealed(db):
            message = "Cannot export an active journal"
            raise ValueError(message)
    target = source.with_name(source.name + ".parquet")
    if target.exists():
        _verify(source, target)
        return target
    with TemporaryDirectory(dir=source.parent) as folder:
        temp = Path(folder) / "pending"
        with pq.ParquetWriter(temp, SCHEMA, compression="zstd") as writer:
            for group in batched(rows(source), BATCH):
                writer.write_table(
                    pa.Table.from_pylist([row._asdict() for row in group], schema=SCHEMA)
                )
        _verify(source, temp)
        target.hardlink_to(temp)
    return target


def main() -> None:
    """Archive one sealed segment."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("segment", type=Path)
    export(parser.parse_args().segment)
