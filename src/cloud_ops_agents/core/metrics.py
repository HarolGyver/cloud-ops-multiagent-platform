"""Thread-safe in-process metrics registry with Prometheus exposition format."""

from __future__ import annotations

import threading
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class LatencySummary:
    """Tracks count, total duration (ms), min, and max for a metric."""

    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0

    def observe(self, duration_ms: float) -> None:
        self.count += 1
        self.total_ms += duration_ms
        if duration_ms > self.max_ms:
            self.max_ms = duration_ms

    @property
    def avg_ms(self) -> float:
        return round(self.total_ms / self.count, 2) if self.count else 0.0


@dataclass
class MetricsRegistry:
    """Enterprise operational telemetry counters and latency summaries."""

    _lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    _counters: dict[tuple[str, tuple[tuple[str, str], ...]], int] = field(
        default_factory=lambda: defaultdict(int), init=False
    )
    _latencies: dict[tuple[str, tuple[tuple[str, str], ...]], LatencySummary] = field(
        default_factory=lambda: defaultdict(LatencySummary), init=False
    )

    def inc(self, name: str, value: int = 1, **labels: str) -> None:
        """Increment a labeled counter."""
        key = (name, tuple(sorted((k, str(v)) for k, v in labels.items())))
        with self._lock:
            self._counters[key] += value

    def observe_latency(self, name: str, duration_ms: float, **labels: str) -> None:
        """Record an operation latency in milliseconds."""
        key = (name, tuple(sorted((k, str(v)) for k, v in labels.items())))
        with self._lock:
            self._latencies[key].observe(max(0.0, duration_ms))

    def get_counter(self, name: str, **labels: str) -> int:
        """Read current value of a counter."""
        key = (name, tuple(sorted((k, str(v)) for k, v in labels.items())))
        with self._lock:
            return self._counters.get(key, 0)

    def snapshot(self) -> dict[str, object]:
        """Return a JSON-serializable snapshot of all metrics."""
        with self._lock:
            counters = {
                f"{name}{self._format_labels(lbls)}": val
                for (name, lbls), val in sorted(self._counters.items())
            }
            latencies = {
                f"{name}{self._format_labels(lbls)}": {
                    "count": summary.count,
                    "total_ms": round(summary.total_ms, 2),
                    "avg_ms": summary.avg_ms,
                    "max_ms": round(summary.max_ms, 2),
                }
                for (name, lbls), summary in sorted(self._latencies.items())
            }
        return {"counters": counters, "latencies": latencies}

    def render_prometheus(self) -> str:
        """Render metrics in standard Prometheus text exposition format."""
        lines: list[str] = []
        with self._lock:
            seen_counters: set[str] = set()
            for (name, lbls), val in sorted(self._counters.items()):
                if name not in seen_counters:
                    lines.append(f"# TYPE {name} counter")
                    seen_counters.add(name)
                lines.append(f"{name}{self._format_labels(lbls)} {val}")

            seen_latencies: set[str] = set()
            for (name, lbls), summary in sorted(self._latencies.items()):
                if name not in seen_latencies:
                    lines.append(f"# TYPE {name}_ms summary")
                    seen_latencies.add(name)
                label_str = self._format_labels(lbls)
                lines.append(f"{name}_ms_sum{label_str} {summary.total_ms:.2f}")
                lines.append(f"{name}_ms_count{label_str} {summary.count}")
        return "\n".join(lines) + ("\n" if lines else "")

    def reset(self) -> None:
        """Clear all recorded metrics (primarily for tests)."""
        with self._lock:
            self._counters.clear()
            self._latencies.clear()

    @staticmethod
    def _format_labels(labels: tuple[tuple[str, str], ...]) -> str:
        if not labels:
            return ""
        escaped = [
            f'{k}="{v.replace(chr(92), chr(92) * 2).replace(chr(34), chr(92) + chr(34))}"'
            for k, v in labels
        ]
        return "{" + ",".join(escaped) + "}"


_DEFAULT_REGISTRY = MetricsRegistry()


def get_metrics_registry() -> MetricsRegistry:
    """Return the process-wide metrics registry singleton."""
    return _DEFAULT_REGISTRY
