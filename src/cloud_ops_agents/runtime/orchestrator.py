"""Production Google ADK Runner orchestrator with retries, guardrails, and trace extraction."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.models.base_llm import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions import BaseSessionService, InMemorySessionService
from google.genai import types

from cloud_ops_agents.agents.hierarchy import AGENT_TRIAGE, build_agent_hierarchy
from cloud_ops_agents.config import Settings, get_settings
from cloud_ops_agents.core.guardrails import InputGuardrail, OutputGuardrail
from cloud_ops_agents.core.logging import correlation_context, get_logger
from cloud_ops_agents.core.metrics import MetricsRegistry, get_metrics_registry
from cloud_ops_agents.core.plugins import PlatformObservabilityPlugin
from cloud_ops_agents.domain.models import AgentTurnResult, HandoffEvent, ToolTrace
from cloud_ops_agents.providers.base import (
    CloudStatusProvider,
    ExchangeRateProvider,
    PlatformDataProvider,
)
from cloud_ops_agents.providers.catalog import LocalCatalogProvider
from cloud_ops_agents.providers.free_apis import (
    FreeCloudStatusClient,
    FreeExchangeRateClient,
)

logger = get_logger(__name__)

_TRANSIENT_ERROR_MARKERS = (
    "429",
    "503",
    "resource_exhausted",
    "rate limit",
    "temporarily unavailable",
    "service unavailable",
    "deadline exceeded",
)


def _is_transient_llm_error(exc: Exception) -> bool:
    """Detect transient provider errors (common on Free Tier rate limits) safe to retry."""
    msg = str(exc).lower()
    return any(marker in msg for marker in _TRANSIENT_ERROR_MARKERS)


def create_session_service(settings: Settings) -> BaseSessionService:
    """Create configured ADK session service (InMemory or Database-backed for horizontal scale)."""
    if settings.session_backend == "memory":
        return InMemorySessionService()

    try:
        from google.adk.sessions import DatabaseSessionService
    except ImportError as exc:
        raise RuntimeError(
            "SESSION_BACKEND=database requer sqlalchemy. Instale com: pip install 'google-adk[db]'."
        ) from exc

    if not settings.session_db_url:
        raise ValueError("SESSION_DB_URL deve ser configurado para SESSION_BACKEND=database.")
    return DatabaseSessionService(db_url=settings.session_db_url)


class CloudOpsOrchestrator:
    """High-scale async facade around Google ADK Runner with observability & resilience."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        model: str | BaseLlm | None = None,
        data_provider: PlatformDataProvider | None = None,
        fx_provider: ExchangeRateProvider | None = None,
        status_provider: CloudStatusProvider | None = None,
        session_service: BaseSessionService | None = None,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._settings.ensure_google_genai_env()
        self._metrics = metrics or get_metrics_registry()

        self._data_provider = data_provider or LocalCatalogProvider(self._settings.catalog_path)
        self._fx_provider = fx_provider or FreeExchangeRateClient(
            enabled=self._settings.enable_external_free_apis,
            timeout_seconds=self._settings.external_api_timeout_seconds,
            cache_ttl_seconds=self._settings.external_api_cache_ttl_seconds,
            metrics=self._metrics,
        )
        self._status_provider = status_provider or FreeCloudStatusClient(
            enabled=self._settings.enable_external_free_apis,
            timeout_seconds=self._settings.external_api_timeout_seconds,
            cache_ttl_seconds=self._settings.external_api_cache_ttl_seconds,
            metrics=self._metrics,
        )

        self._input_guardrail = InputGuardrail(max_chars=self._settings.max_user_message_chars)
        self._output_guardrail = OutputGuardrail()
        self._semaphore = asyncio.Semaphore(self._settings.max_concurrent_requests)

        self._root_agent: LlmAgent = build_agent_hierarchy(
            model=model or self._settings.gemini_model,
            data_provider=self._data_provider,
            fx_provider=self._fx_provider,
            status_provider=self._status_provider,
        )
        self._session_service = session_service or create_session_service(self._settings)
        self._plugin = PlatformObservabilityPlugin(
            metrics=self._metrics,
            max_tool_calls_per_turn=self._settings.max_tool_calls_per_turn,
            output_guardrail=self._output_guardrail,
        )
        self._adk_app = App(
            name=self._settings.app_name,
            root_agent=self._root_agent,
            plugins=[self._plugin],
        )
        self._runner = Runner(
            app=self._adk_app,
            session_service=self._session_service,
            auto_create_session=True,
        )

    @property
    def root_agent(self) -> LlmAgent:
        return self._root_agent

    @property
    def metrics(self) -> MetricsRegistry:
        return self._metrics

    async def send_message(
        self,
        *,
        user_id: str,
        session_id: str,
        message: str,
        correlation_id: str | None = None,
    ) -> AgentTurnResult:
        """Execute a single conversational turn with guardrails, concurrency control, and retries."""
        started = time.perf_counter()

        with correlation_context(
            correlation_id=correlation_id,
            session_id=session_id,
            user_id=user_id,
            active_agent=AGENT_TRIAGE,
        ) as cid:
            guard = self._input_guardrail.evaluate(message)
            if not guard.allowed:
                self._metrics.inc(
                    "cloud_ops_guardrail_blocks_total", reason=guard.reason or "policy"
                )
                logger.warning(
                    "User message blocked by input guardrail",
                    extra={"event": "input_guardrail_blocked", "reason": guard.reason},
                )
                return AgentTurnResult(
                    correlation_id=cid,
                    session_id=session_id,
                    user_id=user_id,
                    response_text=(
                        "Sua mensagem não pôde ser processada pelas políticas de segurança da "
                        "central. Reformule sua dúvida sobre FinOps, Capacidade ou Confiabilidade."
                    ),
                    active_agent=AGENT_TRIAGE,
                    latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                    blocked_by_guardrail=True,
                    guardrail_reason=guard.reason,
                )

            async with self._semaphore:
                return await self._run_with_retry(
                    correlation_id=cid,
                    user_id=user_id,
                    session_id=session_id,
                    sanitized_message=guard.sanitized_text,
                    started=started,
                )

    async def _run_with_retry(
        self,
        *,
        correlation_id: str,
        user_id: str,
        session_id: str,
        sanitized_message: str,
        started: float,
    ) -> AgentTurnResult:
        max_attempts = self._settings.llm_max_retries + 1
        last_error: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                return await self._execute_turn(
                    correlation_id=correlation_id,
                    user_id=user_id,
                    session_id=session_id,
                    sanitized_message=sanitized_message,
                    started=started,
                )
            except Exception as exc:
                last_error = exc
                if attempt < max_attempts and _is_transient_llm_error(exc):
                    delay = self._settings.llm_retry_base_delay_seconds * (2 ** (attempt - 1))
                    self._metrics.inc("cloud_ops_llm_retries_total")
                    logger.warning(
                        "Transient LLM error encountered; retrying with exponential backoff",
                        extra={
                            "event": "llm_retry",
                            "attempt": attempt,
                            "max_attempts": max_attempts,
                            "delay_seconds": delay,
                            "error_type": type(exc).__name__,
                        },
                    )
                    await asyncio.sleep(delay)
                    continue
                break

        self._metrics.inc("cloud_ops_turn_errors_total")
        logger.error(
            "Agent turn failed after retries",
            extra={
                "event": "turn_failed",
                "error_type": type(last_error).__name__ if last_error else "UnknownError",
            },
        )
        assert last_error is not None
        raise last_error

    async def _execute_turn(
        self,
        *,
        correlation_id: str,
        user_id: str,
        session_id: str,
        sanitized_message: str,
        started: float,
    ) -> AgentTurnResult:
        new_message = types.Content(
            role="user",
            parts=[types.Part(text=sanitized_message)],
        )

        agents_involved: list[str] = []
        handoffs: list[HandoffEvent] = []
        tool_calls: list[ToolTrace] = []
        response_chunks: list[str] = []
        last_agent = AGENT_TRIAGE

        async for event in self._runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=new_message,
        ):
            author = getattr(event, "author", None)
            if author and author != "user":
                if not agents_involved or agents_involved[-1] != author:
                    agents_involved.append(author)
                last_agent = author

            # Track tool invocations and explicit transfer_to_agent handoffs
            for fn_call in event.get_function_calls() or []:
                fn_name = fn_call.name or "unknown_tool"
                fn_args: dict[str, Any] = dict(fn_call.args or {})
                tool_calls.append(
                    ToolTrace(
                        agent=last_agent,
                        tool_name=fn_name,
                        arguments=fn_args,
                    )
                )
                if fn_name == "transfer_to_agent":
                    target_agent = str(fn_args.get("agent_name", "unknown"))
                    handoffs.append(HandoffEvent(from_agent=last_agent, to_agent=target_agent))

            # Also detect ADK action-level transfers if set directly on event.actions
            actions = getattr(event, "actions", None)
            transfer_target = getattr(actions, "transfer_to_agent", None) if actions else None
            if transfer_target:
                candidate = HandoffEvent(from_agent=last_agent, to_agent=str(transfer_target))
                if candidate not in handoffs:
                    handoffs.append(candidate)

            if event.is_final_response() and event.content and event.content.parts:
                text = "".join(part.text for part in event.content.parts if part.text).strip()
                if text:
                    response_chunks.append(text)

        final_text = self._output_guardrail.sanitize("\n\n".join(response_chunks).strip())
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        self._metrics.observe_latency("cloud_ops_turn_latency", latency_ms, agent=last_agent)

        return AgentTurnResult(
            correlation_id=correlation_id,
            session_id=session_id,
            user_id=user_id,
            response_text=final_text,
            active_agent=last_agent,
            agents_involved=agents_involved,
            handoffs=handoffs,
            tool_calls=tool_calls,
            latency_ms=latency_ms,
        )

    async def close(self) -> None:
        """Gracefully close the ADK Runner and its plugins."""
        await self._runner.close()
