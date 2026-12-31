"""Discover ordered journal segments and their archive twins."""

import re
from collections.abc import Iterator
from pathlib import Path

from .archive import Row, archived, rows


def sources(base: Path) -> Iterator[Path]:
    """Prefer SQLite by default. A .parquet suffix selects archives only."""
    only = base.suffix == ".parquet"
    name = base.name.removesuffix(".parquet")
    suffix = r"\.parquet" if only else r"(?:\.parquet)?"
    pattern = re.compile(re.escape(name) + r"(?:\.(\d{8}))?" + suffix)
    found: dict[int, Path] = {}
    for file in sorted(base.parent.iterdir()):
        match = pattern.fullmatch(file.name)
        if match:
            found.setdefault(int(match[1] or 0), file)
    yield from _ordered(found)


def _ordered(found: dict[int, Path]) -> Iterator[Path]:
    if not found:
        raise FileNotFoundError
    for expected, index in enumerate(sorted(found)):
        if index != expected:
            message = f"Missing segment {expected}"
            raise ValueError(message)
        yield found[index]


def records(base: Path) -> Iterator[Row]:
    """Iterate one representation per segment."""
    for path in sources(base):
        yield from (archived(path) if path.suffix == ".parquet" else rows(path))
