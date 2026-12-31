"""Export historical or live observations as JSON Lines."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .features import observations
from .query import SECOND
from .reader import read
from .subscription import Subscription


def main() -> None:
    """Write Decimal values as strings and nanoseconds as integers."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("--window", type=int, default=5)
    parser.add_argument("--levels", type=int, default=5)
    parser.add_argument("--follow", action="store_true")
    args = parser.parse_args()
    events = Subscription(args.base).follow() if args.follow else read(args.base)
    for row in observations(events, window_ns=args.window * SECOND, levels=args.levels):
        sys.stdout.write(json.dumps(asdict(row), default=str) + "\n")
        sys.stdout.flush()
