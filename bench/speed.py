#!/usr/bin/env python3
"""Замер скорости agents_lint: in-process и холодный запуск CLI на файлах разного размера."""
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import agents_lint  # noqa: E402

BASE = (ROOT / "examples/python-app/AGENTS.md").read_text("utf-8")
LINE = "- 2026-10-18: правило про `src/app.py` и команду `python -m unittest`.\n"


def bench(size_kb, reps=200):
    text = BASE + LINE * max(0, (size_kb * 1024 - len(BASE.encode())) // len(LINE.encode()))
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "AGENTS.md"
        p.write_text(text, "utf-8")
        t, tp = [], []
        for _ in range(reps):
            t0 = time.perf_counter()
            agents_lint.check(p, ROOT, check_paths=False)
            t.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            agents_lint.check(p, ROOT)
            tp.append((time.perf_counter() - t0) * 1000)
        cli = []
        for _ in range(20):
            t0 = time.perf_counter()
            subprocess.run([sys.executable, str(ROOT / "scripts/agents_lint.py"), "-q", "--no-paths", str(p)],
                           capture_output=True)
            cli.append((time.perf_counter() - t0) * 1000)
    return len(text.encode()) / 1024, statistics.median(t), sorted(t)[int(len(t) * .95)], statistics.median(tp), statistics.median(cli)


if __name__ == "__main__":
    print(f"Python {sys.version.split()[0]} on {sys.platform}")
    print("| Размер файла | check(), медиана | check(), p95 | + проверка путей, медиана | CLI целиком (холодный старт), медиана |")
    print("|---|---|---|---|---|")
    for kb in (1, 4, 16, 32, 128):
        size, med, p95, paths, cli = bench(kb)
        print(f"| {size:.1f} КиБ | {med:.2f} мс | {p95:.2f} мс | {paths:.2f} мс | {cli:.0f} мс |")
