#!/usr/bin/env bash
# Run the same staged tree locally and in GitHub Actions.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
export PATH="$PWD/.venv/bin:$PATH"
export PYTHONNOUSERSITE=1
unset PYTHONPATH
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
mkdir "$scratch/tree"
git checkout-index --all --prefix="$scratch/tree/"
base=${QUALITY_BASE:-}
if [[ -z "$base" ]] && git rev-parse --verify HEAD >/dev/null 2>&1; then
    base=HEAD
fi
if [[ -n "$base" && ! "$base" =~ ^0+$ ]]; then
    git show "$base:.quality.json" > "$scratch/previous.json"
else
    cp "$scratch/tree/.quality.json" "$scratch/previous.json"
fi
cd "$scratch/tree"
python -c '
from pathlib import Path
from scripts.gates import Gates, read_gates
policy = read_gates(Path(".quality.json"))
policy.check(Gates())
policy.check(read_gates(Path("../previous.json")))
print(policy.coverage, policy.complexity)
' > ../limits
read -r coverage_floor complexity < ../limits
ruff format --check .
ruff check --no-fix --config "lint.mccabe.max-complexity=$complexity" .
mypy --strict src scripts tests
radon cc -j src scripts tests > ../metrics.json
python -c '
import json, sys
with open("../metrics.json") as report:
    files = json.load(report)
scores = [block["complexity"] for blocks in files.values() for block in blocks
          if block["type"] in ("function", "method")]
peak = max(scores)
print(f"Peak cyclomatic complexity: {peak}")
if peak != int(sys.argv[1]):
    sys.exit("Peak must match .quality.json. Tighten the ceiling or simplify the code.")
' "$complexity"
python -m coverage run --branch -m pytest -q
python -m coverage report --fail-under="$coverage_floor"
