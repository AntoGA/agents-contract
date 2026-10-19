#!/usr/bin/env bash
# SessionStart-хук для Claude Code: ставит зависимости, проверяет контракт, гоняет тесты.
# Всё, что напечатано в stdout, агент получает как контекст в начале сессии.
# Переменные: AGENTS_SETUP / AGENTS_TEST - команды; AGENTS_SKIP_TESTS=1 - не гонять тесты.
set -u
cd "${CLAUDE_PROJECT_DIR:-$(pwd)}" || exit 0
PY=$(command -v python3 || command -v python || true)
HERE="$(cd "$(dirname "$0")" && pwd)"

echo "## Проверка среды (SessionStart)"
if [ -n "$PY" ]; then
  "$PY" "$HERE/agents_lint.py" -q . && echo "- AGENTS.md: ok" || echo "- AGENTS.md: есть замечания, см. выше"
else
  echo "- python не найден, проверка AGENTS.md пропущена"
fi

if [ -n "${AGENTS_SETUP:-}" ]; then
  if bash -c "$AGENTS_SETUP" >/tmp/agents-setup.log 2>&1; then echo "- Setup: ok"
  else echo "- Setup: FAIL (хвост лога):"; tail -n 20 /tmp/agents-setup.log; fi
fi

if [ -n "${AGENTS_TEST:-}" ] && [ "${AGENTS_SKIP_TESTS:-0}" != "1" ]; then
  if bash -c "$AGENTS_TEST" >/tmp/agents-test.log 2>&1; then echo "- Тесты: зелёные до начала работы"
  else echo "- Тесты: КРАСНЫЕ ещё до изменений (хвост лога):"; tail -n 20 /tmp/agents-test.log; fi
fi
exit 0  # хук не должен блокировать старт сессии
