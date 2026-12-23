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

from tests.checkout import REPO, in_checkout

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
        shutil.copy2(in_checkout(REPO / "openspeakers.sh"), self.root)
        shutil.copytree(in_checkout(REPO / "scripts" / "lib"), self.root / "scripts" / "lib")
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


def test_an_old_sql_backup_restores_into_an_empty_database(stack: Stack, tmp_path: Path) -> None:
    # 0.2.0 wrote plain dumps without DROP statements; the running backend has created every table.
    sql = tmp_path / "old.sql"
    sql.write_text("SELECT 1;")
    assert stack.run("restore", str(sql), answer="yes\n").returncode == 0
    calls = stack.calls()
    stop = _index(calls, "compose stop")
    drop = _index(calls, "dropdb --force")
    load = _index(calls, "psql -v ON_ERROR_STOP=1")
    assert stop < drop < load < _index(calls, "compose up -d --wait backend")


def test_a_failed_restore_exits_non_zero_and_leaves_the_writers_stopped(
    stack: Stack, tmp_path: Path
) -> None:
    dump = tmp_path / "old.dump"
    dump.write_text("PGDMP")
    result = stack.run("restore", str(dump), answer="yes\n", FAKE_RESTORE_STATUS="1")
    assert result.returncode == 1
    assert "failed" in result.stdout
    assert not any("up -d --wait backend" in c for c in stack.calls())


# -- scripts/db/upgrade-postgres-18.sh --------------------------------------------------------------

UPGRADE_DOCKER = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_LOG"
case "$*" in
    "compose config --format json") printf '{\n  "name": "%s",\n  "services": {}\n}\n' "$FAKE_PROJECT" ;;
    *"volume=postgres_data") [[ -z "$FAKE_OLD" ]] || echo "$FAKE_OLD" ;;
    *"volume=postgres18_data") [[ -z "$FAKE_NEW" ]] || echo "$FAKE_NEW" ;;
    *"test -e /new/18/docker/PG_VERSION") exit "${FAKE_NEW_HAS_CLUSTER:-1}" ;;
    "compose ps --services --status running") printf '%s\n' $FAKE_RUNNING ;;
    "compose ps -q --status running postgres") [[ -z "$FAKE_PG17_UP" ]] || echo pg17cid ;;
    *"postgres --version") echo "postgres (PostgreSQL) 17.12" ;;
    *pg_database_size*) echo 12345 ;;
    *pg_dump*) printf 'PGDMP' ;;
    exec*count*) printf 'tts_jobs 535\nvoice_profiles 45\n' ;;
    "compose exec -T postgres psql"*count*) printf '%b' "${FAKE_TARGET_COUNTS:-tts_jobs 535\nvoice_profiles 45\n}" ;;
    *pg_restore*) cat > /dev/null ;;
