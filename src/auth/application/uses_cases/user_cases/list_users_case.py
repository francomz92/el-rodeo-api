"""Use case para listar usuarios con acceso de nivel admin."""

from src.auth.domain.entities import UserEntity
from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.common.application.pagination.cursor import encode_cursor
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import NotFoundError, NotPermissionError


class ListUsersCase:
    """Lista los usuarios del tenant actual. Requiere rol ADMIN o superior."""

    def __init__(self, uow: IUoW) -> None:
        self.uow = uow

    async def execute(
        self,
        current_user: UserEntity,
        page: int = 1,
        per_page: int = 20,
        search: str | None = None,
        role: UserRole | None = None,
        cursor: str | None = None,
    ) -> tuple[list[UserEntity], int, str | None]:
        """Lista los usuarios del tenant del usuario actual.

        Argumentos:
            current_user: El usuario autenticado (debe ser ADMIN/OWNER).
            page: Número de página (base 1, se ignora cuando se proporciona cursor).
            per_page: Elementos por página.
            search: Cadena de búsqueda opcional (coincide con nombre o email).
            role: Filtro de rol opcional.
            cursor: Token de cursor opcional para la paginación por cursor.

        Devuelve:
            Tupla de (lista de UserEntity, conteo total, next_cursor).

        Lanza:
            NotPermissionError: Si el rol del usuario actual es inferior a ADMIN.
        """
        if current_user.role.rank < UserRole.ADMIN.rank:
            raise NotPermissionError(
                "No tienes permisos suficientes para listar usuarios",
            )

        async with self.uow as uow:
            repo: IUserRepository = uow.get_repository(IUserRepository)
            if current_user.tenant_id is None:
                raise NotFoundError("Tenant no encontrado")
            items, total, has_next = await repo.list(
                tenant_id=current_user.tenant_id,
                page=page,
                per_page=per_page,
                search=search,
                role=role,
                cursor=cursor,
            )

        next_cursor: str | None = None
        if cursor is not None and has_next and items:
            last = items[-1]
            next_cursor = encode_cursor(str(last.id), sort_value=last.created_at.isoformat())

        return items, total, next_cursor
