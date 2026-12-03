"""Inyección de dependencias para la aplicación de quotas de billing.

Construye ``CheckQuotaCase`` con la unidad de trabajo compartida del request y un
resolver de contadores de uso por recurso (odd/tasks/pro-feature-gate.md S5/S7).
Cada contador se ata a la sesión del request que ya mantiene el UoW, así que el
caso nunca abre (ni libera) una segunda unidad de trabajo.

``require_quota`` es el punto de entrada de la aplicación de
``odd/tasks/quota-enforcement.md`` (T4/S8): comparte el UoW del request en lugar
de tener uno propio, y el mutex que serializa el conteo con el insert del
llamador (S6) es un lock advisory de *transacción* de PostgreSQL tomado sobre esa
misma sesión, así que la base de datos lo libera cuando la transacción del request
hace commit o rollback.

T6/S9 agrega la operación al mismo guard: cada ``require_quota`` montado declara si
su endpoint aumenta, mantiene o reduce el uso contado, de modo que la
clasificación vive en la ruta (el inventario en
``tests/unit/billing/infrastructure/presentation/test_quota_write_inventory.py``
la lee desde allí) en lugar de en un documento que nadie vuelve a leer.
"""

import hashlib
from typing import Annotated
from uuid import UUID

from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.infrastructure.adapters.user_usage_counter import UserUsageCounter
from src.auth.infrastructure.presentation.dependencies.auth_dependencies import (
    GetCurrentUser,
)
from src.billing.application.ports.resource_usage_counter import (
    IResourceUsageCounter,
    ResourceUsageCounterResolver,
)
from src.billing.application.uses_cases.quota_cases.check_quota_case import (
    CheckQuotaCase,
)
from src.billing.application.uses_cases.quota_cases.quota_usage_lock import (
    IQuotaUsageLock,
)
from src.billing.domain.exceptions import PlanRequiredError
from src.billing.domain.services.quota_policy import QuotaOperation
from src.cattle.infrastructure.adapters.animal_usage_counter import AnimalUsageCounter
from src.common.infrastructure.presentation.dependencies.uow import GetUnitOfWork


class PostgresQuotaUsageLock:
    """Lock advisory de transacción con clave ``(tenant, resource)`` (S6).

    ``pg_advisory_xact_lock`` lo mantiene la transacción actual y PostgreSQL lo
    libera al hacer commit o rollback, así que el llamador no tiene un paso de
    liberación y un request que falla nunca puede dejar el mutex colgado. La sesión
    es la que ya está abierta para el request: el lock, la query del contador y el
    insert corren sobre la misma transacción.

    La espera está acotada a propósito. ``pg_advisory_xact_lock`` bloquea para
    siempre por defecto, así que un request que se traba mientras tiene el mutex
    (una llamada lenta a un tercero dentro de la transacción, una conexión perdida
    que el cliente mantiene abierta) dejaría esperando a toda otra escritura del
    mismo ``(tenant, resource)`` hasta que el cliente HTTP se rindiera, convirtiendo
    un request lento en una caída del camino de escritura del tenant. Antes de
    tomar el lock, la misma transacción fija un ``lock_timeout`` local de
    ``LOCK_TIMEOUT_MS``: pasado ese límite PostgreSQL aborta la espera con ``55P03``
    y el request falla cerrado (un error de base de datos, nunca un permiso
    silencioso), de modo que el radio de impacto de un holder trabado es una espera
    acotada en lugar de una cola sin límite.
    """

    #: Cuánto puede esperar un request el mutex antes de que PostgreSQL lo aborte.
    #: Cinco segundos está muy por encima del tiempo que lleva un chequeo sano (un
    #: count indexado más el insert) y muy por debajo de cualquier timeout de
    #: cliente o proxy.
    LOCK_TIMEOUT_MS = 5_000

    #: ``set_config(..., true)`` es la forma con bind-parameter de ``SET LOCAL``:
    #: el valor vive y muere con la transacción del request, así que una conexión
    #: del pool nunca lo arrastra al siguiente request.
    LOCK_TIMEOUT_STATEMENT = "SELECT set_config('lock_timeout', CAST(:lock_timeout AS text), true)"
    LOCK_STATEMENT = "SELECT pg_advisory_xact_lock(CAST(:lock_key AS bigint))"

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def acquire(self, tenant_id: UUID, resource: str) -> None:
        await self.db.execute(
            text(self.LOCK_TIMEOUT_STATEMENT),
            {"lock_timeout": f"{self.LOCK_TIMEOUT_MS}ms"},
        )
        await self.db.execute(
            text(self.LOCK_STATEMENT),
            {"lock_key": advisory_lock_key(tenant_id, resource)},
        )


