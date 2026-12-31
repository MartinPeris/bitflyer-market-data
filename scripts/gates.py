"""Enforce non-regressing thresholds, including on the initial commit."""

import json
from dataclasses import dataclass
from pathlib import Path

FULL_COVERAGE = 100


@dataclass(frozen=True)
class Gates:
    """Minimum combined statement/branch coverage and maximum cyclomatic complexity."""

    coverage: int = 100
    complexity: int = 5

    def check(self, previous: "Gates") -> None:
        """Reject relaxed or impossible thresholds."""
        if not previous.coverage <= self.coverage <= FULL_COVERAGE:
            message = "Coverage floor cannot decrease or exceed 100"
            raise ValueError(message)
        if not 1 <= self.complexity <= previous.complexity:
            message = "Complexity ceiling cannot increase or fall below one"
            raise ValueError(message)


def read_gates(path: Path) -> Gates:
    """Read mandatory, integer-valued thresholds."""
    values = json.loads(path.read_text(encoding="utf-8"))
    if set(values) != {"coverage", "complexity"} or not all(
        type(value) is int for value in values.values()
    ):
        message = "Invalid quality policy"
        raise ValueError(message)
    return Gates(**values)
