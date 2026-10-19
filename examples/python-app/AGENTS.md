# AGENTS.md

## Project

- Назначение: CLI-утилита, которая конвертирует CSV в JSON.
- Стек: Python 3.11, только стандартная библиотека, тесты на `unittest`.
- Ключевые каталоги: `src/` (код), `tests/` (тесты).

## Commands

- Setup: `python -m pip install -e .`
- Test: `python -m unittest discover -s tests`
- Lint: `python -m pyflakes src`

## Conventions

- Функции и переменные в snake_case, типы в аннотациях обязательны.
- Коммиты в формате Conventional Commits (`feat:`, `fix:`, `docs:`).
- Меняя поведение, добавляйте тест в `tests/`.

## Boundaries

- Не добавлять сторонние зависимости.
- Не коммитить `.env` и тестовые данные с персональными данными.

## Definition of Done

- `python -m unittest discover -s tests` проходит.
- Новая функция покрыта тестом.
- В PR описано, что было и что стало.

## Lessons

- 2026-10-18: агент запускал `pytest`, которого нет в проекте; тесты только через unittest.
