from src.auth.domain.entities import UserEntity
from src.auth.domain.repositories.refresh_token_repository_port import (
    IRefreshTokenRepository,
)
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.auth.domain.services.authentication_services.change_password_service import ChangePasswordService
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import NotFoundError


class ChangePasswordCase:
    def __init__(
        self,
        uow: IUoW,
        change_password_service: ChangePasswordService,
    ) -> None:
        self.uow = uow
        self.change_password_service = change_password_service

    async def execute(
        self,
        user: UserEntity,
        password: str,
        new_password: str,
        confirmed_password: str,
    ) -> None:
        """Cambia la contraseña de un usuario y revoca todos sus refresh tokens.

        El usuario autenticado se resuelve en la dependencia de auth y
        se pasa directamente — no se requiere un parámetro token.

        Argumentos:
            user: La entidad del usuario autenticado.
            password: La contraseña actual del usuario.
            new_password: La nueva contraseña a establecer.
            confirmed_password: Confirmación de la nueva contraseña.

        Lanza:
            UnauthorizedError: Si la contraseña actual no es válida.
        """
        async with self.uow as uow:
            repository = uow.get_repository(IUserRepository)
            fresh_user = await repository.get_by_id(user.id)
            if not fresh_user:
                raise NotFoundError("Usuario no encontrado")
            await self.change_password_service.validate_passwords(fresh_user, password)
            await self.change_password_service.change_password(
                user=fresh_user,
                password=password,
                new_password=new_password,
                confirmed_password=confirmed_password,
                repository=repository,
            )

            # Revoca todos los refresh tokens por seguridad (fuerza un nuevo login)
            refresh_repo = uow.get_repository(IRefreshTokenRepository)
            await refresh_repo.revoke_all_user_tokens(user.id)
            await uow.commit()
