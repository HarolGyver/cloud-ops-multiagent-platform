"""Google ADK BasePlugin providing enterprise observability, audit logs, metrics, and guardrails."""

from __future__ import annotations

import time
from typing import Any

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.invocation_context import InvocationContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from cloud_ops_agents.core.guardrails import OutputGuardrail
from cloud_ops_agents.core.logging import active_agent_var, get_logger
from cloud_ops_agents.core.metrics import MetricsRegistry, get_metrics_registry

logger = get_logger(__name__)


class PlatformObservabilityPlugin(BasePlugin):
    """Cross-cutting ADK plugin for structured telemetry, handoff tracking, and circuit breaking."""

    def __init__(
        self,
        *,
        name: str = "platform_observability_plugin",
        metrics: MetricsRegistry | None = None,
        max_tool_calls_per_turn: int = 12,
        output_guardrail: OutputGuardrail | None = None,
    ) -> None:
        super().__init__(name=name)
        self._metrics = metrics or get_metrics_registry()
        self._max_tool_calls_per_turn = max_tool_calls_per_turn
        self._output_guardrail = output_guardrail or OutputGuardrail()
        self._agent_timers: dict[str, float] = {}
        self._tool_timers: dict[str, float] = {}
        self._turn_tool_counts: dict[str, int] = {}

    async def on_user_message_callback(
        self,
        *,
        invocation_context: InvocationContext,
        user_message: types.Content,
    ) -> types.Content | None:
        inv_id = invocation_context.invocation_id
        self._turn_tool_counts[inv_id] = 0
        self._metrics.inc("cloud_ops_user_turns_total")
        logger.info(
            "User turn received",
            extra={
                "event": "user_message_received",
                "invocation_id": inv_id,
                "part_count": len(user_message.parts or []),
            },
        )
        return None

    async def before_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        inv_id = callback_context.invocation_id
        timer_key = f"{inv_id}:{agent.name}"
        self._agent_timers[timer_key] = time.perf_counter()
        active_agent_var.set(agent.name)

        # Record active agent and handoff history in ADK session state
        state = callback_context.state
        previous_agent = state.get("active_agent")
        if previous_agent and previous_agent != agent.name:
            self._metrics.inc(
                "cloud_ops_agent_handoffs_total",
                from_agent=str(previous_agent),
                to_agent=agent.name,
            )
            logger.info(
                "Agent handoff executed",
                extra={
                    "event": "agent_handoff",
                    "from_agent": previous_agent,
                    "to_agent": agent.name,
                },
            )
        state["active_agent"] = agent.name

        self._metrics.inc("cloud_ops_agent_invocations_total", agent=agent.name)
        logger.info(
            "Agent execution started",
            extra={"event": "agent_started", "agent_name": agent.name},
        )
        return None

    async def after_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        inv_id = callback_context.invocation_id
        timer_key = f"{inv_id}:{agent.name}"
        started = self._agent_timers.pop(timer_key, None)
        duration_ms = (time.perf_counter() - started) * 1000.0 if started is not None else 0.0
        self._metrics.observe_latency("cloud_ops_agent_latency", duration_ms, agent=agent.name)
        logger.info(
            "Agent execution completed",
            extra={
                "event": "agent_completed",
                "agent_name": agent.name,
                "duration_ms": round(duration_ms, 2),
            },
        )
        return None

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        agent_name = callback_context.agent_name
        self._metrics.inc("cloud_ops_llm_calls_total", agent=agent_name)
        logger.debug(
            "Dispatching LLM request",
            extra={
                "event": "llm_request",
                "agent_name": agent_name,
                "model": llm_request.model or "default",
                "message_count": len(llm_request.contents or []),
            },
        )
        return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        agent_name = callback_context.agent_name
        usage = llm_response.usage_metadata
        prompt_tokens = getattr(usage, "prompt_token_count", 0) or 0
        output_tokens = getattr(usage, "candidates_token_count", 0) or 0
        if prompt_tokens:
            self._metrics.inc("cloud_ops_llm_prompt_tokens_total", prompt_tokens, agent=agent_name)
        if output_tokens:
            self._metrics.inc("cloud_ops_llm_output_tokens_total", output_tokens, agent=agent_name)

        logger.info(
            "LLM response received",
            extra={
                "event": "llm_response",
                "agent_name": agent_name,
                "prompt_tokens": prompt_tokens,
                "output_tokens": output_tokens,
            },
        )

        # Output secret/PII redaction guardrail
        if llm_response.content and llm_response.content.parts:
            mutated = False
            new_parts: list[types.Part] = []
            for part in llm_response.content.parts:
                if part.text:
                    sanitized = self._output_guardrail.sanitize(part.text)
                    if sanitized != part.text:
                        mutated = True
                        self._metrics.inc("cloud_ops_output_redactions_total", agent=agent_name)
                        logger.warning(
                            "Sensitive pattern redacted from LLM output",
                            extra={"event": "output_redacted", "agent_name": agent_name},
                        )
                        new_parts.append(types.Part(text=sanitized))
                        continue
                new_parts.append(part)
            if mutated:
                llm_response.content.parts = new_parts
                return llm_response

        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        inv_id = tool_context.invocation_id
        count = self._turn_tool_counts.get(inv_id, 0) + 1
        self._turn_tool_counts[inv_id] = count

        if count > self._max_tool_calls_per_turn:
            self._metrics.inc("cloud_ops_tool_circuit_breaker_total", tool=tool.name)
            logger.warning(
                "Tool call circuit breaker triggered",
                extra={
                    "event": "tool_circuit_breaker",
                    "tool_name": tool.name,
                    "turn_tool_count": count,
                    "limit": self._max_tool_calls_per_turn,
                },
            )
            return {
                "status": "error",
                "error_code": "TOOL_CALL_LIMIT_EXCEEDED",
                "message": (
                    "Limite de chamadas de ferramentas por turno atingido. "
                    "Sintetize a resposta com os dados já coletados."
                ),
            }

        timer_key = f"{inv_id}:{tool.name}:{count}"
        self._tool_timers[timer_key] = time.perf_counter()
        self._metrics.inc(
            "cloud_ops_tool_calls_total",
            tool=tool.name,
            agent=tool_context.agent_name,
        )
        logger.info(
            "Tool invocation started",
            extra={
                "event": "tool_started",
                "tool_name": tool.name,
                "agent_name": tool_context.agent_name,
                "tool_args": tool_args,
            },
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        inv_id = tool_context.invocation_id
        count = self._turn_tool_counts.get(inv_id, 0)
        timer_key = f"{inv_id}:{tool.name}:{count}"
        started = self._tool_timers.pop(timer_key, None)
        duration_ms = (time.perf_counter() - started) * 1000.0 if started is not None else 0.0
        self._metrics.observe_latency("cloud_ops_tool_latency", duration_ms, tool=tool.name)

        status = result.get("status", "ok") if isinstance(result, dict) else "ok"
        logger.info(
            "Tool invocation completed",
            extra={
                "event": "tool_completed",
                "tool_name": tool.name,
                "agent_name": tool_context.agent_name,
                "status": status,
                "duration_ms": round(duration_ms, 2),
            },
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        self._metrics.inc("cloud_ops_tool_errors_total", tool=tool.name)
        logger.error(
            "Tool invocation failed",
            extra={
                "event": "tool_error",
                "tool_name": tool.name,
                "agent_name": tool_context.agent_name,
                "error_type": type(error).__name__,
            },
        )
        return {
            "status": "error",
            "error_code": "TOOL_EXECUTION_FAILED",
            "message": "Falha temporária ao consultar a ferramenta. Tente novamente ou use outro recurso.",
        }

    async def after_run_callback(self, *, invocation_context: InvocationContext) -> None:
        inv_id = invocation_context.invocation_id
        self._turn_tool_counts.pop(inv_id, None)
