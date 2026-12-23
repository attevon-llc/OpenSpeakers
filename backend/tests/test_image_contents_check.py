"""scripts/release/check_image_contents.sh fails a built image that ships more than what runs.

A fake `docker` answers `image inspect` for the image's configuration and runs the script's
in-container commands against a folder standing in for the image's filesystem.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.checkout import in_checkout

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "release" / "check_image_contents.sh"

FAKE_DOCKER = """#!/bin/bash
if [[ "$1 $2" == "image inspect" ]]; then
    [[ "${!#}" == missing:latest ]] && exit 1
    cat "$FAKE_CONFIG"
    exit 0
fi
# run --rm --pull never --network none --user 0 --entrypoint sh IMAGE -c SCRIPT
[[ "$1 $3 $4 $7 $8" == "run --pull never --user 0" ]] || exit 64
script="${!#}"
script="${script/cd \\//cd $FAKE_IMAGE}"
PATH="$FAKE_IMAGE/.bin" exec /bin/sh -c "$script"
"""


def _executable(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def _check(
    tmp_path: Path,
    files: tuple[str, ...] = (),
    packages: tuple[str, ...] | None = None,
    image: str = "some:latest",
    pip_exit: int = 0,
    user: str = "1000",
) -> subprocess.CompletedProcess[str]:
    """Run the check on an image holding `files`; `packages=None` is an image without pip."""
    root = tmp_path / "image"
    (root / ".bin").mkdir(parents=True)
    for tool in ("find", "cat"):
        found = shutil.which(tool)
        assert found
        (root / ".bin" / tool).symlink_to(found)
    for name in files:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("")
    if packages is not None:
        listing = "".join(f"echo {package}\n" for package in packages)
        _executable(root / ".bin" / "pip", f"#!/bin/sh\n{listing}exit {pip_exit}\n")
    (tmp_path / "config").write_text(f"{user}\n")
    _executable(tmp_path / "host" / "docker", FAKE_DOCKER)
    env = os.environ | {
        "PATH": f"{tmp_path / 'host'}{os.pathsep}{os.environ['PATH']}",
        "FAKE_IMAGE": str(root),
        "FAKE_CONFIG": str(tmp_path / "config"),
    }
    return subprocess.run(
        ["bash", str(in_checkout(SCRIPT)), image],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


SITE = "usr/local/lib/python3.12/site-packages"


def test_an_image_with_only_what_runs_passes(tmp_path: Path) -> None:
    result = _check(
        tmp_path,
        files=(
            "app/app/main.py",
            "app/alembic.ini",
            "opt/engine/LICENSE",
            "etc/.pwd.lock",
            # An installed package's own files, and the OS packages' documentation.
            f"{SITE}/pandas/pyproject.toml",
            f"{SITE}/pandas/tests/test_frame.py",
            f"{SITE}/pandas/docs/index.md",
            f"{SITE}/setuptools/_vendor/.lock",
            "usr/lib/python3/dist-packages/six/tests/test_six.py",
            "usr/share/doc/git/contrib/coccinelle/tests/free.res",
            "usr/share/something/pyproject.toml",
        ),
        packages=("fastapi==0.168.3", "mypy-extensions==1.2.0", "pytest-foo==1.0"),
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("path", "reported"),
    [
        ("app/tests/test_x.py", "/app/tests"),
        ("app/requirements-worker-f5.lock", "/app/requirements-worker-f5.lock"),
        ("app/requirements.in", "/app/requirements.in"),
        ("app/Dockerfile.worker", "/app/Dockerfile.worker"),
        ("app/.dockerignore", "/app/.dockerignore"),
        ("VERSION", "/VERSION"),
        ("pyproject.toml", "/pyproject.toml"),
        ("tmp/requirements.lock", "/tmp/requirements.lock"),
        ("opt/engine/requirements.txt", "/opt/engine/requirements.txt"),
        (f"{SITE}/engine/requirements-dev.txt", f"/{SITE}/engine/requirements-dev.txt"),
        ("opt/engine/uv.lock", "/opt/engine/uv.lock"),
        ("opt/engine/pyproject.toml", "/opt/engine/pyproject.toml"),
        ("opt/engine/.git/HEAD", "/opt/engine/.git"),
        # A submodule's .git is a file.
        ("opt/engine/third_party/sub/.git", "/opt/engine/third_party/sub/.git"),
        ("opt/engine/tests/test_engine.py", "/opt/engine/tests"),
        ("opt/engine/docs/index.md", "/opt/engine/docs"),
        ("usr/share/nginx/html/docs/index.html", "/usr/share/nginx/html/docs"),
        ("opt/engine/.env", "/opt/engine/.env"),
        ("opt/engine/.env.example", "/opt/engine/.env.example"),
        ("app/openapi.json", "/app/openapi.json"),
        ("app/node_modules/left-pad/index.js", "/app/node_modules"),
    ],
)
def test_a_file_that_does_not_run_fails_the_image(tmp_path: Path, path: str, reported: str) -> None:
    result = _check(tmp_path, files=("app/app/main.py", path), packages=("fastapi==0.168.3",))
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"holds {reported}\n" in result.stderr


@pytest.mark.parametrize(
    "package",
    ["pytest", "pytest-asyncio", "ruff", "mypy", "pre_commit", "black", "flake8", "pylint"],
)
def test_a_dev_tool_fails_the_image(tmp_path: Path, package: str) -> None:
    result = _check(tmp_path, files=("app/app/main.py",), packages=(f"{package}==1.0",))
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"package {package}" in result.stderr


@pytest.mark.parametrize("user", ["", "root", "0", "0:0", "root:root"])
def test_an_image_that_runs_as_root_fails(tmp_path: Path, user: str) -> None:
    result = _check(tmp_path, user=user)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "root" in result.stderr


@pytest.mark.parametrize("user", ["1000", "101", "appuser", "1000:1000"])
def test_an_image_with_a_user_of_its_own_passes(tmp_path: Path, user: str) -> None:
    result = _check(tmp_path, user=user)
    assert result.returncode == 0, result.stdout + result.stderr


def test_an_image_without_python_or_app_passes(tmp_path: Path) -> None:
    """The frontend (nginx) and database images have neither."""
    result = _check(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(("image", "pip_exit"), [("missing:latest", 0), ("some:latest", 1)])
def test_an_image_that_cannot_be_inspected_is_not_reported_clean(
    tmp_path: Path, image: str, pip_exit: int
) -> None:
    result = _check(tmp_path, packages=("fastapi==1.0",), image=image, pip_exit=pip_exit)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "cannot inspect" in result.stderr
