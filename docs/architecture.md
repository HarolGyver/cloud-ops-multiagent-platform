# Architecture & Production Engineering Guide

## 1. Architectural Principles

`cloud-ops-multiagent-platform` follows **Clean Architecture (Ports & Adapters)** combined with **Google ADK's native hierarchical multi-agent orchestration**:

- **Domain Layer (`domain/`)**: Pure, immutable Pydantic v2 schemas (`ServiceProfile`, `AgentTurnResult`, `HandoffEvent`, `ToolTrace`).
- **Provider Ports & Adapters (`providers/`)**: Protocols (`PlatformDataProvider`, `ExchangeRateProvider`, `CloudStatusProvider`) cleanly separate agent tools from concrete data backends. Replacing the local JSON catalog with BigQuery Billing Export, Cloud Monitoring, or Prometheus requires implementing only the protocol adapter without changing any agent prompt or tool signature.
- **Tool Layer (`tools/`)**: Dependency-injected pure Python functions exposed to ADK agents with strict input validation and deterministic error payloads (`{"status": "error", "error_code": ...}`).
- **Agent Hierarchy (`agents/`)**: Four `LlmAgent` nodes (`triage_orchestrator` + 3 peer specialists) leveraging Google ADK's built-in `transfer_to_agent` handoff over a unified session history.
- **Cross-Cutting Core (`core/`)**:
  - `PlatformObservabilityPlugin(BasePlugin)` intercepts every agent, model, and tool lifecycle hook.
  - `JsonLogFormatter` + `SecretRedactionFilter` emit Cloud Logging/Datadog-ready JSON logs while redacting credentials and PII.
  - `MetricsRegistry` exposes Prometheus counters and latency summaries.
  - `InputGuardrail` and `OutputGuardrail` protect against prompt-injection and credential leakage.
- **Scalable Runtime (`runtime/`)**: `CloudOpsOrchestrator` wraps ADK `Runner` with `asyncio.Semaphore` concurrency limiting, exponential backoff retries for transient 429/503 LLM errors, and pluggable session storage (`InMemorySessionService` or `DatabaseSessionService`).
- **API & Delivery (`api/`, `cli.py`, `agents/cloud_ops_hub/`)**: Hardened FastAPI HTTP server, interactive CLI, and native `adk web` discovery package.

## 2. Scaling to Enterprise Production

| Dimension | Default (Local / Free Tier) | Large-Scale Enterprise Production |
| :--- | :--- | :--- |
| **LLM** | Gemini Free Tier (`gemini-3.5-flash-lite` / `gemini-3.8-flash`) | Vertex AI (`GOOGLE_GENAI_USE_ENTERPRISE=TRUE`) with Provisioned Throughput |
| **Sessions** | `InMemorySessionService` | `DatabaseSessionService` (Cloud SQL PostgreSQL) or `VertexAiSessionService` |
| **Telemetry & Billing** | `LocalCatalogProvider` (`data/platform_catalog.json`) | Custom `PlatformDataProvider` backed by BigQuery Billing + Prometheus/Cloud Monitoring |
| **Observability** | Structured JSON logs + `/metrics` Prometheus | Export JSON logs to Cloud Logging / Datadog + OpenTelemetry traces via `opentelemetry-sdk` |
| **AuthN/AuthZ** | Timing-safe `X-API-Key` + sliding-window rate limit | OAuth 2.0 / OIDC JWT verification + RBAC + API Gateway / Cloud Armor |
| **Deployment** | Local `uvicorn` / `adk web` | Multi-stage non-root `Dockerfile` on Cloud Run / GKE with HPA |

## 3. Security Verification Checklist

- Secrets loaded exclusively from environment variables; production fails closed if `API_AUTH_KEY` is missing.
- All logs and model outputs pass through `redact_sensitive_text`.
- Outbound HTTP requests enforce HTTPS + explicit host allow-list with redirects disabled (`follow_redirects=False`).
- FastAPI enforces strict CORS allow-list (wildcards prohibited), `GET`/`POST` methods only, hardened response headers, timing-safe auth, and rate limiting.
- Tool execution bounded per turn (`MAX_TOOL_CALLS_PER_TURN`) to mitigate infinite-loop / token-burn attacks.
