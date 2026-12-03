"""Use case para el soft delete de un usuario (desactivarlo y desvincularlo)."""

from uuid import UUID

from src.auth.domain.entities import UserEntity
from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.repositories.refresh_token_repository_port import IRefreshTokenRepository
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.auth.domain.value_objects.user_value_object import UserUpdateValueObject
from src.calendar.domain.repositories.gdpr_data_repository_port import ICalendarGDPRDataRepository
from src.cattle.domain.repositories.gdpr_data_repository_port import ICattleGDPRDataRepository
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import NotFoundError, NotPermissionError
from src.finance.domain.repositories.gdpr_data_repository_port import IFinanceGDPRDataRepository
from src.market.domain.repositories.gdpr_data_repository_port import IMarketGDPRDataRepository


class SoftDeleteUserCase:
    """Da de baja a un usuario: desvincula las referencias de negocio, elimina la
    asociación con el tenant, desactiva la cuenta y revoca los refresh tokens.

    Controles: no ser uno mismo, no ser el último OWNER, mismo tenant, rol ADMIN+.
    Las filas de negocio y el historial de auditoría se conservan; esto es una
    desvinculación y desactivación controlada, no un borrado de datos personales. Todas las escrituras
    comparten una única transacción de Unit of Work con un solo commit.
    """

    def __init__(self, uow: IUoW) -> None:
        self.uow = uow

    async def execute(
        self,
        current_user: UserEntity,
        target_user_id: UUID,
    ) -> None:
        """Desvincula y aplica soft delete a un usuario dentro de una única transacción.

        Establece ``users.tenant_id`` en NULL y ``users.is_active`` en False,
        anula las referencias de negocio ``user_id`` a través de los puertos
        GDPR del contexto (eliminando los vínculos de participante de calendar) y revoca todos
        los refresh tokens. Las filas de negocio y las entradas de auditoría se conservan.

        Argumentos:
            current_user: El usuario autenticado que realiza la acción.
            target_user_id: UUID del usuario a dar de baja.

        Lanza:
            NotPermissionError: Si se intenta desactivar a uno mismo.
            NotPermissionError: Si faltan permisos o hay cross-tenant.
            NotFoundError: Si el usuario objetivo no existe o tenant_id es None.
        """
        # Control de auto-desactivación
        if current_user.id == target_user_id:
            raise NotPermissionError("No puedes desactivarte a ti mismo")

        # Control de rol: debe ser ADMIN o superior
        if current_user.role.rank < UserRole.ADMIN.rank:
            raise NotPermissionError(
                "No tienes permisos suficientes para desactivar usuarios",
            )

        async with self.uow as uow:
            repo: IUserRepository = uow.get_repository(IUserRepository)

            target = await repo.get_by_id(target_user_id)
            if not target:
                raise NotFoundError("Usuario no encontrado")

            # Aislamiento cross-tenant
            if target.tenant_id != current_user.tenant_id:
                raise NotPermissionError(
                    "El usuario no pertenece a tu organización",
                )

            # No se puede desactivar al último OWNER
            if target.role == UserRole.OWNER:
                if current_user.tenant_id is None:
                    raise NotFoundError("Tenant no encontrado")
                # NOTA: condición de carrera — count_owners_by_tenant y la
                # desactivación real no son atómicas. En escenarios de alta concurrencia,
                # dos requests concurrentes podrían ver owner_count > 1 y
                # desactivar a los dos últimos owners de forma simultánea.
                # Futuro: usar un advisory lock o aislamiento SERIALIZABLE.
                owner_count = await repo.count_owners_by_tenant(
                    current_user.tenant_id,
                )
                if owner_count <= 1:
                    raise NotPermissionError(
                        "No puedes desactivar al único propietario del tenant",
                    )

            # Desvincula las filas de negocio a través de los puertos GDPR del contexto.
            # Las filas se conservan; solo se separan las referencias al usuario.
            await uow.get_repository(IMarketGDPRDataRepository).unlink_user_data(target_user_id)
            await uow.get_repository(ICattleGDPRDataRepository).unlink_user_data(target_user_id)
            await uow.get_repository(IFinanceGDPRDataRepository).unlink_user_data(target_user_id)
            await uow.get_repository(ICalendarGDPRDataRepository).unlink_user_data(target_user_id)

            # Revoca todos los refresh tokens del usuario dado de baja.
            await uow.get_repository(IRefreshTokenRepository).revoke_all_user_tokens(target_user_id)

            # Elimina la asociación con el tenant y desactiva la cuenta.
            await repo.update_data(
                target_user_id,
                UserUpdateValueObject(tenant_id=None, is_active=False),
            )
            await uow.commit()
