"""Tipos de dominio para las suscripciones de webhook."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass
class WebhookSubscriptionEntity:
    """Datos de una suscripción de webhook devueltos por el límite del repository."""

    id: UUID
    tenant_id: UUID
    url: str
    secret: str
    subscribed_events: list[str]
    is_active: bool
    failure_count: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class WebhookSubscriptionCreateData:
    """Datos cifrados de una suscripción de webhook requeridos antes de la inserción."""

    tenant_id: UUID
    url: str
    secret: str
    subscribed_events: list[str]
