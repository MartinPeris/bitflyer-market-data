[Home](README.md) / **Research and replay** · [Python setup](docs/python.md) · [Operations](docs/recording.md)

# Explore a recording

Start with a small question. **Which message arrived first, and how long did the next one take?** You can answer it with the `demo.jsonl` file from the [Docker walkthrough](README.md#record-your-first-100-messages). No database tools are required.

Examples below use BTC/JPY. Readers infer the market from recorded channel names, including in older journals. Feature JSON includes a `product` field. Keep one market per analysis. Prices and spreads use the quote currency, quantities use the base asset. For example, ETH/BTC spreads are in BTC and volume is in ETH. The CFD feed is distinct from BTC/JPY spot.

## Read the first two messages

Use Python 3 in the folder containing `demo.jsonl`. This example uses only the standard library. For the local Python walkthrough, change the filename to `data/demo.jsonl`.

```python
import json
from itertools import islice

with open("demo.jsonl", encoding="utf-8") as stream:
    records = map(json.loads, stream)
    messages = (row for row in records if "channel" in row)
    for row in islice(messages, 2):
        print(row["sequence"], row["channel"], row["elapsed_ns"] / 1_000_000, "ms")
```

One example recording began like this. The messages and times in yours will differ.

```text
0 lightning_ticker_BTC_JPY 0.0 ms
1 lightning_board_BTC_JPY 3.122328 ms
```

The ticker arrived first. A book update arrived about 3.1 ms later. That update describes a change to the book. You still need a full snapshot to know which other orders were present.

## Replay a recording

The remaining local examples use an [activated Python environment](docs/python.md) and `data/demo.sqlite3`. For Docker users, [copy the demo](docs/recording.md#back-up-a-recording) and substitute `demo-backup/demo.sqlite3`.

| Playback | Command |
| --- | --- |
| As fast as possible | `bitflyer-replay data/demo.sqlite3 > data/demo.jsonl` |
| Original pace | `bitflyer-replay data/demo.sqlite3 --speed 1` |
| Ten times faster | `bitflyer-replay data/demo.sqlite3 --speed 10` |
| Enter advances one record | `bitflyer-replay data/demo.sqlite3 --step` |

Playback speed changes waiting time. The same selection always yields the same order and virtual timestamps. The Python `replay` iterator accepts a `Pace` and a `VirtualClock` for controlled experiments.

### Which clock should I use?

| Field | Meaning | Use it for |
| --- | --- | --- |
| `session_id` + `sequence` | Connection attempt and local message number starting at zero | Identifying an event |
| `received_ns` | UTC Unix nanoseconds at application receipt | Selecting a time range |
| `monotonic_ns` | Local monotonic reading at receipt | Measuring intervals within one connection |
| `elapsed_ns` | Virtual time since the start of replay | Comparing algorithm runs |
| `exec_date` | Exchange timestamp inside a trade | Studying exchange-reported execution times |

The recorder samples both local clocks before parsing. Buffering and disk writes can delay receipt. Virtual time accumulates nonnegative monotonic deltas between selected messages within each connection. A session’s first event adds zero. Replay skips reconnect downtime.

A replay session begins with a marker containing `session_id` and `started_ns`. Each market record carries `payload` as the original JSON text. Use `json.loads(row["payload"])["params"]["message"]` to unpack it.

Use `--start-ns` and `--end-ns` for UTC receipt time filters. The start is inclusive and the end exclusive. Wall-clock adjustments never reorder events. Readers prefer SQLite when both formats exist. Append `.parquet` to the original base name for archive-only reads.

## Query trades and candles

One executions message can hold multiple trades. This example counts traded BTC, prints the first trade and shows up to three one-minute candles.

```python
from itertools import islice
from pathlib import Path
from bitflyer_market_data.query import MarketData, SECOND

market = MarketData(Path("data/demo.sqlite3"))
print("BTC traded", market.volume())
print("First trade", next(market.executions(), None))
for candle in islice(market.candles(60 * SECOND), 3):
    print(candle.start_ns, candle.opened, candle.close, candle.volume)
```

**No trades yet?** A short sample can contain only quotes and book updates. Record a longer session or try the book example below. The tool leaves empty candle intervals blank.

`MarketData(base, start_ns=0, end_ns=None)` uses the same receipt-time bounds as replay. Each query scans the series anew. Candles use UTC receipt time and capture order within each batch. Session boundaries split candles. Range edges can produce partial candles. Each trade retains its exchange timestamp in `exchange_time`.

## Rebuild the order book

Pass **every channel** to the book. Skipping ticker or execution messages creates apparent sequence gaps. This example stops at the first two-sided book and prints the best prices and available BTC at each price.

```python
from pathlib import Path
from bitflyer_market_data.book import OrderBook
from bitflyer_market_data.reader import read
from bitflyer_market_data.replay import replay

book = OrderBook()
for elapsed_ns, item in replay(read(Path("data/demo.sqlite3"))):
    book.update(item)
    depth = book.depth(5)
    if depth and depth.best_bid and depth.best_ask:
        print(elapsed_ns, depth.best_bid, depth.best_ask)
        break
else:
    print("Record a longer sample to capture a two-sided snapshot.")
```

A snapshot replaces both sides. Updates set absolute quantities, zero size removes a level, and auction price zero is excluded. Depth becomes unavailable after a gap, reconnect or backwards monotonic clock until a new snapshot arrives.

For a point-in-time query, `market.order_book_at(utc_ns, levels=5)` reads earlier history through that instant, independently of the view bounds. A range-limited replay instead starts with an empty book.

## Measure order flow

```bash
bitflyer-features data/demo.sqlite3 --window 5 --levels 5 > data/features.jsonl
```

Each line contains a two-sided quote and indicators computed from messages received so far. Decimal values are strings to retain precision. Timestamps are integers. The first observation requires a full trailing window and a valid book with bid below ask. A new session, sequence gap or monotonic clock regression restarts the window.

| Indicator | Interpretation |
| --- | --- |
| `spread` | Best ask minus best bid, in JPY |
| `imbalance` | Bid BTC minus ask BTC, divided by their sum over the chosen levels |
| `microprice` | A weighted average of the two best prices, each weighted by the opposite side’s size |
| `buy_ratio` | Buyer-initiated volume divided by classified buy and sell volume |
| `vwap` | Sum of price times size divided by traded BTC |
| `volume` · `trades_per_second` | All executed BTC and average execution count per second |
| `buy_to_ask_depth` | Trailing buy volume divided by current ask depth. Cancellations and replenishment can change the denominator. |

The trailing window excludes its lower boundary and includes the current message. Unclassified trades count toward volume and VWAP. An undefined ratio or VWAP is `null`. An empty output file can mean the recording ended before the window filled.

For Python consumers pass `market.events()` to `bitflyer_market_data.features.observations`. For offline studies, save a finite feature file. This example reads the first observation and reports the spread in the market’s quote currency.

```python
import json

with open("data/features.jsonl", encoding="utf-8") as stream:
    first = next(map(json.loads, stream), None)
    if first is None:
        print("Record a longer sample to fill the observation window.")
    else:
        print(first["product"], "spread", first["spread"])
```

## Follow a running recorder

From the repository root, run this against the continuous Docker service. Press **Ctrl+C** to stop the reader. The writer stays online.

```bash
docker compose run --rm -T --no-deps --entrypoint bitflyer-features recorder /data/BTC_JPY.sqlite3 --follow --window 5 --levels 5
```

For a local Python recorder, the equivalent is `bitflyer-features data/BTC_JPY.sqlite3 --follow`. Leave off `--follow` to process historical messages.

Each Python `Subscription(base)` begins after the newest committed SQLite message. Use `.poll()` for one bounded batch or `.follow(interval=0.1)` for continuous reads. Polling adds latency. Consumers release the database between batches and follow rotation independently. Restarting a consumer skips messages from its downtime. For reproducible analysis use a [stable copy](docs/recording.md#back-up-a-recording).

<details>
<summary><strong>SQLite reference · count messages by session and channel</strong></summary>

Run this query against one segment. A failed connection with no messages appears with a count of zero. Sessions spanning multiple files share an ID.

```sql
SELECT s.session_id, s.started_ns, s.ended_ns, s.reason,
       e.channel, count(e.sequence) AS messages
FROM sessions AS s LEFT JOIN events AS e USING (session_id)
GROUP BY s.rowid, e.channel
ORDER BY s.rowid, e.channel;
```

The writer uses write-ahead logging and FULL synchronization. Each event commits the raw JSON bytes in `events.payload`. The reader walks segments in numeric order, then sessions and messages in insertion order. It emits a session marker before each session’s first selected message. Empty attempts remain visible to the audit tool.

</details>
