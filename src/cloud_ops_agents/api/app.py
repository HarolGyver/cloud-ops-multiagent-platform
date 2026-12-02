"""Hardened FastAPI application exposing the Cloud Platform Multi-Agent Hub."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from cloud_ops_agents import __version__
from cloud_ops_agents.api.security import (
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
    make_api_key_dependency,
    make_rate_limit_dependency,
)
from cloud_ops_agents.config import Settings, get_settings
from cloud_ops_agents.core.logging import configure_logging, get_logger
from cloud_ops_agents.domain.models import AgentTurnResult
from cloud_ops_agents.runtime.orchestrator import CloudOpsOrchestrator

logger = get_logger(__name__)


class ChatRequest(BaseModel):
    """Validated input contract for conversational agent turns."""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    session_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    message: str = Field(min_length=1, max_length=4000)


class HealthResponse(BaseModel):
    status: str
    version: str
    environment: str


def create_app(
    *,
    settings: Settings | None = None,
    orchestrator: CloudOpsOrchestrator | None = None,
) -> FastAPI:
    """Create and configure the hardened FastAPI service."""
    cfg = settings or get_settings()
    configure_logging(level=cfg.log_level, log_format=cfg.log_format)

    expected_api_key = cfg.resolve_api_auth_key()
    rate_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.api_rate_limit_requests,
        window_seconds=cfg.api_rate_limit_window_seconds,
    )
    runtime = orchestrator or CloudOpsOrchestrator(settings=cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting Cloud Ops Multi-Agent API",
            extra={"event": "api_startup", "env": cfg.app_env, "version": __version__},
        )
        yield
        await runtime.close()
        logger.info("Cloud Ops Multi-Agent API shut down cleanly", extra={"event": "api_shutdown"})

    app = FastAPI(
        title="Cloud Platform Ops Multi-Agent Hub",
        version=__version__,
        docs_url=None if cfg.app_env == "production" else "/docs",
        redoc_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-API-Key", "X-Correlation-ID"],
    )

    require_auth = make_api_key_dependency(expected_api_key)
    enforce_rate_limit = make_rate_limit_dependency(rate_limiter)

    @app.get("/healthz", response_model=HealthResponse, tags=["Health"])
    async def healthz() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__, environment=cfg.app_env)

    @app.get("/readyz", response_model=HealthResponse, tags=["Health"])
    async def readyz() -> HealthResponse:
        return HealthResponse(status="ready", version=__version__, environment=cfg.app_env)

    @app.get(
        "/metrics",
        response_class=PlainTextResponse,
        dependencies=[Depends(require_auth), Depends(enforce_rate_limit)],
        tags=["Observability"],
    )
    async def prometheus_metrics() -> str:
        return runtime.metrics.render_prometheus()

    @app.post(
        "/v1/chat",
        response_model=AgentTurnResult,
        dependencies=[Depends(require_auth), Depends(enforce_rate_limit)],
        tags=["Agents"],
    )
    async def chat_turn(payload: ChatRequest, request: Request) -> AgentTurnResult:
        correlation_id = getattr(request.state, "correlation_id", None)
        try:
            return await runtime.send_message(
                user_id=payload.user_id,
                session_id=payload.session_id,
                message=payload.message,
                correlation_id=correlation_id,
            )
        except Exception as exc:
            logger.exception(
                "Unhandled error processing /v1/chat request",
                extra={"event": "api_chat_error", "error_type": type(exc).__name__},
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unable to process agent request at this time.",
            ) from None

    app.state.orchestrator = runtime
    app.state.rate_limiter = rate_limiter
    return app


def run_server() -> None:
    """Start Uvicorn server bound to configured host (defaults to 127.0.0.1)."""
    cfg = get_settings()
    uvicorn.run(
        create_app(settings=cfg),
        host=cfg.api_host,
        port=cfg.api_port,
        log_config=None,
    )
