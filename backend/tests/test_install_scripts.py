"""The installer, the management script and the compose files, run against stand-in commands.

`docker` on PATH is a stand-in that records every call and forwards only `compose ... config`, which
renders the files and touches no container, image or volume. `curl`, `nvidia-smi`, `sudo`,
`systemctl`, `sleep` and `groups` are stand-ins too, so nothing here reaches the host.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tarfile
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
COPIED = (
    "setup-openspeakers.sh",
    "openspeakers.sh",
    ".env.example",
    "docker-compose.yml",
    "docker-compose.gpu.yml",
    "docker-compose.override.yml",
    "docker-compose.prod.yml",
    "docker-compose.offline.yml",
    "docker-compose.multigpu.yml",
    "docker-compose.openwebui.yml",
    "scripts",
    "configs",
)

FAKES = {
    "docker": r"""
printf '%s\n' "$*" >> "$FAKE_LOG"
case "$1" in
    compose)
        for arg in "${@:2}"; do
            case "$arg" in
                config) exec "$REAL_DOCKER" "$@" ;;
                exec) exit "${FAKE_EXEC_STATUS:-0}" ;;
                version) exit 0 ;;
            esac
        done
        ;;
    info)
        [[ "${FAKE_INFO_STATUS:-0}" == 0 ]] || exit 1
        if [[ "$*" == *--format* ]]; then
            echo "$FAKE_RUNTIMES"
        else
            echo "Runtimes: $FAKE_RUNTIMES"
        fi
        ;;
    --version) echo "Docker version 29.0.0, build fake" ;;
esac
exit 0
""",
    "curl": r"""
dest=""
url=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        -o) dest="$2"; shift ;;
        http*) url="$1" ;;
    esac
    shift
done
if [[ "$url" == *.tar.gz ]]; then
    cp "$FAKE_ARCHIVE" "$dest"
fi
""",
    "nvidia-smi": r"""
