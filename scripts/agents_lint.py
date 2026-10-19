#!/usr/bin/env python3
"""agents_lint: проверяет файл-контракт AGENTS.md / CLAUDE.md.

Только стандартная библиотека, Python 3.9+, Windows/macOS/Linux.

Коды выхода: 0 - ок, 1 - есть ошибки (или предупреждения при --strict), 2 - неверный запуск.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

__version__ = "0.1.0"

CANDIDATES = ("AGENTS.md", "CLAUDE.md")
# Codex по умолчанию читает не больше 32 КиБ инструкций проекта.
MAX_BYTES = 32 * 1024

# Обязательные разделы: ключ -> допустимые заголовки (регистр не важен).
REQUIRED_SECTIONS = {
    "project": ("project", "overview", "about", "stack", "о проекте", "проект", "стек"),
    "commands": ("commands", "build and test", "build & test", "setup", "команды", "сборка и тесты"),
    "conventions": ("conventions", "code style", "style", "соглашения", "стиль кода"),
    "boundaries": ("boundaries", "don'ts", "donts", "restrictions", "do not", "запреты", "ограничения", "нельзя"),
    "done": ("definition of done", "done", "acceptance", "готово", "критерии готовности", "definition of done (dod)"),
}
COMMAND_KEYS = ("test",)  # без команды тестов агенту нечем проверить себя

PLACEHOLDER_RE = re.compile(r"<[^<>\n]{2,80}>|\{\{[^}]+\}\}|\bTODO\b|\bTBD\b|\bFIXME\b")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
HTML_TAG_RE = re.compile(
    r"</?(?:a|b|i|p|br|hr|img|div|span|sub|sup|kbd|code|pre|em|strong|details|summary|table|tr|td|th|ul|ol|li)"
    r"(?:\s[^<>]*)?/?>", re.I)
FENCE_RE = re.compile(r"^(```|~~~)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
IMPORT_RE = re.compile(r"^@(\S+)\s*$")

SECRET_PATTERNS = {
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "OpenAI/Anthropic key": re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_\-]{20,}\b"),
    "Slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b"),
    "Private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
}


@dataclass
class Finding:
    level: str  # "error" | "warning"
    code: str
    message: str
    line: int = 0


@dataclass
class Report:
    file: str
    findings: list = field(default_factory=list)
    elapsed_ms: float = 0.0

    def add(self, level, code, message, line=0):
        self.findings.append(Finding(level, code, message, line))

    @property
    def errors(self):
        return [f for f in self.findings if f.level == "error"]

    @property
    def warnings(self):
        return [f for f in self.findings if f.level == "warning"]


def _norm(title: str) -> str:
    title = re.sub(r"[*_`]", "", title).strip().lower()
    return re.sub(r"^[\d.\s]+", "", title)  # "1. Commands" -> "commands"


def parse(text: str):
    """Возвращает (headings, sections, code_lines).

    headings: [(line_no, level, normalized_title)]
    sections: {normalized_title: [lines]} - текст под каждым заголовком.
    """
    headings, sections = [], {}
    current, in_fence = None, False
    for no, raw in enumerate(text.splitlines(), 1):
        if FENCE_RE.match(raw.strip()):
            in_fence = not in_fence
        if not in_fence:
            m = HEADING_RE.match(raw)
            if m:
                current = _norm(m.group(2))
                headings.append((no, len(m.group(1)), current))
                sections.setdefault(current, [])
                continue
        if current is not None:
            sections[current].append((no, raw))
    return headings, sections


def find_section(sections, aliases):
    for title in sections:
        for alias in aliases:
            if title == alias or title.startswith(alias + " ") or title.startswith(alias + ":"):
                return title
    return None


def extract_commands(lines):
    """Ищет строки вида '- Test: `pytest -q`' и команды в блоках кода."""
    cmds, in_fence = {}, False
    for no, raw in lines:
        s = raw.strip()
        if FENCE_RE.match(s):
            in_fence = not in_fence
            continue
        if in_fence:
            if s and not s.startswith("#"):
                cmds.setdefault("_block", []).append((no, s))
            continue
        m = re.match(r"^[-*+]?\s*\**([\w ]+?)\**\s*[:—-]\s*(.*)$", s)
        if m:
            key = m.group(1).strip().lower()
            codes = INLINE_CODE_RE.findall(m.group(2))
            if codes:
                cmds.setdefault(key, []).extend((no, c) for c in codes)
    return cmds


def check(path: Path, root: Path, check_commands=False, check_paths=True) -> Report:
    t0 = time.perf_counter()
    rep = Report(str(path))
    try:
        data = path.read_bytes()
    except OSError as e:
        rep.add("error", "E001", f"не удалось прочитать файл: {e}")
        return rep

    if len(data) > MAX_BYTES:
        rep.add("warning", "W101", f"файл {len(data)} байт > {MAX_BYTES}: часть агентов обрежет его")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        rep.add("error", "E002", "файл не в UTF-8")
        return rep

    stripped = text.strip()
    imports = [IMPORT_RE.match(l.strip()).group(1) for l in stripped.splitlines() if IMPORT_RE.match(l.strip())]
    imported_text = []
    for imp in imports:
        target = (path.parent / imp).resolve()
        if not target.is_file():
            rep.add("error", "E003", f"импорт @{imp}: файл не найден")
        else:
            imported_text.append(target.read_text("utf-8-sig", errors="replace"))
    # CLAUDE.md, состоящий только из импортов (@AGENTS.md), проверяем через импортируемый файл.
    if stripped and all(IMPORT_RE.match(l.strip()) or not l.strip() for l in stripped.splitlines()):
        rep.elapsed_ms = (time.perf_counter() - t0) * 1000
        return rep

    if not stripped:
        rep.add("error", "E004", "файл пуст")
        rep.elapsed_ms = (time.perf_counter() - t0) * 1000
        return rep

    visible = HTML_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    headings, sections = parse(visible)
    if imported_text:
        # Разделы из импортированных файлов (@AGENTS.md) засчитываются этому файлу.
        merged = "\n".join([visible] + [HTML_COMMENT_RE.sub("", t) for t in imported_text])
        _, sections = parse(merged)

    # 1. Обязательные разделы
    found = {}
    for key, aliases in REQUIRED_SECTIONS.items():
        title = find_section(sections, aliases)
        if title is None:
            rep.add("error", "E010", f"нет раздела «{key}» (допустимые заголовки: {', '.join(aliases[:3])}…)")
        else:
            found[key] = title
            body = [l for _, l in sections[title] if l.strip()]
            if not body:
                rep.add("warning", "W011", f"раздел «{title}» пустой")

    # 2. Команды
    if "commands" in found:
        cmds = extract_commands(sections[found["commands"]])
        for key in COMMAND_KEYS:
            in_block = any(re.search(r"\btest", c, re.I) for _, c in cmds.get("_block", []))
            if not in_block and not any(k.startswith(key) or k.startswith("тест") for k in cmds):
                rep.add("error", "E020", "в разделе Commands нет команды тестов (строка вида '- Test: `...`')")
        if not cmds:
            rep.add("error", "E021", "в разделе Commands не найдено ни одной команды в `обратных кавычках` или блоке кода")
        if check_commands:
            for key, items in cmds.items():
                for no, cmd in items:
                    if PLACEHOLDER_RE.search(cmd):
                        continue
                    exe = _first_word(cmd)
                    if exe and not _resolvable(exe, root):
                        rep.add("warning", "W022", f"команда «{cmd}»: «{exe}» не найдена в PATH", no)

    # 3. Незаполненные заглушки
    in_fence = False
    for no, line in enumerate(visible.splitlines(), 1):
        if FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            continue
        # В `коде` заглушкой считаем только целиком `<...>`, чтобы не ловить `List<T>`.
        spans = [c for c in INLINE_CODE_RE.findall(line) if re.fullmatch(r"<[^<>]+>|\{\{[^}]+\}\}", c.strip())]
        prose = INLINE_CODE_RE.sub(" ", line)
        for ph in spans + [m.group(0) for m in PLACEHOLDER_RE.finditer(prose)
                            if not HTML_TAG_RE.fullmatch(m.group(0))]:
            rep.add("error", "E030", f"незаполненная заглушка {ph!r}", no)

    # 4. Секреты (ищем по всему тексту, включая комментарии)
    for no, line in enumerate(text.splitlines(), 1):
        for name, rx in SECRET_PATTERNS.items():
            if rx.search(line):
                rep.add("error", "E040", f"похоже на секрет: {name}", no)

    # 5. Пути в `коде`, которых нет в репозитории
    if check_paths:
        for no, line in enumerate(visible.splitlines(), 1):
            for code in INLINE_CODE_RE.findall(line):
                if _looks_like_path(code) and not (root / code.rstrip("/")).exists():
                    rep.add("warning", "W050", f"путь `{code}` не найден в {root}", no)

    # 6. Дубли заголовков
    seen = {}
    for no, _lvl, title in headings:
        if title in seen:
            rep.add("warning", "W060", f"заголовок «{title}» повторяется (первый раз в строке {seen[title]})", no)
        else:
            seen[title] = no

    rep.elapsed_ms = (time.perf_counter() - t0) * 1000
    return rep


def _first_word(cmd: str) -> str:
    try:
        parts = shlex.split(cmd, posix=os.name != "nt")
    except ValueError:
        parts = cmd.split()
    while parts and re.match(r"^\w+=", parts[0]):  # FOO=1 npm test
        parts.pop(0)
    return parts[0] if parts else ""


def _resolvable(exe: str, root: Path) -> bool:
    if shutil.which(exe):
        return True
    p = (root / exe)
    return p.exists()


def _looks_like_path(s: str) -> bool:
    s = s.strip()
    if " " in s or s.startswith(("-", "$", "http", "@")) or PLACEHOLDER_RE.search(s):
        return False
    if s.endswith("/"):
        return True
    return "/" in s and bool(re.search(r"\.[A-Za-z0-9]{1,6}$", s))


SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "vendor"}


def discover(root: Path, recursive=False):
    if not recursive:
        return [root / n for n in CANDIDATES if (root / n).is_file()]
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        found.extend(Path(dirpath) / n for n in CANDIDATES if n in filenames)
    return found


def cross_checks(files, rep_by_file):
    by_dir = {}
    for f in files:
        by_dir.setdefault(f.parent, {})[f.name] = f
    for names in by_dir.values():
        if "AGENTS.md" not in names or "CLAUDE.md" not in names:
            continue
        claude = names["CLAUDE.md"]
        txt = claude.read_text("utf-8-sig", errors="replace")
        if not re.search(r"^@(\./)?AGENTS\.md\s*$", txt, re.M) and not claude.is_symlink():
            rep_by_file[str(claude)].add(
                "warning", "W070",
                "есть и AGENTS.md, и CLAUDE.md, но CLAUDE.md не импортирует @AGENTS.md: правила разойдутся")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="agents_lint", description="Проверка AGENTS.md / CLAUDE.md")
    ap.add_argument("paths", nargs="*", help="файлы или каталоги (по умолчанию текущий каталог)")
    ap.add_argument("-r", "--recursive", action="store_true", help="искать контракты во всех подкаталогах (монорепо)")
    ap.add_argument("--root", help="корень репозитория для проверки путей (по умолчанию каталог файла)")
    ap.add_argument("--strict", action="store_true", help="предупреждения считаются ошибками")
    ap.add_argument("--check-commands", action="store_true", help="проверить, что команды есть в PATH")
    ap.add_argument("--no-paths", action="store_true", help="не проверять существование путей")
    ap.add_argument("--json", action="store_true", help="вывод в JSON")
    ap.add_argument("-q", "--quiet", action="store_true", help="печатать только проблемы")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)

    targets = []
    for p in (args.paths or ["."]):
        p = Path(p)
        if p.is_dir():
            targets.extend(discover(p, args.recursive))
        elif p.is_file():
            targets.append(p)
        else:
            print(f"agents_lint: {p}: не найден", file=sys.stderr)
            return 2
    if not targets:
        msg = "не найден ни AGENTS.md, ни CLAUDE.md"
        if args.json:
            print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
        else:
            print(f"agents_lint: {msg}", file=sys.stderr)
        return 1

    reports = {}
    for t in targets:
        root = Path(args.root) if args.root else t.parent
        reports[str(t)] = check(t, root, args.check_commands, not args.no_paths)
    cross_checks(targets, reports)

    n_err = sum(len(r.errors) for r in reports.values())
    n_warn = sum(len(r.warnings) for r in reports.values())
    failed = n_err > 0 or (args.strict and n_warn > 0)

    if args.json:
        out = {
            "ok": not failed, "errors": n_err, "warnings": n_warn,
            "files": [{"file": r.file, "elapsed_ms": round(r.elapsed_ms, 3),
                       "findings": [asdict(f) for f in r.findings]} for r in reports.values()],
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for r in reports.values():
            for f in r.findings:
                loc = f"{r.file}:{f.line}" if f.line else r.file
                print(f"{loc}: {f.level} {f.code}: {f.message}")
            if not args.quiet and not r.findings:
                print(f"{r.file}: ok ({r.elapsed_ms:.1f} мс)")
        if not args.quiet or failed:
            print(f"Итого: ошибок {n_err}, предупреждений {n_warn}" + (" — FAIL" if failed else " — OK"))
    return 1 if failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:  # кириллица в консоли Windows
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass
    sys.exit(main())
