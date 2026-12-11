# Cloud Ops Multi-Agent Platform — GatoFlix (Google ADK)

Plataforma multiagente de operações em nuvem (**AIOps / FinOps / SRE**) para o ecossistema **GatoFlix**, construída com o **Google Agent Development Kit (ADK)**, arquitetura limpa (*Ports & Adapters*), observabilidade estruturada em JSON, métricas Prometheus, guardrails de segurança, testes automatizados de trajetória de *handoff* e integração prioritária com **APIs gratuitas**.

> Monitora e opera o ecossistema **GatoFlix**: `gatoflix-admin-catalogo` (Java 27 + Spring Boot + MySQL/HikariCP), `gatoflix-streaming-api` (Playback & HLS), `gatoflix-video-encoder` (Pipeline de Transcodificação) e `gatoflix-auth-assinaturas` (Auth & Assinaturas).

---

## Arquitetura Multiagente

```mermaid
flowchart LR
    U[Usuário / API / ADK Web] --> G[Input Guardrail & Rate Limit]
    G --> R[CloudOpsOrchestrator + ADK Runner]
    R --> P[PlatformObservabilityPlugin<br/>Logs JSON · Métricas · Redação · Circuit Breaker]
    R --> T[triage_orchestrator<br/>Root LlmAgent]

    T -- transfer_to_agent --> F[finops_specialist]
    T -- transfer_to_agent --> C[capacity_sre_specialist]
    T -- transfer_to_agent --> S[reliability_incident_specialist]

    F <--> C
    C <--> S
    F <--> S

    F --> CAT[(Platform Catalog / Providers)]
    F --> FX[Frankfurter FX API<br/>Free · No Key]
    C --> CAT
    S --> CAT
    S --> ST[GCP & GitHub Status APIs<br/>Free · No Key]
```

### Especialistas e Governança

| Agente | Responsabilidade | Regras de Governança |
| :--- | :--- | :--- |
| **`triage_orchestrator`** | Classificação de intenção e roteamento nativo via `transfer_to_agent` | Nunca responde mérito técnico/financeiro; faz 1 pergunta objetiva se ambíguo; recusa fora de escopo |
| **`finops_specialist`** | Custos mensais MoM, anomalias, ociosos, custo de réplicas extras, otimização e câmbio USD→BRL/EUR | Ao detectar alta na fatura consulta ociosos; **sempre confirma com o usuário antes de recomendar desligamento** |
| **`capacity_sre_specialist`** | Telemetria (réplicas, HPA, CPU, memória, banco), picos históricos e projeções de carga | Pergunta o multiplicador de tráfego esperado antes de projetar; transfere dúvidas de custo para FinOps |
| **`reliability_incident_specialist`** | SLO, disponibilidade 30d, *error budget*, incidentes internos e status público GCP/GitHub | Sinaliza *error budget* em atenção/crítico e verifica feeds públicos gratuitos com fallback seguro |

---

## APIs Gratuitas Utilizadas

