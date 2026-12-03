from __future__ import annotations

from typing import ClassVar, Protocol

from src.reports.application.dto.report_spec import ReportSpec


class IReportExporter(Protocol):
    """Exporta una especificación declarativa de report a un formato de bytes descargable.

    Las implementaciones declaran sus metadatos de transporte (``media_type`` y
    ``file_extension``) como atributos de clase para que los routers puedan armar
    la response sin conocer los formatos concretos.
    """

    media_type: ClassVar[str]
    file_extension: ClassVar[str]

    def export(self, spec: ReportSpec) -> bytes:
        """Genera una especificación declarativa de report como bytes de documento."""
        ...
