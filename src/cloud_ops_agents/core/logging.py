"""Enterprise structured JSON logging with correlation context and secret redaction."""

from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

# Correlation context propagated automatically across async agent/tool invocations
correlation_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "correlation_id", default="-"
)
session_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("session_id", default="-")
user_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("user_id", default="-")
active_agent_var: contextvars.ContextVar[str] = contextvars.ContextVar("active_agent", default="-")

# Patterns redacted from logs and outputs to prevent credential/PII leakage
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Google API keys (AIza...)
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED_GOOGLE_API_KEY]"),
    # Generic Bearer / Authorization tokens
    (
        re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
        r"\1[REDACTED_TOKEN]",
    ),
    # Key-value secret assignments (api_key, token, secret, password)
    (
        re.compile(
            r"(?i)(api[_-]?key|secret|password|passwd|access[_-]?token|auth[_-]?key)"
            r"(\s*[:=]\s*['\"]?)([^\s'\",;}]+)"
        ),
        r"\1\2[REDACTED]",
    ),
    # Email addresses (PII)
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    # Payment card-like sequences (13-19 digits with optional spaces/dashes)
    (
        re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
        "[REDACTED_CARD]",
    ),
)

_RESERVED_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
    }
)


def redact_sensitive_text(text: str) -> str:
    """Mask secrets, tokens, and common PII patterns from a string."""
    redacted = text
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def _redact_value(value: Any) -> Any:
    """Recursively sanitize structured log metadata."""
    if isinstance(value, str):
        return redact_sensitive_text(value)
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(
                marker in key_lower
                for marker in ("api_key", "secret", "password", "token", "authorization")
            ):
                sanitized[str(k)] = "[REDACTED]"
            else:
                sanitized[str(k)] = _redact_value(v)
        return sanitized
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item) for item in value)
    return value


class SecretRedactionFilter(logging.Filter):
    """Logging filter that injects correlation IDs and redacts secrets."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = correlation_id_var.get()
        record.session_id = session_id_var.get()
        record.user_id = user_id_var.get()
        record.active_agent = active_agent_var.get()

        if isinstance(record.msg, str):
            record.msg = redact_sensitive_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = _redact_value(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(_redact_value(arg) for arg in record.args)
        return True


class JsonLogFormatter(logging.Formatter):
    """Cloud-native JSON log formatter compatible with Cloud Logging / Datadog / ELK."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
            "correlation_id": getattr(record, "correlation_id", "-"),
            "session_id": getattr(record, "session_id", "-"),
            "user_id": getattr(record, "user_id", "-"),
            "active_agent": getattr(record, "active_agent", "-"),
        }

        extra_fields: dict[str, Any] = {}
        for key, value in record.__dict__.items():
            if key in _RESERVED_RECORD_ATTRS or key in payload or key.startswith("_"):
                continue
            extra_fields[key] = _redact_value(value)

        if extra_fields:
            payload["metadata"] = extra_fields

        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))

        return json.dumps(payload, ensure_ascii=False, default=str)


class ConsoleLogFormatter(logging.Formatter):
    """Human-readable structured formatter for local terminal development."""

    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.fromtimestamp(record.created, tz=UTC).strftime("%H:%M:%S")
        corr = getattr(record, "correlation_id", "-")[:8]
        agent = getattr(record, "active_agent", "-")
        msg = redact_sensitive_text(record.getMessage())
        base = f"{ts} [{record.levelname:<7}] [{corr}] [{agent}] {record.name}: {msg}"
        if record.exc_info:
            base = f"{base}\n{redact_sensitive_text(self.formatException(record.exc_info))}"
        return base


def configure_logging(level: str = "INFO", log_format: str = "json") -> None:
    """Configure root logging with structured output and secret redaction."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    for handler in list(root.handlers):
        root.removeHandler(handler)

    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.addFilter(SecretRedactionFilter())
    if log_format == "console":
        stream_handler.setFormatter(ConsoleLogFormatter())
    else:
        stream_handler.setFormatter(JsonLogFormatter())

    root.addHandler(stream_handler)

    # Keep noisy third-party transport loggers calm unless debugging
    for noisy_logger in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return a module logger."""
    return logging.getLogger(name)


@contextmanager
def correlation_context(
    *,
    correlation_id: str | None = None,
    session_id: str | None = None,
    user_id: str | None = None,
    active_agent: str | None = None,
) -> Iterator[str]:
    """Bind request/session correlation metadata to the current async context."""
    cid = correlation_id or uuid.uuid4().hex
    tokens: list[tuple[contextvars.ContextVar[str], contextvars.Token[str]]] = [
        (correlation_id_var, correlation_id_var.set(cid))
    ]
    if session_id is not None:
        tokens.append((session_id_var, session_id_var.set(session_id)))
    if user_id is not None:
        tokens.append((user_id_var, user_id_var.set(user_id)))
    if active_agent is not None:
        tokens.append((active_agent_var, active_agent_var.set(active_agent)))

    try:
        yield cid
    finally:
        for var, token in reversed(tokens):
            var.reset(token)
