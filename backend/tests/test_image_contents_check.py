"""scripts/release/check_image_contents.sh fails a built image that ships more than what runs.

A fake `docker` runs the script's in-container commands against a folder standing in for the image.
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
# run --rm --pull never --entrypoint sh IMAGE -c SCRIPT
[[ "$3 $4" == "--pull never" ]] || exit 64
[[ "${@: -3:1}" == missing:latest ]] && exit 125
script="${!#}"
script="${script//\\/app/$FAKE_IMAGE\\/app}"
script="${script//\\/pyproject.toml/$FAKE_IMAGE\\/pyproject.toml}"
script="${script//\\/VERSION/$FAKE_IMAGE\\/VERSION}"
PATH="$FAKE_IMAGE/bin" exec /bin/sh -c "$script"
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
) -> subprocess.CompletedProcess[str]:
    """Run the check on an image holding `files`; `packages=None` is an image without pip."""
    root = tmp_path / "image"
    (root / "bin").mkdir(parents=True)
    for tool in ("ls", "sed", "cat"):
        found = shutil.which(tool)
        assert found
        (root / "bin" / tool).symlink_to(found)
    for name in files:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("")
    if packages is not None:
        listing = "".join(f"echo {package}\n" for package in packages)
        _executable(root / "bin" / "pip", f"#!/bin/sh\n{listing}exit {pip_exit}\n")
    _executable(tmp_path / "host" / "docker", FAKE_DOCKER)
    env = os.environ | {
        "PATH": f"{tmp_path / 'host'}{os.pathsep}{os.environ['PATH']}",
        "FAKE_IMAGE": str(root),
    }
    return subprocess.run(
        ["bash", str(in_checkout(SCRIPT)), image],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_an_image_with_only_what_runs_passes(tmp_path: Path) -> None:
    result = _check(
        tmp_path,
        files=("app/app/main.py", "app/alembic.ini"),
        packages=("fastapi==0.168.3", "mypy-extensions==1.2.0", "pytest-foo==1.0"),
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "path",
    [
        "app/tests/test_x.py",
        "app/requirements-worker-f5.lock",
        "app/requirements.txt",
        "app/Dockerfile.worker",
        "app/.dockerignore",
        "pyproject.toml",
        "VERSION",
    ],
)
def test_a_file_that_does_not_run_fails_the_image(tmp_path: Path, path: str) -> None:
    result = _check(tmp_path, files=("app/app/main.py", path), packages=("fastapi==0.168.3",))
    assert result.returncode == 1, result.stdout + result.stderr
    name = path.removeprefix("app/").split("/")[0]
    assert name in result.stderr


@pytest.mark.parametrize("package", ["pytest", "pytest-asyncio", "ruff", "mypy"])
def test_a_dev_tool_fails_the_image(tmp_path: Path, package: str) -> None:
    result = _check(tmp_path, files=("app/app/main.py",), packages=(f"{package}==1.0",))
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"package {package}" in result.stderr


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
