"""scripts/release/trivy_gate.sh passes Trivy the flags each scan mode takes and reports honestly.

A fake `trivy` records its arguments; the gate's own exit codes and arguments are what is checked.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from tests.checkout import in_checkout

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "release" / "trivy_gate.sh"

FAKE_TRIVY = """#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
ignored = ""
if "--ignorefile" in args:
    path = args[args.index("--ignorefile") + 1]
    ignored = open(path).read() if path else ""
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps({"args": args, "ignored": ignored.split()}) + "\\n")
report = "--format" in args
with open(os.environ["FAKE_LOG"]) as log:
    calls = sum(1 for _ in log)
if calls <= int(os.environ.get("FAKE_LOCKED_CALLS", "0")):
    print("FATAL cache may be in use by another process: timeout", file=sys.stderr)
    sys.exit(1)
sys.exit(int(os.environ.get("FAKE_REPORT_EXIT" if report else "FAKE_EXIT", "0")))
"""


def _gate(
    tmp_path: Path, *args: str, allowlist: str = "", env: dict[str, str] | None = None
) -> tuple[subprocess.CompletedProcess[str], list[dict]]:
    fake = tmp_path / "bin" / "trivy"
    fake.parent.mkdir(exist_ok=True)
    fake.write_text(FAKE_TRIVY)
    fake.chmod(0o755)
    (fake.parent / "sleep").write_text("#!/bin/sh\nexit 0\n")
    (fake.parent / "sleep").chmod(0o755)
    listed = tmp_path / "allowlist.txt"
    listed.write_text(allowlist)
    log = tmp_path / "calls"
    base = {k: v for k, v in os.environ.items() if k not in ("TRIVY_TIMEOUT", "SCAN_SEVERITY")}
    result = subprocess.run(
        ["bash", str(in_checkout(SCRIPT)), "--allowlist", str(listed), *args],
        env=base
        | {"PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}", "FAKE_LOG": str(log)}
        | (env or {}),
        capture_output=True,
        text=True,
        check=False,
    )
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return result, calls


def _values(args: list[str], flag: str) -> list[str]:
    return [args[i + 1] for i, arg in enumerate(args) if arg == flag]


def test_config_scan_gets_only_the_flags_trivy_config_takes(tmp_path: Path) -> None:
    result, calls = _gate(tmp_path, "config", ".")
    assert result.returncode == 0, result.stderr
    args = calls[0]["args"]
    assert args[0] == "config" and args[-1] == "."
    refused = {"--no-progress", "--scanners", "--ignore-unfixed", "--file-patterns"}
    assert not refused & set(args)
    assert {".claude", "frontend/node_modules"} <= set(_values(args, "--skip-dirs"))


def test_fs_scan_reads_every_backend_lock_and_skips_other_checkouts(tmp_path: Path) -> None:
    result, calls = _gate(tmp_path, "fs", ".")
    assert result.returncode == 0, result.stderr
    args = calls[0]["args"]
    assert {".claude", "frontend/node_modules"} <= set(_values(args, "--skip-dirs"))
    (pattern,) = _values(args, "--file-patterns")
    analyzer, regex = pattern.split(":", 1)
    assert analyzer == "pip"
    locks = sorted(in_checkout(SCRIPT.parents[2] / "backend").glob("requirements*.lock"))
    assert len(locks) >= 8
    assert [lock.name for lock in locks if not re.search(regex, f"backend/{lock.name}")] == []


@pytest.mark.parametrize(("env", "timeout"), [({}, "30m"), ({"TRIVY_TIMEOUT": "45m"}, "45m")])
def test_an_image_scan_waits_long_enough_for_a_gpu_image(
    tmp_path: Path, env: dict[str, str], timeout: str
) -> None:
    result, calls = _gate(tmp_path, "image", "some:latest", env=env)
    assert result.returncode == 0, result.stderr
    args = calls[0]["args"]
    assert _values(args, "--timeout") == [timeout]
    assert "--skip-dirs" not in args


@pytest.mark.parametrize(("trivy_exit", "gate_exit"), [(0, 0), (10, 1), (1, 2), (2, 2)])
def test_a_scan_that_could_not_run_is_not_reported_as_findings_or_clean(
    tmp_path: Path, trivy_exit: int, gate_exit: int
) -> None:
    result, calls = _gate(tmp_path, "fs", ".", env={"FAKE_EXIT": str(trivy_exit)})
    assert result.returncode == gate_exit, result.stderr
    assert _values(calls[0]["args"], "--exit-code") == ["10"]


def test_ignore_unfixed_is_refused_for_a_config_scan(tmp_path: Path) -> None:
    result, calls = _gate(tmp_path, "--ignore-unfixed", "config", ".")
    assert result.returncode == 2
    assert "--ignore-unfixed" in result.stderr
    assert calls == []


def test_the_report_holds_everything_the_gate_leaves_out(tmp_path: Path) -> None:
    result, calls = _gate(
        tmp_path,
        "--ignore-unfixed",
        "--report",
        "report.json",
        "image",
        "some:latest",
        allowlist="CVE-2000-0001 # not reachable: no server\n",
    )
    assert result.returncode == 0, result.stderr
    report, gate = calls
    assert _values(report["args"], "--format") == ["json"]
    assert _values(report["args"], "--output") == ["report.json"]
    assert "--ignore-unfixed" not in report["args"] and report["ignored"] == []
    assert "--ignore-unfixed" in gate["args"] and gate["ignored"] == ["CVE-2000-0001"]


def test_a_report_that_cannot_be_written_stops_the_gate(tmp_path: Path) -> None:
    result, calls = _gate(
        tmp_path, "--report", "report.json", "fs", ".", env={"FAKE_REPORT_EXIT": "1"}
    )
    assert result.returncode == 2
    assert len(calls) == 1


def test_an_allowlist_line_without_a_reason_is_rejected(tmp_path: Path) -> None:
    result, calls = _gate(tmp_path, "fs", ".", allowlist="CVE-2000-0001\n")
    assert result.returncode == 2
    assert "reason" in result.stderr
    assert calls == []


def test_every_line_of_the_repository_allowlist_has_a_reason(tmp_path: Path) -> None:
    listed = in_checkout(SCRIPT.parent / "trivy-allowlist.txt")
    result, calls = _gate(tmp_path, "fs", ".", allowlist=listed.read_text())
    assert result.returncode == 0, result.stderr
    assert len(calls) == 1


def test_a_scan_waits_for_a_cache_another_project_holds(tmp_path: Path) -> None:
    # Trivy's cache takes one scan at a time, and the gates of every project on the machine share it.
    result, calls = _gate(tmp_path, "fs", ".", env={"FAKE_LOCKED_CALLS": "2"})

    assert result.returncode == 0, result.stderr
    assert len(calls) == 3
    assert "in use by another scan" in result.stderr


def test_the_report_scan_waits_for_the_cache_too(tmp_path: Path) -> None:
    report = tmp_path / "report.json"
    result, calls = _gate(
        tmp_path, "--report", str(report), "fs", ".", env={"FAKE_LOCKED_CALLS": "1"}
    )

    assert result.returncode == 0, result.stderr
    assert ["--format" in c["args"] for c in calls] == [True, True, False]


def test_the_wait_for_the_cache_ends_at_its_deadline(tmp_path: Path) -> None:
    result, calls = _gate(
        tmp_path, "fs", ".", env={"FAKE_LOCKED_CALLS": "99", "TRIVY_LOCK_WAIT": "0"}
    )

    assert result.returncode == 2
    assert len(calls) == 1
