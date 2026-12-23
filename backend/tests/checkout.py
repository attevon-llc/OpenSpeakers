"""The repository around backend/, for tests of what lives outside it (scripts, installer, compose).

A test that needs such a file takes its path through `in_checkout`. The unit tier runs from a checkout
(scripts/guards/tiers.toml); in a container only the development overlay has one, mounted at /repo with
/app/tests linked into it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def in_checkout(path: Path) -> Path:
    """`path`, or a failure that says where the test can run. Not a skip: the tier has the file."""
    if not path.exists():
        pytest.fail(
            f"{path} is missing: this test runs from a repository checkout or the development "
            "overlay (tier unit, scripts/guards/tiers.toml)"
        )
    return path
