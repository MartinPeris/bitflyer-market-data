[Home](../README.md) / **Recording and storage** · [Python setup](python.md) · [Research](../RESEARCH.md)

# Run a recorder you can trust

Use the commands below from the repository root. Docker Compose stores the recording in the `recordings` volume at `/data/BTC_JPY.sqlite3`. Keep one writer per journal. Start as many read-only consumers as you need.

## Run continuously

```bash
docker compose up -d --build recorder
docker compose ps
docker compose logs --tail 20 -f recorder
```

The recorder connects to the [public bitFlyer WebSocket](https://bf-lightning-api.readme.io/docs/endpoint-json-rpc) and starts a session. It logs session starts and retries. **Ctrl+C** ends the log view while capture continues.

| Task | Command |
| --- | --- |
| View the current connection and counters | `docker compose exec recorder bitflyer-health --database /data/BTC_JPY.sqlite3` |
| Stop writing and keep the data | `docker compose stop recorder` |
| Resume after a stop | `docker compose start recorder` |
| Remove the containers but keep the volume | `docker compose down` |

> [!WARNING]
> `docker compose down -v` removes the named volume and its recordings. Keep a separate backup. Use the same Compose project name on restart to reconnect to the same volume.

### Know when capture is working

Run the health command twice a few seconds apart. Look for `state` set to `connected`, a rising `written` timestamp and increasing `counts`. An empty `warnings` list during startup can simply mean the grace period is still active.

| Health field | How to read it |
| --- | --- |
| `started`, `written` | Process start and sampled last successful write in Unix nanoseconds |
| `counts`, `retries` | Messages per channel and retries since the process started |
| `received` | Last observed receipt time per channel in the current connection |
| `free_bytes`, `warnings` | Available space and conditions that need attention |

The health command returns zero when healthy. It samples active writes about once a second. Retrying and stopped states fail immediately. The default checks allow 60 seconds to start (`--grace`), flag stale board, snapshot and ticker channels after 90 seconds (`--stale`), and require 1 GiB free (`--min-free` in bytes). Executions may go quiet. Set `--executions` in seconds to check them too.

Compose checks health every 30 seconds. An unhealthy status alone does not restart a container. The `unless-stopped` policy restarts the service after it exits unless you stopped it manually.

## Record another market

Use a **different Compose project name per market**. This example starts ETH/JPY alongside the default BTC/JPY project. Each has a separate volume, recording process and health check.

```bash
BITFLYER_PRODUCT=ETH_JPY docker compose -p eth-jpy up -d --build recorder
docker compose -p eth-jpy ps
docker compose -p eth-jpy exec recorder bitflyer-health --product ETH_JPY
```

To archive the ETH/JPY series and then check its logs, use the same project name and product code.

```bash
BITFLYER_PRODUCT=ETH_JPY docker compose -p eth-jpy --profile archive up -d --build --no-deps archive
docker compose -p eth-jpy logs --tail 5 archive
```

Repeat the environment setting on every `up` for this project. Changing the product in an existing project replaces its service. To stop only the ETH/JPY project, use `docker compose -p eth-jpy --profile archive down`. Its volume persists.

The examples elsewhere use the default project. For a different market, add its `-p` option and substitute the matching filename, such as `/data/ETH_JPY.sqlite3`. One-off `docker compose run` arguments replace the service command. Pass `--product` explicitly when recording a sample.

## Investigate a gap

```bash
docker compose exec recorder bitflyer-audit /data/BTC_JPY.sqlite3 --json
```

The audit reads the series from the beginning. For a large or rapidly changing journal, audit a [stable copy](#back-up-a-recording). A zero exit status allows warnings. Exit 1 can indicate a confirmed fault. If the command itself fails, check the path and file permissions first.

| Finding | What happened | What to do |
| --- | --- | --- |
| `no_snapshot` | No usable starting book for the reported sequence interval | Skip book analysis from `start` up to but excluding `end`. |
| `reconnect` | A new connection attempt began, including after a manual restart | Reset rolling calculations. Wait for a new snapshot. |
| `unfinished` | The last session fragment has no end time | Expected for an active writer. On a stopped copy, check logs for interruptions. |
| `missing_sequence` or `duplicate_or_reordered` | Local sequence numbers jumped or repeated | Verify segment order and compare against backups. |
| `clock_regression` | Monotonic time moved backwards within a session | Exclude the affected interval from timing studies. |

Each connection attempt gets a new session ID. Network disconnects and idle timeouts trigger retries with delays from 1 to 60 seconds. After a failure, preserve the SQLite files and their sidecars, check disk space, restart against the same base path and audit. Local numbering cannot prove that the exchange delivered every update. Messages missed while offline cannot be recovered by replay.

## Manage disk space

When the current journal reaches its target, the next message starts a new segment. A rotation keeps the active session ID, original start time and next sequence number. Only the final fragment has the end reason.

```text
/data/
├── BTC_JPY.sqlite3                first segment
├── BTC_JPY.sqlite3.parquet        verified copy of the first segment
├── BTC_JPY.sqlite3.00000001       next segment
├── BTC_JPY.sqlite3.00000002       newest segment in this example
└── BTC_JPY.sqlite3.health.json     current process status
```

The default target is **1 GiB**. `bitflyer-record --max-bytes N` changes it. The recorder checks allocated SQLite pages before each append. A large event can push the segment over target. Sidecars such as `-wal` and `-shm` use additional space.

### Archive sealed segments

A **sealed** segment has finished rotating. Stopping the recorder does not seal the latest file. A fresh installation can run for some time before it produces its first archive.

```bash
docker compose --profile archive up -d --build --no-deps archive
docker compose logs --tail 5 archive
```

The optional service checks every five minutes and writes Zstandard-compressed Parquet alongside the SQLite files. Start the recorder first so a database exists. To pause archiving, run `docker compose --profile archive stop archive`.

For [local Python installations](python.md), use `bitflyer-storage data/BTC_JPY.sqlite3` for one pass. The JSON report lists SQLite and archive bytes, free space, newly exported files, pending files and `low_space`. A one-shot check exits 1 on low space. Set `--every` in seconds for polling and `--reserve` in bytes for the free-space reserve (default 1 GiB). Export requires estimated headroom of twice the source size plus that reserve.

Each new archive uses schema v1. The exporter compares every row, including empty sessions, before publishing with a same-filesystem hard link. Automatic passes skip existing copies. Run `bitflyer-export data/BTC_JPY.sqlite3` on a sealed segment to create or reverify its archive.

**Keep the original series together.** The archive service does not remove originals. Plan for both formats and separate disk alerts.

## Back up a recording

For a simple, consistent copy, stop the archive service if enabled, then briefly pause capture. Use a fresh destination. The recorder misses messages during this pause.

```bash
docker compose stop recorder
docker compose cp recorder:/data ./backup
docker compose start recorder
```

Restart the archive service if you stopped it. The local copy contains `backup/BTC_JPY.sqlite3` and its related files. For the [first recording](../README.md#record-your-first-100-messages), look for `backup/demo.sqlite3`. If you only ran the one-off demo, use the command below instead of the stop/copy/start sequence.

```bash
docker compose create --no-recreate recorder
docker compose cp recorder:/data ./demo-backup
```

The demo copy is now at `demo-backup/demo.sqlite3`. For an active database use SQLite’s online backup API. Copying only a live database file can omit committed rows still in the write-ahead log.
