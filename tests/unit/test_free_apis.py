"""Unit tests for free public API clients (Frankfurter FX, GCP & GitHub Status)."""

from __future__ import annotations

import httpx
import pytest

from cloud_ops_agents.core.metrics import MetricsRegistry
from cloud_ops_agents.providers.free_apis import (
    FreeCloudStatusClient,
    FreeExchangeRateClient,
    _validate_safe_url,
)


@pytest.mark.unit
def test_ssrf_url_validator_rejects_disallowed_hosts_and_http() -> None:
    with pytest.raises(ValueError, match="disallowed"):
        _validate_safe_url("http://api.frankfurter.dev/v1/latest")
    with pytest.raises(ValueError, match="disallowed"):
        _validate_safe_url("https://169.254.169.254/latest/meta-data/")
    _validate_safe_url("https://api.frankfurter.dev/v1/latest")


@pytest.mark.unit
async def test_frankfurter_fx_live_and_ttl_cache() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={"amount": 1.0, "base": "USD", "date": "2026-12-01", "rates": {"BRL": 5.82}},
        )

    metrics = MetricsRegistry()
    client = FreeExchangeRateClient(
        enabled=True,
        transport=httpx.MockTransport(handler),
        metrics=metrics,
    )

    first = await client.get_rate("USD", "BRL")
    second = await client.get_rate("USD", "BRL")

    assert first.rate == 5.82
    assert first.source == "frankfurter_ecb_live"
    assert second == first
    assert calls == 1  # Second call served from TTL cache
    assert metrics.get_counter("cloud_ops_external_api_cache_hits_total", api="frankfurter") == 1


@pytest.mark.unit
async def test_frankfurter_fx_fallback_on_http_error_and_identity() -> None:
    def failing_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    client = FreeExchangeRateClient(
        enabled=True,
        transport=httpx.MockTransport(failing_handler),
    )

    fallback = await client.get_rate("USD", "BRL")
    assert fallback.source == "fallback_reference"
    assert fallback.rate > 0

    same = await client.get_rate("USD", "USD")
    assert same.rate == 1.0
    assert same.source == "identity"

    with pytest.raises(ValueError, match="Moeda não suportada"):
        await client.get_rate("USD", "XYZ")


@pytest.mark.unit
async def test_cloud_status_client_github_and_gcp_live_and_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "githubstatus.com" in str(request.url):
            return httpx.Response(
                200,
                json={"status": {"indicator": "none", "description": "All Systems Operational"}},
            )
        return httpx.Response(
            200,
            json=[
                {"external_desc": "Resolved incident", "end": "2026-11-01T10:00:00Z"},
                {"external_desc": "Minor Cloud Storage latency in us-east1"},
            ],
        )

    client = FreeCloudStatusClient(enabled=True, transport=httpx.MockTransport(handler))
    gh = await client.get_status("github")
    assert gh.indicator == "none"
    assert gh.active_incidents_count == 0
    assert gh.source == "github_status_live"

    gcp = await client.get_status("gcp")
    assert gcp.indicator == "minor"
    assert gcp.active_incidents_count == 1
    assert "Cloud Storage" in gcp.description

    # Test unreachable fallback
    def timeout_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    degraded_client = FreeCloudStatusClient(
        enabled=True, transport=httpx.MockTransport(timeout_handler)
    )
    degraded = await degraded_client.get_status("gcp")
    assert degraded.source == "fallback_unreachable"
    assert degraded.indicator == "degraded_check"

    with pytest.raises(ValueError, match="não suportado"):
        await client.get_status("unknown-cloud")
