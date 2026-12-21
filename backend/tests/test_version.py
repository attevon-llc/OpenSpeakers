"""One version everywhere."""

from __future__ import annotations

import tomllib
from pathlib import Path

from app import __version__
from app.main import app

ROOT = Path(__file__).resolve().parents[2]


def test_app_version_matches_the_project_files() -> None:
    assert app.version == __version__
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert pyproject["project"]["version"] == __version__
    assert (ROOT / "VERSION").read_text().strip().removeprefix("v") == __version__
