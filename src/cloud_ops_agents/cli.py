"""Interactive CLI for testing the Cloud Platform Operations Multi-Agent Hub."""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid

from cloud_ops_agents.config import get_settings
from cloud_ops_agents.core.logging import configure_logging
from cloud_ops_agents.runtime.orchestrator import CloudOpsOrchestrator


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="cloud-ops-cli",
        description="Central de Operações Cloud Multi-Agente (Google ADK + Gemini Free Tier).",
    )
    parser.add_argument("--user-id", default="platform-engineer", help="ID do usuário da sessão.")
    parser.add_argument(
        "--session-id",
        default=f"cli-{uuid.uuid4().hex[:8]}",
        help="ID da sessão conversacional.",
    )
    parser.add_argument(
        "--log-format",
        choices=("console", "json"),
        default="console",
        help="Formato de logs exibidos em stderr.",
    )
    parser.add_argument(
        "--show-trace",
        action="store_true",
        default=True,
        help="Exibe agente ativo, handoffs e ferramentas acionadas a cada turno.",
    )
    return parser.parse_args(argv)


async def _run_interactive_loop(args: argparse.Namespace) -> int:
    settings = get_settings()
    configure_logging(level=settings.log_level, log_format=args.log_format)

    if not settings.effective_google_api_key and not settings.google_genai_use_vertexai:
        print(
            "ERRO: Configure GOOGLE_API_KEY (gratuita em https://aistudio.google.com/apikey) "
            "no arquivo .env antes de iniciar.",
            file=sys.stderr,
        )
        return 1

    orchestrator = CloudOpsOrchestrator(settings=settings)
    print("====================================================================")
    print(" Cloud Platform Ops Multi-Agent Hub (Google ADK)")
    print(f" Modelo: {settings.gemini_model} | Sessão: {args.session_id}")
    print(" Digite 'sair' ou 'exit' para encerrar, ou '/metrics' para ver telemetria.")
    print("====================================================================")

    try:
        while True:
            try:
                user_input = (await asyncio.to_thread(input, "\nVocê > ")).strip()
            except (EOFError, KeyboardInterrupt):
                print("\nEncerrando sessão.")
                break

            if not user_input:
                continue
            if user_input.lower() in {"sair", "exit", "quit"}:
                print("Até logo!")
                break
            if user_input == "/metrics":
                print("\n--- Métricas Prometheus ---")
                print(orchestrator.metrics.render_prometheus())
                continue

            result = await orchestrator.send_message(
                user_id=args.user_id,
                session_id=args.session_id,
                message=user_input,
            )
            print(f"\n[{result.active_agent}] > {result.response_text}")
            if args.show_trace:
                handoff_str = (
                    " -> ".join(f"{h.from_agent}->{h.to_agent}" for h in result.handoffs)
                    or "nenhum"
                )
                tools_str = ", ".join(t.tool_name for t in result.tool_calls) or "nenhuma"
                print(
                    f"  [trace] agentes={result.agents_involved} | "
                    f"handoffs={handoff_str} | tools=[{tools_str}] | "
                    f"latência={result.latency_ms}ms | cid={result.correlation_id[:8]}"
                )
    finally:
        await orchestrator.close()
    return 0


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    raise SystemExit(asyncio.run(_run_interactive_loop(args)))


if __name__ == "__main__":
    main()
