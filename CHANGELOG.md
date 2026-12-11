# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed
- Upgraded GitHub Actions `actions/checkout` from `v4` (deprecated Node.js 20) to SHA-pinned `v7.0.1` (Node.js 24 native).
- Upgraded `.pre-commit-config.yaml` hooks (`ruff-pre-commit` to `v0.17.7`, `mirrors-mypy` to `v2.4.1`) to match `uv.lock`.
- Updated `Dockerfile` to `# syntax=docker/dockerfile:1` and Debian 13 (`trixie-slim`) base images.
- Updated default `GEMINI_MODEL` to `gemini-3.5-flash-lite` and aligned `pyproject.toml` dependency lower bounds with current locked releases.
- Migrated dependency, virtual environment, build, Docker, and GitHub Actions CI workflows from `venv + pip` to **Astral `uv`** with deterministic `uv.lock`, PEP 735 `[dependency-groups]`, `.python-version`, and `hatchling` build backend.

## [1.0.0] - 2026-12-02

### Added
- Hierarchical multi-agent system built with **Google ADK 2.x** (`triage_orchestrator`, `finops_specialist`, `capacity_sre_specialist`, `reliability_incident_specialist`) with native peer `transfer_to_agent` handoffs.
- Pluggable Ports & Adapters provider architecture (`PlatformDataProvider`, `ExchangeRateProvider`, `CloudStatusProvider`).
- Free keyless public API integrations (**Frankfurter ECB FX API**, **Google Cloud Status**, **GitHub Status v2**) with SSRF allow-list guards, TTL caching, and deterministic offline fallback.
- `PlatformObservabilityPlugin(BasePlugin)` with structured JSON logging, secret/PII redaction, correlation IDs, Prometheus metrics, output sanitization, and per-turn tool circuit breaker.
- Hardened FastAPI service (`/v1/chat`, `/metrics`, `/healthz`, `/readyz`), interactive CLI (`cloud-ops-cli`), and native `adk web` discovery package (`agents/cloud_ops_hub`).
- Automated unit, multi-turn ADK `Runner` handoff integration tests, ADK evaluation dataset, GitHub Actions CI pipeline, and non-root multi-stage `Dockerfile`.
