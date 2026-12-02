"""Top-level Google ADK entrypoint exporting `root_agent` and factory helpers."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from cloud_ops_agents.agents.hierarchy import build_agent_hierarchy
from cloud_ops_agents.config import Settings, get_settings
from cloud_ops_agents.providers.catalog import LocalCatalogProvider
from cloud_ops_agents.providers.free_apis import (
    FreeCloudStatusClient,
    FreeExchangeRateClient,
)


def build_multi_agent_system(settings: Settings | None = None) -> LlmAgent:
    """Build the configured Cloud Platform Operations multi-agent hierarchy."""
    cfg = settings or get_settings()
    cfg.ensure_google_genai_env()
    data_provider = LocalCatalogProvider(cfg.catalog_path)
    fx_provider = FreeExchangeRateClient(
        enabled=cfg.enable_external_free_apis,
        timeout_seconds=cfg.external_api_timeout_seconds,
        cache_ttl_seconds=cfg.external_api_cache_ttl_seconds,
    )
    status_provider = FreeCloudStatusClient(
        enabled=cfg.enable_external_free_apis,
        timeout_seconds=cfg.external_api_timeout_seconds,
        cache_ttl_seconds=cfg.external_api_cache_ttl_seconds,
    )
    return build_agent_hierarchy(
        model=cfg.gemini_model,
        data_provider=data_provider,
        fx_provider=fx_provider,
        status_provider=status_provider,
    )


# Standard ADK export discovered by `adk web`, `adk run`, and `adk eval`
root_agent: LlmAgent = build_multi_agent_system()

__all__ = ["build_multi_agent_system", "root_agent"]
