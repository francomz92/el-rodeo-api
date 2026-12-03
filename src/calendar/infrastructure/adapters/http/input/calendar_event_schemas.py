from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from src.calendar.domain.constants.calendar_event import CalendarEventType
from src.common.domain.exceptions import BusinessValidationError
from src.common.utils.date_utils import get_current_datetime


class CalendarEventsQueryParams(BaseModel):
    title: str | None = Field(None, max_length=50, description="Título del evento.")
    start: datetime = Field(..., description="Fecha de inicio del evento.")
    end: datetime = Field(..., description="Fecha de fin del evento.")
    order_by: str = Field("start", description="Campo de ordenamiento.")
    type: CalendarEventType | None = Field(None, description="Tipo de evento.")
    participants: list[UUID] | None = Field(None, description="Participantes del evento.")
    pending: bool | None = Field(None, description="Estado del evento.")


class CalendarEventCreationSchema(BaseModel):
    title: str = Field(..., max_length=50, description="Título del evento.")
    description: str = Field(..., max_length=255, description="Descripción del evento.")
    start: datetime = Field(..., description="Fecha de inicio del evento.")
    end: datetime = Field(..., description="Fecha de fin del evento.")
    type: CalendarEventType = Field(..., description="Tipo de evento.")
    participants: list[UUID] = Field(..., description="Participantes del evento.")

    @model_validator(mode="after")
    def validate_event_date(self) -> Self:
        # valildación: inicio de evento no puede ser menor a este instante
        if self.start < get_current_datetime():
            raise BusinessValidationError(
                message="La fecha de inicio no es válida",
                details=[
                    {
                        "field": "start",
                        "message": "La fecha de inicio no puede ser anterior a ahora",
                    }
                ],
            )
        # validación: fin de evento no puede ser menor al inicio
        if self.end < self.start:
            raise BusinessValidationError(
                message="La fecha de fin no es válida",
                details=[
                    {
                        "field": "end",
                        "message": "La fecha de fin no puede ser anterior a la fecha de inicio",
                    }
                ],
            )
        # valicadión: el evento debe tener al menos un participante
        if not self.participants:
            raise BusinessValidationError(
                message="La lista de participantes no puede estar vacía",
                details=[
                    {
                        "field": "participants",
                        "message": "El evento debe tener al menos un participante",
                    }
                ],
            )
        return self


class CalendarEventUpdateSchema(BaseModel):
    title: str = Field(..., max_length=50, description="Título del evento.")
    description: str = Field(..., max_length=255, description="Descripción del evento.")
    start: datetime = Field(..., description="Fecha de inicio del evento.")
    end: datetime = Field(..., description="Fecha de fin del evento.")
    type: CalendarEventType = Field(..., description="Tipo de evento.")
    participants: list[UUID] = Field(..., description="Participantes del evento.")

    @model_validator(mode="after")
    def validate_dates(self) -> Self:
        # valildación: inicio de evento no puede ser menor a este instante
        if self.start < get_current_datetime():
            raise BusinessValidationError(
                message="El inicio del evento no es válido",
                details=[
                    {
                        "field": "start",
                        "message": "El inicio del evento no puede ser anterior a ahora",
                    }
                ],
            )
        # validación: fin de evento no puede ser menor al inicio
        if self.end <= self.start:
            raise BusinessValidationError(
                message="El final del evento no es válido",
                details=[
                    {
                        "field": "end",
                        "message": "El final del evento no puede ser anterior o igual al inicio",
                    }
                ],
            )
        # valicadión: el evento debe tener al menos un participante
        if not self.participants:
            raise BusinessValidationError(
                message="La lista de participantes no puede estar vacía",
                details=[
                    {
                        "field": "participants",
                        "message": "El evento debe tener al menos un participante",
                    }
                ],
            )
        return self
