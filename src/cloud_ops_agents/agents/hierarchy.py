"""Google ADK multi-agent hierarchy builder with native specialist handoff."""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm

from cloud_ops_agents.agents.prompts import (
    CAPACITY_INSTRUCTION,
    FINOPS_INSTRUCTION,
    RELIABILITY_INSTRUCTION,
    TRIAGE_INSTRUCTION,
)
from cloud_ops_agents.providers.base import (
    CloudStatusProvider,
    ExchangeRateProvider,
    PlatformDataProvider,
)
from cloud_ops_agents.tools.capacity import create_capacity_tools
from cloud_ops_agents.tools.finops import create_finops_tools
from cloud_ops_agents.tools.reliability import create_reliability_tools

AGENT_TRIAGE = "triage_orchestrator"
AGENT_FINOPS = "finops_specialist"
AGENT_CAPACITY = "capacity_sre_specialist"
AGENT_RELIABILITY = "reliability_incident_specialist"


def build_agent_hierarchy(
    *,
    model: str | BaseLlm,
    data_provider: PlatformDataProvider,
    fx_provider: ExchangeRateProvider,
    status_provider: CloudStatusProvider,
) -> LlmAgent:
    """Construct the Google ADK hierarchical multi-agent system.

    Architecture:
        triage_orchestrator (root_agent)
        ├── finops_specialist          (peer handoffs enabled)
        ├── capacity_sre_specialist    (peer handoffs enabled)
        └── reliability_incident_specialist (peer handoffs enabled)

    All specialists share the same session context and can transfer control directly
    to peer specialists via Google ADK's native `transfer_to_agent` mechanism.
    """
    finops_tools: list[Any] = list(
        create_finops_tools(data_provider=data_provider, fx_provider=fx_provider)
    )
    capacity_tools: list[Any] = list(create_capacity_tools(data_provider=data_provider))
    reliability_tools: list[Any] = list(
        create_reliability_tools(
            data_provider=data_provider,
            status_provider=status_provider,
        )
    )

    finops_agent = LlmAgent(
        name=AGENT_FINOPS,
        model=model,
        description=(
            "Especialista em FinOps: analisa custos mensais por serviço, anomalias de fatura, "
            "recursos ociosos, otimização de economia, custo de réplicas extras e câmbio USD/BRL/EUR."
        ),
        instruction=FINOPS_INSTRUCTION,
        tools=finops_tools,
        disallow_transfer_to_parent=False,
        disallow_transfer_to_peers=False,
    )

    capacity_agent = LlmAgent(
        name=AGENT_CAPACITY,
        model=model,
        description=(
            "Especialista em Capacidade e Escalabilidade SRE: analisa uso atual de réplicas, HPA, "
            "CPU, memória, conexões de banco, picos históricos e projeta gargalos de tráfego."
        ),
        instruction=CAPACITY_INSTRUCTION,
        tools=capacity_tools,
        disallow_transfer_to_parent=False,
        disallow_transfer_to_peers=False,
    )

    reliability_agent = LlmAgent(
        name=AGENT_RELIABILITY,
        model=model,
        description=(
            "Especialista em Confiabilidade e Incidentes: analisa SLO, disponibilidade, error budget, "
            "incidentes recentes de serviços e status público em tempo real do GCP e GitHub."
        ),
        instruction=RELIABILITY_INSTRUCTION,
        tools=reliability_tools,
        disallow_transfer_to_parent=False,
        disallow_transfer_to_peers=False,
    )

    triage_agent = LlmAgent(
        name=AGENT_TRIAGE,
        model=model,
        description=(
            "Orquestrador de triagem da Central de Operações Cloud que classifica demandas de "
            "FinOps, Capacidade SRE e Confiabilidade/Incidentes e realiza handoff para especialistas."
        ),
        instruction=TRIAGE_INSTRUCTION,
        sub_agents=[finops_agent, capacity_agent, reliability_agent],
    )
    return triage_agent
