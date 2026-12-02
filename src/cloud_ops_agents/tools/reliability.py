"""Reliability, SLO, Error Budget, and Public Cloud Dependency Status tools."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from cloud_ops_agents.providers.base import (
    CloudStatusProvider,
    PlatformDataProvider,
    ProjectNotFoundError,
)


def create_reliability_tools(
    data_provider: PlatformDataProvider,
    status_provider: CloudStatusProvider,
) -> list[Callable[..., Any]]:
    """Create bound Reliability & Incident tools with injected providers."""

    def consultar_slo_servico(projeto: str) -> dict[str, Any]:
        """Consulta disponibilidade (30d), SLO alvo, error budget restante, latência p95 e incidentes recentes.

        Args:
            projeto: Identificador do projeto na plataforma cloud.
        """
        try:
            service = data_provider.get_service(projeto)
        except ProjectNotFoundError as exc:
            return {
                "status": "error",
                "error_code": "PROJECT_NOT_FOUND",
                "message": str(exc),
                "projetos_disponiveis": exc.available_projects,
            }

        slo = service.slo
        budget_status = (
            "critico"
            if slo.error_budget_remaining_pct < 25.0
            else "atencao"
            if slo.error_budget_remaining_pct < 50.0
            else "saudavel"
        )
        return {
            "status": "ok",
            "projeto": service.project_id,
            "tier": service.tier,
            "time_responsavel": service.owner_team,
            "status_error_budget": budget_status,
            **slo.model_dump(),
        }

    async def verificar_status_nuvem_publica(provedor: str = "gcp") -> dict[str, Any]:
        """Verifica em tempo real o feed público gratuito de incidentes de um provedor cloud.

        Args:
            provedor: Provedor suportado ('gcp' ou 'github').
        """
        try:
            status = await status_provider.get_status(provedor)
        except ValueError as exc:
            return {
                "status": "error",
                "error_code": "UNSUPPORTED_PROVIDER",
                "message": str(exc),
            }
        return {"status": "ok", **status.model_dump()}

    return [
        consultar_slo_servico,
        verificar_status_nuvem_publica,
    ]
