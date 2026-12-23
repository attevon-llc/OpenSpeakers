"""`openspeakers.sh db reset|backup|restore`, run against a stand-in `docker` that only records.

The stand-in prints what a running stack would (running services, dump bytes) and answers every
other call with success, so nothing here reaches a container, an image or a volume.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

FAKE_DOCKER = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_LOG"
case "$*" in
    "compose ps --services --status running") printf '%s\n' $FAKE_RUNNING ;;
    *pg_dump*) printf 'PGDMP-bytes' ;;
    *pg_restore*|*psql*) cat > /dev/null; exit "${FAKE_RESTORE_STATUS:-0}" ;;
esac
exit 0
"""


class Stack:
    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        self.root.mkdir()
        shutil.copy2(ROOT / "openspeakers.sh", self.root)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        docker = bin_dir / "docker"
        docker.write_text(FAKE_DOCKER)
        docker.chmod(0o755)
        self.log = tmp_path / "docker.log"
        self.env = {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "HOME": str(tmp_path),
            "FAKE_LOG": str(self.log),
            "FAKE_RUNNING": "postgres redis backend worker-kokoro worker-f5 frontend",
        }

    def run(self, *args: str, answer: str = "", **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(self.root / "openspeakers.sh"), "db", *args],
            input=answer,
            capture_output=True,
            text=True,
            env={**self.env, **env},
            timeout=60,
            check=False,
        )

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


@pytest.fixture
def stack(tmp_path: Path) -> Stack:
    return Stack(tmp_path)


def _index(calls: list[str], needle: str) -> int:
    return next(i for i, call in enumerate(calls) if needle in call)


def test_reset_drops_the_database_inside_the_running_server(stack: Stack) -> None:
    result = stack.run("reset", answer="yes\n")
    assert result.returncode == 0, result.stdout + result.stderr
    calls = stack.calls()
    assert not any("volume rm" in c or c.startswith("compose rm") for c in calls), calls
    stop = _index(calls, "compose stop backend worker-kokoro worker-f5")
    drop = _index(calls, "dropdb --force")
    start = _index(calls, "compose up -d --wait backend")
    assert stop < drop < start
    assert not any(c.startswith("compose exec") and "backend" in c for c in calls[stop:start])
    assert calls[-1] == "compose up -d worker-kokoro worker-f5", "what ran before runs again"
    assert "Audio files" in result.stdout


def test_reset_answered_no_runs_nothing(stack: Stack) -> None:
    result = stack.run("reset", answer="no\n")
    assert result.returncode == 0
    assert stack.calls() == []


def test_backup_is_a_custom_format_dump(stack: Stack) -> None:
    result = stack.run("backup")
    assert result.returncode == 0, result.stdout + result.stderr
    (dump,) = (stack.root / "backups").glob("openspeakers_*.dump")
    assert dump.read_text() == "PGDMP-bytes"
    assert any("pg_dump -Fc" in c for c in stack.calls())


def test_restore_of_a_dump_stops_at_the_first_error(stack: Stack, tmp_path: Path) -> None:
    dump = tmp_path / "old.dump"
    dump.write_text("PGDMP")
    assert stack.run("restore", str(dump), answer="yes\n").returncode == 0
    calls = stack.calls()
    restore = calls[_index(calls, "pg_restore")]
    assert "--exit-on-error" in restore and "--no-owner" in restore and "--clean" in restore
    assert _index(calls, "compose stop") < _index(calls, "pg_restore")


def test_an_old_sql_backup_restores_with_on_error_stop(stack: Stack, tmp_path: Path) -> None:
    sql = tmp_path / "old.sql"
    sql.write_text("SELECT 1;")
    assert stack.run("restore", str(sql), answer="yes\n").returncode == 0
    assert any("psql -v ON_ERROR_STOP=1" in c for c in stack.calls())


def test_a_failed_restore_exits_non_zero_and_leaves_the_writers_stopped(
    stack: Stack, tmp_path: Path
) -> None:
    dump = tmp_path / "old.dump"
    dump.write_text("PGDMP")
    result = stack.run("restore", str(dump), answer="yes\n", FAKE_RESTORE_STATUS="1")
    assert result.returncode == 1
    assert "failed" in result.stdout
    assert not any("up -d --wait backend" in c for c in stack.calls())
