# AGENTS.md

## Project

- Назначение: шаблон контракта AGENTS.md для ИИ-агентов, линтер и SessionStart-хук.
- Стек: Python 3.9+, только стандартная библиотека; хуки на bash и PowerShell.
- Ключевые каталоги: `scripts/` (линтер и хуки), `templates/` (шаблоны), `tests/`, `bench/`.

## Commands

- Test: `python -m unittest discover -s tests -v`
- Lint contract: `python scripts/agents_lint.py --strict .`
- Speed bench: `python bench/speed.py`

## Conventions

- Сообщения линтера на русском, у каждой проверки свой код (`E0xx` ошибка, `W0xx` предупреждение).
- Новая проверка добавляется вместе с тестом в `tests/test_agents_lint.py` и строкой в таблице кодов в `README.md`.
- Скрипты должны работать на Windows, macOS и Linux.

## Boundaries

- Не добавлять сторонние зависимости в `scripts/agents_lint.py`.
- Не менять цифры бенчмарков в `README.md` без перезапуска `bench/`.

## Definition of Done

- Тесты зелёные, `python scripts/agents_lint.py --strict .` без замечаний.
- README отражает изменение.
