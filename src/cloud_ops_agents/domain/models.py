"""Strict Pydantic v2 domain schemas for FinOps, Capacity SRE, Reliability, and Runtime."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class MonthlyServiceCost(BaseModel):
    model_config = ConfigDict(frozen=True)

    compute: float = Field(ge=0.0)
    banco: float = Field(ge=0.0)
    gpu: float = Field(ge=0.0)
    rede: float = Field(ge=0.0)

    @property
    def total(self) -> float:
        return round(self.compute + self.banco + self.gpu + self.rede, 2)


class IdleResource(BaseModel):
    model_config = ConfigDict(frozen=True)

    recurso: str
    ambiente: str
    custo_mensal: float = Field(ge=0.0)
    uso_medio_cpu: str
    criado_em: str


class CurrentUsage(BaseModel):
    model_config = ConfigDict(frozen=True)

    replicas: int = Field(ge=1)
    hpa_max: int = Field(ge=1)
    requisicoes_por_segundo: float = Field(ge=0.0)
    cpu_por_replica: str
    memoria_por_replica: str = "N/A"
    conexoes_banco_em_uso: int = Field(ge=0)
    conexoes_banco_max: int = Field(ge=1)


class TrafficPeak(BaseModel):
    model_config = ConfigDict(frozen=True)

    evento: str
    requisicoes_por_segundo: float = Field(ge=0.0)
    replicas_usadas: int = Field(ge=1)
    pico_cpu: str = "N/A"
    pico_memoria: str = "N/A"


class IncidentSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    date: str
    severity: str
    summary: str
    resolved: bool


class SloStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    target_availability_pct: float = Field(ge=0.0, le=100.0)
    current_30d_availability_pct: float = Field(ge=0.0, le=100.0)
    error_budget_remaining_pct: float = Field(ge=0.0, le=100.0)
    p95_latency_ms: int = Field(ge=0)
    recent_incidents: list[IncidentSummary] = Field(default_factory=list)


class ServiceProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    project_id: str
    display_name: str
    aliases: list[str] = Field(default_factory=list)
    owner_team: str
    tier: str
    region: str
    rps_per_replica: int = Field(default=50, ge=1)
    costs: dict[str, MonthlyServiceCost]
    idle_resources: list[IdleResource] = Field(default_factory=list)
    current_usage: CurrentUsage
    historical_peak: TrafficPeak
    slo: SloStatus


class ExchangeRateQuote(BaseModel):
    model_config = ConfigDict(frozen=True)

    base_currency: str
    target_currency: str
    rate: float = Field(gt=0.0)
    as_of_date: str
    source: str


class CloudProviderStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    provider: str
    indicator: str
    description: str
    active_incidents_count: int = Field(ge=0)
    source: str


class ToolTrace(BaseModel):
    model_config = ConfigDict(frozen=True)

    agent: str
    tool_name: str
    arguments: dict[str, object] = Field(default_factory=dict)


class HandoffEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    from_agent: str
    to_agent: str


class AgentTurnResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    correlation_id: str
    session_id: str
    user_id: str
    response_text: str
    active_agent: str
    agents_involved: list[str] = Field(default_factory=list)
    handoffs: list[HandoffEvent] = Field(default_factory=list)
    tool_calls: list[ToolTrace] = Field(default_factory=list)
    latency_ms: float = Field(ge=0.0)
    blocked_by_guardrail: bool = False
    guardrail_reason: str | None = None
