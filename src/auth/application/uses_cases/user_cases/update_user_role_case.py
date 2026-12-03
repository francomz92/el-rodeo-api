"""Use case para actualizar el rol de un usuario.

Orquesta:
1. La carga del usuario objetivo mediante el repository
2. La verificación de aislamiento cross-tenant
3. La validación de reglas de negocio mediante UpdateUserRoleService
4. La persistencia del cambio de rol
5. El retorno del usuario actualizado
"""

from uuid import UUID

from src.auth.domain.entities import UserEntity
from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.auth.domain.services.user_services.update_user_role_service import UpdateUserRoleService
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import NotFoundError, NotPermissionError


class UpdateUserRoleCase:
    """Actualiza el rol de un usuario con validación completa.

    Valida:
    - El actor tiene rol OWNER
    - El actor no cambia su propio rol (prevención de auto-escalada)
    - Protección del último OWNER (no se puede degradar al último OWNER de un tenant)
    - Aislamiento cross-tenant (actor y objetivo deben estar en el mismo tenant)
    """

    def __init__(
        self,
        uow: IUoW,
        update_user_role_service: UpdateUserRoleService,
    ) -> None:
        self.uow = uow
        self.service = update_user_role_service

    async def execute(
        self,
        actor: UserEntity,
        target_user_id: UUID,
        new_role: UserRole,
    ) -> UserEntity:
        """Ejecuta la actualización de rol.

        Argumentos:
            actor: El usuario que realiza el cambio de rol (debe ser OWNER).
            target_user_id: UUID del usuario cuyo rol se está cambiando.
            new_role: El rol a asignar al usuario objetivo.

        Devuelve:
            La UserEntity actualizada con el nuevo rol.

        Lanza:
            NotFoundError: Si el usuario objetivo no existe.
            NotPermissionError: Si alguna regla de negocio impide el cambio.
        """
        async with self.uow as uow:
            repo = uow.get_repository(IUserRepository)

            target = await repo.get_by_id(target_user_id)
            if not target:
                raise NotFoundError(
                    f"Usuario con ID '{target_user_id}' no encontrado",
                )

            # Aislamiento cross-tenant: actor y objetivo deben estar en el mismo tenant
            if not actor.tenant_id or not target.tenant_id:
                raise NotPermissionError(
                    "No tienes permisos para modificar usuarios de otro tenant",
                )
            if target.tenant_id != actor.tenant_id:
                raise NotPermissionError(
                    "No tienes permisos para modificar usuarios de otro tenant",
                )

            # Cuenta los owners para la verificación de protección del último OWNER
            if actor.tenant_id is None:
                raise NotFoundError("Tenant no encontrado")
            owners_count = await repo.count_owners_by_tenant(actor.tenant_id)

            # Valida las reglas de negocio mediante el domain service
            await self.service.can_update_role(
                actor=actor,
                target=target,
                new_role=new_role,
                owners_in_tenant=owners_count,
            )

            # Persiste el cambio de rol
            await repo.update_role(target_user_id, new_role)
            await uow.commit()

            # Devuelve el usuario actualizado
            updated = await repo.get_by_id(target_user_id)
            if updated is None:
                msg = f"Usuario con ID '{target_user_id}' no encontrado después de actualizar"
                raise NotFoundError(msg)

            return updated
