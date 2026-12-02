"""Shared pytest fixtures and deterministic ScriptedBaseLlm for ADK Runner testing."""

from __future__ import annotations

from collections import deque
from collections.abc import AsyncGenerator
from typing import Any

import pytest
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from pydantic import PrivateAttr

from cloud_ops_agents.config import Settings
from cloud_ops_agents.core.metrics import MetricsRegistry
from cloud_ops_agents.providers.catalog import LocalCatalogProvider
from cloud_ops_agents.providers.free_apis import (
    FreeCloudStatusClient,
    FreeExchangeRateClient,
)


class ScriptedBaseLlm(BaseLlm):
    """Deterministic ADK BaseLlm stub that yields scripted responses or raises errors."""

    model: str = "scripted-test-model"
    _script: deque[LlmResponse | Exception] = PrivateAttr(default_factory=deque)
    _requests: list[LlmRequest] = PrivateAttr(default_factory=list)

    def __init__(self, responses: list[LlmResponse | Exception], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._script = deque(responses)
        self._requests = []

    @classmethod
    def supported_models(cls) -> list[str]:
        return [r"scripted-.*"]

    @property
    def recorded_requests(self) -> list[LlmRequest]:
        return self._requests

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse, None]:
        self._requests.append(llm_request)
        if not self._script:
            raise AssertionError("ScriptedBaseLlm ran out of scripted responses!")
        item = self._script.popleft()
        if isinstance(item, Exception):
            raise item
        yield item


def make_text_response(
    text: str, *, prompt_tokens: int = 120, output_tokens: int = 45
) -> LlmResponse:
    """Helper constructing a standard ADK LlmResponse containing model text."""
    return LlmResponse(
        content=types.Content(role="model", parts=[types.Part(text=text)]),
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=prompt_tokens,
            candidates_token_count=output_tokens,
            total_token_count=prompt_tokens + output_tokens,
        ),
    )


def make_tool_call_response(
    name: str,
    args: dict[str, Any],
    *,
    prompt_tokens: int = 100,
    output_tokens: int = 25,
) -> LlmResponse:
    """Helper constructing an ADK LlmResponse requesting a function/tool call."""
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part(function_call=types.FunctionCall(name=name, args=args))],
        ),
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=prompt_tokens,
            candidates_token_count=output_tokens,
            total_token_count=prompt_tokens + output_tokens,
        ),
    )


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        LOG_LEVEL="DEBUG",
        LOG_FORMAT="json",
        ENABLE_EXTERNAL_FREE_APIS=False,
        API_AUTH_KEY="test-super-secret-api-key-123456",
        API_RATE_LIMIT_REQUESTS=10,
        API_RATE_LIMIT_WINDOW_SECONDS=60,
        LLM_MAX_RETRIES=2,
        LLM_RETRY_BASE_DELAY_SECONDS=0.1,
    )


@pytest.fixture
def catalog_provider() -> LocalCatalogProvider:
    return LocalCatalogProvider()


@pytest.fixture
def offline_fx_provider(metrics_registry: MetricsRegistry) -> FreeExchangeRateClient:
    return FreeExchangeRateClient(enabled=False, metrics=metrics_registry)


@pytest.fixture
def offline_status_provider(metrics_registry: MetricsRegistry) -> FreeCloudStatusClient:
    return FreeCloudStatusClient(enabled=False, metrics=metrics_registry)


@pytest.fixture
def metrics_registry() -> MetricsRegistry:
    return MetricsRegistry()
