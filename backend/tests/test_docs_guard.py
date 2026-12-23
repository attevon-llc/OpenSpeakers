"""The docs-vs-code guard, as this repo configures it, refuses a setting no code reads."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

GUARDS = Path(__file__).resolve().parents[2] / "scripts" / "guards"


def _check(repo: Path, readme: str) -> subprocess.CompletedProcess[str]:
    (repo / "README.md").write_text(readme)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    return subprocess.run(
        [sys.executable, "-B", "scripts/guards/check_docs_vs_code.py"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    if not GUARDS.is_dir():
        pytest.fail(f"{GUARDS} is missing: run the unit tier from a repository checkout")
    shutil.copytree(GUARDS, tmp_path / "scripts" / "guards")
    (tmp_path / "config.py").write_text("MODEL_STORE_DIR = ALLOWED_GPUS = API_TOKEN = ''\n")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


@pytest.mark.parametrize(
    "prefix", ["OPENAI_", "ASR_", "WHISPER_", "MODEL_", "MAX_", "API_", "ALLOWED_"]
)
def test_a_documented_setting_that_nothing_reads_fails(repo: Path, prefix: str) -> None:
    result = _check(repo, f"Set `{prefix}FAKE_KNOB`.\n")
    assert result.returncode == 1, result.stderr
    assert f"{prefix}FAKE_KNOB is read by no code" in result.stderr


def test_a_setting_the_code_reads_passes(repo: Path) -> None:
    result = _check(repo, "Set `MODEL_STORE_DIR`, `ALLOWED_GPUS` and `API_TOKEN`.\n")
    assert result.returncode == 0, result.stderr
