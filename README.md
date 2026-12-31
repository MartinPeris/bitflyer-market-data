# bitflyer-market-data

Python 3.12 project for recording and replaying public bitFlyer market data.

## Record public BTC/JPY data

Install with Python 3.12 and SQLite 3.37 or later. No account or API keys are needed.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/bitflyer-record --database data/BTC_JPY.sqlite3 --limit 100
```

Omit `--limit` to run continuously. Stop with Ctrl-C. The limit counts market
messages across all connections, excluding acknowledgements. One executions
message may contain several trades. Use one writer per file. Data accumulates
across segments, so monitor free space. Use SQLite's backup API for live copies.

The recorder subscribes to the public board, board snapshot, executions and
ticker channels via [bitFlyer JSON-RPC](https://bf-lightning-api.readme.io/docs/endpoint-json-rpc).
A fresh session starts on every connection attempt. Network failures and idle
timeouts trigger retries with delays from 1 to 60 seconds. Protocol errors and
database failures halt recording. An unfinished session has a NULL end time.

Each row in `events` stores a full JSON message as a BLOB, including any
exchange timestamps. The wall clock and monotonic timestamps are sampled
in nanoseconds at application receive time, before parsing. They include
possible socket buffering while SQLite commits the preceding message.
SQLite uses WAL and FULL synchronization for each append.

Inspect counts and connection boundaries with this query.

```sql
SELECT s.session_id, s.started_ns, s.ended_ns, s.reason, e.channel, count(e.sequence)
FROM sessions AS s LEFT JOIN events AS e USING (session_id)
GROUP BY s.rowid, e.channel
ORDER BY s.rowid, e.channel;
```

For reconstruction, read sessions by session rowid and messages by ascending
sequence within each session. Start a new book at the first snapshot in each
session. Earlier deltas are retained for inspection and cannot seed a book.
Local sequence numbers record delivery order and cannot prove exchange-side
completeness. The replay engine and Parquet export are future work.

## Local setup

Use Python 3.12 with venv support and Bash. From the repository root run

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
git config --local core.hooksPath .githooks
bash scripts/quality.sh
```

Enable the hook once per clone. Stage changes before running checks. Both the hook and
GitHub Actions run the same script against a temporary export of the index. Unstaged
changes and ignored data stay outside the test tree.

## Quality policy

- Ruff checks formatting and all lint families. Conflicting docstring and formatting
  rules and copyright headers are excluded. Assertions are allowed in tests.
- mypy runs in strict mode across the package, Python tooling and tests.
- pytest treats warnings as errors. Coverage requires every statement and branch
  in the package and Python tooling. Tests and shell orchestration are outside that metric.
- Radon measures peak function and method complexity across source, tooling and tests.
  Ruff also enforces the ceiling. If the peak falls, lower the complexity value in
  `.quality.json` and stage it in the same commit. The script rejects a stale ceiling.
- The policy cannot relax against HEAD locally, the previous tip on pushes, or the
  target branch on pull requests. The initial limits also apply to new branches.
  Preserve these checks when editing tooling and review policy changes carefully.

Git hooks can be bypassed. Require the GitHub Actions quality check on the default
branch where the repository plan supports protected branches.

## Journal rotation

Use `--max-bytes` to change the default 1 GiB target. Before the next event the
writer checks allocated SQLite pages (excluding WAL and sidecars). A single
message can exceed the target. The base file comes first, then .00000001,
.00000002 and so on. Keep the entire series together. A sealed segment is
immutable. The same session ID and original start time carry across files,
and only the last fragment contains the end reason. Rotation does not reclaim disk space.

## Parquet export

Run `bitflyer-export data/BTC_JPY.sqlite3` on a sealed segment. Repeat for each
numbered segment. The command writes a sibling .parquet file (schema v1, Zstandard),
verifies every row including empty sessions and publishes via a same-filesystem
hard link. Reruns verify existing output. Keep originals for recovery.

## Continuity checks

