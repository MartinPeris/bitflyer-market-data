# bitflyer-market-data

**Record a bitFlyer market once. Replay the same events as often as you need.**

A one-minute candle can tell you the price rose. Did buyers start trading more aggressively first, or did sell orders disappear from the book? To investigate, you need the sequence of events inside that minute.

This tool saves the public messages your computer receives from bitFlyer. You can watch them arrive, go back to a specific moment, or compare two algorithms on the same recording. **No bitFlyer account or API keys are required. The tool never places orders.**

![Four BTC/JPY feeds merge into one SQLite journal. At twice the replay speed, the six example messages keep their original order.](docs/capture.svg)

[MIT + NO CLAUDE (MITNC-1.0)](LICENSE) · **[Record your first 100 messages](#record-your-first-100-messages)** · [Run continuously](docs/recording.md) · [Explore the data](RESEARCH.md) · [Contribute](CONTRIBUTING.md)

## How it works

1. **Capture** · One WebSocket receives order book snapshots, changes to individual price levels, executed trades and ticker updates.
2. **Store** · Each message goes into a local SQLite database with its original contents, arrival time and sequence number. Other programs can read committed messages while recording continues.
3. **Replay** · Read events in arrival order at the original pace, faster, or one step at a time. The replay clock lets you compare runs even when they take different amounts of time.

| What would you like to find out? | Where to start |
| --- | --- |
| What did the best bid and ask look like before a price jump? | [Rebuild the order book](RESEARCH.md#rebuild-the-order-book) |
| How much BTC traded in each minute? | [Query trades and candles](RESEARCH.md#query-trades-and-candles) |
| Did buying pressure rise before the spread widened? | [Measure order flow](RESEARCH.md#measure-order-flow) |
| Can my software reproduce a decision I saw yesterday? | [Replay a recording](RESEARCH.md#replay-a-recording) |

## Choose a market

The walkthrough uses **BTC/JPY** by default. To try ETH/JPY instead, add
`--product ETH_JPY` after `recorder` in step 2 and choose a fresh demo filename
for all three commands. Each recording holds one market.

| Market | Supported bitFlyer product codes |
| --- | --- |
| JPY spot | `BTC_JPY`, `ETH_JPY`, `XRP_JPY`, `XLM_JPY`, `MONA_JPY`, `ELF_JPY` |
| BTC spot | `ETH_BTC`, `BCH_BTC` |
| Crypto CFD | `FX_BTC_JPY` |

[Run several markets at once](docs/recording.md#record-another-market) · [Check current exchange availability](https://api.bitflyer.com/v1/markets)

## Record your first 100 messages

Use **Git** and **Docker with Compose v2 or later**. You need an internet connection to download the project and reach bitFlyer. Docker includes Python and SQLite. If you prefer a local Python environment, [start here instead](docs/python.md).

### 1. Get the project

```bash
git clone https://github.com/MartinPeris/bitflyer-market-data.git
cd bitflyer-market-data
docker compose build recorder
```

Already cloned it? Run the build command from the repository root.

### 2. Record a small sample

```bash
docker compose run --rm -T recorder --database /data/demo.sqlite3 --limit 100
```

Look for `Starting BTC_JPY session` followed by a session ID. The recorder can be quiet while it works. **It stops automatically** after 100 market messages. A single message may contain several trades.

The container goes away when it finishes. Your recording stays in the Docker volume under `/data/demo.sqlite3`. Repeating the command adds another session to the same file.

### 3. Replay it on your computer

```bash
docker compose run --rm -T --entrypoint bitflyer-replay recorder /data/demo.sqlite3 > demo.jsonl
```

Open **`demo.jsonl`** in your editor. The file is in the repository folder on your computer. The first line marks the session start. Each following event includes the channel, its sequence number, elapsed time and the original message.

On a fresh recording with one connection, expect **101 lines**. The extra line is the session marker. You can repeat this step offline without connecting to bitFlyer again.

Here’s how one real 100-message sample broke down. Your mix will vary.

| Book updates | Ticker updates | Book snapshots | Trade messages |
| ---: | ---: | ---: | ---: |
| 78 | 20 | 2 | 0 |

Even with no trades, the sample captured changes to the best bid and ask. [Read the first two messages](RESEARCH.md#read-the-first-two-messages) to see what happened first.

### 4. Check what you captured

```bash
docker compose run --rm -T --entrypoint bitflyer-audit recorder /data/demo.sqlite3
```

| Result | What it means |
| --- | --- |
| `0 findings` | The audit found no local continuity problems. |
| `no_snapshot` | Messages arrived before the first full book. Keep them, but wait for a snapshot before using the book. |
| `reconnect` | A new session started. Rebuild the book from its next snapshot. |
| `missing_sequence` or `clock_regression` | Treat the affected interval as unreliable. [Inspect the recording](docs/recording.md#investigate-a-gap). |

> [!TIP]
> **Try this.** Run the replay command again with `--speed 1` after the database path and remove `> demo.jsonl`. Watch the same events arrive at their original pace. Press **Ctrl+C** to stop playback.

## Keep recording

```bash
docker compose up -d recorder
docker compose ps
```

This starts a background recorder using **`/data/BTC_JPY.sqlite3`**, separate from the demo. Allow time for the first health check. Stop it with `docker compose stop recorder`.

> [!IMPORTANT]
> Recordings grow until you stop capture or run out of disk space. Rotation splits files and archival creates compressed copies. Neither deletes originals. [Set up monitoring and backups](docs/recording.md#manage-disk-space) before leaving the recorder unattended.

## Guides

| Guide | Contents |
| --- | --- |
| [Recording and storage](docs/recording.md) | Docker, health checks, gaps, rotation, Parquet and backups |
| [Python setup](docs/python.md) | Local installation, a first recording and command reference |
| [Research and replay](RESEARCH.md) | Live subscriptions, historical queries, order books and indicators |
| [Contributing](CONTRIBUTING.md) | Quality gates, pre-commit checks and the restart exercise |

## License

This project is source-available under the [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE).
It excludes Anthropic and the other parties defined in Section 2. Redistribution
must preserve the required notices and restrictions. See the [original license
text](https://github.com/the-shop/mitnc/blob/main/versions/MITNC-1.0/LICENSE)
for the upstream version.
