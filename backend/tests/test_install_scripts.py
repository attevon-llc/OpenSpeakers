"""The installer, the management script and the compose files, run against stand-in commands.

`docker` on PATH is a stand-in that records every call and forwards only `compose ... config`, which
renders the files and touches no container, image or volume. `curl`, `nvidia-smi`, `sudo`,
`systemctl`, `sleep` and `groups` are stand-ins too, so nothing here reaches the host.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import tarfile
from pathlib import Path
from typing import Any

import pytest

from app.core import registry
from app.core.registry import gpu_env_name, queue_names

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
    "docker-compose.gate.yml",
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
        http* | file:*) url="$1" ;;
    esac
    shift
done
printf 'curl %s\n' "$url" >> "$FAKE_LOG"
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
        """Run the installer unattended, as the one-liner does."""
        env = {"OPENSPEAKERS_UNATTENDED": "1", **self._release_env(without), **env}
        return self.run(str(self.repo / "setup-openspeakers.sh"), cwd=self.work, **env)

    def setup_on_a_terminal(self, answer: str) -> subprocess.CompletedProcess[str]:
        """Run the installer with a controlling terminal on which `answer` is typed."""
        keyboard, terminal = os.openpty()
        try:
            os.write(keyboard, answer.encode())
            return subprocess.run(
                ["setsid", "--ctty", "--wait", "bash", str(self.repo / "setup-openspeakers.sh")],
                cwd=self.work,
                env={**self.env, **self._release_env(())},
                stdin=terminal,
                capture_output=True,
                text=True,
                timeout=60,
            )
        finally:
            os.close(keyboard)
            os.close(terminal)

    def _release_env(self, without: tuple[str, ...]) -> dict[str, str]:
        return {
            "OPENSPEAKERS_VERSION": "9.9.9",
            "FAKE_ARCHIVE": str(self.release(without)),
        }

    @property
    def work(self) -> Path:
        work = self.base / "work"
        work.mkdir(exist_ok=True)
        return work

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


def test_setup_moves_a_postgres_17_database_before_starting(box: Sandbox) -> None:
    # Re-running the installer is the documented upgrade; 0.3.0 runs PostgreSQL 18 in a new volume.
    done = box.setup()

    assert done.returncode == 0, done.stdout + done.stderr
    assert (box.install_dir / "scripts" / "db" / "upgrade-postgres-18.sh").stat().st_mode & 0o100
    calls = box.calls()
    looked = next(i for i, c in enumerate(calls) if "volume=postgres_data" in c)
    started = calls.index("compose up -d")
    assert looked < started


def test_setup_takes_the_files_from_the_archive_it_is_given(box: Sandbox) -> None:
    # A release round installs the commit under test before it is published.
    done = box.setup(OPENSPEAKERS_ARCHIVE="file:///somewhere/source.tar.gz")

    assert done.returncode == 0, done.stdout + done.stderr
    fetched = [c for c in box.calls() if c.startswith("curl ") and c.endswith(".tar.gz")]
    assert fetched == ["curl file:///somewhere/source.tar.gz"]
    assert env_line(box.install_dir / ".env", "VERSION") == "9.9.9"


def test_setup_takes_the_release_archive_by_default(box: Sandbox) -> None:
    assert box.setup().returncode == 0
    fetched = [c for c in box.calls() if c.startswith("curl ") and c.endswith(".tar.gz")]
    assert fetched == [
        "curl https://github.com/attevon-llc/OpenSpeakers/archive/refs/tags/v9.9.9.tar.gz"
    ]


def test_setup_allows_this_machine_by_name(box: Sandbox) -> None:
    done = box.setup()

    assert done.returncode == 0, done.stdout + done.stderr
    allowed = env_line(box.install_dir / ".env", "ALLOWED_HOSTS").split(",")
    assert socket.gethostname().lower().split(".")[0] in allowed


def test_setup_keeps_the_allowed_hosts_already_set(box: Sandbox) -> None:
    assert box.setup().returncode == 0
    env_file = box.install_dir / ".env"
    env_file.write_text(
        re.sub(
            r"^ALLOWED_HOSTS=.*$", "ALLOWED_HOSTS=studio.example", env_file.read_text(), flags=re.M
        )
    )

    done = box.setup()

    assert done.returncode == 0, done.stdout + done.stderr
    assert env_line(env_file, "ALLOWED_HOSTS") == "studio.example"


# -- the /v1 token -------------------------------------------------------------

TOKEN = r"[0-9a-f]{64}"


def test_setup_protects_v1_with_a_generated_token(box: Sandbox) -> None:
    done = box.setup()

    assert done.returncode == 0, done.stdout + done.stderr
    token = env_line(box.install_dir / ".env", "API_TOKEN")
    assert re.fullmatch(TOKEN, token)
    backend = box.config(box.install_dir)["services"]["backend"]
    assert backend["environment"]["API_TOKEN"] == token
    [hint] = [line for line in done.stdout.splitlines() if "Open WebUI" in line]
    assert "API_TOKEN" in hint and "API key" in hint
    assert token not in done.stdout + done.stderr


@pytest.mark.parametrize("line", ["", "API_TOKEN=\n", 'API_TOKEN="" # none yet\n'])
def test_setup_adds_a_token_to_an_env_without_one(box: Sandbox, line: str) -> None:
    env_file = old_install(box, f"COMPOSE_FILE={PUBLISHED_GPU}\n{line}")

    done = box.setup()

    assert done.returncode == 0, done.stdout + done.stderr
    backend = box.config(box.install_dir)["services"]["backend"]
    assert re.fullmatch(TOKEN, backend["environment"]["API_TOKEN"]), env_file.read_text()


@pytest.mark.parametrize("line", ["API_TOKEN=chosen-long-ago", 'API_TOKEN="chosen-long-ago"'])
def test_setup_keeps_the_api_token_already_set(box: Sandbox, line: str) -> None:
    env_file = old_install(box, f"COMPOSE_FILE={PUBLISHED_GPU}\n{line}\n")

    done = box.setup()

    assert done.returncode == 0, done.stdout + done.stderr
    assert [kept for kept in env_file.read_text().splitlines() if "API_TOKEN=" in kept] == [line]


def offline_package(box: Sandbox) -> Path:
    """A package as scripts/package-offline.sh writes it, without weights."""
    (box.base / "vibevoice").mkdir()
    package = box.base / "package"
    done = box.run(
        "scripts/package-offline.sh",
        "--no-models",
        "-o",
        str(package),
        VIBEVOICE_REPO_PATH=str(box.base / "vibevoice"),
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return package


def test_the_offline_install_generates_a_token_and_keeps_it(box: Sandbox) -> None:
    package = offline_package(box)

    done = box.run(str(package / "install.sh"), cwd=box.base)

    assert done.returncode == 0, done.stdout + done.stderr
    token = env_line(package / ".env", "API_TOKEN")
    assert re.fullmatch(TOKEN, token)
    backend = box.config(package)["services"]["backend"]
    assert backend["environment"]["API_TOKEN"] == token
    [hint] = [line for line in done.stdout.splitlines() if "Open WebUI" in line]
    assert "API_TOKEN" in hint and "API key" in hint
    assert token not in done.stdout + done.stderr

    assert box.run(str(package / "install.sh"), cwd=box.base).returncode == 0
    assert env_line(package / ".env", "API_TOKEN") == token


def test_the_offline_install_keeps_a_token_already_set(box: Sandbox) -> None:
    package = offline_package(box)
    (package / ".env").write_text("API_TOKEN=chosen-long-ago\n")

    done = box.run(str(package / "install.sh"), cwd=box.base)

    assert done.returncode == 0, done.stdout + done.stderr
    assert (package / ".env").read_text() == "API_TOKEN=chosen-long-ago\n"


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


# -- machines without a GPU ---------------------------------------------------------

CORE = "postgres redis backend frontend"


def runtimes(stack: dict[str, Any]) -> set[str]:
    return {name for name, svc in stack["services"].items() if "runtime" in svc}


@pytest.mark.parametrize(
    "machine",
    [{"FAKE_RUNTIMES": WITHOUT_NVIDIA}, {"FAKE_NVIDIA_SMI": "1"}],
    ids=["no-rt", "no-gpu"],
)
def test_setup_without_a_gpu_installs_the_core_services(
    box: Sandbox, machine: dict[str, str]
) -> None:
    done = box.setup(**machine)

    assert done.returncode == 0, done.stdout + done.stderr
    assert env_line(box.install_dir / ".env", "COMPOSE_FILE") == (
        "docker-compose.yml:docker-compose.prod.yml"
    )
    assert f"compose pull {CORE}" in box.calls()
    assert f"compose up -d {CORE}" in box.calls()
    assert runtimes(box.config(box.install_dir)) == set()


def test_setup_with_a_gpu_installs_every_service(box: Sandbox) -> None:
    assert box.setup().returncode == 0

    assert env_line(box.install_dir / ".env", "COMPOSE_FILE").endswith(":docker-compose.gpu.yml")
    assert "compose up -d" in box.calls()
    assert "worker" in runtimes(box.config(box.install_dir))


PROD_GPU = (
    "COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml:docker-compose.gpu.yml:"
    "docker-compose.multigpu.yml\nALLOWED_GPUS=0,2\n"
)


@pytest.mark.parametrize(("mode", "build"), [("gpu", ""), ("build", " --build")])
def test_start_without_a_gpu_drops_only_the_gpu_files(box: Sandbox, mode: str, build: str) -> None:
    (box.repo / ".env").write_text(PROD_GPU)

    done = box.run("openspeakers.sh", "start", mode, FAKE_NVIDIA_SMI="1")

    assert done.returncode == 0, done.stdout + done.stderr
    files = "-f docker-compose.yml -f docker-compose.prod.yml"
    assert f"compose {files} up -d{build} {CORE}" in box.calls()


def test_start_with_a_gpu_uses_the_configured_files(box: Sandbox) -> None:
    (box.repo / ".env").write_text(PROD_GPU)

    assert box.run("openspeakers.sh", "start").returncode == 0

    assert "compose up -d" in box.calls()


def test_start_dev_keeps_the_development_overlay(box: Sandbox) -> None:
    (box.repo / ".env").write_text(PROD_GPU)

    assert box.run("openspeakers.sh", "start", "dev").returncode == 0

    files = "-f docker-compose.yml -f docker-compose.override.yml"
    assert f"compose {files} up -d {CORE}" in box.calls()


@pytest.mark.parametrize(
    "page",
    [
        "README.md",
        ".env.example",
        "docs-site/docs/getting-started/requirements.md",
        "docs-site/docs/getting-started/build-from-source.md",
        "docs-site/docs/configuration/compose-files.md",
    ],
)
def test_the_documented_no_gpu_setting_asks_for_no_gpu(box: Sandbox, page: str) -> None:
    documented = re.search(
        r"COMPOSE_FILE=(docker-compose\.yml)(?![\w:])", (ROOT / page).read_text()
    )

    assert documented, f"{page} does not give the COMPOSE_FILE for a machine without a GPU"
    assert runtimes(box.config(box.repo, documented.group(1))) == set()


# -- an install from 0.2.0 ----------------------------------------------------------

# What 0.2.0 left behind: its setup copied .env.example and passed the compose files with -f.
OLD_ENV = """COMPOSE_FILE=docker-compose.yml:docker-compose.override.yml:docker-compose.gpu.yml
POSTGRES_PASSWORD=chosen-long-ago
MODEL_CACHE_DIR=./model_cache
QWEN3_TTS_MODEL_PATH=Qwen/Qwen3-TTS
"""
PUBLISHED_GPU = "docker-compose.yml:docker-compose.prod.yml:docker-compose.gpu.yml"


def old_install(box: Sandbox, env: str = OLD_ENV) -> Path:
    box.install_dir.mkdir(parents=True)
    env_file = box.install_dir / ".env"
    env_file.write_text(env)
    return env_file


def started(box: Sandbox) -> bool:
    return any(call.startswith(("compose up", "compose pull")) for call in box.calls())


def test_unattended_setup_prints_the_new_line_and_changes_nothing(box: Sandbox) -> None:
    env_file = old_install(box)

    done = box.setup()

    assert done.returncode != 0
    assert f"COMPOSE_FILE={PUBLISHED_GPU}\n" in done.stdout
    assert env_file.read_text() == OLD_ENV
    assert not started(box)


def test_setup_rewrites_an_old_compose_file_when_told_to(box: Sandbox) -> None:
    env_file = old_install(box)
    leftover = box.install_dir / "docker-compose.override.yml"
    leftover.write_text("services:\n  backend:\n    command: left-over\n")

    done = box.setup_on_a_terminal("y\n")

    assert done.returncode == 0, done.stdout + done.stderr
    assert env_line(env_file, "COMPOSE_FILE") == PUBLISHED_GPU
    assert env_line(env_file, "POSTGRES_PASSWORD") == "chosen-long-ago"
    assert "MODEL_STORE_DIR" in done.stdout
    backend = box.config(box.install_dir)["services"]["backend"]
    assert backend["image"] == "davidamacey/openspeakers-backend:9.9.9"
    assert backend.get("command") != ["left-over"]


def test_setup_leaves_env_alone_when_told_no(box: Sandbox) -> None:
    env_file = old_install(box)

    done = box.setup_on_a_terminal("n\n")

    assert done.returncode != 0
    assert env_file.read_text() == OLD_ENV
    assert not started(box)


def test_setup_keeps_an_added_compose_file(box: Sandbox) -> None:
    old_install(box, OLD_ENV.replace("gpu.yml\n", "gpu.yml:docker-compose.openwebui.yml\n", 1))

    done = box.setup()

    assert f"COMPOSE_FILE={PUBLISHED_GPU}:docker-compose.openwebui.yml\n" in done.stdout


def test_setup_offers_to_drop_gpu_files_from_env_without_a_gpu(box: Sandbox) -> None:
    env_file = old_install(box, f"COMPOSE_FILE={PUBLISHED_GPU}\nVERSION=9.9.8\n")

    done = box.setup(FAKE_RUNTIMES=WITHOUT_NVIDIA)

    assert done.returncode != 0
    assert "COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml\n" in done.stdout
    assert env_line(env_file, "COMPOSE_FILE") == PUBLISHED_GPU


def test_setup_run_again_leaves_a_current_env_alone(box: Sandbox) -> None:
    assert box.setup().returncode == 0
    env_file = box.install_dir / ".env"
    env_file.write_text(env_file.read_text() + "MODEL_CACHE_DIR=./model_cache\n")
    before = env_file.read_text()

    done = box.setup()

    assert done.returncode == 0, done.stdout + done.stderr
    assert env_file.read_text() == before


# -- folders Docker would otherwise create as root ----------------------------------


def bind_sources(stack: dict[str, Any]) -> set[Path]:
    return {
        Path(volume["source"])
        for service in stack["services"].values()
        for volume in service.get("volumes", [])
        if volume["type"] == "bind"
    }


def test_setup_creates_every_bind_mount_source(box: Sandbox) -> None:
    assert box.setup().returncode == 0

    sources = bind_sources(box.config(box.install_dir))
    assert box.install_dir / "configs" in sources
    assert box.install_dir / "vibevoice-repo" in sources
    assert {path for path in sources if not path.is_dir()} == set()
    # The registry the API and workers read, not only the folder it is mounted from.
    shipped = sorted(p.name for p in (ROOT / "configs").glob("*.yaml"))
    assert shipped
    assert sorted(p.name for p in (box.install_dir / "configs").glob("*.yaml")) == shipped


def test_setup_creates_the_folders_env_names(box: Sandbox) -> None:
    store, audio = box.base / "big disk" / "store", box.base / "big disk" / "audio"
    old_install(
        box,
        f'COMPOSE_FILE={PUBLISHED_GPU}\nMODEL_STORE_DIR="{store}"\nAUDIO_OUTPUT_DIR={audio}\n',
    )

    assert box.setup().returncode == 0

    assert {
        path for path in bind_sources(box.config(box.install_dir)) if not path.is_dir()
    } == set()
    assert store.is_dir() and audio.is_dir()


def test_start_creates_every_bind_mount_source(box: Sandbox) -> None:
    (box.repo / ".env").write_text("COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml\n")

    assert box.run("openspeakers.sh", "start").returncode == 0

    sources = bind_sources(box.config(box.repo))
    assert {path for path in sources if not path.is_dir()} == set()


# -- openspeakers.sh ----------------------------------------------------------------


def test_clean_touches_only_this_project(box: Sandbox) -> None:
    project = box.config(box.repo, "docker-compose.yml")["name"]

    done = box.run("openspeakers.sh", "clean")

    assert done.returncode == 0, done.stdout + done.stderr
    assert "compose rm -f" in box.calls()
    assert [call for call in box.calls() if "prune" in call] == [
        f"image prune -f --filter label=com.docker.compose.project={project}"
    ]


@pytest.mark.parametrize(("status", "code"), [("0", 0), ("1", 1)])
def test_health_exits_with_the_state_of_the_core_services(
    box: Sandbox, status: str, code: int
) -> None:
    done = box.run("openspeakers.sh", "health", FAKE_EXEC_STATUS=status)

    assert done.returncode == code, done.stdout + done.stderr


@pytest.mark.parametrize("command", [("help",), ("health",), ("workers", "status")])
def test_every_worker_is_listed(box: Sandbox, command: tuple[str, ...]) -> None:
    listed = workers(box.config(box.repo, "docker-compose.yml"))

    out = box.run("openspeakers.sh", *command).stdout

    for name in listed:
        assert re.search(rf"^\s*{name}\b", out, re.MULTILINE), name


# -- .env.example ------------------------------------------------------------------


def example_keys() -> list[str]:
    """Every setting .env.example offers, commented out or not."""
    text = (ROOT / ".env.example").read_text()
    return re.findall(r"^(?:# )?([A-Z][A-Z0-9_]*)=", text, re.MULTILINE)


def code(*patterns: str) -> str:
    """The text of these files without comment lines."""
    return "\n".join(
        line
        for pattern in patterns
        for path in sorted(ROOT.glob(pattern))
        for line in path.read_text().splitlines()
        if not line.lstrip().startswith("#")
    )


def has_a_reader(key: str) -> bool:
    compose = rf"\$\{{{key}\b"
    app = rf'(settings|self)\.{key}\b|(getattr\(settings, |environ\.get\()"{key}"'
    script = rf"(setting|env_file_value) {key}\b|\$\{{?{key}\b"
    return bool(
        re.search(compose, code("docker-compose*.yml"))
        or re.search(app, code("backend/app/**/*.py"))
        or re.search(script, code("*.sh", "scripts/**/*.sh"))
        or key in {gpu_env_name(queue) for queue in queue_names()}
    )


def test_the_reader_search_finds_a_known_reader() -> None:
    assert has_a_reader("POSTGRES_PASSWORD")
    assert not has_a_reader("NOTHING_READS_THIS")


# One test, not one per key: nothing may read the checkout while pytest collects, or a run without
# one (the backend container) stops before any test.
def test_every_example_setting_has_a_reader() -> None:
    keys = example_keys()

    assert "POSTGRES_PASSWORD" in keys
    assert [key for key in keys if not has_a_reader(key)] == [], "in .env.example, read by nothing"


def test_the_example_names_the_settings_that_have_no_value() -> None:
    offered = set(example_keys())

    assert {gpu_env_name(queue) for queue in queue_names()} <= offered
    assert {"MAX_GENERATION_SECONDS", "F5_TTS_AUTO_TRANSCRIBE"} <= offered


def test_setup_says_how_to_pass_the_hugging_face_token(box: Sandbox) -> None:
    out = box.setup().stdout

    assert "HF_TOKEN=... ./scripts/download-models.sh --models orpheus-3b" in out


# -- the installer's ports and Docker access -----------------------------------------


def test_setup_run_again_reports_the_ports_in_env(box: Sandbox) -> None:
    assert box.setup().returncode == 0
    env_file = box.install_dir / ".env"
    env_file.write_text(
        env_file.read_text()
        .replace("FRONTEND_PORT=5200", "FRONTEND_PORT=5300")
        .replace("BACKEND_PORT=8080", 'BACKEND_PORT="8300" # moved')
    )

    out = box.setup().stdout

    assert "http://localhost:5300" in out
    assert "http://localhost:8300/docs" in out


def test_setup_names_the_docker_group_when_docker_is_out_of_reach(box: Sandbox) -> None:
    done = box.setup(FAKE_INFO_STATUS="1", FAKE_GROUPS="someone")

    assert done.returncode != 0
    error = done.stdout[done.stdout.index("✗") :]
    assert "'docker' group" in error
    assert "usermod -aG docker" in error


# -- worker-kokoro runs the image `worker` builds -------------------------------------

PAGES = sorted(
    str(path.relative_to(ROOT))
    for pattern in (
        "README.md",
        "docs-site/docs/getting-started/*.md",
        "docs-site/docs/configuration/*.md",
        "docs-site/docs/operations/commands.md",
    )
    for path in ROOT.glob(pattern)
)


def command_blocks(page: str) -> list[str]:
    """The fenced code blocks of a page, or the landing page's quick start command."""
    text = (ROOT / page).read_text()
    if page.endswith(".ts"):
        command = text[text.index("command:") : text.index("guideLabel:")]
        literals = re.findall(r"'([^']*)'|`([^`]*)`", command)
        joined = "".join(single or template for single, template in literals)
        return [joined.replace("\\\\\\n", " ").replace("\\n", "\n")]
    return re.findall(r"^```\w*\n(.*?)^```", text, re.MULTILINE | re.DOTALL)


