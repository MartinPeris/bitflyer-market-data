# bitflyer-market-data

Python 3.12 project for recording and replaying public bitFlyer market data.
The initial package defines raw market events. Recording and replay are still to come.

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