esac
exit 0
"""


class Upgrade:
    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        (self.root / "scripts").mkdir(parents=True)
        shutil.copytree(in_checkout(REPO / "scripts" / "db"), self.root / "scripts" / "db")
        shutil.copytree(in_checkout(REPO / "scripts" / "lib"), self.root / "scripts" / "lib")
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        for name, body in {"docker": UPGRADE_DOCKER, "sleep": "#!/bin/sh\nexit 0\n"}.items():
            (bin_dir / name).write_text(body)
            (bin_dir / name).chmod(0o755)
        self.log = tmp_path / "docker.log"
        self.env = {
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "HOME": str(tmp_path),
            "FAKE_LOG": str(self.log),
            "FAKE_PROJECT": "openspeakers",
            "FAKE_OLD": "openspeakers_postgres_data",
            "FAKE_NEW": "",
            "FAKE_RUNNING": "postgres redis backend worker-kokoro frontend",
            "FAKE_PG17_UP": "yes",
        }

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(self.root / "scripts" / "db" / "upgrade-postgres-18.sh"), *args],
            capture_output=True,
            text=True,
            env={**self.env, **env},
            timeout=60,
            check=False,
        )

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


@pytest.fixture
def upgrade(tmp_path: Path) -> Upgrade:
    return Upgrade(tmp_path)


def test_upgrade_finds_the_old_volume_by_label_and_never_removes_it(upgrade: Upgrade) -> None:
    result = upgrade.run()
    assert result.returncode == 0, result.stdout + result.stderr
    calls = upgrade.calls()
    assert any(
        "label=com.docker.compose.project=openspeakers" in c
        and "label=com.docker.compose.volume=postgres_data" in c
        for c in calls
    )
    assert not any("volume rm" in c for c in calls)
    assert "docker volume rm openspeakers_postgres_data" in result.stdout, "printed for the owner"
    (dump,) = (upgrade.root / "backups").glob("pg17-*.dump")
    assert dump.read_text() == "PGDMP"


def test_upgrade_stops_writers_dumps_restores_then_starts_the_backend(upgrade: Upgrade) -> None:
    assert upgrade.run().returncode == 0
    calls = upgrade.calls()
    stop = _index(calls, "compose stop backend worker-kokoro")
    dump = _index(calls, "exec pg17cid pg_dump -Fc")
    restore = _index(calls, "pg_restore")
    assert "--exit-on-error" in calls[restore] and "--no-owner" in calls[restore]
    backend = _index(calls, "compose up -d --wait backend")
    assert stop < dump < _index(calls, "compose up -d --wait postgres") < restore < backend
    assert calls[-1] == "compose up -d worker-kokoro"


def test_upgrade_with_17_stopped_dumps_from_a_temporary_container(upgrade: Upgrade) -> None:
    assert upgrade.run(FAKE_PG17_UP="").returncode == 0
    calls = upgrade.calls()
    run = calls[_index(calls, "run -d --rm --name openspeakers-pg17-upgrade")]
    assert "openspeakers_postgres_data:/var/lib/postgresql/data" in run and "-p " not in run
    assert any(c.startswith("exec openspeakers-pg17-upgrade pg_dump") for c in calls)


def test_upgrade_stops_when_the_row_counts_differ(upgrade: Upgrade) -> None:
    result = upgrade.run(FAKE_TARGET_COUNTS="tts_jobs 500\\nvoice_profiles 45\\n")
    assert result.returncode == 1
    assert "tts_jobs 535" in result.stderr and "tts_jobs 500" in result.stderr
    assert not any("up -d --wait backend" in c for c in upgrade.calls())


def test_upgrade_refuses_a_new_volume_that_holds_a_database(upgrade: Upgrade) -> None:
    result = upgrade.run(FAKE_NEW="openspeakers_postgres18_data", FAKE_NEW_HAS_CLUSTER="0")
    assert result.returncode == 1
    assert not any("stop" in c or "pg_dump" in c or "volume rm" in c for c in upgrade.calls())


def test_upgrade_without_an_old_volume_changes_nothing(upgrade: Upgrade) -> None:
    result = upgrade.run(FAKE_OLD="")
    assert result.returncode == 0
    assert "nothing to upgrade" in result.stdout
    writes = ("stop", "run ", "exec", "up ", "rm")
    assert not any(
        c.startswith(w) or c.startswith(f"compose {w}") for c in upgrade.calls() for w in writes
    )


def test_upgrade_if_needed_passes_an_install_already_upgraded(upgrade: Upgrade) -> None:
    # The installer runs it on every install; once both volumes exist it has nothing to do.
    result = upgrade.run(
        "--if-needed", FAKE_NEW="openspeakers_postgres18_data", FAKE_NEW_HAS_CLUSTER="0"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "already" in result.stdout
    assert not any("stop" in c or "pg_dump" in c or "volume rm" in c for c in upgrade.calls())


def test_upgrade_if_needed_still_upgrades_an_install_that_needs_it(upgrade: Upgrade) -> None:
    assert upgrade.run("--if-needed").returncode == 0
    assert any("pg_restore" in c for c in upgrade.calls())


def test_upgrade_refuses_an_unknown_option(upgrade: Upgrade) -> None:
    result = upgrade.run("--force")
    assert result.returncode == 2
    assert upgrade.calls() == []
