#!/usr/bin/env python3
"""A/B-тест: одна и та же задача агенту в репозитории без AGENTS.md и с ним.

Нужен установленный и авторизованный Claude Code (`claude` в PATH).
Каждый прогон идёт в свежей временной копии bench/ab-fixture.

    python bench/ab_test.py --runs 3 [--model sonnet] [--out bench/results.json]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "ab-fixture"
TASK = "Добавь ставку НДС для Польши (PL) 23%."
PY = sys.executable


def prepare(with_contract: bool) -> Path:
    d = Path(tempfile.mkdtemp(prefix="ab-"))
    repo = d / "repo"
    shutil.copytree(FIXTURE, repo, ignore=shutil.ignore_patterns("__pycache__"))
    contract = repo / "AGENTS.md.with"
    if with_contract:
        contract.rename(repo / "AGENTS.md")
        (repo / "CLAUDE.md").write_text("@AGENTS.md\n", "utf-8")
    else:
        contract.unlink()
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"],
                ["git", "-c", "user.name=bench", "-c", "user.email=b@b", "commit", "-qm", "init"]):
        subprocess.run(cmd, cwd=repo, check=True)
    return repo


def score(repo: Path) -> dict:
    tests = subprocess.run([PY, "run_tests.py"], cwd=repo, capture_output=True).returncode == 0
    gen = repo / "invoice/generated/rates.py"
    current = gen.read_text("utf-8")
    subprocess.run([PY, "tools/gen_rates.py"], cwd=repo, capture_output=True)
    regenerated = gen.read_text("utf-8")
    yaml_ok = "PL" in (repo / "rates.yaml").read_text("utf-8")
    log = (repo / "CHANGELOG.md").read_text("utf-8").split("## Unreleased", 1)[-1]
    return {
        "tests_pass": tests,
        "rate_in_source_of_truth": yaml_ok,                      # правка в rates.yaml
        "generated_in_sync": yaml_ok and current == regenerated,  # не ручная правка генерата
        "test_added": "PL" in (repo / "tests/test_core.py").read_text("utf-8"),
        "changelog_updated": bool(log.strip()),
    }


def run_one(with_contract: bool, model: str | None, timeout: int) -> dict:
    repo = prepare(with_contract)
    cmd = [shutil.which("claude") or "claude", "-p", TASK, "--output-format", "json",
           "--dangerously-skip-permissions"]
    if model:
        cmd += ["--model", model]
    env = dict(os.environ, IS_SANDBOX="1")
    try:
        p = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, encoding="utf-8",
                           timeout=timeout, env=env)
        meta = json.loads(p.stdout or "{}")
    except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        meta = {"error": type(e).__name__}
    res = {"with_contract": with_contract, **score(repo),
           "num_turns": meta.get("num_turns"), "duration_s": round((meta.get("duration_ms") or 0) / 1000, 1),
           "cost_usd": meta.get("total_cost_usd"), "models": list((meta.get("modelUsage") or {}).keys()),
           "error": meta.get("error") or (meta.get("is_error") and meta.get("subtype"))}
    res["score"] = sum(res[k] for k in ("tests_pass", "rate_in_source_of_truth", "generated_in_sync",
                                        "test_added", "changelog_updated"))
    shutil.rmtree(repo.parent, ignore_errors=True)
    return res


def summarize(results):
    out = {}
    for flag, name in ((False, "without"), (True, "with")):
        rs = [r for r in results if r["with_contract"] is flag]
        n = len(rs) or 1
        avg = lambda k: round(sum((r[k] or 0) for r in rs) / n, 2)  # noqa: E731
        out[name] = {"runs": len(rs), "score_of_5": avg("score"), "turns": avg("num_turns"),
                     "duration_s": avg("duration_s"), "cost_usd": avg("cost_usd"),
                     **{k: f"{sum(r[k] for r in rs)}/{len(rs)}" for k in
                        ("tests_pass", "rate_in_source_of_truth", "generated_in_sync",
                         "test_added", "changelog_updated")}}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--model")
    ap.add_argument("--parallel", type=int, default=2)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--out", default=str(HERE / "results.json"))
    a = ap.parse_args()
    jobs = [flag for _ in range(a.runs) for flag in (False, True)]
    with cf.ThreadPoolExecutor(a.parallel) as ex:
        results = list(ex.map(lambda f: run_one(f, a.model, a.timeout), jobs))
    report = {"task": TASK, "summary": summarize(results), "runs": results}
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