def unbuilt_services(block: str, services: dict[str, Any]) -> set[str]:
    """Services the block starts whose image none of its commands builds."""
    builder = {
        name: next(n for n, s in services.items() if "build" in s and s["image"] == svc["image"])
        for name, svc in services.items()
        if svc.get("pull_policy") == "never"
    }
    built: set[str] = set()
    missing: set[str] = set()
    for verb, rest in re.findall(r"^docker compose (build|up)\b([^\n#&]*)", block, re.MULTILINE):
        named = {word for word in rest.split() if word in services}
        named = named or set(services)
        built |= {name for name in named if "build" in services[name]}
        if verb == "up":
            missing |= {name for name in named if name in builder and builder[name] not in built}
    return missing


def test_a_command_list_without_the_builder_is_caught(box: Sandbox) -> None:
    services = box.config(box.repo, "docker-compose.yml")["services"]

    assert unbuilt_services("docker compose up -d --build backend worker-kokoro\n", services) == {
        "worker-kokoro"
    }
    assert (
        unbuilt_services("docker compose up -d --build worker worker-kokoro\n", services) == set()
    )


@pytest.mark.parametrize("page", [*PAGES, "docs-site/site.config.ts"])
def test_documented_commands_build_what_they_start(box: Sandbox, page: str) -> None:
    services = box.config(box.repo, "docker-compose.yml")["services"]

    for block in command_blocks(page):
        assert unbuilt_services(block, services) == set(), block


