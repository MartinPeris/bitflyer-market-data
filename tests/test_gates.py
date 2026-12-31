"""Regression tests for the quality policy."""

from pathlib import Path

import pytest

from scripts.gates import Gates, read_gates


def test_tighten_and_hold() -> None:
    """Ratchets can tighten and remain steady."""
    strict = Gates(complexity=3)
    strict.check(Gates())
    strict.check(strict)


@pytest.mark.parametrize("policy", [Gates(99), Gates(101), Gates(100, 4), Gates(100, 0)])
def test_reject_regression(policy: Gates) -> None:
    """Reject rollbacks even within the original limits."""
    with pytest.raises(ValueError, match="cannot"):
        policy.check(Gates(complexity=3))


def test_policy_file(tmp_path: Path) -> None:
    """Require a complete policy with integer thresholds."""
    path = tmp_path / "policy.json"
    path.write_text('{"coverage": 100, "complexity": 5}', encoding="utf-8")
    assert read_gates(path) == Gates()
    for invalid in ("{}", '{"coverage": 100, "complexity": true}'):
        path.write_text(invalid, encoding="utf-8")
        with pytest.raises(ValueError, match="Invalid"):
            read_gates(path)
