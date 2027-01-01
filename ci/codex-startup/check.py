#!/usr/bin/env python3
"""Fixture preparation and fail-closed assertions for the optional Codex CI."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

FIXTURE = ".relay-fixture"
CASES = {
    "root": (".", ("AGENTS.md",), None, "PASSED"),
    "example": ("examples/python-app", ("AGENTS.md", "examples/python-app/AGENTS.md"), None, "PASSED"),
    "nested-full": (FIXTURE + "/child", ("AGENTS.md", "child/AGENTS.md"), 65536, "PASSED"),
    "budget-overflow": (FIXTURE + "/child", ("AGENTS.md", "child/AGENTS.md"), 32768, "REJECTED"),
    "missing": (FIXTURE + "/child", ("AGENTS.md", "child/AGENTS.md"), 32768, "REJECTED"),
}
SHA = "d21cf2f75c069b244b212f8988085d952b2159e4e07842ed806235c52998dcda"
HEADER = b"""# Synthetic AGENTS.md

## Project
Synthetic test only.

## Commands
- Test: `python -m unittest`

## Conventions
Use plain ASCII.

## Boundaries
Do not modify this guidance.

## Definition of Done
Check the expected result.

"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, stdout=subprocess.DEVNULL)


def contents(size):
    # Non-whitespace prefixes and exact byte lengths; no multibyte boundary effects.
    return HEADER + b"x" * (size - len(HEADER) - 1) + b"\n"


def prepare(case, workspace):
    project, required, budget, _ = CASES[case]
    if budget is not None:
        root = workspace / FIXTURE
        root.mkdir()  # refuse collisions; never overwrite anything
        (root / "child").mkdir()
        (root / ".codex").mkdir()
        (root / ".codex/config.toml").write_bytes(
            f"project_doc_max_bytes = {budget}\n".encode("ascii"))
        (root / "AGENTS.md").write_bytes(contents(24000))
        if case != "missing":
            (root / "child/AGENTS.md").write_bytes(contents(18000))
        else:
            (root / "child/.gitkeep").touch()
        # A separate committed Git project inside the caller checkout; the
        # real repository's guidance and config cannot consume its budget.
        git(root, "init", "-q")
        git(root, "add", ".")
        git(root, "-c", "user.name=Codex CI", "-c", "user.email=ci@example.invalid",
            "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
            "commit", "-qm", "Synthetic startup control")
    else:
        require((workspace / project).is_dir(), "startup directory missing")
        for path in required:
            require((workspace / path).is_file(), "required source missing before inspection")
    return project, required


def expected_rows(case, workspace):
    _, required, budget, _ = CASES[case]
    root = workspace / FIXTURE if budget is not None else workspace
    rows = []
    for path in required:
        p = root / path
        if case == "missing" and path == "child/AGENTS.md":
            require(not p.exists(), "missing fixture unexpectedly exists")
            rows.append(dict(path=path, native_listed=False, estimated_status="MISSING",
                             file_bytes=None, examined_bytes=None, full_estimate=False))
        else:
            size = p.stat().st_size
            if budget is not None:
                require(size == (24000 if path == "AGENTS.md" else 18000), "fixture size changed")
            partial = case == "budget-overflow" and path == "child/AGENTS.md"
            rows.append(dict(path=path, native_listed=True,
                             estimated_status="TRUNCATED" if partial else "FULL",
                             file_bytes=size, examined_bytes=8768 if partial else size,
                             full_estimate=not partial))
    return rows


def verify(case, workspace, report, status, outcome):
    _, _, budget, expected = CASES[case]
    require(status == expected and report.get("status") == expected, "unexpected relay status")
    require(outcome == ("success" if expected == "PASSED" else "failure"),
            "unexpected action outcome")
    metadata = {
        "schema_version": "1", "tool": "agent-relay-ci", "common_version": "0.1.4",
        "codex_version": "0.164.0", "package_sha256": SHA,
        "receipt": "NOT_TESTED", "compliance": "NOT_TESTED",
        "package_download_started": True, "cli_install_started": True,
        "inspection_started": True, "auth_file_created": False,
        "runner_tracking_inherited": True,
    }
    require(all(report.get(k) == v for k, v in metadata.items()), "report metadata mismatch")
    inspection = {"status": "INSPECTED", "model_turn_requests": 0,
                  "native_servers_started": 2, "native_servers_closed": 2,
                  "cleanup_confirmed": True, "snapshot_stable": True}
    require(report.get("inspection") == inspection, "native inspection unconfirmed")
    if budget is not None:
        require(report.get("effective_project_doc_max_bytes") == budget, "wrong effective budget")
    require(report.get("required") == expected_rows(case, workspace), "required source evidence mismatch")
    failure = {
        "budget-overflow": [{"path": "child/AGENTS.md", "code": "required_source_not_full"}],
        "missing": [{"path": "child/AGENTS.md", "code": "required_source_not_listed"}],
    }.get(case, [])
    require(report.get("failures") == failure, "unexpected rejection reason")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "verify"])
    parser.add_argument("case", choices=CASES)
    args = parser.parse_args()
    workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    if args.command == "prepare":
        project, required = prepare(args.case, workspace)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            stream.write("project=" + project + "\nrequired<<RELAY_REQUIRED\n"
                         + "\n".join(required) + "\nRELAY_REQUIRED\n")
    else:
        raw = os.environ["RELAY_REPORT"]
        require(bool(raw), "relay report missing (setup or execution failure)")
        path = Path(raw).resolve(strict=True)
        temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        require(temp in path.parents and path.name == "result.json" and path.is_file(),
                "report not in runner temporary directory")
        require(path.stat().st_size <= 65536, "report too large")
        report = json.loads(path.read_text("utf-8"))
        verify(args.case, workspace, report, os.environ["RELAY_STATUS"], os.environ["RELAY_OUTCOME"])
    print(f"{args.case}: {args.command} OK")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Codex startup harness: {exc}", file=sys.stderr)
        sys.exit(1)
