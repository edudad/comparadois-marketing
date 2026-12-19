from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PublishResult:
    success: bool
    platform: str
    external_id: str | None = None
    external_url: str | None = None
    is_dry_run: bool = False
    error: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class BasePublisher(ABC):
    platform_name: str = "unknown"

    @abstractmethod
    def is_configured(self) -> bool:
        """Retorna True se as credenciais da plataforma estão configuradas."""

    @abstractmethod
    def publish(self, pub: dict[str, Any], dry_run: bool = False) -> PublishResult:
        """Publica o conteúdo (ou simula se dry_run=True)."""

    def fetch_metrics(self, external_id: str) -> dict[str, Any]:
        """Coleta métricas de desempenho da publicação (views, likes, etc.)."""
        return {}
