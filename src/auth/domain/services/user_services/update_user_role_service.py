"""Servicio de dominio para validar las operaciones de actualización de rol.

Lógica de negocio pura, sin dependencias de I/O. Valida:
- Solo OWNER puede cambiar roles
- Sin autoescalada (un usuario no puede cambiar su propio rol)
- Protección del último OWNER (no se puede degradar al último OWNER)
"""

from src.auth.domain.entities._user_entity import UserEntity
from src.auth.domain.entities._user_role import UserRole
from src.common.domain.exceptions import NotPermissionError


class UpdateUserRoleService:
    """Valida las reglas de negocio del cambio de rol.

    Todos los métodos de validación son async por consistencia con el patrón de
    servicios, pero no realizan I/O: son lógica de dominio pura.
    """

    async def can_update_role(
        self,
        actor: UserEntity,
        target: UserEntity,
        new_role: UserRole,
        owners_in_tenant: int,
    ) -> bool:
        """Valida que las reglas de negocio permitan el cambio de rol.

        Argumentos:
            actor: El usuario que realiza el cambio de rol.
            target: El usuario cuyo rol se está cambiando.
            new_role: El nuevo rol deseado para el usuario objetivo.
            owners_in_tenant: Cantidad actual de OWNER en el tenant del actor.

        Devuelve:
            True si el cambio de rol está permitido.

        Lanza:
            NotPermissionError: Si alguna regla de negocio impide el cambio.
        """
        # Regla 1: solo OWNER puede cambiar roles
        if actor.role.rank < UserRole.OWNER.rank:
            raise NotPermissionError(
                "Solo los propietarios pueden cambiar roles",
            )

        # Regla 2: sin autoescalada (un usuario no puede cambiar su propio rol)
        if actor.id == target.id:
            raise NotPermissionError(
                "No puedes modificar tu propio rol",
            )

        # Regla 3: protección del último OWNER
        # Al degradar a un OWNER, se verifica que quede al menos otro OWNER
        if target.role == UserRole.OWNER and new_role != UserRole.OWNER:
            if owners_in_tenant <= 1:
                raise NotPermissionError(
                    "Debe haber al menos un propietario en el tenant",
                )

        # Regla 4: SUPER_ADMIN no puede asignarse mediante este servicio
        if new_role == UserRole.SUPER_ADMIN:
            raise NotPermissionError(
                "El rol SUPER_ADMIN no puede asignarse a través de este servicio",
            )

        # Todas las reglas se cumplen: el cambio está permitido
        return True
