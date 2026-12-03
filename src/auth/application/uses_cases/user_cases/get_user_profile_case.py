"""Use case para obtener el perfil del usuario actual."""

from src.auth.domain.entities import UserEntity


class GetUserProfileCase:
    """Devuelve el usuario autenticado actual tal como está."""

    async def execute(self, current_user: UserEntity) -> UserEntity:
        """Devuelve el usuario actual sin cambios."""
        return current_user
