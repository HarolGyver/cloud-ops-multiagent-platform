"""Unit tests for PlatformObservabilityPlugin callbacks and circuit breaker."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from cloud_ops_agents.core.metrics import MetricsRegistry
from cloud_ops_agents.core.plugins import PlatformObservabilityPlugin


@pytest.mark.unit
async def test_plugin_circuit_breaker_and_tool_error_handler() -> None:
    metrics = MetricsRegistry()
    plugin = PlatformObservabilityPlugin(metrics=metrics, max_tool_calls_per_turn=2)

    inv_ctx: Any = SimpleNamespace(invocation_id="inv-001")
    await plugin.on_user_message_callback(
        invocation_context=inv_ctx,
        user_message=types.Content(role="user", parts=[types.Part(text="teste")]),
    )

    tool: Any = SimpleNamespace(name="custos_por_servico")
    tool_ctx: Any = SimpleNamespace(invocation_id="inv-001", agent_name="finops_specialist")

    # First two calls pass
    assert await plugin.before_tool_callback(tool=tool, tool_args={}, tool_context=tool_ctx) is None
    await plugin.after_tool_callback(
        tool=tool, tool_args={}, tool_context=tool_ctx, result={"status": "ok"}
    )
    assert await plugin.before_tool_callback(tool=tool, tool_args={}, tool_context=tool_ctx) is None
    await plugin.after_tool_callback(
        tool=tool, tool_args={}, tool_context=tool_ctx, result={"status": "ok"}
    )

    # Third call trips circuit breaker
    blocked = await plugin.before_tool_callback(tool=tool, tool_args={}, tool_context=tool_ctx)
    assert blocked is not None
    assert blocked["error_code"] == "TOOL_CALL_LIMIT_EXCEEDED"
    assert (
        metrics.get_counter("cloud_ops_tool_circuit_breaker_total", tool="custos_por_servico") == 1
    )

    # Tool error callback degrades gracefully without exposing exception internals
    err_result = await plugin.on_tool_error_callback(
        tool=tool,
        tool_args={},
        tool_context=tool_ctx,
        error=RuntimeError("sensitive db connection string"),
    )
    assert err_result is not None
    assert err_result["error_code"] == "TOOL_EXECUTION_FAILED"
    assert "connection string" not in err_result["message"]

    await plugin.after_run_callback(invocation_context=inv_ctx)


@pytest.mark.unit
async def test_plugin_after_model_callback_redacts_secrets_and_counts_tokens() -> None:
    metrics = MetricsRegistry()
    plugin = PlatformObservabilityPlugin(metrics=metrics)
    cb_ctx: Any = SimpleNamespace(agent_name="finops_specialist")
    resp = LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part(text="Contato: eng@acme.io chave AIzaSyFakeSecretKey1234567890abcd")],
        ),
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=200,
            candidates_token_count=80,
            total_token_count=280,
        ),
    )

    mutated = await plugin.after_model_callback(callback_context=cb_ctx, llm_response=resp)
    assert mutated is not None
    assert mutated.content is not None
    assert mutated.content.parts is not None
    sanitized_text = mutated.content.parts[0].text or ""
    assert "eng@acme.io" not in sanitized_text
    assert "AIzaSyFakeSecretKey" not in sanitized_text
    assert metrics.get_counter("cloud_ops_output_redactions_total", agent="finops_specialist") == 1
    assert (
        metrics.get_counter("cloud_ops_llm_prompt_tokens_total", agent="finops_specialist") == 200
    )
    assert metrics.get_counter("cloud_ops_llm_output_tokens_total", agent="finops_specialist") == 80
