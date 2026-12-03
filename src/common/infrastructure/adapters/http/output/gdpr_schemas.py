"""Esquemas Pydantic para las respuestas de los endpoints de GDPR."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class GDPRUserProfileSchema(BaseModel):
    """Datos del perfil de usuario para la exportación GDPR (sin hash de contraseña)."""

    id: UUID
    name: str
    dni: str
    email: str
    role: str
    created_at: datetime


class GDPRExportResponse(BaseModel):
    """Respuesta completa de exportación de datos GDPR."""

    user_profile: GDPRUserProfileSchema | None = None
    buyers: list[dict] = []
    sales: list[dict] = []
    animals: list[dict] = []
    animal_protocols: list[dict] = []
    purchases: list[dict] = []
    animal_supplies: list[dict] = []
    schedule_events: list[dict] = []
    audit_log: list[dict] = []

    model_config = ConfigDict(from_attributes=True)
