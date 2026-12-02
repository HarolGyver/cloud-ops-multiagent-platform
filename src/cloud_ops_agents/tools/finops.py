"""FinOps specialist tools for cost analytics, idle resource auditing, and FX conversion."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from cloud_ops_agents.providers.base import (
    ExchangeRateProvider,
    PlatformDataProvider,
    ProjectNotFoundError,
)


def create_finops_tools(
    data_provider: PlatformDataProvider,
    fx_provider: ExchangeRateProvider,
) -> list[Callable[..., Any]]:
    """Create bound FinOps tool functions with injected providers."""

    def listar_projetos_finops() -> dict[str, Any]:
        """Lista todos os projetos cloud monitorados pela central de FinOps."""
        projects = []
        for pid in data_provider.list_projects():
            svc = data_provider.get_service(pid)
            projects.append(
                {
                    "projeto": svc.project_id,
                    "nome": svc.display_name,
                    "time": svc.owner_team,
                    "tier": svc.tier,
                    "regiao": svc.region,
                }
            )
        return {"status": "ok", "projetos": projects}

    def custos_por_servico(projeto: str) -> dict[str, Any]:
        """Retorna o custo mensal em dólares (USD) por serviço nos últimos meses e a variação MoM.

        Args:
            projeto: Identificador do microsserviço GatoFlix (ex: gatoflix-admin-catalogo,
                gatoflix-streaming-api, gatoflix-video-encoder, gatoflix-auth-assinaturas).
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

        ordered_months = sorted(service.costs.keys())
        monthly_breakdown: dict[str, dict[str, float]] = {}
        totals: list[tuple[str, float]] = []
        for month in ordered_months:
            cost = service.costs[month]
            monthly_breakdown[month] = {
                "compute": cost.compute,
                "banco": cost.banco,
                "gpu": cost.gpu,
                "rede": cost.rede,
                "total_usd": cost.total,
            }
            totals.append((month, cost.total))

        mom_delta_usd = 0.0
        mom_delta_pct = 0.0
        anomaly_detected = False
        if len(totals) >= 2:
            prev_total = totals[-2][1]
            curr_total = totals[-1][1]
            mom_delta_usd = round(curr_total - prev_total, 2)
            if prev_total > 0:
                mom_delta_pct = round((mom_delta_usd / prev_total) * 100.0, 2)
            anomaly_detected = mom_delta_pct >= 20.0

        return {
            "status": "ok",
            "projeto": service.project_id,
            "moeda": "USD",
            "custos_mensais": monthly_breakdown,
            "variacao_ultimo_mes_usd": mom_delta_usd,
            "variacao_ultimo_mes_pct": mom_delta_pct,
            "anomalia_detectada": anomaly_detected,
        }

    def recursos_ociosos(projeto: str) -> dict[str, Any]:
        """Lista recursos com uso muito baixo no projeto, com custo mensal em USD e data de criação.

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

        items = [res.model_dump() for res in service.idle_resources]
        total_waste = round(sum(res.custo_mensal for res in service.idle_resources), 2)
        return {
            "status": "ok",
            "projeto": service.project_id,
            "moeda": "USD",
            "total_desperdicio_mensal_usd": total_waste,
            "recursos_ociosos": items,
        }

    def estimar_custo_adicional(projeto: str, replicas_extras: int) -> dict[str, Any]:
        """Calcula o custo mensal adicional em USD para rodar réplicas extras além das atuais.

        Args:
            projeto: Identificador do projeto na plataforma cloud.
            replicas_extras: Quantidade de réplicas adicionais desejadas (inteiro >= 0).
        """
        if replicas_extras < 0 or replicas_extras > 500:
            return {
                "status": "error",
                "error_code": "INVALID_REPLICAS_VALUE",
                "message": "replicas_extras deve estar entre 0 e 500.",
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

        latest_month = sorted(service.costs.keys())[-1]
        compute_atual = service.costs[latest_month].compute
        replicas_atuais = service.current_usage.replicas
        custo_por_replica = compute_atual / replicas_atuais
        custo_adicional = custo_por_replica * replicas_extras
        return {
            "status": "ok",
            "projeto": service.project_id,
            "mes_referencia": latest_month,
            "moeda": "USD",
            "replicas_atuais": replicas_atuais,
            "custo_por_replica_usd": round(custo_por_replica, 2),
            "replicas_extras": replicas_extras,
            "custo_mensal_adicional_usd": round(custo_adicional, 2),
            "custo_compute_projetado_usd": round(compute_atual + custo_adicional, 2),
        }

    def analisar_otimizacao_custos(projeto: str) -> dict[str, Any]:
        """Gera resumo quantitativo de potencial economia mensal e anual baseada nos custos e ociosidade.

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

        latest_month = sorted(service.costs.keys())[-1]
        latest_cost = service.costs[latest_month]
        idle_monthly = round(sum(r.custo_mensal for r in service.idle_resources), 2)
        savings_pct = (
            round((idle_monthly / latest_cost.total) * 100.0, 2) if latest_cost.total > 0 else 0.0
        )

        # Conservative 15% savings potential on steady-state compute via CUD / Savings Plans
        cud_compute_savings = round(latest_cost.compute * 0.15, 2)
        return {
            "status": "ok",
            "projeto": service.project_id,
            "mes_referencia": latest_month,
            "custo_total_atual_usd": latest_cost.total,
            "economia_potencial_ociosos_mensal_usd": idle_monthly,
            "economia_potencial_ociosos_anual_usd": round(idle_monthly * 12, 2),
            "percentual_fatura_em_ociosos": savings_pct,
            "economia_estimada_cud_compute_mensal_usd": cud_compute_savings,
            "requer_confirmacao_usuario_antes_de_desligar": bool(service.idle_resources),
        }

    async def converter_custo_moeda(valor_usd: float, moeda_destino: str = "BRL") -> dict[str, Any]:
        """Converte um valor em dólares (USD) para outra moeda (ex: BRL, EUR) usando cotação gratuita ECB.

        Args:
            valor_usd: Valor em USD a ser convertido (>= 0).
            moeda_destino: Código ISO da moeda de destino (BRL, EUR, GBP, CAD, JPY).
        """
        if valor_usd < 0:
            return {
                "status": "error",
                "error_code": "INVALID_AMOUNT",
                "message": "valor_usd deve ser maior ou igual a zero.",
            }
        try:
            quote = await fx_provider.get_rate("USD", moeda_destino)
        except ValueError as exc:
            return {
                "status": "error",
                "error_code": "UNSUPPORTED_CURRENCY",
                "message": str(exc),
            }

        converted = round(valor_usd * quote.rate, 2)
        return {
            "status": "ok",
            "valor_usd": round(valor_usd, 2),
            "moeda_destino": quote.target_currency,
            "taxa_cambio": quote.rate,
            "valor_convertido": converted,
            "data_cotacao": quote.as_of_date,
            "fonte": quote.source,
        }

    return [
        listar_projetos_finops,
        custos_por_servico,
        recursos_ociosos,
        estimar_custo_adicional,
        analisar_otimizacao_custos,
        converter_custo_moeda,
    ]
