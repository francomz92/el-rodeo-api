"""Esquemas Pydantic para los parámetros de consulta de report."""

from datetime import date, timedelta
from enum import Enum

from pydantic import BaseModel, field_validator, model_validator


class ReportExportFormat(str, Enum):
    """Formatos de descarga para los endpoint de exportación de report."""

    PDF = "pdf"
    XLSX = "xlsx"


class SalesSummaryQuery(BaseModel):
    """Parámetros de consulta para el report de resumen de ventas.

    Requiere un rango de fechas con una extensión máxima de 365 días.
    """

    from_date: date
    to_date: date

    @field_validator("to_date")
    @classmethod
    def validate_range(cls, v: date, info) -> date:
        from_val = info.data.get("from_date")
        if from_val is not None and (v - from_val) > timedelta(days=365):
            raise ValueError("El rango de fechas no puede superar los 365 días")
        return v

    @model_validator(mode="after")
    def _validate_date_order(self) -> "SalesSummaryQuery":
        if self.from_date > self.to_date:
            raise ValueError("from_date debe ser anterior o igual a to_date")
        return self