Run `bitflyer-audit data/BTC_JPY.sqlite3 [--json]` on a series. Supply the
base with .parquet appended to check archives only. Exit 1 indicates local
sequence or monotonic clock faults. Missing files abort the scan. Reconnects,
unfinished sessions (including a live writer) and half-open sequence intervals
without a snapshot are warnings. Continuous local numbering cannot establish
whether the exchange delivered every update.

## Health checks

Run `bitflyer-health --database data/BTC_JPY.sqlite3` next to the running
recorder. The JSON snapshot samples successful writes once per second. Counts
and retries cover this process, reception times cover the latest connection.
Times are Unix nanoseconds. Exit zero means healthy. Defaults are 60 seconds
startup grace, 90 seconds stale time for board, snapshot and ticker, and
1 GiB minimum free. Tune with --grace, --stale, --min-free (bytes) and
--executions (seconds, disabled at zero). Stopped and retrying states fail immediately.

## Unattended capture

Run `docker compose up -d --build`, `docker compose ps` and
`docker compose logs -f recorder`. The non-root service owns /data on a
named volume. Health checks report failures. The restart policy handles exits.
To back up, stop writes with `docker compose stop recorder`, then run
`docker compose cp recorder:/data ./backup` to a fresh destination.
Use `docker compose start recorder` to resume or `docker compose down`
to remove containers while preserving the volume. Never use down -v on
a deployment with data you want to keep.

## Burst and restart exercise (Linux)

Run `BURST=5000 python -m pytest -qs tests/soak.py` separately from the
fast suite. It sends three bursts from a loopback WebSocket, disconnects
after the first and terminates the recorder with SIGTERM after the second
has committed. A fresh process resumes on the same directory. The test
compares every payload, audits the two expected transitions, and measures
append latency including rotation, worker peak RSS and directory size.

Local run with 512 padding bytes per message and 1 MiB segments

| Messages | Wall time including retries and startup | Rate | p95 append by process | Peak worker RSS | Disk |
| --- | --- | --- | --- | --- | --- |
| 15,000 | 29.04 s | 516.6/s | 2.658 / 2.649 ms | 101,076 KiB | 13,766,879 bytes |

No unexpected gaps. At the same average row size, 100 messages/s requires
about 7.9 GB/day before archives and headroom. Real snapshot sizes and
filesystem sync costs vary. This bounded run measures local recovery and
does not establish sustained production capacity or recover events sent
while offline. After a fault check free space, preserve all journal files
and sidecars, restart with the same base, then audit. Exclude incomplete
intervals from research and resume book use at the next valid snapshot.

## Ordered event stream

`bitflyer_market_data.reader.read(Path("data/BTC_JPY.sqlite3"), start_ns=0, end_ns=None)`
yields a SessionStart before the first matching MarketEvent per connection.
Empty attempts remain visible to the audit command. Bounds use UTC Unix
reception nanoseconds, inclusive start and exclusive end. A backwards wall
clock never reorders events. SQLite takes priority over matching archives.
Use a .parquet suffix for archive-only reads. Read a stable copy for reproducibility.

## Deterministic replay

Run `bitflyer-replay data/BTC_JPY.sqlite3` at maximum speed, add
`--speed 1` for real time, `--speed 10` for tenfold, or `--step` to press
Enter before each record. Use --start-ns and --end-ns for the same range
as the reader. JSON lines include session markers and event payloads as
original JSON text. The Python replay iterator accepts a Pace and VirtualClock.
Virtual time accumulates monotonic differences between selected events within
a session. The first event, reconnect downtime and negative deltas add zero.
Audit before replaying damaged sessions.

## Replay order book

```python
from pathlib import Path
from bitflyer_market_data.book import OrderBook
from bitflyer_market_data.reader import read
from bitflyer_market_data.replay import replay

book = OrderBook()
for elapsed_ns, item in replay(read(Path("data/BTC_JPY.sqlite3"))):
    book.update(item)
    depth = book.depth(5)
    if depth is not None:
        print(elapsed_ns, depth.best_bid, depth.best_ask)
```

Pass every channel to update. Depth is unavailable until a snapshot, including
mid-session starts, reconnects, sequence gaps and backwards monotonic clocks.
Snapshots replace all levels. Absolute quantities use Decimal. Zero size
deletes a level and auction price zero is excluded from visible depth.
