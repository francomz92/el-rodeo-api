"""Use case para actualizar el perfil del usuario actual."""

from src.auth.domain.entities import UserEntity
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.auth.domain.value_objects.user_value_object import UserUpdateValueObject
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import ConflictError, NotFoundError


class UpdateUserProfileCase:
    """Actualiza el nombre y/o el email del usuario actual."""

    def __init__(self, uow: IUoW) -> None:
        self.uow = uow

    async def execute(
        self,
        current_user: UserEntity,
        name: str | None = None,
        email: str | None = None,
    ) -> UserEntity:
        """Actualiza el perfil del usuario actual.

        Valida la unicidad del email (excluyendo al propio usuario) antes de actualizar.

        Argumentos:
            current_user: El usuario autenticado.
            name: Nuevo nombre opcional.
            email: Nuevo email opcional.

        Devuelve:
            La UserEntity actualizada.

        Lanza:
            ConflictError: Si el email ya está tomado por otro usuario.
        """
        async with self.uow as uow:
            repo: IUserRepository = uow.get_repository(IUserRepository)

            if email and email != current_user.email:
                exists = await repo.exists_by_email_excluding_user(
                    email,
                    current_user.id,
                )
                if exists:
                    raise ConflictError(
                        "El email ya está en uso por otro usuario",
                    )

            update_data = UserUpdateValueObject()
            if name is not None:
                update_data.name = name
            if email is not None:
                update_data.email = email

            await repo.update_data(current_user.id, update_data)
            await uow.commit()

            # Devuelve el usuario actualizado desde el repository
            updated = await repo.get_by_id(current_user.id)
            if updated is None:
                msg = f"Usuario con ID '{current_user.id}' no encontrado después de actualizar"
                raise NotFoundError(msg)
            return updated
