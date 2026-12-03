"""Implementación SQLAlchemy de IAuditLogQueryRepository."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.application.ports.audit_log_query_port import IAuditLogQueryRepository
from src.common.infrastructure.persistence.models import AuditLog


class AuditLogQueryRepository(IAuditLogQueryRepository):
    """Lecturas del log de auditoría propias de common para la exportación GDPR.

    Acotado al usuario y agnóstico al tenant: las consultas GDPR actuales
    filtran solo por ``user_id``. Se ejecuta dentro de la transacción del Unit
    of Work de quien invoca y nunca hace commit.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.db = session

    async def fetch_audit_log(self, user_id: UUID) -> list[dict]:
        rows = await self.db.execute(
            select(AuditLog.__table__).where(AuditLog.user_id == user_id).order_by(AuditLog.created_at.desc()).limit(100)
        )
        return [dict(row) for row in rows.mappings().all()]
