UV := uv

.PHONY: help sync lock lint format typecheck test test-live quality run-cli run-api run-adk-web

help:
	@echo "Comandos disponíveis (gerenciados com uv):"
	@echo "  make sync          - Sincroniza ambiente .venv a partir do uv.lock (determinístico)"
	@echo "  make lock          - Atualiza o arquivo uv.lock conforme pyproject.toml"
	@echo "  make lint          - Executa Ruff lint + security checks (Bandit rules)"
	@echo "  make format        - Formata o código com Ruff"
	@echo "  make typecheck     - Executa verificação estática de tipos com Mypy"
	@echo "  make test          - Executa testes unitários + integração com cobertura >= 85%"
	@echo "  make test-live     - Executa avaliação end-to-end com Google Gemini Free Tier"
	@echo "  make quality       - Executa todo o gate de CI (lint + format check + mypy + test)"
	@echo "  make run-cli       - Inicia o chat interativo no terminal"
	@echo "  make run-api       - Inicia a API FastAPI (127.0.0.1:8080)"
	@echo "  make run-adk-web   - Inicia a interface visual oficial do Google ADK (adk web)"

sync:
	$(UV) sync --locked

lock:
	$(UV) lock

lint:
	$(UV) run --no-sync ruff check src tests agents

format:
	$(UV) run --no-sync ruff format src tests agents

typecheck:
	$(UV) run --no-sync mypy src

test:
	$(UV) run --no-sync pytest --cov=src/cloud_ops_agents --cov-report=term-missing

test-live:
	$(UV) run --no-sync pytest -m live -v

quality: lint typecheck test
	$(UV) run --no-sync ruff format --check src tests agents

run-cli:
	$(UV) run --no-sync cloud-ops-cli

run-api:
	$(UV) run --no-sync cloud-ops-api

run-adk-web:
	$(UV) run --no-sync adk web agents --host 127.0.0.1 --port 8000