def advisory_lock_key(tenant_id: UUID, resource: str) -> int:
    """Deriva la clave con signo de 64 bits del lock advisory de un par ``(tenant, resource)``.

    La clave debe ser idéntica entre procesos y reinicios, así que es un digest
    estable del par en lugar de ``hash()``.
    """
    digest = hashlib.sha256(f"quota:{tenant_id}:{resource}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def _build_usage_counter_resolver(uow: GetUnitOfWork) -> ResourceUsageCounterResolver:
    """Ata un contador por recurso a la sesión compartida del request."""
    counters: list[IResourceUsageCounter] = [
        AnimalUsageCounter(uow.db),
        UserUsageCounter(uow.db),
    ]
    by_resource = {counter.resource: counter for counter in counters}
    return by_resource.get


def _build_usage_lock(uow: GetUnitOfWork) -> IQuotaUsageLock:
    """Ata el mutex de quota a la transacción compartida del request (S6)."""
    return PostgresQuotaUsageLock(uow.db)


def _get_check_quota_case(uow: GetUnitOfWork) -> CheckQuotaCase:
    return CheckQuotaCase(
        uow=uow,
        usage_counter_resolver=_build_usage_counter_resolver(uow),
        usage_lock=_build_usage_lock(uow),
    )


GetCheckQuotaCase = Annotated[CheckQuotaCase, Depends(_get_check_quota_case)]


def require_quota(resource: str, operation: QuotaOperation = QuotaOperation.GROW):
    """Crea un guard de FastAPI Depends que aplica la quota del plan de ``resource``.

    Uso (después de ``require_role`` y ``require_feature``, según S8):

        @router.post(
            "/animals",
            dependencies=[
                require_role(UserRole.EDITOR),
                require_feature("cattle.write"),
                require_quota("animals", QuotaOperation.GROW),
            ],
        )
        async def register_animal(...): ...

    El guard comparte la unidad de trabajo del request (S8): nunca entra en
    ``async with uow`` ni la libera, porque el use case del endpoint hace commit de
    esa misma transacción, que es también lo que libera el mutex tomado alrededor
    del conteo (S6).

    ``operation`` es la clasificación S9 del endpoint. ``GROW`` (el valor por
    defecto y la única regla que existía antes de T6) rechaza una escritura que
    superaría el límite; ``NEUTRAL`` la rechaza solo cuando el uso ya está por
    encima del límite; ``SHRINK`` siempre se permite, así que su guard nunca
    verifica nada y existe para clasificar el endpoint (S2).

    Lanza PlanRequiredError (HTTP 403, ``plan_required_error``) cuando el tenant es
    desconocido o no tiene un plan resoluble (S5), y QuotaExceededException
    (HTTP 409, ``quota_exceeded_error``) cuando el request no entra en la quota del
    plan (S3).
    """

    async def _quota_checker(current_user: GetCurrentUser, uow: GetUnitOfWork) -> None:
        # S2: una operación que reduce el uso siempre se permite, así que tampoco
        # debe depender de un plan resoluble: un tenant por encima del límite tiene
        # que poder vender un animal o desactivar un usuario para volver a estar
        # dentro.
        if operation is QuotaOperation.SHRINK:
            return

        tenant_id = current_user.tenant_id
        if tenant_id is None:
            raise PlanRequiredError(resource)
        await _get_check_quota_case(uow).execute(
            tenant_id=tenant_id,
            resource=resource,
            operation=operation,
        )

    # Solo hooks de introspección: permiten a los tests y a las herramientas leer
    # qué recurso y qué operación aplica una dependencia montada. FastAPI ignora
    # los atributos extra de un callable, así que el camino del request no cambia.
    _quota_checker.resource = resource  # type: ignore[attr-defined]
    _quota_checker.operation = operation  # type: ignore[attr-defined]

    return Depends(_quota_checker)


__all__ = ["GetCheckQuotaCase", "PostgresQuotaUsageLock", "advisory_lock_key", "require_quota"]
