"""Funciones de mapeo para UserRepository.

Se extrajeron de user_repository.py para reducir el tamaño del archivo (tarea 3.4 de
modularizacion-estructura).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import RowMapping

from src.auth.domain.entities import UserEntity
from src.auth.domain.entities._user_role import UserRole


def build_user(user_db: RowMapping) -> UserEntity:
    """Construye un UserEntity a partir de un RowMapping de SQLAlchemy."""
    return UserEntity(
        id=user_db["id"],
        name=user_db["name"],
        dni=user_db["dni"],
        email=user_db["email"],
        created_at=user_db["created_at"],
        role=UserRole(user_db["role"]) if user_db["role"] else UserRole.VIEWER,
        _hashed_password=user_db["password"],
        tenant_id=user_db.get("tenant_id"),
        is_active=user_db.get("is_active", True),
    )


def json_safe(value: object) -> object:
    """Convierte en cadenas los valores que no son serializables a JSON."""
    if isinstance(value, (UUID, datetime)):
        return str(value)
    return value