def test_the_landing_page_quick_start_is_read() -> None:
    [block] = command_blocks("docs-site/site.config.ts")

    assert "\ndocker compose build worker backend frontend worker-asr\n" in block
    assert re.search(r"^docker compose up -d .*worker-kokoro", block, re.MULTILINE), block


@pytest.mark.parametrize("command", [("build",), ("workers", "rebuild")])
def test_rebuilding_kokoro_builds_the_worker_image(box: Sandbox, command: tuple[str, ...]) -> None:
    (box.repo / ".env").write_text("COMPOSE_FILE=docker-compose.yml:docker-compose.gpu.yml\n")

    done = box.run("openspeakers.sh", *command, "worker-kokoro")

    assert done.returncode == 0, done.stdout + done.stderr
    acted = [call for call in box.calls() if call.startswith(("compose build", "compose up"))]
    assert acted == ["compose build worker", "compose up -d --build worker-kokoro"]


# -- the offline package carries what the registry loads -----------------------------


def test_the_offline_package_holds_every_registered_models_folder(box: Sandbox) -> None:
    store = box.base / "store"
    registered = {
        "/".join(glob.split("/")[:2])
        for spec in registry._all_specs().values()
        for glob in spec.requires
    }
    unused = {"tts-candidates/not-registered", "vibevoice/Some-Other-Model"}
    for folder in registered | unused:
        (store / folder).mkdir(parents=True, exist_ok=True)

    done = box.run(
        "scripts/package-offline.sh",
        "--dry-run",
        "-o",
        str(box.base / "out"),
        MODEL_STORE_DIR=str(store),
    )

    assert done.returncode == 0, done.stderr
    [rsync] = [line for line in done.stdout.splitlines() if f"{store}/./" in line]
    copied = set(re.findall(rf"{re.escape(str(store))}/\./(\S+)", rsync))
    assert "vibevoice/VibeVoice-Large" in registered
    missing = {f for f in registered if f not in copied and f.split("/")[0] not in copied}
    assert missing == set()
    assert copied & unused == set()
    for folder in unused:
        assert folder in done.stderr


