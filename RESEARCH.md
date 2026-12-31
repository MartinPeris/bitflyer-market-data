# BTC/JPY data access

Run the examples in the recorder checkout after installing the local package
with `.venv/bin/python -m pip install -e .`. The CLI tools also ship in the
optional archive image. Build that image with `docker compose build archive`.
This does not replace the recorder container.

## Inspect a local recording

```python
from pathlib import Path
from itertools import islice
from bitflyer_market_data.query import MarketData, SECOND
from bitflyer_market_data.features import observations
from bitflyer_market_data.subscription import Subscription

base = Path("data/BTC_JPY.sqlite3")
view = MarketData(base, start_ns=0, end_ns=None)
print(view.volume())
print(list(islice(view.candles(60 * SECOND), 3)))
print(next(view.executions(), None))
print(next(observations(view.events()), None))
```

The view selects UTC receipt nanoseconds in [start_ns, end_ns). Executions
retain the original exchange timestamp. Each query streams the series anew.
Candles use capture order, including within a trade batch. They are aligned
to UTC, omit empty buckets and split at session changes. A range boundary
can leave a partial candle. Use `view.order_book_at(utc_ns, levels=5)` for
depth through that instant, including earlier history outside the view.
A snapshot must be present. Audit gaps before relying on historical quotes.
Use a stable copy for reproducible research and avoid long scans on an
active WAL database.

## Live consumption

`Subscription(base)` starts at the current SQLite tail. Call `.poll()` for a
bounded batch or iterate `.follow(interval=0.1)` for continuous reads. Supply
the original SQLite base path with all journal segments present. Each
consumer has its own in-memory cursor. Restarting a consumer skips downtime.
A poll releases the database before delivering results. Polling adds latency.
For the Compose volume, run the following command from this checkout.

```bash
docker compose run --rm -T --no-deps --entrypoint bitflyer-features archive \
  /data/BTC_JPY.sqlite3 --follow --window 5 --levels 5
```

Omit --follow to export historical observations. For a local copy use
`bitflyer-features data/BTC_JPY.sqlite3 --window 5 --levels 5`.
JSON Lines carry decimal strings and integer nanosecond timestamps.
Feed the output to WUAS as described in its RESEARCH.md.

Observations need a full trailing window, an initial snapshot and uncrossed
two-sided depth. Session changes, missing sequence numbers and reversed
monotonic timestamps reset the window. The trailing interval is (now - window,
now] in local monotonic time. Spread is ask minus bid in JPY. Imbalance is
(bid volume - ask volume) / total displayed volume over the requested levels.
Microprice weights each best price by the opposite queue size. Buy ratio
excludes unclassified trades. VWAP, total BTC and executions/second include
all trades. Missing ratios and VWAP are null. Buy-to-ask depth divides recent
buy volume by current visible ask volume. It is a proxy and cannot distinguish
cancellations or replenishment.

## Storage monitoring and archival

```bash
docker compose --profile archive up -d --no-deps archive
docker compose logs -f archive
docker compose stop archive
```

The service checks every five minutes and keeps the original SQLite files.
For one pass on a local series run `bitflyer-storage data/BTC_JPY.sqlite3`.
Use --every SECONDS for polling and --reserve BYTES for minimum free space
(default 1 GiB). Each cycle reports journal and archive bytes, remaining disk,
new exports, pending segments and low_space. A one-shot run exits 1 on low
space. Keep a separate free-space alert. Export requires estimated headroom
of twice the source file plus the reserve. Existing archives are skipped.
Use bitflyer-export to reverify them. No automatic deletion occurs and
keeping both formats increases disk use.
