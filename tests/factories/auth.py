"""Factory helpers for auth domain objects (User)."""

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from faker import Faker

from src.auth.domain.entities import UserEntity
from src.auth.domain.entities._user_role import UserRole

_faker = Faker()


def make_user_entity(**overrides: Any) -> UserEntity:
    """Build a UserEntity with realistic defaults."""
    defaults = dict(
        id=uuid4(),
        tenant_id=uuid4(),
        name=_faker.name(),
        dni=_faker.unique.numerify(text="########"),
        email=_faker.unique.email(),
        created_at=datetime.now(tz=timezone.utc),
        role=UserRole.VIEWER,
        _hashed_password=_faker.sha256(),
    )
    defaults.update(overrides)
    return UserEntity(**defaults)