# -- a second install beside the first ------------------------------------------


def test_containers_take_the_project_name_so_two_installs_do_not_collide(box: Sandbox) -> None:
    assert box.setup().returncode == 0

    default = box.config(box.install_dir)["services"]
    beside = box.config(box.install_dir, COMPOSE_PROJECT_NAME="osfresh")["services"]

    named = {n for n, s in default.items() if "container_name" in s}
    assert "backend" in named and "worker-kokoro" in named
    # Compose names the project after the folder unless COMPOSE_PROJECT_NAME says otherwise.
    assert {default[n]["container_name"] for n in named} == {f"openspeakers-{n}" for n in named}
    assert {beside[n]["container_name"] for n in named} == {f"osfresh-{n}" for n in named}


def test_a_first_start_of_postgres_is_not_called_unhealthy_while_it_initialises(
    box: Sandbox,
) -> None:
    # A first start runs initdb before any server answers (27 s on a loaded machine). Only the
    # image's temporary init server answers on the socket; the real one is the first on TCP.
    check = box.config(box.repo, "docker-compose.yml")["services"]["postgres"]["healthcheck"]

    assert check.get("start_period") in ("2m0s", "3m0s", "5m0s"), check
    assert "-h 127.0.0.1" in " ".join(check["test"]), check


