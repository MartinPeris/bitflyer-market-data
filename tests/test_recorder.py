"""Exercise the real recorder and SQLite journal with deterministic socket traffic."""

import json
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

from bitflyer_market_data.feed import CHANNELS, stream
from bitflyer_market_data.journal import journal
from bitflyer_market_data.recorder import main, record

BOARD = (
    b'{"method":"channelMessage","params":{"channel":"lightning_board_BTC_JPY","message":{}}}'
)
TICK = (
    b'{"method":"channelMessage","params":{"channel":"lightning_ticker_BTC_JPY","message":{}}}'
)


def test_record_and_reopen(tmp_path: Path) -> None:
    """Subscription responses do not consume sequence numbers or the CLI limit."""
    path = tmp_path / "nested" / "test.db"
    socket = MagicMock()
    replies = [json.dumps({"id": name, "result": True}).encode() for name in CHANNELS]
    socket.recv.side_effect = [BOARD, *replies, TICK]
    with (
        patch("bitflyer_market_data.feed.connect") as connect,
        patch("sys.argv", ["bitflyer-record", "--limit", "2", "--database", str(path)]),
    ):
        connect.return_value.__enter__.return_value = socket
        main()
    assert [
        json.loads(item.args[0])["params"]["channel"] for item in socket.send.call_args_list
    ] == list(CHANNELS)
    _verify_journal(path)


def _verify_journal(path: Path) -> None:
    with journal(path) as database:
        rows = database.execute(
            "SELECT sequence, channel, payload FROM events ORDER BY sequence"
        ).fetchall()
        assert rows == [(0, CHANNELS[0], BOARD), (1, CHANNELS[-1], TICK)]
        assert database.execute("SELECT reason FROM sessions").fetchone() == ("limit",)
        assert database.execute(
            "SELECT min(received_ns)>0 AND min(monotonic_ns)>0 FROM events"
        ).fetchone() == (1,)


def test_reconnect(tmp_path: Path) -> None:
    """Back off on repeated failure and restart sequencing after reconnect."""
    with (
        journal(tmp_path / "test.db") as database,
        patch("bitflyer_market_data.feed.connect") as connect,
        patch("bitflyer_market_data.recorder.sleep") as sleep,
    ):
        socket = connect.return_value.__enter__.return_value
        socket.recv.side_effect = [TimeoutError, TimeoutError, BOARD, ConnectionError, TICK]
        record(database, 2)
        assert sleep.call_args_list == [call(1), call(2), call(1)]
        assert database.execute("SELECT reason FROM sessions ORDER BY rowid").fetchall() == [
            ("TimeoutError",),
            ("TimeoutError",),
            ("ConnectionError",),
            ("limit",),
        ]
        assert database.execute(
            "SELECT sequence, payload FROM events ORDER BY rowid"
        ).fetchall() == [
            (0, BOARD),
            (0, TICK),
        ]


def test_interrupt(tmp_path: Path) -> None:
    """An unlimited recording exits cleanly on Ctrl-C."""
    with (
        journal(tmp_path / "test.db") as database,
        patch("bitflyer_market_data.feed.connect", side_effect=KeyboardInterrupt),
    ):
        record(database, None)
        assert database.execute("SELECT reason FROM sessions").fetchone() == ("interrupt",)


def test_storage_error(tmp_path: Path) -> None:
    """Disk write failures must halt capture."""
    with (
        journal(tmp_path / "test.db") as database,
        patch("bitflyer_market_data.feed.connect") as connect,
    ):
        connect.return_value.__enter__.return_value.recv.return_value = BOARD
        database.execute("DROP TABLE events")
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            record(database, 1)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"error":{}}',
        b'{"result": true, "id": "bad"}',
        b'{"method":"channelMessage","params":{"channel":"bad","message":{}}}',
    ],
)
def test_invalid_response(raw: bytes) -> None:
    """Unknown channels or failed subscriptions cannot silently corrupt the journal."""
    with patch("bitflyer_market_data.feed.connect") as connect:
        connect.return_value.__enter__.return_value.recv.return_value = raw
        with pytest.raises(ValueError, match="Unexpected"):
            next(stream("session"))


def test_subscription_timeout() -> None:
    """Even a partially active feed must confirm every subscription."""
    with (
        patch("bitflyer_market_data.feed.connect"),
        patch("bitflyer_market_data.feed.monotonic_ns", side_effect=[0, 31_000_000_000]),
        pytest.raises(TimeoutError),
    ):
        next(stream("session"))


def test_invalid_limit() -> None:
    """Reject invalid limits before accessing the network."""
    with patch("sys.argv", ["bitflyer-record", "--limit", "0"]), pytest.raises(SystemExit):
        main()


def test_stop_during_retry(tmp_path: Path) -> None:
    """An interrupt in backoff ends the loop with no new attempt."""
    with (
        journal(tmp_path / "data") as db,
        patch("bitflyer_market_data.feed.connect", side_effect=TimeoutError),
        patch("bitflyer_market_data.recorder.sleep", side_effect=KeyboardInterrupt),
    ):
        record(db, None)
        assert db.execute("SELECT reason FROM sessions").fetchall() == [("TimeoutError",)]
