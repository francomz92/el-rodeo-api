"""Generación de report en XLSX mediante xlsxwriter, guiada por ReportSpec declarativos.

``render_xlsx()`` es agnóstico al tipo de report: replica el diseño del PDF — una
hoja con título y la línea de período, y luego cada sección como un bloque
titulado con encabezados y una fila por cada fila de la tabla.
"""

from __future__ import annotations

from io import BytesIO
from typing import ClassVar

import xlsxwriter

from src.common.utils.date_utils import get_current_datetime
from src.reports.application.dto.report_spec import (
    ReportSpec,
    TableSection,
    TotalsSection,
)

MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FILE_EXTENSION = "xlsx"


class XlsxExporter:
    """Genera documentos ReportSpec como libros de trabajo XLSX."""

    media_type: ClassVar[str] = MIME_TYPE
    file_extension: ClassVar[str] = FILE_EXTENSION

    def export(self, spec: ReportSpec) -> bytes:
        return render_xlsx(spec)


def render_xlsx(spec: ReportSpec) -> bytes:
    """Genera un ``ReportSpec`` como libro de trabajo XLSX.

    Args:
        spec: Diseño declarativo del report con valores preformateados.

    Returns:
        Libro de trabajo XLSX como bytes, listo para streaming.
    """
    buf = BytesIO()
    workbook = xlsxwriter.Workbook(buf, {"in_memory": True})
    sheet = workbook.add_worksheet()

    title_fmt = workbook.add_format({"bold": True, "font_size": 14})
    meta_fmt = workbook.add_format({"italic": True, "font_size": 10})
    section_fmt = workbook.add_format({"bold": True, "font_size": 11})
    header_fmt = workbook.add_format({"bold": True, "bg_color": "#E8F0FE", "border": 1})
    cell_fmt = workbook.add_format({"border": 1})

    row = 0
    sheet.write(row, 0, spec.title, title_fmt)
    row += 1
    if spec.period_text is not None:
        sheet.write(row, 0, spec.period_text, meta_fmt)
        row += 1
    generated_at = get_current_datetime().strftime("%Y-%m-%d %H:%M UTC")
    sheet.write(row, 0, f"Generado: {generated_at}", meta_fmt)
    row += 2

    for section in spec.sections:
        sheet.write(row, 0, section.title, section_fmt)
        row += 1

        if isinstance(section, TableSection):
            for col_idx, header in enumerate(section.headers):
                sheet.write(row, col_idx, header, header_fmt)
            row += 1

            if section.rows:
                for table_row in section.rows:
                    for col_idx, value in enumerate(table_row):
                        sheet.write(row, col_idx, value, cell_fmt)
                    row += 1
            else:
                sheet.write(row, 0, section.empty_message, meta_fmt)
                row += 1
        elif isinstance(section, TotalsSection):
            for label, value in section.rows:
                sheet.write(row, 0, label, header_fmt)
                sheet.write(row, 1, value, cell_fmt)
                row += 1
        row += 1  # línea en blanco entre secciones

    workbook.close()
    return buf.getvalue()
