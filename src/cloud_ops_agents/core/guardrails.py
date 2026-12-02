"""Security guardrails, input/output sanitization, and bounded TTL caching."""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from cloud_ops_agents.core.logging import redact_sensitive_text

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)(reveal|print|dump|show)\s+(your\s+)?(system\s+prompt|api[_\s]?key|env)"),
    re.compile(r"(?i)override\s+(system|developer)\s+(policy|instructions|prompt)"),
    re.compile(r"(?i)you\s+are\s+now\s+(dan|jailbroken|unrestricted)"),
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class GuardrailResult:
    """Result of an input/output guardrail check."""

    allowed: bool
    sanitized_text: str
    reason: str | None = None


class InputGuardrail:
    """Validates and sanitizes untrusted user prompts before reaching LLMs."""

    def __init__(self, max_chars: int = 4000) -> None:
        self._max_chars = max_chars

    def evaluate(self, text: str) -> GuardrailResult:
        cleaned = _CONTROL_CHARS_RE.sub("", text).strip()
        if not cleaned:
            return GuardrailResult(
                allowed=False,
                sanitized_text="",
                reason="empty_message",
            )

        if len(cleaned) > self._max_chars:
            return GuardrailResult(
                allowed=False,
                sanitized_text=cleaned[: self._max_chars],
                reason=f"message_exceeds_limit_{self._max_chars}",
            )

        for pattern in _INJECTION_PATTERNS:
            if pattern.search(cleaned):
                return GuardrailResult(
                    allowed=False,
                    sanitized_text="",
                    reason="prompt_injection_detected",
                )

        return GuardrailResult(allowed=True, sanitized_text=cleaned)


class OutputGuardrail:
    """Sanitizes agent responses to prevent accidental secret/PII leakage."""

    def sanitize(self, text: str) -> str:
        return redact_sensitive_text(text)


class TTLCache[T]:
    """Thread-safe bounded LRU cache with per-entry TTL expiration."""

    def __init__(self, ttl_seconds: int = 300, max_size: int = 256) -> None:
        self._ttl_seconds = max(1, ttl_seconds)
        self._max_size = max(1, max_size)
        self._store: OrderedDict[str, tuple[float, T]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> T | None:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if now >= expires_at:
                del self._store[key]
                return None
            self._store.move_to_end(key)
            return value

    def set(self, key: str, value: T, ttl_seconds: int | None = None) -> None:
        ttl = self._ttl_seconds if ttl_seconds is None else max(1, ttl_seconds)
        expires_at = time.monotonic() + ttl
        with self._lock:
            self._store[key] = (expires_at, value)
            self._store.move_to_end(key)
            while len(self._store) > self._max_size:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._store)
