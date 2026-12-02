"""Integration tests for FastAPI security controls, auth, rate limiting, and endpoints."""

from __future__ import annotations

import httpx
import pytest

from cloud_ops_agents.api.app import create_app
from cloud_ops_agents.config import Settings
from cloud_ops_agents.core.metrics import MetricsRegistry
from cloud_ops_agents.providers.catalog import LocalCatalogProvider
from cloud_ops_agents.providers.free_apis import (
    FreeCloudStatusClient,
    FreeExchangeRateClient,
)
from cloud_ops_agents.runtime.orchestrator import CloudOpsOrchestrator
from tests.conftest import ScriptedBaseLlm, make_text_response


@pytest.mark.integration
async def test_fastapi_endpoints_security_headers_auth_and_rate_limit(
    catalog_provider: LocalCatalogProvider,
    offline_fx_provider: FreeExchangeRateClient,
    offline_status_provider: FreeCloudStatusClient,
) -> None:
    api_key = "secure-integration-test-key-987654"
    settings = Settings(
        APP_ENV="test",
        ENABLE_EXTERNAL_FREE_APIS=False,
        API_AUTH_KEY=api_key,
        API_RATE_LIMIT_REQUESTS=3,
        API_RATE_LIMIT_WINDOW_SECONDS=60,
    )
    metrics = MetricsRegistry()
    llm = ScriptedBaseLlm(
        responses=[
            make_text_response("Resposta FinOps segura."),
            make_text_response("Segunda resposta."),
        ]
    )
    orchestrator = CloudOpsOrchestrator(
        settings=settings,
        model=llm,
        data_provider=catalog_provider,
        fx_provider=offline_fx_provider,
        status_provider=offline_status_provider,
        metrics=metrics,
    )
    app = create_app(settings=settings, orchestrator=orchestrator)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8080") as client:
        # 1. Health probes + hardened security headers
        health = await client.get("/healthz", headers={"X-Correlation-ID": "corr-abc-12345"})
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.headers["X-Correlation-ID"] == "corr-abc-12345"
        assert health.headers["X-Content-Type-Options"] == "nosniff"
        assert health.headers["X-Frame-Options"] == "DENY"
        assert "default-src 'none'" in health.headers["Content-Security-Policy"]
        assert health.headers["Cache-Control"] == "no-store"

        ready = await client.get("/readyz")
        assert ready.status_code == 200

        # 2. Authentication required on /v1/chat and /metrics
        unauth = await client.post(
            "/v1/chat",
            json={"user_id": "u1", "session_id": "s1", "message": "oi"},
        )
        assert unauth.status_code == 401

        wrong_key = await client.post(
            "/v1/chat",
            headers={"X-API-Key": "wrong-key"},
            json={"user_id": "u1", "session_id": "s1", "message": "oi"},
        )
        assert wrong_key.status_code == 401

        # 3. Valid authenticated chat turn
        ok_resp = await client.post(
            "/v1/chat",
            headers={"X-API-Key": api_key},
            json={
                "user_id": "eng-01",
                "session_id": "sess-api-01",
                "message": "Qual o custo do gatoflix-admin-catalogo?",
            },
        )
        assert ok_resp.status_code == 200
        body = ok_resp.json()
        assert body["response_text"] == "Resposta FinOps segura."
        assert body["session_id"] == "sess-api-01"

        # 4. Input validation rejects unsafe user_id characters (still counted by rate limiter!)
        bad_input = await client.post(
            "/v1/chat",
            headers={"X-API-Key": api_key},
            json={
                "user_id": "../admin;drop",
                "session_id": "sess-api-01",
                "message": "teste",
            },
        )
        assert bad_input.status_code == 422

        # 5. Prometheus metrics endpoint (3rd rate-limited request)
        metrics_resp = await client.get("/metrics", headers={"X-API-Key": api_key})
        assert metrics_resp.status_code == 200
        assert "cloud_ops_user_turns_total" in metrics_resp.text

        # 6. 4th authenticated request trips sliding-window rate limiter (429 + Retry-After)
        rate_limited = await client.get("/metrics", headers={"X-API-Key": api_key})
        assert rate_limited.status_code == 429
        assert "Retry-After" in rate_limited.headers

    await orchestrator.close()


@pytest.mark.integration
async def test_fastapi_hides_internal_errors_with_502(
    catalog_provider: LocalCatalogProvider,
    offline_fx_provider: FreeExchangeRateClient,
    offline_status_provider: FreeCloudStatusClient,
) -> None:
    api_key = "secure-integration-test-key-987654"
    settings = Settings(
        APP_ENV="test",
        ENABLE_EXTERNAL_FREE_APIS=False,
        API_AUTH_KEY=api_key,
        LLM_MAX_RETRIES=0,
    )
    failing_llm = ScriptedBaseLlm(responses=[ValueError("internal secret traceback detail")])
    orchestrator = CloudOpsOrchestrator(
        settings=settings,
        model=failing_llm,
        data_provider=catalog_provider,
        fx_provider=offline_fx_provider,
        status_provider=offline_status_provider,
    )
    app = create_app(settings=settings, orchestrator=orchestrator)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8080") as client:
        resp = await client.post(
            "/v1/chat",
            headers={"X-API-Key": api_key},
            json={"user_id": "eng-01", "session_id": "s-err", "message": "teste"},
        )
        assert resp.status_code == 502
        assert "traceback detail" not in resp.text

    await orchestrator.close()
