"""Unit tests for FinOps, Capacity SRE, and Reliability ADK tools."""

from __future__ import annotations

import pytest

from cloud_ops_agents.providers.catalog import LocalCatalogProvider
from cloud_ops_agents.providers.free_apis import (
    FreeCloudStatusClient,
    FreeExchangeRateClient,
)
from cloud_ops_agents.tools.capacity import create_capacity_tools
from cloud_ops_agents.tools.finops import create_finops_tools
from cloud_ops_agents.tools.reliability import create_reliability_tools


@pytest.mark.unit
async def test_finops_tools_accuracy_and_validation(
    catalog_provider: LocalCatalogProvider,
    offline_fx_provider: FreeExchangeRateClient,
) -> None:
    tools = {fn.__name__: fn for fn in create_finops_tools(catalog_provider, offline_fx_provider)}

    projects = tools["listar_projetos_finops"]()
    assert projects["status"] == "ok"
    assert len(projects["projetos"]) >= 4

    costs = tools["custos_por_servico"]("kube-news")
    assert costs["status"] == "ok"
    assert costs["custos_mensais"]["2026-10"]["gpu"] == 1240.0
    assert costs["anomalia_detectada"] is True
    assert costs["variacao_ultimo_mes_usd"] == 1251.0

    idle = tools["recursos_ociosos"]("kube-news")
    assert idle["total_desperdicio_mensal_usd"] == 1240.0
    assert len(idle["recursos_ociosos"]) == 1

    extra = tools["estimar_custo_adicional"]("kube-news", 3)
    assert extra["custo_por_replica_usd"] == 143.33
    assert extra["custo_mensal_adicional_usd"] == 430.0

    opt = tools["analisar_otimizacao_custos"]("kube-news")
    assert opt["economia_potencial_ociosos_mensal_usd"] == 1240.0
    assert opt["requer_confirmacao_usuario_antes_de_desligar"] is True

    fx = await tools["converter_custo_moeda"](1240.0, "BRL")
    assert fx["status"] == "ok"
    assert fx["moeda_destino"] == "BRL"
    assert fx["valor_convertido"] > 0

    # Validation edge cases
    assert tools["custos_por_servico"]("inexistente")["error_code"] == "PROJECT_NOT_FOUND"
    assert (
        tools["estimar_custo_adicional"]("kube-news", -1)["error_code"] == "INVALID_REPLICAS_VALUE"
    )
    assert (await tools["converter_custo_moeda"](-10.0, "BRL"))["error_code"] == "INVALID_AMOUNT"
    assert (await tools["converter_custo_moeda"](10.0, "ZZZ"))[
        "error_code"
    ] == "UNSUPPORTED_CURRENCY"


@pytest.mark.unit
def test_capacity_tools_projection_and_bottlenecks(
    catalog_provider: LocalCatalogProvider,
) -> None:
    tools = {fn.__name__: fn for fn in create_capacity_tools(catalog_provider)}

    assert tools["listar_projetos_capacidade"]()["status"] == "ok"

    usage = tools["uso_atual"]("kube-news")
    assert usage["replicas"] == 3
    assert usage["utilizacao_pool_banco_pct"] == 70.0

    peak = tools["historico_pico"]("kube-news")
    assert peak["evento"] == "campanha de junho"
    assert peak["requisicoes_por_segundo"] == 260

    # 3x traffic on kube-news -> 360 RPS -> 8 replicas (> hpa_max 6) & 210 DB conns (> 100)
    proj = tools["projetar_capacidade"]("kube-news", 3.0)
    assert proj["status"] == "ok"
    assert proj["replicas_necessarias"] == 8
    assert proj["replicas_extras_necessarias"] == 5
    assert proj["conexoes_banco_necessarias"] == 210
    assert proj["suporta_sem_alteracoes"] is False
    assert len(proj["gargalos"]) == 2

    # 1.5x traffic on encontros-tech -> 60 RPS -> 2 replicas, 30 conns -> supported cleanly
    ok_proj = tools["projetar_capacidade"]("encontros-tech", 1.5)
    assert ok_proj["suporta_sem_alteracoes"] is True
    assert ok_proj["gargalos"] == []

    # Validation edge cases
    assert tools["projetar_capacidade"]("kube-news", 0)["error_code"] == "INVALID_MULTIPLIER"
    assert tools["uso_atual"]("nao-existe")["error_code"] == "PROJECT_NOT_FOUND"


@pytest.mark.unit
async def test_reliability_tools_slo_and_status(
    catalog_provider: LocalCatalogProvider,
    offline_status_provider: FreeCloudStatusClient,
) -> None:
    tools = {
        fn.__name__: fn
        for fn in create_reliability_tools(catalog_provider, offline_status_provider)
    }

    checkout_slo = tools["consultar_slo_servico"]("checkout-api")
    assert checkout_slo["status"] == "ok"
    assert checkout_slo["status_error_budget"] == "critico"

    news_slo = tools["consultar_slo_servico"]("kube-news")
    assert news_slo["status_error_budget"] == "saudavel"

    gcp_status = await tools["verificar_status_nuvem_publica"]("gcp")
    assert gcp_status["status"] == "ok"
    assert gcp_status["provider"] == "gcp"

    bad_provider = await tools["verificar_status_nuvem_publica"]("invalid")
    assert bad_provider["error_code"] == "UNSUPPORTED_PROVIDER"
    assert tools["consultar_slo_servico"]("inexistente")["error_code"] == "PROJECT_NOT_FOUND"
