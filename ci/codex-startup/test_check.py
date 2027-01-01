import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import check

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import agents_lint


def simulated_report(case, workspace):
    # Deliberately synthetic: this is not native Codex evidence.
    _, _, budget, status = check.CASES[case]
    return dict(schema_version="1", tool="agent-relay-ci", common_version="0.1.4",
                codex_version="0.164.0", package_sha256=check.SHA, status=status,
                receipt="NOT_TESTED", compliance="NOT_TESTED", package_download_started=True,
                cli_install_started=True, inspection_started=True, auth_file_created=False,
                runner_tracking_inherited=True, effective_project_doc_max_bytes=budget,
                inspection=dict(status="INSPECTED", model_turn_requests=0,
                                native_servers_started=2, native_servers_closed=2,
                                cleanup_confirmed=True, snapshot_stable=True),
                required=check.expected_rows(case, workspace), failures={
                    "budget-overflow": [{"path": "child/AGENTS.md", "code": "required_source_not_full"}],
                    "missing": [{"path": "child/AGENTS.md", "code": "required_source_not_listed"}],
                }.get(case, []))


class Controls(unittest.TestCase):
    def test_all_cases(self):
        for case, (_, _, budget, status) in check.CASES.items():
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                ws = Path(tmp) if budget is not None else ROOT
                check.prepare(case, ws)
                report = simulated_report(case, ws)
                check.verify(case, ws, report, status, "success" if status == "PASSED" else "failure")
                if budget is not None:
                    fixture = ws / check.FIXTURE
                    self.assertEqual(subprocess.check_output(["git", "-C", str(fixture), "status", "--porcelain"]), b"")
                    self.assertEqual((fixture / "AGENTS.md").stat().st_size, 24000)
                    self.assertEqual((fixture / ".codex/config.toml").read_text(), f"project_doc_max_bytes = {budget}\n")
                    if case != "missing":
                        self.assertEqual((fixture / "child/AGENTS.md").stat().st_size, 18000)
                    else:
                        self.assertFalse((fixture / "child/AGENTS.md").exists())

    def test_w101_is_not_cumulative(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            check.prepare("budget-overflow", ws)
            fixture = ws / check.FIXTURE
            paths = [fixture / "AGENTS.md", fixture / "child/AGENTS.md"]
            self.assertEqual(sum(p.stat().st_size for p in paths), 42000)
            for p in paths:
                result = agents_lint.check(p, p.parent, check_paths=False)
                self.assertEqual(result.findings, [])
            self.assertEqual(check.expected_rows("budget-overflow", ws)[1]["examined_bytes"], 8768)

    def test_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            case = "budget-overflow"
            check.prepare(case, ws)
            base = simulated_report(case, ws)
            for label, mutate in {
                "wrong failure": lambda r: r.update(failures=[{"code": "official_cli_install_failed"}]),
                "inconclusive": lambda r: r.update(status="INCONCLUSIVE"),
                "wrong bytes": lambda r: r["required"][1].update(examined_bytes=8767),
                "not listed": lambda r: r["required"][1].update(native_listed=False),
                "wrong budget": lambda r: r.update(effective_project_doc_max_bytes=65536),
                "turn": lambda r: r["inspection"].update(model_turn_requests=1),
                "no cleanup": lambda r: r["inspection"].update(cleanup_confirmed=False),
                "receipt claim": lambda r: r.update(receipt="RECEIVED"),
                "missing report": lambda r: r.clear(),
            }.items():
                with self.subTest(label=label):
                    report = copy.deepcopy(base)
                    mutate(report)
                    with self.assertRaises(ValueError):
                        check.verify(case, ws, report, "REJECTED", "failure")
            with self.assertRaises(ValueError):
                check.verify(case, ws, base, "REJECTED", "success")
            with self.assertRaises(ValueError):
                check.verify(case, ws, base, "", "failure")


if __name__ == "__main__":
    unittest.main()