# -- behind the home gate ------------------------------------------------------------------


def published(service: dict[str, Any]) -> set[str]:
    return {port.get("host_ip", "") for port in service.get("ports", [])}


# Unset, the port stays on every interface as before (no host address: IPv4 and IPv6).
@pytest.mark.parametrize(
    ("env", "address"), [({}, ""), ({"FRONTEND_BIND_ADDRESS": "127.0.0.1"}, "127.0.0.1")]
)
def test_the_web_port_is_published_where_frontend_bind_address_says(
    box: Sandbox, env: dict[str, str], address: str
) -> None:
    stack = box.config(box.repo, "docker-compose.yml", **env)

    assert published(stack["services"]["frontend"]) == {address}


def test_behind_the_gate_only_this_machine_reaches_either_port(box: Sandbox) -> None:
    # The gate is the only way in from the network: a port open on the LAN would skip its sign-in.
    stack = box.config(
        box.repo, "docker-compose.yml", "docker-compose.gate.yml", GATE_DOMAIN="home.example.org"
    )

    assert published(stack["services"]["frontend"]) == {"127.0.0.1"}
    assert published(stack["services"]["backend"]) == {"127.0.0.1"}


def test_behind_the_gate_the_web_page_joins_only_its_own_gate_network(box: Sandbox) -> None:
    stack = box.config(
        box.repo, "docker-compose.yml", "docker-compose.gate.yml", GATE_DOMAIN="home.example.org"
    )

    gate = {n for n, v in stack["networks"].items() if v.get("name") == "gate_openspeakers"}
    assert len(gate) == 1 and stack["networks"][gate.pop()]["external"] is True
    joined = {name for name, svc in stack["services"].items() if "gate" in svc.get("networks", {})}
    assert joined == {"frontend"}
    # The gate's route (gate/apps.example.yaml in run_openwebui) needs one name for every install;
    # container names follow the install's folder.
    aliases = stack["services"]["frontend"]["networks"]["gate"]["aliases"]
    assert aliases == ["openspeakers-web"]


@pytest.mark.parametrize(
    ("env", "hosts"),
    [
        ({}, "speakers.home.example.org"),
        ({"ALLOWED_HOSTS": "tts.example.com"}, "speakers.home.example.org,tts.example.com"),
    ],
)
def test_behind_the_gate_the_api_answers_the_gate_name(
    box: Sandbox, env: dict[str, str], hosts: str
) -> None:
    stack = box.config(
        box.repo,
        "docker-compose.yml",
        "docker-compose.gate.yml",
        GATE_DOMAIN="home.example.org",
        **env,
    )

    assert stack["services"]["backend"]["environment"]["ALLOWED_HOSTS"] == hosts


def test_the_gate_overlay_refuses_to_start_without_its_domain(box: Sandbox) -> None:
    done = subprocess.run(
        [
            box.env["REAL_DOCKER"],
            "compose",
            "-f",
            "docker-compose.yml",
            "-f",
            "docker-compose.gate.yml",
            "config",
        ],
        cwd=box.repo,
        env={"PATH": "/usr/bin:/bin", "HOME": box.env["HOME"]},
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode != 0
    assert "GATE_DOMAIN" in done.stderr
