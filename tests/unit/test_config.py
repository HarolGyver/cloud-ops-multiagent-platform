"""Unit tests for typed settings and fail-closed security configuration."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cloud_ops_agents.config import Settings, get_settings, reset_settings_cache


@pytest.mark.unit
def test_cors_wildcard_is_rejected() -> None:
    with pytest.raises(ValidationError, match="Wildcard"):
        Settings(API_CORS_ORIGINS="*")


@pytest.mark.unit
def test_database_backend_requires_db_url() -> None:
    with pytest.raises(ValidationError, match="SESSION_DB_URL"):
        Settings(SESSION_BACKEND="database", SESSION_DB_URL=None)


@pytest.mark.unit
def test_production_fails_closed_without_api_auth_key() -> None:
    cfg = Settings(APP_ENV="production", API_AUTH_KEY=None)
    with pytest.raises(RuntimeError, match="mandatory"):
        cfg.resolve_api_auth_key()


@pytest.mark.unit
def test_dev_generates_ephemeral_api_auth_key_when_unset() -> None:
    cfg = Settings(APP_ENV="development", API_AUTH_KEY=None)
    key = cfg.resolve_api_auth_key()
    assert len(key) >= 32


@pytest.mark.unit
def test_effective_google_api_key_accepts_gemini_alias() -> None:
    cfg = Settings(GOOGLE_API_KEY=None, GEMINI_API_KEY="AIzaFakeAliasKeyForUnitTesting0001")
    assert cfg.effective_google_api_key == "AIzaFakeAliasKeyForUnitTesting0001"
    assert cfg.cors_origins_list == ["http://127.0.0.1:3000", "http://localhost:3000"]


@pytest.mark.unit
def test_settings_cache_reset() -> None:
    reset_settings_cache()
    first = get_settings()
    second = get_settings()
    assert first is second
    reset_settings_cache()


@pytest.mark.unit
def test_adk_root_agent_entrypoint_exposes_three_specialists() -> None:
    from cloud_ops_agents.agent import build_multi_agent_system, root_agent

    assert root_agent.name == "triage_orchestrator"
    sub_names = [agent.name for agent in root_agent.sub_agents]
    assert sub_names == [
        "finops_specialist",
        "capacity_sre_specialist",
        "reliability_incident_specialist",
    ]
    rebuilt = build_multi_agent_system(Settings(APP_ENV="test", ENABLE_EXTERNAL_FREE_APIS=False))
    assert rebuilt.name == "triage_orchestrator"
