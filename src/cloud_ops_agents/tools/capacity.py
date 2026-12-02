"""Capacity Planning & SRE scaling tools."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from cloud_ops_agents.providers.base import PlatformDataProvider, ProjectNotFoundError


def create_capacity_tools(
    data_provider: PlatformDataProvider,
) -> list[Callable[..., Any]]:
    """Create bound Capacity & Infrastructure Scaling tools with injected data provider."""

    def listar_projetos_capacidade() -> dict[str, Any]:
        """Lista os projetos monitorados pela equipe de Capacidade e SRE."""
        projects = []
        for pid in data_provider.list_projects():
            svc = data_provider.get_service(pid)
            projects.append(
                {
                    "projeto": svc.project_id,
                    "nome": svc.display_name,
                    "tier": svc.tier,
                    "regiao": svc.region,
                    "replicas_atuais": svc.current_usage.replicas,
                    "hpa_max": svc.current_usage.hpa_max,
                }
            )
        return {"status": "ok", "projetos": projects}

    def uso_atual(projeto: str) -> dict[str, Any]:
        """Consulta telemetria atual: réplicas, HPA máximo, RPS, CPU, memória e conexões de banco.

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

        usage = service.current_usage
        db_utilization_pct = round(
            (usage.conexoes_banco_em_uso / usage.conexoes_banco_max) * 100.0, 1
        )
        hpa_headroom = usage.hpa_max - usage.replicas
        return {
            "status": "ok",
            "projeto": service.project_id,
            "regiao": service.region,
            **usage.model_dump(),
            "folga_hpa_replicas": hpa_headroom,
            "utilizacao_pool_banco_pct": db_utilization_pct,
            "capacidade_rps_por_replica": service.rps_per_replica,
        }

    def historico_pico(projeto: str) -> dict[str, Any]:
        """Retorna o maior pico histórico de tráfego, CPU, memória e réplicas já atendido pelo projeto.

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

        return {
            "status": "ok",
            "projeto": service.project_id,
            **service.historical_peak.model_dump(),
        }

    def projetar_capacidade(projeto: str, multiplicador: float) -> dict[str, Any]:
        """Projeta réplicas e conexões de banco para um multiplicador de tráfego e identifica gargalos.

        Args:
            projeto: Identificador do projeto na plataforma cloud.
            multiplicador: Fator multiplicador sobre o tráfego atual (ex: 2.0 para o dobro, 3.0 para 3x).
        """
        if multiplicador <= 0 or multiplicador > 100:
            return {
                "status": "error",
                "error_code": "INVALID_MULTIPLIER",
                "message": "multiplicador deve ser maior que 0 e menor ou igual a 100.",
            }
        try:
            service = data_provider.get_service(projeto)
        except ProjectNotFoundError as exc:
            return {
                "status": "error",
                "error_code": "PROJECT_NOT_FOUND",
                "message": str(exc),
                "projetos_disponiveis": exc.available_projects,
            }

        usage = service.current_usage
        requisicoes = round(usage.requisicoes_por_segundo * multiplicador, 2)
        replicas_necessarias = math.ceil(requisicoes / service.rps_per_replica)
        replicas_extras = max(0, replicas_necessarias - usage.replicas)
        conexoes_necessarias = math.ceil(usage.conexoes_banco_em_uso * multiplicador)

        gargalos: list[str] = []
        if replicas_necessarias > usage.hpa_max:
            gargalos.append(
                f"HPA limitado a {usage.hpa_max} réplicas, precisa de {replicas_necessarias}"
            )
        if conexoes_necessarias > usage.conexoes_banco_max:
            gargalos.append(
                f"banco limitado a {usage.conexoes_banco_max} conexões, precisa de {conexoes_necessarias}"
            )

        return {
            "status": "ok",
            "projeto": service.project_id,
            "multiplicador": multiplicador,
            "requisicoes_por_segundo_projetadas": requisicoes,
            "replicas_atuais": usage.replicas,
            "hpa_max_atual": usage.hpa_max,
            "replicas_necessarias": replicas_necessarias,
            "replicas_extras_necessarias": replicas_extras,
            "conexoes_banco_necessarias": conexoes_necessarias,
            "conexoes_banco_max_atual": usage.conexoes_banco_max,
            "suporta_sem_alteracoes": len(gargalos) == 0,
            "gargalos": gargalos,
        }

    return [
        listar_projetos_capacidade,
        uso_atual,
        historico_pico,
        projetar_capacidade,
    ]
