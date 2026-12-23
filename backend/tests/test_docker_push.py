"""scripts/docker_push.sh pushes nothing unless every selected image passes the contents check
and the vulnerability gate.

`docker` is a stand-in: every image exists, and `run` (the contents check's look inside) lists
whatever FAKE_CONTENTS names for the backend image. `trivy` is a stand-in that records its scans
and exits FAKE_TRIVY_EXIT (10: findings, as the gate asks for).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from tests.checkout import REPO, in_checkout

FAKE_DOCKER = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_LOG"
case "$*" in
    "image inspect"*"--format"*) echo 1000 ;;
    run*open_speakers-backend*) printf '%b' "$FAKE_CONTENTS" ;;
esac
exit 0
"""

FAKE_TRIVY = r"""#!/usr/bin/env bash
printf 'trivy %s\n' "$*" >> "$FAKE_LOG"
exit "${FAKE_TRIVY_EXIT:-0}"
"""


def _push(
    tmp_path: Path, contents: str, trivy_exit: int = 0
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy2(in_checkout(REPO / "scripts" / "docker_push.sh"), repo / "scripts")
    shutil.copytree(in_checkout(REPO / "scripts" / "release"), repo / "scripts" / "release")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    (bin_dir / "trivy").write_text(FAKE_TRIVY)
    (bin_dir / "trivy").chmod(0o755)
    log = tmp_path / "docker.log"
    result = subprocess.run(
        ["bash", str(repo / "scripts" / "docker_push.sh"), "9.9.9"],
        capture_output=True,
        text=True,
        env={
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "FAKE_LOG": str(log),
            "FAKE_CONTENTS": contents,
            "ONLY": "postgres,backend",
            "FAKE_TRIVY_EXIT": str(trivy_exit),
        },
        timeout=60,
        check=False,
    )
    return result, log.read_text().splitlines()


def test_an_image_with_tests_inside_stops_every_push(tmp_path: Path) -> None:
    result, calls = _push(tmp_path, "@names\\n./app/tests\\n@packages\\npytest==9.2.0\\n")
    assert result.returncode == 3, result.stdout + result.stderr
    assert not any(c.startswith(("push", "tag")) for c in calls)


def test_clean_images_are_checked_then_pushed_postgres_included(tmp_path: Path) -> None:
    result, calls = _push(tmp_path, "@packages\\nfastapi==0.168.3\\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "push davidamacey/openspeakers-postgres:9.9.9" in calls
    first_push = next(i for i, c in enumerate(calls) if c.startswith("push"))
    checks = [i for i, c in enumerate(calls) if c.startswith("run --rm --pull never")]
    assert len(checks) == 2 and max(checks) < first_push
    scans = [i for i, c in enumerate(calls) if c.startswith("trivy image") and "--exit-code" in c]
    assert len(scans) == 2 and max(scans) < first_push
    assert all("--ignore-unfixed" in calls[i] for i in scans)


def test_an_image_with_a_fixable_cve_stops_every_push(tmp_path: Path) -> None:
    result, calls = _push(tmp_path, "@packages\\nfastapi==0.168.3\\n", trivy_exit=10)
    assert result.returncode == 4, result.stdout + result.stderr
    assert "vulnerability gate" in result.stderr
    assert not any(c.startswith(("push", "tag")) for c in calls)
