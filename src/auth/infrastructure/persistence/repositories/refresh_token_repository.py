from uuid import UUID

from sqlalchemy import RowMapping, func, insert, select, update

from src.auth.domain.entities import RefreshTokenEntity
from src.auth.domain.repositories.refresh_token_repository_port import (
    IRefreshTokenRepository,
)
from src.auth.infrastructure.persistence.models import RefreshToken
from src.common.infrastructure.persistence.repositories._auditable_mixin import (
    AuditableRepositoryMixin,
)
from src.common.infrastructure.persistence.repositories.tenant_aware_repository import (
    TenantAwareRepository,
)
from src.common.utils.date_utils import get_current_datetime


class RefreshTokenRepository(IRefreshTokenRepository, TenantAwareRepository, AuditableRepositoryMixin):
    # Requerido por el ABC TenantAwareRepository. Este repository nunca llama a _filter_tenant:
    # la capa de identidad deliberadamente no está acotada por tenant (login/register buscan usuarios
    # entre tenants antes de que exista cualquier contexto de tenant)..
    @property
    def _model(self) -> type:
        return RefreshToken

    async def save(self, token: RefreshTokenEntity) -> None:
        """Persiste un nuevo refresh token."""
        stmt = insert(RefreshToken).values(
            id=token.id,
            user_id=token.user_id,
            token_hash=token.token_hash,
            family_id=token.family_id,
            expires_at=token.expires_at,
            created_at=token.created_at,
        )
        await self.db.execute(stmt)
        self._audit_create(
            "refresh_token",
            token.id,
            {
                "user_id": str(token.user_id),
                "family_id": str(token.family_id),
            },
        )

    async def find_by_id(self, token_id: UUID) -> RefreshTokenEntity | None:
        """Busca un token por su clave primaria."""
        stmt = select(
            RefreshToken.id,
            RefreshToken.user_id,
            RefreshToken.token_hash,
            RefreshToken.family_id,
            RefreshToken.expires_at,
            RefreshToken.revoked_at,
            RefreshToken.created_at,
        ).where(RefreshToken.id == token_id)
        result = await self.db.execute(stmt)
        row = result.mappings().one_or_none()
        return self._build_entity(row) if row else None

    async def find_by_token_hash(self, token_hash: str) -> RefreshTokenEntity | None:
        """Busca un token por su hash bcrypt."""
        stmt = select(
            RefreshToken.id,
            RefreshToken.user_id,
            RefreshToken.token_hash,
            RefreshToken.family_id,
            RefreshToken.expires_at,
            RefreshToken.revoked_at,
            RefreshToken.created_at,
        ).where(RefreshToken.token_hash == token_hash)
        result = await self.db.execute(stmt)
        row = result.mappings().one_or_none()
        return self._build_entity(row) if row else None

    async def find_by_family(self, family_id: UUID) -> list[RefreshTokenEntity]:
        """Devuelve todos los tokens de una familia (activos y revocados)."""
        stmt = select(
            RefreshToken.id,
            RefreshToken.user_id,
            RefreshToken.token_hash,
            RefreshToken.family_id,
            RefreshToken.expires_at,
            RefreshToken.revoked_at,
            RefreshToken.created_at,
        ).where(RefreshToken.family_id == family_id)
        result = await self.db.execute(stmt)
        rows = result.mappings().all()
        return [self._build_entity(row) for row in rows]

    async def revoke_token(self, token: RefreshTokenEntity) -> None:
        """Revoca un único token estableciendo su marca de tiempo revoked_at."""

        # Captura los valores anteriores antes de la actualización
        old_values = vars(token)
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.id == token.id)
            .values(
                revoked_at=get_current_datetime(),
                updated_at=func.now(),
            )
        )
        await self.db.execute(stmt)
        self._audit_update("refresh_token", token.id, old_values, {"revoked_at": "now"})

    async def revoke_family(self, family_id: UUID) -> None:
        """Revoca todos los tokens de una familia (escenario de detección de reutilización)."""
        # Captura los valores anteriores antes de la actualización
        old_rows = await self.db.execute(
            select(RefreshToken.__table__)
            .where(
                RefreshToken.family_id == family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .with_for_update()
        )
        old_tokens = old_rows.mappings().all()
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id)
            .where(RefreshToken.revoked_at.is_(None))
            .values(
                revoked_at=get_current_datetime(),
                updated_at=func.now(),
            )
        )
        await self.db.execute(stmt)
        for t in old_tokens:
            self._audit_update(
                "refresh_token",
                t["id"],
                dict(t),
                {"revoked_at": "now"},
            )

    async def revoke_all_user_tokens(self, user_id: UUID) -> None:
        """Revoca todos los refresh tokens activos de un usuario."""
        # Captura los valores anteriores antes de la actualización
        old_rows = await self.db.execute(
            select(RefreshToken.__table__)
            .where(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .with_for_update()
        )
        old_tokens = old_rows.mappings().all()
        stmt = (
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id)
            .where(RefreshToken.revoked_at.is_(None))
            .values(
                revoked_at=get_current_datetime(),
                updated_at=func.now(),
            )
        )
        await self.db.execute(stmt)
        for t in old_tokens:
            self._audit_update(
                "refresh_token",
                t["id"],
                dict(t),
                {"revoked_at": "now"},
            )

    @staticmethod
    def _build_entity(row: RowMapping) -> RefreshTokenEntity:
        """Convierte una fila de la DB en una entidad de dominio.

        La base de datos usa revoked_at (datetime | None), mientras que el dominio
        usa is_revoked (bool). Un revoked_at distinto de NULL significa revocado.
        """
        return RefreshTokenEntity(
            id=row["id"],
            user_id=row["user_id"],
            token_hash=row["token_hash"],
            family_id=row["family_id"],
            expires_at=row["expires_at"],
            is_revoked=row["revoked_at"] is not None,
            created_at=row["created_at"],
        )
