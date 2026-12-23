"""scripts/test/round.sh, on a copy of the project with stand-in tools: the tiers that run images run
only when every image was built from the commit under test, a red scan alone blocks none of them, and
the verdict names the commit and every tier.

`docker` is a stand-in that keeps images as "ref id" lines (an id is new for each build); the release
gates are stand-ins that fail for the image FAKE_SCAN_FAIL names; every other tool exits 0.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.checkout import REPO, in_checkout

IMAGES = [
    "postgres",
    "frontend",
    "backend",
    "worker",
    "worker-asr",
    "worker-fish",
    "worker-qwen3",
    "worker-f5",
    "worker-dia",
    "worker-orpheus",
]
IMAGE_TIERS = ["stack", "integration", "smoke", "fresh"]

FAKE_DOCKER = r"""#!/usr/bin/env bash
id_of() { awk -v ref="$1" '$1 == ref { id = $2 } END { if (id) print id; else exit 1 }' "$IMAGE_DB"; }
case "$1 ${2:-}" in
    "compose build")
        [[ -z "${FAKE_BUILD_FAIL:-}" ]] || exit 1
        id="id-$(wc -l < "$IMAGE_DB")"
        for name in $IMAGES; do echo "open_speakers-$name:latest $id-$name" >> "$IMAGE_DB"; done
        ;;
    "image inspect") id_of "${!#}" ;;
    "tag "*) id="$(id_of "$2")" && echo "$3 $id" >> "$IMAGE_DB" ;;
    "port "*) echo "127.0.0.1:55999" ;;
esac
exit 0
"""

FAKE_GATE = r"""#!/usr/bin/env bash
[[ -z "${FAKE_SCAN_FAIL:-}" || "$*" != *"open_speakers-$FAKE_SCAN_FAIL:"* ]]
"""

OK = "#!/bin/sh\nexit 0\n"


class Project:
    """A copy of round.sh in a git repository whose tools all stand in."""

    def __init__(self, base: Path) -> None:
        self.root = base / "project"
        self.images = base / "images"
        self.images.write_text("")
        bin_dir = base / "bin"
        bin_dir.mkdir()
        for tool, body in {
            "docker": FAKE_DOCKER,
            "npm": OK,
            "curl": OK,
            "gh": OK,
            "trivy": OK,
        }.items():
            _script(bin_dir / tool, body)
        _script(bin_dir / "df", '#!/bin/sh\nprintf "Avail\\n900G\\n"\n')
        (self.root / "scripts" / "test").mkdir(parents=True)
        shutil.copy2(
            in_checkout(REPO / "scripts" / "test" / "round.sh"), self.root / "scripts" / "test"
        )
        for stub in (".venv/bin/python", ".venv/bin/pre-commit", "scripts/test/fresh_install.sh"):
            _script(self.root / stub, OK)
        for gate in ("check_image_contents.sh", "trivy_gate.sh"):
            _script(self.root / "scripts" / "release" / gate, FAKE_GATE)
        for folder in ("backend", "frontend", "docs-site"):
            (self.root / folder).mkdir()
            (self.root / folder / ".keep").write_text("")
        (self.root / "VERSION").write_text("v9.9.0\n")
        self.env = {
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": str(base),
            "IMAGE_DB": str(self.images),
            "MODEL_STORE_DIR": str(base),
        }
        self.git("init", "-q")
        self.commit("first")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True
        ).stdout.strip()

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git(
            "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
            "-c", "core.hooksPath=/dev/null", "commit", "-q", "--allow-empty", "-m", message,
        )  # fmt: skip

    def round(self, *args: str, **env: str) -> Round:
        out = self.root.parent / "out"
        shutil.rmtree(out, ignore_errors=True)
        done = subprocess.run(
            ["bash", str(self.root / "scripts" / "test" / "round.sh"), "--out", str(out), *args],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=120,
        )
        return Round(done, out)


class Round:
    def __init__(self, done: subprocess.CompletedProcess[str], out: Path) -> None:
        self.code = done.returncode
        self.output = done.stdout + done.stderr
        self.out = out

    def tier(self, name: str) -> str:
        rows = (self.out / "status.tsv").read_text().splitlines()[1:]
        return next((row.split("\t")[1] for row in rows if row.split("\t")[0] == name), "")

    def image_tiers(self) -> list[str]:
        return [self.tier(name) for name in IMAGE_TIERS]

    @property
    def verdict(self) -> str:
        return (self.out / "verdict.txt").read_text()


def _script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(0o755)


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


def test_a_clean_round_runs_every_tier_and_names_the_commit(project: Project) -> None:
    done = project.round()

    assert done.code == 0, done.output
    assert done.image_tiers() == ["pass"] * 4
    assert f"commit: {project.git('rev-parse', 'HEAD')}" in done.verdict
    assert "verdict: PASS\n" in done.verdict


def test_a_red_scan_fails_the_round_but_blocks_no_tier(project: Project) -> None:
    done = project.round(FAKE_SCAN_FAIL="backend")

    assert done.code == 1
    assert done.tier("images") == "FAIL"
    assert done.image_tiers() == ["pass"] * 4
    assert "verdict: FAIL (images)" in done.verdict


def test_a_failed_build_blocks_every_tier_that_runs_images(project: Project) -> None:
    done = project.round(FAKE_BUILD_FAIL="1")

    assert done.code == 1
    assert done.image_tiers() == ["blocked"] * 4
    assert "open_speakers-backend" in (done.out / "stack.log").read_text()
    assert "blocked: stack integration smoke fresh" in done.verdict


def test_images_of_an_earlier_commit_do_not_stand_for_this_one(project: Project) -> None:
    assert project.round("--only", "images").code == 0
    project.commit("second")

    assert project.round("--only", "stack").tier("stack") == "blocked"
    project.round("--only", "images")
    assert project.round("--only", "stack").tier("stack") == "pass"


def test_images_of_the_clean_commit_do_not_stand_for_a_changed_tree(project: Project) -> None:
    assert project.round("--only", "images").code == 0
    (project.root / "uncommitted").write_text("")

    assert project.round("--only", "stack").tier("stack") == "blocked"


def test_a_partial_round_says_so(project: Project) -> None:
    done = project.round("--only", "unit,docs")

    assert done.code == 0
    assert "verdict: PASS (partial)" in done.verdict
    assert "tiers not run: precommit cloning-eval frontend images" in done.verdict


@pytest.mark.parametrize(
    "args",
    [("--expect-head", "0000000"), ("--only", "nosuch"), ("--nosuch",)],
    ids=["another head", "unknown tier", "unknown option"],
)
def test_a_wrong_request_runs_nothing(project: Project, args: tuple[str, ...]) -> None:
    done = project.round(*args)

    assert done.code == 2
    assert not (done.out / "status.tsv").exists()


def test_the_round_names_every_tier_of_the_tier_matrix() -> None:
    script = in_checkout(REPO / "scripts" / "test" / "round.sh").read_text()
    tiers = (REPO / "scripts" / "guards" / "tiers.toml").read_text()
    order = next(line for line in script.splitlines() if line.startswith("ORDER=("))
    for name in ("unit", "integration", "db", "frontend", "cloning-eval", "smoke"):
        assert f"[tier.{name}]" in tiers
        assert f" {name} " in f" {order[7:-1]} ", f"{name} is not in the round's ORDER"
