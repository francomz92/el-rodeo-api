"""Esquemas Pydantic para la salida HTTP de la gestión de roles."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class UserRoleResponseSchema(BaseModel):
    """Esquema de response para las operaciones de actualización de rol."""

    id: UUID
    name: str
    dni: str
    email: str
    role: str

    model_config = ConfigDict(from_attributes=True)
