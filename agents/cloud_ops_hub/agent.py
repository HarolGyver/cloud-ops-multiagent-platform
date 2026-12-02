"""ADK CLI/Web entrypoint: run `adk web agents` or `adk run agents/cloud_ops_hub`."""

from cloud_ops_agents.agent import root_agent

__all__ = ["root_agent"]
