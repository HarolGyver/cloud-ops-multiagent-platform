"""Live end-to-end quality tests against Google Gemini Free Tier (run with `pytest -m live`)."""

from __future__ import annotations

import os

import pytest

from cloud_ops_agents.agents.hierarchy import AGENT_CAPACITY, AGENT_FINOPS
from cloud_ops_agents.config import Settings
from cloud_ops_agents.runtime.orchestrator import CloudOpsOrchestrator

HAS_GOOGLE_KEY = bool(os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"))


@pytest.mark.live
@pytest.mark.skipif(
    not HAS_GOOGLE_KEY,
    reason="Configure GOOGLE_API_KEY (Free Tier via Google AI Studio) para executar testes live.",
)
async def test_live_gemini_free_tier_handoff_finops_to_capacity() -> None:
    """Validates real Gemini Free Tier tool calling and specialist handoff for GatoFlix."""
    settings = Settings(APP_ENV="test", ENABLE_EXTERNAL_FREE_APIS=True)
    orchestrator = CloudOpsOrchestrator(settings=settings)
    try:
        t1 = await orchestrator.send_message(
            user_id="live-eval",
            session_id="live-sess-01",
            message="Como está o custo do serviço gatoflix-admin-catalogo?",
        )
        assert t1.active_agent == AGENT_FINOPS
        assert "1240" in t1.response_text or "1.240" in t1.response_text

        t2 = await orchestrator.send_message(
            user_id="live-eval",
            session_id="live-sess-01",
            message=(
                "Identifique os picos históricos de consumo de CPU e memória do "
                "gatoflix-admin-catalogo."
            ),
        )
        assert t2.active_agent == AGENT_CAPACITY
        assert "260" in t2.response_text
    finally:
        await orchestrator.close()
