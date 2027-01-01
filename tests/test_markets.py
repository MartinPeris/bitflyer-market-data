"""Market selection and journal isolation across the pipeline."""

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from bitflyer_market_data.archive import export
from bitflyer_market_data.audit import audit
from bitflyer_market_data.features import observations
from bitflyer_market_data.feed import stream
from bitflyer_market_data.health import Limits, Status, status_path
from bitflyer_market_data.journal import begin, finish
from bitflyer_market_data.markets import PRODUCTS, channels
from bitflyer_market_data.query import SECOND, MarketData
from bitflyer_market_data.recorder import main, record
from bitflyer_market_data.segments import Segments
from bitflyer_market_data.series import records

from .test_book import DELTA, SNAPSHOT
from .test_query import BATCH


@pytest.mark.parametrize("product", PRODUCTS)
def test_cli(tmp_path: Path, product: str) -> None:
    """Select all four channels and derive the product-specific status and journal."""
    names = channels(product)
    with (
        patch.dict("os.environ", {"BITFLYER_DATA_DIR": str(tmp_path)}),
        patch("sys.argv", ["record", "--product", product, "--limit", "1"]),
        patch("bitflyer_market_data.feed.connect") as connect,
    ):
        socket = connect.return_value.__enter__.return_value
        socket.recv.return_value = json.dumps(
            {"method": "channelMessage", "params": {"channel": names.ticker, "message": {}}}
        ).encode()
        main()
    assert [
        json.loads(call.args[0])["params"]["channel"] for call in socket.send.call_args_list
    ] == list(names)
    _verify_status(tmp_path / f"{product}.sqlite3", product)


def _verify_status(base: Path, product: str) -> None:
    status = Status(**json.loads(status_path(base).read_text(encoding="utf8")))
    assert status.product == product
    assert next(records(base)).channel == channels(product).ticker
    status.state = "connected"
    status.received = dict.fromkeys(channels(product), status.started)
    assert not Limits(grace=0).warnings(status, status.started)


def test_reject_foreign_channel() -> None:
    """An FX channel must not be treated as a spot message with a shared suffix."""
    with patch("bitflyer_market_data.feed.connect") as connect:
        socket = connect.return_value.__enter__.return_value
        socket.recv.return_value = (
            b'{"method":"channelMessage","params":'
            b'{"channel":"lightning_board_FX_BTC_JPY","message":{}}}'
        )
        with pytest.raises(ValueError, match="Unexpected"):
            next(stream("spot", "BTC_JPY"))


def test_reject_unknown() -> None:
    """Avoid connecting to an invalid market."""
    with pytest.raises(ValueError, match="Unsupported"):
        next(stream("s", "INVALID"))


def test_rotated_mismatch(tmp_path: Path) -> None:
    """Prevent accidental reuse even if a new segment is still empty."""
    base = tmp_path / "custom"
    with Segments(base, 1) as files:
        files.write(replace(SNAPSHOT, session_id=begin(files.db)))
        files.db.execute("CREATE TABLE sealed(version INTEGER)")
    with Segments(base, 1) as resumed, pytest.raises(ValueError, match="cannot append ETH_JPY"):
        record(resumed.db, 1, resumed, product="ETH_JPY")


@pytest.mark.parametrize("product", ["ETH_JPY", "ETH_BTC", "FX_BTC_JPY"])
def test_other_markets(tmp_path: Path, product: str) -> None:
    """Recognize trades, snapshots and deltas in both reader formats."""
    base = tmp_path / product
    with Segments(base, 1024**3) as files:
        session = begin(files.db)
        for item in [SNAPSHOT, BATCH, replace(DELTA, sequence=2, monotonic_ns=2 * SECOND)]:
            files.write(
                replace(
                    item, session_id=session, channel=item.channel.replace("BTC_JPY", product)
                )
            )
        finish(files.db, session, "limit")
        files.db.execute("CREATE TABLE sealed(version INTEGER)")
    for path in [base, export(base)]:
        _verify_data(path, product)


def _verify_data(path: Path, product: str) -> None:
    assert not list(audit(records(path)))
    market = MarketData(path)
    assert market.volume() == Decimal("0.4")
    first, last = observations(market.events(), window_ns=SECOND)
    assert first.product == product
    assert last.ask == Decimal(101)