[[ "${FAKE_NVIDIA_SMI:-0}" == 0 ]] || exit 1
echo "Fake GPU, 8192, 999.0"
""",
    "sudo": 'printf "sudo %s\\n" "$*" >> "$FAKE_LOG"\n',
    "systemctl": "exit 0\n",
    "sleep": "exit 0\n",
    "groups": 'echo "${FAKE_GROUPS:-user docker}"\n',
}

WITH_NVIDIA = '{"nvidia":{"path":"nvidia-container-runtime"},"runc":{"path":"runc"}}'
WITHOUT_NVIDIA = '{"runc":{"path":"runc"}}'


@pytest.fixture(autouse=True)
def _repository_checkout() -> None:
    if not (ROOT / "setup-openspeakers.sh").is_file():
        pytest.fail(
            f"{ROOT}/setup-openspeakers.sh is missing: these tests run from a repository checkout "
            "(tier unit, scripts/guards/tiers.toml)"
        )


class Sandbox:
    """A copy of the install files, and the stand-in commands on PATH."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.repo = base / "repo"
        self.log = base / "docker.log"
        self.repo.mkdir()
        for name in COPIED:
            source = ROOT / name
            if source.is_dir():
                shutil.copytree(source, self.repo / name, ignore=shutil.ignore_patterns("__*"))
            else:
                shutil.copy(source, self.repo / name)
        bin_dir = base / "bin"
        bin_dir.mkdir()
        for name, body in FAKES.items():
            fake = bin_dir / name
            fake.write_text("#!/bin/bash\n" + body)
            fake.chmod(0o755)
        real_docker = shutil.which("docker")
        assert real_docker, "`docker compose config` is needed to render the compose files"
        self.env = {
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": os.environ.get("HOME", str(base)),
            "USER": "someone",
            "FAKE_LOG": str(self.log),
            "REAL_DOCKER": real_docker,
            "FAKE_RUNTIMES": WITH_NVIDIA,
        }

    def run(
        self, *args: str, cwd: Path | None = None, **env: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", *args],
            cwd=cwd or self.repo,
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []

    def release(self, without: tuple[str, ...] = ()) -> Path:
        """A release archive as GitHub serves it: every file under one top folder."""
        archive = self.base / "release.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for name in COPIED:
                if name not in without:
                    tar.add(self.repo / name, arcname=f"OpenSpeakers-9.9.9/{name}")
        return archive

    def setup(self, without: tuple[str, ...] = (), **env: str) -> subprocess.CompletedProcess[str]:
        """Run the installer the way the one-liner does, from an empty folder."""
        work = self.base / "work"
        work.mkdir(exist_ok=True)
        env = {
            "OPENSPEAKERS_UNATTENDED": "1",
            "OPENSPEAKERS_VERSION": "9.9.9",
            "FAKE_ARCHIVE": str(self.release(without)),
            **env,
        }
        return self.run(str(self.repo / "setup-openspeakers.sh"), cwd=work, **env)

    @property
    def install_dir(self) -> Path:
        return self.base / "work" / "openspeakers"

    def config(self, cwd: Path, *files: str, **env: str) -> dict[str, Any]:
        """The rendered stack, as `docker compose config` sees it from `cwd`."""
        flags = [part for name in files for part in ("-f", name)]
        done = subprocess.run(
            [self.env["REAL_DOCKER"], "compose", *flags, "config", "--format", "json"],
            cwd=cwd,
            env={"PATH": "/usr/bin:/bin", "HOME": self.env["HOME"], **env},
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)


@pytest.fixture
def box(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path)


def env_line(env_file: Path, key: str) -> str:
    lines = [line for line in env_file.read_text().splitlines() if line.startswith(f"{key}=")]
    return lines[-1].partition("=")[2] if lines else ""


# -- .env values are read the way Compose reads them ----------------------------

ENV_VALUES = [
    "/srv/models",
    '"/srv/models"',
    "'/srv/models'",
    "/srv/models # the big disk",
    '"/srv/models" # the big disk',
    "/srv/mo#dels",
    '"/srv/my models"',
    "/srv/models   ",
]


@pytest.mark.parametrize("written", ENV_VALUES)
def test_the_downloader_reads_env_values_as_compose_does(box: Sandbox, written: str) -> None:
    (box.repo / ".env").write_text(f"MODEL_STORE_DIR={written}\n")
    (box.repo / "probe.yml").write_text(
        "services:\n  probe:\n    image: busybox\n    environment:\n      V: ${MODEL_STORE_DIR}\n"
    )
    compose_value = box.config(box.repo, "probe.yml")["services"]["probe"]["environment"]["V"]

    done = box.run("scripts/download-models.sh", "--models", "asr", "--dry-run")

    assert done.returncode == 0, done.stderr
    assert f"Model store: {compose_value}\n" in done.stdout


def test_the_environment_wins_over_env_file(box: Sandbox) -> None:
    (box.repo / ".env").write_text("MODEL_STORE_DIR=/from/file\n")

    done = box.run(
        "scripts/download-models.sh", "--models", "asr", "--dry-run", MODEL_STORE_DIR="/from/env"
    )

    assert "Model store: /from/env\n" in done.stdout


def test_the_offline_packager_reads_a_quoted_store(box: Sandbox) -> None:
    store = box.base / "my store"
    (store / "open_speakers").mkdir(parents=True)
    (box.repo / ".env").write_text(f'MODEL_STORE_DIR="{store}" # quoted\n')

    done = box.run("scripts/package-offline.sh", "--dry-run", "-o", str(box.base / "out"))

    assert done.returncode == 0, done.stderr
    assert f"{store}/./open_speakers" in done.stdout


def test_the_management_script_does_not_execute_env_file(box: Sandbox) -> None:
    marker = box.base / "executed"
    (box.repo / ".env").write_text(f"POSTGRES_PASSWORD=$(touch {marker})\n")

    done = box.run("openspeakers.sh", "help")

    assert done.returncode == 0, done.stderr
    assert not marker.exists()


def test_the_management_script_uses_ports_from_env_file(box: Sandbox) -> None:
    (box.repo / ".env").write_text('FRONTEND_PORT="5300" # moved\n')

    done = box.run("openspeakers.sh", "start", "dev")

    assert done.returncode == 0, done.stderr
    assert "http://localhost:5300" in done.stdout


def test_an_installed_downloader_runs(box: Sandbox) -> None:
    assert box.setup().returncode == 0

    done = box.run(
        "scripts/download-models.sh", "--models", "asr", "--dry-run", cwd=box.install_dir
    )

    assert done.returncode == 0, done.stderr


# -- the installer and releases -------------------------------------------------


def test_setup_refuses_a_release_older_than_these_files(box: Sandbox) -> None:
    done = box.setup(without=("docker-compose.multigpu.yml",))

    assert done.returncode != 0
    assert "Build from source" in done.stdout
    assert list(box.install_dir.iterdir()) == []
    assert not any(call.startswith("compose pull") for call in box.calls())


def test_setup_installs_a_current_release(box: Sandbox) -> None:
    done = box.setup()

    assert done.returncode == 0, done.stdout + done.stderr
    assert env_line(box.install_dir / ".env", "VERSION") == "9.9.9"
    assert "compose up -d" in box.calls()


# -- newly downloaded models -----------------------------------------------------

RESTART = "docker compose restart"


def test_the_downloader_ends_by_naming_the_restart(box: Sandbox) -> None:
    done = box.run("scripts/download-models.sh", "--models", "kokoro", "--dry-run")

    assert done.returncode == 0, done.stderr
    assert done.stdout.rstrip().splitlines()[-1].endswith(RESTART)


def test_the_downloader_help_does_not_run_anything(box: Sandbox) -> None:
    done = box.run("scripts/download-models.sh", "--help")

    assert done.stdout.startswith("The only downloader")
    assert "[dry-run]" not in done.stdout


def test_setup_names_the_restart_after_the_download(box: Sandbox) -> None:
    out = box.setup().stdout

    assert RESTART in out[out.index("download-models.sh --models") :]


# -- settings reach what they name ------------------------------------------------


def workers(stack: dict[str, Any]) -> dict[str, Any]:
    return {name: svc for name, svc in stack["services"].items() if name.startswith("worker")}


@pytest.mark.parametrize(("env", "level"), [({}, "info"), ({"LOG_LEVEL": "DEBUG"}, "DEBUG")])
def test_log_level_reaches_every_worker(box: Sandbox, env: dict[str, str], level: str) -> None:
    stack = box.config(box.repo, "docker-compose.yml", **env)

    assert len(workers(stack)) == 8
    for name, service in workers(stack).items():
        assert f"--loglevel={level}" in service["command"], name


def test_every_service_that_runs_rotates_its_logs(box: Sandbox) -> None:
    stack = box.config(box.repo, "docker-compose.yml")

    running = {
        name: svc
        for name, svc in stack["services"].items()
        if svc.get("deploy", {}).get("replicas") != 0
    }
    assert {"postgres", "redis", "backend", "frontend", "worker"} <= set(running)
    for name, service in running.items():
        assert service.get("logging", {}).get("driver") == "json-file", name
        assert service["logging"]["options"] == {"max-size": "10m", "max-file": "3"}, name
