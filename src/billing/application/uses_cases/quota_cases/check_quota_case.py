"""CheckQuotaCase — verifica las quotas de recursos contra los límites del plan.

Expone execute para hacer cumplir los límites del plan sobre el uso de recursos.
Lanza QuotaExceededException cuando un tenant supera la quota de su plan.
Admite el flag skip_check para el bypass de administración/interno y valores de
quota -1 (ilimitada).

Reglas que dan forma a este case:

* S7 de ``odd/tasks/pro-feature-gate.md`` — el case nunca debe ser dueño de la
  unidad de trabajo. ``UnitOfWork`` tiene alcance de request y la comparte cada
  use case del request, y salir de un bloque ``async with`` descarta la sesión,
  así que este case opera directamente sobre la UoW inyectada y la aritmética de
  quotas vive en el módulo puro ``domain/services/quota_policy.py``.
* S5 del mismo documento — el uso actual viene de la tabla dueña del recurso, a
  través de un resolver ``IResourceUsageCounter``. ``subscription.metadata``
  nunca se lee como contador.
* S5 de ``odd/tasks/quota-enforcement.md`` — una suscripción ausente o un plan no
  resoluble falla cerrado como ``PlanRequiredError`` (HTTP 403), nunca como un
  ``ValueError`` desnudo que saldría como 500. Un error de base de datos durante
  la verificación se propaga: nunca permite en silencio.
* S6 — el conteo y el insert del llamador se serializan por ``(tenant,
  resource)`` mediante un ``IQuotaUsageLock`` tomado sobre la transacción del
  request. PostgreSQL lo libera al hacer commit, así que este case nunca lo
  libera y nunca abre una segunda unidad de trabajo.
* S7 de ``odd/tasks/quota-enforcement.md`` — ``-1`` es ilimitado, y un recurso
  que el plan no limita no tiene restricción, así que ninguno de los dos gasta la
  consulta del contador ni el mutex.
* S2/S9 del mismo documento — el llamador declara si la escritura suma, mantiene
  o reduce el uso. Una reducción siempre se permite (de lo contrario un tenant
  por encima del límite no podría regularizarse) y no gasta ni la consulta del
  contador ni el mutex; una escritura neutral se bloquea solo por encima del
  límite.
* S10 — cada rechazo deja un registro de log con ``tenant_id``, ``resource``,
  ``limit`` y ``usage``, y el rechazo en sí queda igual (la misma excepción llega
  al handler de 409).
"""

from uuid import UUID

from src.billing.application.ports.resource_usage_counter import (
    ResourceUsageCounterResolver,
)
from src.billing.application.uses_cases.quota_cases.quota_usage_lock import (
    IQuotaUsageLock,
)
from src.billing.domain.exceptions import PlanRequiredError, QuotaExceededException
from src.billing.domain.repositories import IPlanRepository, ISubscriptionRepository
from src.billing.domain.services.quota_policy import QuotaOperation, enforce_quota
from src.common.application.ports.uow import IUoW
from src.common.utils import log


class CheckQuotaCase:
    """Use case que hace cumplir las quotas de recursos por plan."""

    def __init__(
        self,
        uow: IUoW,
        usage_counter_resolver: ResourceUsageCounterResolver,
        usage_lock: IQuotaUsageLock | None = None,
    ) -> None:
        self.uow = uow
        self._resolve_usage_counter = usage_counter_resolver
        self._usage_lock = usage_lock

    async def execute(
        self,
        tenant_id: UUID,
        resource: str,
        delta: int = 1,
        skip_check: bool = False,
        operation: QuotaOperation = QuotaOperation.GROW,
    ) -> None:
        """Verifica si un tenant tiene quota disponible para el recurso indicado.

        Args:
            tenant_id: El tenant cuya quota se verifica.
            resource: El nombre del recurso a verificar (por ejemplo, "animals", "users").
            delta: La cantidad de recurso que solicita un crecimiento (por defecto 1).
            skip_check: Si es True, omite la verificación por completo.
            operation: Qué le hace la escritura al uso contado (S9). Un ``SHRINK``
                siempre se permite y no resuelve nada; una escritura ``NEUTRAL`` se
                bloquea solo por encima del límite.

        Raises:
            PlanRequiredError: Si el tenant no tiene suscripción o su plan no se
                puede resolver (S5).
            QuotaExceededException: Si la escritura no entra en la quota
                (crecimiento por encima del límite, o cualquier operación que no
                reduzca estando por encima de él).

        Returns:
            None si la verificación de quota pasa.
        """
        if skip_check:
            return

        # S2: una escritura que reduce el uso siempre se permite. Salir aquí
        # también sostiene la promesa de que una reducción no cuesta nada: sin
        # consulta de suscripción, sin consulta del contador y sin mutex.
        if operation is QuotaOperation.SHRINK:
            return

        plan_repo = self.uow.get_repository(IPlanRepository)
        subscription_repo = self.uow.get_repository(ISubscriptionRepository)

        subscription = await subscription_repo.get_current_by_tenant(tenant_id)
        if subscription is None:
            raise PlanRequiredError(resource)

        plan = await plan_repo.get_by_id(subscription.plan_id)
        if plan is None:
            raise PlanRequiredError(resource)

        # Busca la quota que corresponde por nombre de recurso
        quota = next((q for q in plan.quotas if q.name == resource), None)

        # S7: una quota ilimitada (-1) o ausente nunca bloquea, así que no debe
        # gastar la consulta de uso ni el mutex.
        if quota is None:
            # S7 también dice que una quota ausente nunca bloquea, pero eso es
            # una mala configuración del plan, no una quota ilimitada buscada a
            # propósito: dejarlo en silencio descartaría un control de
            # facturación sin ninguna señal.
            log.warning(
                "Quota not configured: tenant_id={tenant_id} resource={resource} plan_id={plan_id}",
                tenant_id=str(tenant_id),
                resource=resource,
                plan_id=str(plan.id),
            )
            return
        if quota.limit == -1:
            return

        # S6: serializa el conteo de abajo con el insert del llamador. El lock
        # lo mantiene la transacción del request hasta que hace commit o
        # rollback.
        if self._usage_lock is not None:
            await self._usage_lock.acquire(tenant_id, resource)

        # S5: el uso se cuenta en la tabla dueña del recurso. Un recurso sin
        # contador registrado tiene uso desconocido, informado como 0.
        usage_counter = self._resolve_usage_counter(resource)
        current_usage = await usage_counter.count_for_tenant(tenant_id) if usage_counter is not None else 0

        try:
            enforce_quota(
                quota=quota,
                current_usage=current_usage,
                delta=delta,
                resource_name=resource,
                operation=operation,
            )
        except QuotaExceededException:
            # S10: cada rechazo es observable, con los cuatro campos que un
            # operador necesita para explicarlo. El rechazo en sí queda igual:
            # la misma excepción llega al handler de 409.
            log.warning(
                "Quota rejected: tenant_id={tenant_id} resource={resource} limit={limit} usage={usage}",
                tenant_id=str(tenant_id),
                resource=resource,
                limit=quota.limit,
                usage=current_usage,
            )
            raise
