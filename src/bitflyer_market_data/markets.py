"""Map bitFlyer product codes to their four public channels."""

import argparse
import os
from pathlib import Path
from typing import NamedTuple

DEFAULT_PRODUCT = "BTC_JPY"
PRODUCTS = (
    DEFAULT_PRODUCT,
    "ETH_JPY",
    "XRP_JPY",
    "XLM_JPY",
    "MONA_JPY",
    "ELF_JPY",
    "ETH_BTC",
    "BCH_BTC",
    "FX_BTC_JPY",
)


class Channels(NamedTuple):
    """Exact subscription names for one product."""

    board: str
    board_snapshot: str
    executions: str
    ticker: str


def channels(product: str) -> Channels:
    """Validate the product before opening a connection or deriving a path."""
    if product not in PRODUCTS:
        message = f"Unsupported product {product!r}"
        raise ValueError(message)
    return Channels(*(f"lightning_{topic}_{product}" for topic in Channels._fields))


PRODUCT_BY_CHANNEL = {name: product for product in PRODUCTS for name in channels(product)}
BOARDS = frozenset(channels(product).board for product in PRODUCTS)
SNAPSHOTS = frozenset(channels(product).board_snapshot for product in PRODUCTS)
EXECUTIONS = frozenset(channels(product).executions for product in PRODUCTS)


def add_market_options(parser: argparse.ArgumentParser) -> None:
    """Share market selection between the recorder and its health probe."""
    parser.add_argument(
        "--product",
        choices=PRODUCTS,
        default=DEFAULT_PRODUCT,
        help="bitFlyer product code (default: %(default)s)",
    )
    parser.add_argument(
        "--database", type=Path, help="Override the product-specific journal path"
    )


def database_path(product: str, override: Path | None) -> Path:
    """Keep the local and container storage roots separate."""
    return override or Path(os.environ.get("BITFLYER_DATA_DIR", "data")) / f"{product}.sqlite3"
