from typing import Protocol
from uuid import UUID

from src.common.application.ports.uow import IUoW


class ITrialProvisioner(Protocol):
    """Provisiona un trial de tenant dentro de la unit of work del llamador."""

    async def provision_trial(self, tenant_id: UUID, uow: IUoW) -> None:
        """Provisiona un trial usando los repository de la transacción activa."""
        ...
