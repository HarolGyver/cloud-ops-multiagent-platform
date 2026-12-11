# Contributing Guide

## Development Standards

- **Branching**: Create short-lived feature branches from `main` (e.g., `feat/bigquery-provider`, `fix/fx-cache-ttl`).
- **Commit Messages**: Follow [Conventional Commits](https://www.conventionalcommits.org/):
  - `feat(finops): add commitment utilization analysis tool`
  - `fix(api): tighten correlation id header validation`
  - `test(handoff): add multi-turn reliability trajectory test`
- **Gerenciamento de Dependências (`uv`)**: Use sempre `uv add <pacote>` (produção) ou `uv add --group dev <pacote>` (desenvolvimento) e commite o `uv.lock` atualizado. Nunca edite dependências sem sincronizar o lockfile (`uv sync --locked`).
- **Code Quality Gate**: Before opening a PR, run:
  ```bash
  make quality
  ```
  All PRs must pass `uv run ruff check`, `uv run ruff format --check`, `uv run mypy src`, and `uv run pytest` with >= 85% coverage.
- **Security**: Never commit `.env` files, API keys, or real production telemetry exports. Add unit tests for any new input validation or guardrail rule.
