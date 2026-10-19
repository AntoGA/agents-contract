import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import agents_lint  # noqa: E402

GOOD = (ROOT / "examples" / "python-app" / "AGENTS.md").read_text("utf-8")


def codes(text, name="AGENTS.md", **kw):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / name
        p.write_text(text, "utf-8")
        rep = agents_lint.check(p, Path(d), **kw)
        return {f.code for f in rep.findings}


class LintTests(unittest.TestCase):
    def test_good_example_has_no_errors(self):
        rep = agents_lint.check(ROOT / "examples/python-app/AGENTS.md", ROOT / "examples/python-app")
        self.assertEqual(rep.findings, [])

    def test_template_is_flagged_until_filled(self):
        rep = agents_lint.check(ROOT / "templates/AGENTS.md", ROOT / "templates", check_paths=False)
        self.assertIn("E030", {f.code for f in rep.findings})

    def test_missing_section(self):
        self.assertIn("E010", codes(GOOD.replace("## Boundaries", "## Misc")))

    def test_missing_test_command(self):
        self.assertIn("E020", codes(GOOD.replace("- Test: `python -m unittest discover -s tests`\n", "")))

    def test_secret_detected_even_in_comment(self):
        self.assertIn("E040", codes(GOOD + "\n<!-- ghp_" + "a" * 36 + " -->\n"))

    def test_generic_type_in_code_is_not_placeholder(self):
        self.assertNotIn("E030", codes(GOOD + "\n- Используйте `List<String>` и <br> в тексте.\n"))

    def test_russian_headings(self):
        ru = GOOD.replace("## Project", "## О проекте").replace("## Commands", "## Команды") \
            .replace("## Conventions", "## Соглашения").replace("## Boundaries", "## Запреты") \
            .replace("## Definition of Done", "## Критерии готовности")
        self.assertNotIn("E010", codes(ru))

    def test_headings_inside_code_fence_ignored(self):
        self.assertIn("E010", codes("```\n## Project\n## Commands\n```\n"))

    def test_too_big(self):
        self.assertIn("W101", codes(GOOD + "x" * 40000))

    def test_import_only_claude_md(self):
        self.assertIn("E003", codes("@AGENTS.md\n", name="CLAUDE.md"))

    def test_claude_md_with_import_and_extra_rules(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "AGENTS.md").write_text(GOOD, "utf-8")
            p = Path(d, "CLAUDE.md")
            p.write_text("@AGENTS.md\n\n## Claude\n\n- Сначала план, потом код.\n", "utf-8")
            self.assertEqual(agents_lint.check(p, Path(d)).findings, [])

    def test_test_command_in_code_block(self):
        block = GOOD.replace("- Test: `python -m unittest discover -s tests`\n",
                             "```bash\npython -m unittest discover -s tests\n```\n")
        self.assertNotIn("E020", codes(block))

    def test_missing_path_warning(self):
        self.assertIn("W050", codes(GOOD + "\nСм. `docs/arch.md`.\n"))

    def test_recursive_and_claude_without_import(self):
        lint = str(ROOT / "scripts/agents_lint.py")
        with tempfile.TemporaryDirectory() as d:
            sub = Path(d, "packages", "api")
            sub.mkdir(parents=True)
            Path(sub, "AGENTS.md").write_text(GOOD, "utf-8")
            Path(sub, "CLAUDE.md").write_text(GOOD, "utf-8")
            r = subprocess.run([sys.executable, lint, "--json", "--no-paths", "-r", d],
                               capture_output=True, text=True, encoding="utf-8")
            out = json.loads(r.stdout)
            self.assertEqual(len(out["files"]), 2)
            self.assertIn("W070", {f["code"] for x in out["files"] for f in x["findings"]})

    def test_cli_json_and_exit_codes(self):
        lint = str(ROOT / "scripts/agents_lint.py")
        ok = subprocess.run([sys.executable, lint, "--json", str(ROOT / "examples/python-app")],
                            capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertTrue(json.loads(ok.stdout)["ok"])
        bad = subprocess.run([sys.executable, lint, str(ROOT / "templates")], capture_output=True)
        self.assertEqual(bad.returncode, 1)
        with tempfile.TemporaryDirectory() as d:
            none = subprocess.run([sys.executable, lint, d], capture_output=True)
            self.assertEqual(none.returncode, 1)


if __name__ == "__main__":
    unittest.main()
