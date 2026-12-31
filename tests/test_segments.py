"""Storage boundary and recovery tests."""

from pathlib import Path

from bitflyer_market_data.events import MarketEvent
from bitflyer_market_data.journal import begin, finish, journal
from bitflyer_market_data.segments import Segments, sealed, segment


def test_rotate(tmp_path: Path) -> None:
    """Keep capture order and resume after sealing but before opening a successor."""
    total = 3
    base = tmp_path / "capture"
    with Segments(base, 1) as files:
        session = begin(files.db)
        for index in range(total):
            files.write(MarketEvent(session, index, index, "board", b"{}"))
        finish(files.db, session, "limit")
        files.db.execute("CREATE TABLE sealed(version INTEGER)")
    with Segments(base, 1) as resumed:
        assert resumed.index == total
    _verify(base, session, total)


def _verify(base: Path, session: str, total: int) -> None:
    for index in range(total):
        with journal(segment(base, index)) as db:
            assert sealed(db)
            assert db.execute("SELECT session_id,sequence FROM events").fetchall() == [
                (session, index)
            ]
