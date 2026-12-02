"""Unit tests for structured JSON logging, correlation context, and secret redaction."""

from __future__ import annotations

import json
import logging

import pytest

from cloud_ops_agents.core.logging import (
    ConsoleLogFormatter,
    JsonLogFormatter,
    SecretRedactionFilter,
    configure_logging,
    correlation_context,
    redact_sensitive_text,
)


@pytest.mark.unit
def test_redact_sensitive_text_masks_keys_tokens_emails_and_cards() -> None:
    raw = (
        "key=AIzaSyD1234567890abcdefghijkLMNOPQ "
        "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig "
        "password=SuperSecret123! email=eng@example.com card=4532-1234-5678-9012"
    )
    redacted = redact_sensitive_text(raw)
    assert "AIzaSyD1234567890" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "SuperSecret123!" not in redacted
    assert "eng@example.com" not in redacted
    assert "4532-1234-5678-9012" not in redacted
    assert "[REDACTED_GOOGLE_API_KEY]" in redacted
    assert "[REDACTED_EMAIL]" in redacted


@pytest.mark.unit
def test_json_log_formatter_includes_correlation_and_redacts_extra() -> None:
    formatter = JsonLogFormatter()
    filt = SecretRedactionFilter()
    record = logging.LogRecord(
        name="cloud_ops_agents.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=42,
        msg="Processing request with api_key=mysecretvalue123",
        args=(),
        exc_info=None,
    )
    record.tool_args = {"api_key": "should-never-appear", "projeto": "gatoflix-admin-catalogo"}

    with correlation_context(
        correlation_id="corr-12345678",
        session_id="sess-99",
        user_id="sre-user",
        active_agent="finops_specialist",
    ):
        assert filt.filter(record) is True
        output = formatter.format(record)

    payload = json.loads(output)
    assert payload["correlation_id"] == "corr-12345678"
    assert payload["session_id"] == "sess-99"
    assert payload["user_id"] == "sre-user"
    assert payload["active_agent"] == "finops_specialist"
    assert "mysecretvalue123" not in payload["message"]
    assert payload["metadata"]["tool_args"]["api_key"] == "[REDACTED]"
    assert payload["metadata"]["tool_args"]["projeto"] == "gatoflix-admin-catalogo"


@pytest.mark.unit
def test_console_log_formatter_and_configure_logging() -> None:
    configure_logging(level="INFO", log_format="console")
    formatter = ConsoleLogFormatter()
    record = logging.LogRecord(
        name="cloud_ops_agents.test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=10,
        msg="Alert for admin@company.com",
        args=(),
        exc_info=None,
    )
    rendered = formatter.format(record)
    assert "[REDACTED_EMAIL]" in rendered
    assert "admin@company.com" not in rendered
    configure_logging(level="INFO", log_format="json")
