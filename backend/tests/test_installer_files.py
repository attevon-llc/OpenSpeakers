"""``setup-openspeakers.sh`` downloads every file its compose files name or mount."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
SETUP = REPO / "setup-openspeakers.sh"

# Not in the release archive: written by the installer or by download-models.sh.
MADE_ON_THE_MACHINE = {".env", "vibevoice-repo"}

_VARIABLE = re.compile(r"\$\{[^{}:]+(?::-([^{}]*))?\}")


class _Loader(yaml.SafeLoader):
    """Reads compose's ``!reset`` and ``!override`` tags as nothing."""


for _tag in ("!reset", "!override"):
    _Loader.add_constructor(_tag, lambda _loader, _node: None)


@pytest.fixture(scope="module")
def script() -> str:
    if not SETUP.is_file():
        pytest.fail(f"{SETUP} is missing: run the unit tier from a repository checkout")
    return SETUP.read_text().replace("\\\n", " ")


def _copied(script: str) -> set[str]:
    files: set[str] = set()
    for names in re.findall(r"^for file in (.+?); do$", script, re.M):
        files.update(names.split())
    for pattern in re.findall(r'^\s*cp "\$SOURCE_DIR"/(\S+) \S+$', script, re.M):
        files.update(str(p.relative_to(REPO)) for p in REPO.glob(pattern))
    return files


def _compose_files(script: str) -> list[str]:
    return re.search(r"\|COMPOSE_FILE=([^|]+)\|", script).group(1).split(":")


def _expand(value: str) -> str:
    while _VARIABLE.search(value):
        value = _VARIABLE.sub(lambda m: m.group(1) or "", value)
    return value


def _paths_named(compose: Path) -> set[str]:
    """Relative host paths that the services of one compose file mount or read."""
    paths: set[str] = set()
    for service in yaml.load(compose.read_text(), Loader=_Loader)["services"].values():
        service = service or {}
        for volume in service.get("volumes") or []:
            source = volume if isinstance(volume, str) else volume["source"]
            source = _expand(source).split(":")[0]
            if source.startswith("./"):
                paths.add(source.removeprefix("./"))
        for entry in service.get("env_file") or []:
            paths.add(_expand(entry if isinstance(entry, str) else entry["path"]))
    return paths


def test_the_generated_compose_file_names_only_downloaded_files(script: str) -> None:
    named = _compose_files(script)
    assert "docker-compose.prod.yml" in named
    assert set(named) <= _copied(script)


def test_every_path_the_compose_files_mount_is_there_after_install(script: str) -> None:
    copied = _copied(script)
    compose = {f for f in copied if re.fullmatch(r"docker-compose[\w.]*\.yml", f)}
    named = set().union(*(_paths_named(REPO / f) for f in compose))
    assert "configs" in named
    made = {d for line in re.findall(r"^mkdir -p (.+)$", script, re.M) for d in line.split()}
    folders = {str(parent) for f in copied for parent in Path(f).parents}
    missing = named - copied - folders - (made - folders) - MADE_ON_THE_MACHINE
    assert not missing
