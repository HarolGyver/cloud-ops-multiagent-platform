"""Local JSON-backed PlatformDataProvider implementation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from cloud_ops_agents.config import DEFAULT_CATALOG_PATH
from cloud_ops_agents.core.logging import get_logger
from cloud_ops_agents.domain.models import ServiceProfile
from cloud_ops_agents.providers.base import ProjectNotFoundError

logger = get_logger(__name__)


class LocalCatalogProvider:
    """Loads cloud platform FinOps, telemetry, and SLO profiles from a JSON catalog."""

    def __init__(self, catalog_path: Path | None = None) -> None:
        self._catalog_path = (catalog_path or DEFAULT_CATALOG_PATH).resolve()
        self._services: dict[str, ServiceProfile] = self._load_catalog(self._catalog_path)
        self._aliases: dict[str, str] = {}
        for project_id, service in self._services.items():
            for alias in service.aliases:
                self._aliases[alias.strip().lower()] = project_id

    @staticmethod
    def _load_catalog(path: Path) -> dict[str, ServiceProfile]:
        if not path.is_file():
            raise FileNotFoundError(f"Platform catalog file not found: {path}")

        raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        projects_raw = raw.get("projects")
        if not isinstance(projects_raw, dict) or not projects_raw:
            raise ValueError("Platform catalog must contain a non-empty 'projects' mapping.")

        services: dict[str, ServiceProfile] = {}
        for project_id, payload in projects_raw.items():
            services[project_id] = ServiceProfile.model_validate(
                {"project_id": project_id, **payload}
            )

        logger.info(
            "Loaded cloud platform service catalog",
            extra={"event": "catalog_loaded", "project_count": len(services)},
        )
        return services

    def list_projects(self) -> list[str]:
        return sorted(self._services.keys())

    def get_service(self, project_id: str) -> ServiceProfile:
        normalized = project_id.strip().lower()
        canonical_id = self._aliases.get(normalized, normalized)
        service = self._services.get(canonical_id)
        if service is None:
            raise ProjectNotFoundError(normalized, self.list_projects())
        return service
