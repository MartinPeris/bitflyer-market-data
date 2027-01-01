[Home](README.md) / **Contributing** · [Python setup](docs/python.md) · [Research](RESEARCH.md)

# Contributing

Use Python 3.12 with venv support, Git and Bash. Run these commands from the repository root. If you already have an environment from the [Python guide](docs/python.md), skip the first line.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip install -e .
git config --local core.hooksPath .githooks
bash scripts/quality.sh
```

The hook setting is local to this clone. The pre-commit hook and [GitHub Actions](.github/workflows/quality.yml) run the same [quality script](scripts/quality.sh).

## Before opening a pull request

1. Use `python -m pytest -q` to exercise your working tree. Update the relevant guide when a command or behavior changes.
2. Stage the files you intend to commit. Check the selection with `git diff --cached --stat`.
3. Run `bash scripts/quality.sh`. The script exports **only the staged files** to a temporary directory. Unstaged fixes and ignored recordings do not participate.

| Check | Requirement |
| --- | --- |
| Ruff | Formatting and lint checks. See [the configuration](pyproject.toml) for exceptions. |
| mypy | Strict type checking of source, Python tooling and tests |
| pytest | All tests pass, warnings treated as errors |
| Coverage | 100% of statements and branches in the package and Python tooling. Tests and shell orchestration are outside this metric. |
| Radon and Ruff | Keep peak function and method complexity within [the policy](.quality.json), including tests. |

When peak complexity falls, lower the ceiling in `.quality.json` and stage it with the change. A stale ceiling fails the check. Coverage cannot decrease. The policy compares thresholds against HEAD locally, the prior branch tip on pushes and the target branch on pull requests. The original limits still apply to new branches.

Git hooks can be bypassed. Require the quality check on the default branch where branch protection is available.

## Exercise disconnects and restarts on Linux

```bash
BURST=5000 python -m pytest -qs tests/soak.py
```

This opt-in test uses a loopback WebSocket and a temporary directory. It sends three bursts, disconnects after the first, and terminates the recorder with SIGTERM after the second commits. A new process resumes on the same volume. The test checks every payload and audits the two expected transitions.

### Example measurement

A local run used 512 padding bytes per message and 1 MiB segments. No unexpected gaps were observed.

| Measurement | Result |
| --- | ---: |
| Messages | 15,000 |
| Wall time including retries and startup | 29.04 s |
| End-to-end rate | 516.6 messages/s |
| 95th percentile append latency by process | 2.658 ms and 2.649 ms |
| Peak worker memory | 101,076 KiB |
| Directory size | 13,766,879 bytes |

At that average row size, 100 messages per second would use about 7.9 GB/day before archives and headroom. Snapshot sizes and filesystem sync costs vary. Measure your own workload before sizing storage. See [recovery and backups](docs/recording.md#investigate-a-gap) for production incidents.
