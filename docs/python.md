[Home](../README.md) / **Python setup** · [Research and replay](../RESEARCH.md) · [Operations](recording.md)

# Record with Python

Use this path if you want local files or plan to work in a Python notebook. The examples use a POSIX shell, Python 3.12 with `venv` and SQLite 3.37 or newer. No separate database server is required.

## Install once

```bash
git clone https://github.com/MartinPeris/bitflyer-market-data.git
cd bitflyer-market-data
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -c 'import sqlite3; print(sqlite3.sqlite_version)'
bitflyer-record --help
```

If you already have a checkout, start at the third command from the repository root. In each new terminal, activate the environment again with `source .venv/bin/activate`.

## Make a recording you can inspect

```bash
bitflyer-record --database data/demo.sqlite3 --limit 100
bitflyer-audit data/demo.sqlite3
bitflyer-replay data/demo.sqlite3 > data/demo.jsonl
```

The recorder creates the `data` directory. Open `data/demo.jsonl` to see the session marker and individual messages. A `no_snapshot` warning is common at the beginning. The [research examples](../RESEARCH.md) use this sample.

For continuous recording run `bitflyer-record`. It writes to `data/BTC_JPY.sqlite3` until **Ctrl+C**. Check progress in another activated terminal with `bitflyer-health`.

> [!NOTE]
> Local commands use the current working directory. Docker uses a named volume mounted at `/data`. A host file named `data/demo.sqlite3` and a container file named `/data/demo.sqlite3` are separate recordings. [Copy a Docker recording to your computer](recording.md#back-up-a-recording).

## Record another market

Run one process per product. To capture 100 ETH/JPY messages in a separate journal, run

```bash
bitflyer-record --product ETH_JPY --limit 100
bitflyer-audit data/ETH_JPY.sqlite3
bitflyer-replay data/ETH_JPY.sqlite3 > data/ETH_JPY.jsonl
```

Omit the limit for continuous recording. While it runs, check `bitflyer-health --product ETH_JPY` in another terminal. Both commands default to BTC_JPY and use `data/<product>.sqlite3`. Override the directory with `BITFLYER_DATA_DIR` or use `--database` to choose an explicit path. The recorder refuses to append to a journal containing another product. See [supported codes](../README.md#choose-a-market).

## Command reference

Append `--help` to any command to see its options. The examples assume the environment is active.

| Command | What it does | Input |
| --- | --- | --- |
| `bitflyer-record` | Capture public market messages | `--database PATH`, optional `--limit N` |
| `bitflyer-health` | Check the live writer and free space | `--database PATH` |
| `bitflyer-audit` | Find gaps and incomplete book intervals | Base path, optional `--json` |
| `bitflyer-replay` | Emit session markers and raw events as JSON Lines | Base path, optional `--speed N` or `--step` |
| `bitflyer-features` | Compute quote and order flow indicators | Base path, optional `--follow` |
| `bitflyer-export` | Verify and publish one Parquet archive | One sealed SQLite file |
| `bitflyer-storage` | Archive pending segments and report space | SQLite base path, optional `--every SECONDS` |

**Base path** means the original unnumbered file. Readers discover its numbered segments automatically. For example, pass `data/BTC_JPY.sqlite3` even if the latest file ends in `.00000004`.

## Common setup problems

| Symptom | Check |
| --- | --- |
| `No module named venv` or `ensurepip is not available` | Install your operating system’s venv support for Python 3.12, then recreate the environment. |
| `bitflyer-record: command not found` | Activate the environment. Run `python -m pip install -e .` from the repository root. |
| SQLite rejects `STRICT` | Check the SQLite version linked to Python with the command above. Use the [Docker setup](../README.md#record-your-first-100-messages) if the version is older than 3.37. |
| The recorder keeps retrying | Check internet access and outbound WebSocket connectivity to `ws.lightstream.bitflyer.com` on port 443. |
