"""Puerto de repository para la persistencia de WebhookSubscription."""

from __future__ import annotations

from abc import abstractmethod
from uuid import UUID

from src.common.domain.entities.webhook_subscription import (
    WebhookSubscriptionCreateData,
    WebhookSubscriptionEntity,
)
from src.common.domain.repository import IRepository


class IWebhookSubscriptionRepository(IRepository):
    """Interfaz de acceso a los datos de las suscripciones de webhook."""

    @abstractmethod
    async def create(self, sub: WebhookSubscriptionCreateData) -> WebhookSubscriptionEntity:
        """Persiste una nueva suscripción de webhook y devuelve su entidad de dominio."""
        raise NotImplementedError

    @abstractmethod
    async def get_by_id(self, id: UUID) -> WebhookSubscriptionEntity | None:
        """Recupera una suscripción por su ID, o None."""
        raise NotImplementedError

    @abstractmethod
    async def list_by_tenant(self, tenant_id: UUID) -> list[WebhookSubscriptionEntity]:
        """Lista todas las suscripciones de un tenant, ordenadas por fecha de creación."""
        raise NotImplementedError

    @abstractmethod
    async def update(
        self,
        id: UUID,
        url: str | None = None,
        subscribed_events: list[str] | None = None,
        is_active: bool | None = None,
        failure_count: int | None = None,
    ) -> WebhookSubscriptionEntity:
        """Actualiza parcialmente una suscripción y devuelve la entidad actualizada."""
        raise NotImplementedError

    @abstractmethod
    async def delete(self, id: UUID) -> None:
        """Elimina una suscripción por su ID."""
        raise NotImplementedError

    @abstractmethod
    async def list_all_active(self) -> list[WebhookSubscriptionEntity]:
        """Devuelve todas las suscripciones activas de todos los tenants (consulta de administración).

        La usa la tarea del forwarder de outbox para comparar los eventos
        pendientes con los suscriptores activos. Es una consulta entre tenants
        que omite el filtro de tenant.
        """
        raise NotImplementedError
