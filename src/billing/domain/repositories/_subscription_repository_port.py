from abc import abstractmethod
from uuid import UUID

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.entities.subscriptions import SubscriptionEntity
from src.common.domain.repository import IRepository


class ISubscriptionRepository(IRepository):
    @abstractmethod
    async def create(self, subscription: SubscriptionEntity) -> SubscriptionEntity:
        """Persiste una nueva suscripción."""
        raise NotImplementedError

    @abstractmethod
    async def update(self, subscription: SubscriptionEntity) -> SubscriptionEntity:
        """Actualiza una suscripción existente."""
        raise NotImplementedError

    @abstractmethod
    async def get_current_by_tenant(self, tenant_id: UUID) -> SubscriptionEntity | None:
        """Recupera la suscripción vigente del tenant como una sola fila, o None.

        Semántica de una fila: es la contraparte de ``list_by_tenant`` (la lista
        sin límite), no una consulta de listado.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_by_id(self, id: UUID) -> SubscriptionEntity | None:
        """Recupera una suscripción por su UUID, o None."""
        raise NotImplementedError

    @abstractmethod
    async def list_expired_trials(self) -> list[SubscriptionEntity]:
        """Devuelve todas las suscripciones cuyo trial terminó pero siguen activas."""
        raise NotImplementedError

    @abstractmethod
    async def list_expired_active(self) -> list[SubscriptionEntity]:
        """Devuelve todas las suscripciones ACTIVE cuyo período actual ya terminó.

        La elegibilidad la decide el estado, no la entidad: el filtro ``ACTIVE``
        también vuelve idempotente esta consulta, porque una fila ya conciliada a
        ``EXPIRED`` nunca puede volver a aparecer.
        """
        raise NotImplementedError

    @abstractmethod
    async def expire_if_still_lapsed(self, subscription_id: UUID, free_plan_id: UUID) -> bool:
        """Degrada una suscripción vencida, o informa que ya avanzó de estado.

        El predicado y la escritura son UNA sola sentencia, así que una
        renovación entre la consulta del batch y esta llamada no puede quedar
        sobrescrita. Devuelve True cuando la fila se degradó y False cuando ya no
        coincidía.
        """
        raise NotImplementedError

    @abstractmethod
    async def list_active_near_period_end(self, days_ahead: int) -> list[SubscriptionEntity]:
        """Devuelve las suscripciones ACTIVE cuyo current_period_end cae dentro de
        los días indicados a partir de ahora (y todavía en el futuro).

        La usa la tarea de facturación mensual de Celery para crear preferencias
        de pago de forma anticipada, antes de que termine el período actual.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_by_gateway_subscription_id(self, gateway_subscription_id: str) -> SubscriptionEntity | None:
        """Recupera una suscripción por su ID de suscripción en la pasarela, o None.

        Lo usa el handler de webhooks para resolver las notificaciones de
        suscripción de la pasarela a entidades SubscriptionEntity locales.
        """
        raise NotImplementedError

    @abstractmethod
    async def list_by_tenant(
        self,
        tenant_id: UUID,
        status_filter: SubscriptionStatus | None = None,
    ) -> list[SubscriptionEntity]:
        """Lista las suscripciones de un tenant, opcionalmente filtradas por estado.

        Args:
            tenant_id: El UUID del tenant.
            status_filter: Estado de suscripción opcional por el que filtrar.

        Returns:
            Una lista de entidades SubscriptionEntity (puede estar vacía).
        """
        raise NotImplementedError
