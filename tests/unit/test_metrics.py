"""Unit tests for thread-safe Prometheus metrics registry."""

from __future__ import annotations

import pytest

from cloud_ops_agents.core.metrics import MetricsRegistry


@pytest.mark.unit
def test_metrics_counters_latencies_and_prometheus_rendering() -> None:
    reg = MetricsRegistry()
    reg.inc("cloud_ops_requests_total", agent="finops_specialist")
    reg.inc("cloud_ops_requests_total", 2, agent="finops_specialist")
    reg.observe_latency("cloud_ops_turn_latency", 120.5, agent="finops_specialist")
    reg.observe_latency("cloud_ops_turn_latency", 180.5, agent="finops_specialist")

    assert reg.get_counter("cloud_ops_requests_total", agent="finops_specialist") == 3

    snap = reg.snapshot()
    assert snap["counters"] == {'cloud_ops_requests_total{agent="finops_specialist"}': 3}
    assert snap["latencies"]['cloud_ops_turn_latency{agent="finops_specialist"}']["avg_ms"] == 150.5

    prom = reg.render_prometheus()
    assert "# TYPE cloud_ops_requests_total counter" in prom
    assert 'cloud_ops_requests_total{agent="finops_specialist"} 3' in prom
    assert "# TYPE cloud_ops_turn_latency_ms summary" in prom
    assert 'cloud_ops_turn_latency_ms_count{agent="finops_specialist"} 2' in prom

    reg.reset()
    assert reg.render_prometheus() == ""
