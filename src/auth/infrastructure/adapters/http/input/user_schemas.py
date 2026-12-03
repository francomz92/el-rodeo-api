"""Esquemas Pydantic para la entrada HTTP del perfil de usuario."""

from pydantic import BaseModel, EmailStr, Field


class UpdateProfileSchema(BaseModel):
    """Cuerpo del request para PUT /users/me."""

    name: str | None = Field(None, max_length=50)
    email: EmailStr | None = None
