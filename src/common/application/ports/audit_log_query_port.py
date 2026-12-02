"""Puerto de repository para las lecturas de exportación del registro de auditoría propio de common."""

from __future__ import annotations

from abc import abstractmethod
from uuid import UUID

from src.common.domain.repository import IRepository


class IAuditLogQueryRepository(IRepository):
    """Acceso de lectura al registro de auditoría para la exportación GDPR.

    Las implementaciones operan dentro del límite transaccional de la Unit of
    Work del llamador y nunca hacen commit.
    """

    @abstractmethod
    async def fetch_audit_log(self, user_id: UUID) -> list[dict]:
        """Devuelve los mapeos de ``AuditLog`` con todas las columnas para el usuario.

        Primero las entradas más nuevas, limitado a las 100 filas más recientes.
        """
        raise NotImplementedError
