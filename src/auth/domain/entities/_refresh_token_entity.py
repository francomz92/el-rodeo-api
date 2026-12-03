from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from src.common.utils.date_utils import get_current_datetime


@dataclass
class RefreshTokenEntity:
    id: UUID
    user_id: UUID
    token_hash: str
    family_id: UUID
    expires_at: datetime
    is_revoked: bool = False
    created_at: datetime = field(default_factory=get_current_datetime)

    def is_expired(self) -> bool:
        """Devuelve True si la hora actual ya superó la expiración del token."""
        return get_current_datetime() > self.expires_at

    def revoke(self) -> None:
        """Marca este token como revocado (por ejemplo, en una rotación o en un logout)."""
        self.is_revoked = True
