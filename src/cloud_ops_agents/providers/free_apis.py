"""Free, keyless public HTTP API clients with SSRF guards, TTL caching, and safe fallback."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx

from cloud_ops_agents.core.guardrails import TTLCache
from cloud_ops_agents.core.logging import get_logger
from cloud_ops_agents.core.metrics import MetricsRegistry, get_metrics_registry
from cloud_ops_agents.domain.models import CloudProviderStatus, ExchangeRateQuote

logger = get_logger(__name__)

# Strict HTTPS host allow-list preventing SSRF
ALLOWED_EXTERNAL_HOSTS: frozenset[str] = frozenset(
    {
        "api.frankfurter.dev",
        "www.githubstatus.com",
        "status.cloud.google.com",
    }
)

SUPPORTED_CURRENCIES: frozenset[str] = frozenset({"USD", "BRL", "EUR", "GBP", "CAD", "JPY"})

# Deterministic reference fallback rates when offline or external APIs are disabled
_FALLBACK_USD_RATES: dict[str, float] = {
    "USD": 1.0,
    "BRL": 5.75,
    "EUR": 0.92,
    "GBP": 0.79,
    "CAD": 1.38,
    "JPY": 152.0,
}

_STATUS_ENDPOINTS: dict[str, str] = {
    "github": "https://www.githubstatus.com/api/v2/status.json",
    "gcp": "https://status.cloud.google.com/incidents.json",
}


def _validate_safe_url(url: str) -> None:
    """Enforce HTTPS and explicit host allow-list before outbound HTTP requests."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_EXTERNAL_HOSTS:
        raise ValueError(f"Blocked disallowed outbound URL host: {parsed.hostname}")


