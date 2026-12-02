PYTHON := .venv/bin/python
PYTEST := .venv/bin/pytest
RUFF := .venv/bin/ruff
MYPY := .venv/bin/mypy
ADK := .venv/bin/adk

.PHONY: help install lint format typecheck test test-live eval run-cli run-api run-adk-web quality

help:
	@echo "Comandos disponíveis:"
	@echo "  make install       - Instala o pacote em modo editável e dependências dev no .venv"
	@echo "  make lint          - Executa Ruff lint + security checks (Bandit rules)"
	@echo "  make format        - Formata o código com Ruff"
	@echo "  make typecheck     - Executa verificação estática de tipos com Mypy"
	@echo "  make test          - Executa testes unitários + integração com cobertura >= 85%"
	@echo "  make test-live     - Executa avaliação end-to-end com Google Gemini Free Tier"
	@echo "  make quality       - Executa todo o gate de CI (lint + format check + mypy + test)"
	@echo "  make run-cli       - Inicia o chat interativo no terminal"
	@echo "  make run-api       - Inicia a API FastAPI (127.0.0.1:8080)"
	@echo "  make run-adk-web   - Inicia a interface visual oficial do Google ADK (adk web)"

install:
	.venv/bin/pip install -e ".[dev]"

lint:
	$(RUFF) check src tests agents

format:
	$(RUFF) format src tests agents

typecheck:
	$(MYPY) src

test:
	$(PYTEST) --cov=src/cloud_ops_agents --cov-report=term-missing

test-live:
	$(PYTEST) -m live -v

quality: lint typecheck test
	$(RUFF) format --check src tests agents

run-cli:
	PYTHONPATH=src $(PYTHON) -m cloud_ops_agents.cli

run-api:
	PYTHONPATH=src $(PYTHON) -c "from cloud_ops_agents.api.app import run_server; run_server()"

run-adk-web:
	PYTHONPATH=src $(ADK) web agents --host 127.0.0.1 --port 8000