1. **Google Gemini API (Google AI Studio — Free Tier)**: modelo padrão `gemini-3.5-flash-lite` (configurável via `GEMINI_MODEL`, ex.: `gemini-3.8-flash`). Obtenha uma chave gratuita em [Google AI Studio](https://aistudio.google.com/apikey).
2. **Frankfurter API (ECB — 100% gratuita, sem chave)**: `https://api.frankfurter.dev/v1/latest` para conversão de custos FinOps (USD → BRL, EUR, GBP, CAD, JPY), com cache TTL e fallback determinístico offline.
3. **Google Cloud Status & GitHub Status v2 (100% gratuitas, sem chave)**: feeds públicos de incidentes consultados pelo especialista de Confiabilidade com proteção anti-SSRF, timeout estrito e fallback seguro.

---

## Início Rápido

### 1. Instalar o `uv` e sincronizar o ambiente determinístico (`uv.lock`)

```bash
# Instale o uv caso ainda não tenha (https://docs.astral.sh/uv/)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Crie o .venv e instale todas as dependências travadas pelo uv.lock
uv sync --locked

cp .env.example .env
# Edite .env e preencha GOOGLE_API_KEY (gratuita via Google AI Studio)
```

### 2. Executar o Multiagente

#### Opção A — Interface Visual Oficial do Google ADK (`adk web`)
```bash
make run-adk-web
# Acesse http://127.0.0.1:8000 e selecione "cloud_ops_hub"
```

#### Opção B — CLI Interativa com Trace de Handoff
```bash
make run-cli
```

#### Opção C — API REST FastAPI para Produção
```bash
export API_AUTH_KEY="sua-chave-forte-minimo-16-chars"
make run-api
```

Exemplo de chamada autenticada:
```bash
curl -s -X POST http://127.0.0.1:8080/v1/chat \
  -H "Content-Type: application/json" \
  -H "X-API-Key: sua-chave-forte-minimo-16-chars" \
  -d '{
    "user_id": "eng-sre-01",
    "session_id": "inc-2026-001",
    "message": "Como está o custo do serviço gatoflix-admin-catalogo?"
  }'
```

Endpoints disponíveis:
- `GET /healthz` — Liveness probe
- `GET /readyz` — Readiness probe
- `GET /metrics` — Métricas em formato Prometheus (requer `X-API-Key`)
- `POST /v1/chat` — Turno conversacional multiagente com retorno estruturado de handoffs e ferramentas (requer `X-API-Key`)

---

## Sequência de Teste Multi-Turno (Handoff em Ação)

Experimente enviar em uma mesma sessão:
1. `Como está o custo do serviço gatoflix-admin-catalogo?` *(Triagem → FinOps)*
2. `Quanto de recurso ocioso eu tenho na aplicação?` *(FinOps consulta ociosos e pergunta se foi planejado)*
3. `Converta esse desperdício mensal para reais (BRL).` *(FinOps chama Frankfurter API gratuita)*
4. `Identifique os picos de consumo de CPU e memória dessa aplicação.` *(FinOps → Capacidade SRE)*
5. `O serviço aguenta 3x mais tráfego?` *(Capacidade projeta gargalos de HPA e pool MySQL/HikariCP)*
6. `Baseado nesses dados, quanto custam as réplicas extras e como economizar na próxima fatura?` *(Capacidade → FinOps)*
7. `Qual o estado do error budget do gatoflix-admin-catalogo e há algum incidente público no GCP agora?` *(FinOps → Confiabilidade)*

---

## Qualidade, Logs, Segurança e Testes

```bash
# Gate completo (Ruff lint + security rules, Ruff format, Mypy strict, Pytest + cobertura >= 85%)
make quality

# Rodar apenas testes unitários e de integração (100% offline/determinísticos)
make test

# Rodar avaliação live contra Google Gemini Free Tier (requer GOOGLE_API_KEY no .env)
make test-live
```

### Padrões Enterprise Aplicados
- **Logs Estruturados JSON**: `correlation_id`, `session_id`, `user_id`, `active_agent`, latência, uso de tokens e **filtro automático de redação de segredos e PII** (API keys, Bearer tokens, senhas, e-mails, cartões).
- **ADK `BasePlugin` (`PlatformObservabilityPlugin`)**: instrumenta todos os eventos de ciclo de vida de agente, LLM e ferramenta, incluindo *circuit breaker* de chamadas por turno (`MAX_TOOL_CALLS_PER_TURN`).
- **Resiliência para Free Tier e Escala**: semáforo de concorrência (`MAX_CONCURRENT_REQUESTS`), *retry* com *exponential backoff* para erros transitórios (429/503), cache TTL para APIs externas e suporte a `DatabaseSessionService` para persistência distribuída.
- **Segurança em Profundidade**: validação estrita com Pydantic v2, proteção anti-SSRF via allow-list HTTPS, autenticação timing-safe (`hmac.compare_digest`), *rate limiting* por janela deslizante e cabeçalhos HTTP endurecidos (`CSP`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`).

Consulte [docs/architecture.md](docs/architecture.md) e [SECURITY.md](SECURITY.md) para detalhes arquiteturais e de segurança.