class FreeExchangeRateClient:
    """Queries the free, keyless Frankfurter ECB API with TTL caching and offline fallback."""

    BASE_URL = "https://api.frankfurter.dev/v1/latest"

    def __init__(
        self,
        *,
        enabled: bool = True,
        timeout_seconds: float = 4.0,
        cache_ttl_seconds: int = 300,
        transport: httpx.AsyncBaseTransport | None = None,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._enabled = enabled
        self._timeout = timeout_seconds
        self._cache: TTLCache[ExchangeRateQuote] = TTLCache(ttl_seconds=cache_ttl_seconds)
        self._transport = transport
        self._metrics = metrics or get_metrics_registry()

    async def get_rate(self, base_currency: str, target_currency: str) -> ExchangeRateQuote:
        base = base_currency.strip().upper()
        target = target_currency.strip().upper()
        if base not in SUPPORTED_CURRENCIES or target not in SUPPORTED_CURRENCIES:
            raise ValueError(
                f"Moeda não suportada. Use uma das opções: {sorted(SUPPORTED_CURRENCIES)}."
            )

        if base == target:
            return ExchangeRateQuote(
                base_currency=base,
                target_currency=target,
                rate=1.0,
                as_of_date=datetime.now(tz=UTC).date().isoformat(),
                source="identity",
            )

        cache_key = f"fx:{base}:{target}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._metrics.inc("cloud_ops_external_api_cache_hits_total", api="frankfurter")
            return cached

        if not self._enabled:
            return self._build_fallback(base, target, reason="external_apis_disabled")

        _validate_safe_url(self.BASE_URL)
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = await client.get(
                    self.BASE_URL,
                    params={"from": base, "to": target},
                    headers={"Accept": "application/json"},
                )
                response.raise_for_status()
                payload: dict[str, Any] = response.json()

            rate_value = float(payload["rates"][target])
            quote = ExchangeRateQuote(
                base_currency=base,
                target_currency=target,
                rate=round(rate_value, 4),
                as_of_date=str(payload.get("date", datetime.now(tz=UTC).date().isoformat())),
                source="frankfurter_ecb_live",
            )
            self._cache.set(cache_key, quote)
            self._metrics.inc(
                "cloud_ops_external_api_requests_total", api="frankfurter", status="ok"
            )
            return quote
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
            self._metrics.inc(
                "cloud_ops_external_api_requests_total", api="frankfurter", status="fallback"
            )
            logger.warning(
                "Frankfurter FX API unavailable; using deterministic reference rate",
                extra={"event": "fx_api_fallback", "error_type": type(exc).__name__},
            )
            return self._build_fallback(base, target, reason="fallback_reference")

    def _build_fallback(self, base: str, target: str, *, reason: str) -> ExchangeRateQuote:
        usd_to_base = _FALLBACK_USD_RATES[base]
        usd_to_target = _FALLBACK_USD_RATES[target]
        computed_rate = round(usd_to_target / usd_to_base, 4)
        return ExchangeRateQuote(
            base_currency=base,
            target_currency=target,
            rate=computed_rate,
            as_of_date=datetime.now(tz=UTC).date().isoformat(),
            source=reason,
        )


class FreeCloudStatusClient:
    """Checks free public status APIs (GCP Cloud Status & GitHub Status) safely."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        timeout_seconds: float = 4.0,
        cache_ttl_seconds: int = 180,
        transport: httpx.AsyncBaseTransport | None = None,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._enabled = enabled
        self._timeout = timeout_seconds
        self._cache: TTLCache[CloudProviderStatus] = TTLCache(ttl_seconds=cache_ttl_seconds)
        self._transport = transport
        self._metrics = metrics or get_metrics_registry()

    async def get_status(self, provider: str) -> CloudProviderStatus:
        normalized = provider.strip().lower()
        if normalized not in _STATUS_ENDPOINTS:
            raise ValueError(
                f"Provedor '{provider}' não suportado. Use: {sorted(_STATUS_ENDPOINTS.keys())}."
            )

        cache_key = f"status:{normalized}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            self._metrics.inc("cloud_ops_external_api_cache_hits_total", api=f"status_{normalized}")
            return cached

        if not self._enabled:
            return CloudProviderStatus(
                provider=normalized,
                indicator="unknown",
                description="Consulta a feeds externos desabilitada (ENABLE_EXTERNAL_FREE_APIS=false).",
                active_incidents_count=0,
                source="external_apis_disabled",
            )

        url = _STATUS_ENDPOINTS[normalized]
        _validate_safe_url(url)
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = await client.get(url, headers={"Accept": "application/json"})
                response.raise_for_status()
                payload = response.json()

            status = (
                self._parse_github_status(payload)
                if normalized == "github"
                else self._parse_gcp_status(payload)
            )
            self._cache.set(cache_key, status)
            self._metrics.inc(
                "cloud_ops_external_api_requests_total",
                api=f"status_{normalized}",
                status="ok",
            )
            return status
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
            self._metrics.inc(
                "cloud_ops_external_api_requests_total",
                api=f"status_{normalized}",
                status="fallback",
            )
            logger.warning(
                "Public status feed unreachable; returning degraded fallback",
                extra={
                    "event": "status_api_fallback",
                    "provider": normalized,
                    "error_type": type(exc).__name__,
                },
            )
            return CloudProviderStatus(
                provider=normalized,
                indicator="degraded_check",
                description=(
                    f"Não foi possível consultar o feed público do {normalized.upper()} "
                    "no momento (timeout ou rede indisponível)."
                ),
                active_incidents_count=0,
                source="fallback_unreachable",
            )

    @staticmethod
    def _parse_github_status(payload: Any) -> CloudProviderStatus:
        if not isinstance(payload, dict) or "status" not in payload:
            raise ValueError("Invalid GitHub status payload")
        status_block = payload["status"]
        indicator = str(status_block.get("indicator", "unknown"))
        description = str(status_block.get("description", "Status indisponível"))
        return CloudProviderStatus(
            provider="github",
            indicator=indicator,
            description=description,
            active_incidents_count=0 if indicator == "none" else 1,
            source="github_status_live",
        )

    @staticmethod
    def _parse_gcp_status(payload: Any) -> CloudProviderStatus:
        if not isinstance(payload, list):
            raise ValueError("Invalid GCP incidents payload")
        active = [inc for inc in payload if isinstance(inc, dict) and not inc.get("end")]
        if not active:
            return CloudProviderStatus(
                provider="gcp",
                indicator="none",
                description="All Google Cloud services operational (no active public incidents).",
                active_incidents_count=0,
                source="gcp_status_live",
            )
        top_title = str(active[0].get("external_desc", "Incidente ativo reportado"))
        return CloudProviderStatus(
            provider="gcp",
            indicator="major" if len(active) > 1 else "minor",
            description=f"{len(active)} incidente(s) ativo(s). Principal: {top_title}",
            active_incidents_count=len(active),
            source="gcp_status_live",
        )
