"""Puerto de repository para las lecturas GDPR de desvinculación y exportación de datos de Calendar."""

from __future__ import annotations

from abc import abstractmethod
from uuid import UUID

from src.common.domain.repository import IRepository


class ICalendarGDPRDataRepository(IRepository):
    """Acceso a datos GDPR de Calendar.

    Las implementaciones operan dentro del límite transaccional de la Unit of Work
    del llamador y nunca hacen commit.
    """

    @abstractmethod
    async def unlink_user_data(self, user_id: UUID) -> None:
        """Desvincula al usuario de las filas de negocio de Calendar.

        Establece ``CalendarEvent.user_id`` en NULL en las filas que coinciden y
        elimina las filas de ``CalendarEventParticipant`` del usuario (su
        ``user_id`` es una columna no nula de la clave primaria compuesta y no se
        puede anular).
        """
        raise NotImplementedError

    @abstractmethod
    async def fetch_schedule_events(self, user_id: UUID) -> list[dict]:
        """Devuelve los mapeos de todas las columnas de las filas de ``CalendarEvent`` del usuario.

        Los vínculos de participante nunca se exportan.
        """
        raise NotImplementedError
