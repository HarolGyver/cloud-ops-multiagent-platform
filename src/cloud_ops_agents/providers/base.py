"""Provider protocols (interfaces) decoupling ADK tools from concrete backends."""

from __future__ import annotations

from typing import Protocol

from cloud_ops_agents.domain.models import (
    CloudProviderStatus,
    ExchangeRateQuote,
    ServiceProfile,
)


class ProjectNotFoundError(KeyError):
    """Raised when a requested project ID does not exist in the catalog."""

    def __init__(self, project_id: str, available_projects: list[str]) -> None:
        self.project_id = project_id
        self.available_projects = available_projects
        super().__init__(
            f"Projeto '{project_id}' não encontrado. "
            f"Projetos disponíveis: {', '.join(available_projects)}."
        )


class PlatformDataProvider(Protocol):
    """Port for querying cloud platform FinOps, capacity, and SLO data."""

    def list_projects(self) -> list[str]: ...

    def get_service(self, project_id: str) -> ServiceProfile: ...


class ExchangeRateProvider(Protocol):
    """Port for fetching currency exchange rates for FinOps reporting."""

    async def get_rate(self, base_currency: str, target_currency: str) -> ExchangeRateQuote: ...


class CloudStatusProvider(Protocol):
    """Port for checking public cloud / platform dependency health feeds."""

    async def get_status(self, provider: str) -> CloudProviderStatus: ...
