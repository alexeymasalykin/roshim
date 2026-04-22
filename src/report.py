"""Excel report with Cyrillic headers, frozen header row, auto-width columns.

Formula-injection defense: every LLM-derived string is sent through _safe_cell.
"""
from __future__ import annotations

from pathlib import Path
from typing import IO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from src.models import Company, CompanyType, PipelineContext

_TYPE_RU = {
    CompanyType.MANUFACTURER: "Производитель",
    CompanyType.DISTRIBUTOR:  "Дистрибьютор",
    CompanyType.TRADER:       "Трейдер",
    CompanyType.IMPORTER:     "Импортёр",
    CompanyType.UNKNOWN:      "—",
}

_HEADERS = [
    "Название", "Тип", "Сайт", "ИНН", "Телефоны",
    "Email", "Город", "Адрес", "Confidence", "Обоснование", "Источники",
]

# Only guard genuine formula starters; + and - are common in phone numbers and
# negative numbers (legit user-facing content). LLM emitting `+SUM(...)` or
# `-CMD(...)` in our classifier output is improbable given structured JSON schema.
_FORMULA_TRIGGERS = ("=", "@", "\t", "\r")


def _safe_cell(v: str | None) -> str:
    """CSV/formula injection defense: prepend apostrophe so Excel treats
    the cell as text, not a formula. Only applies to genuine formula starters
    (=, @, \\t, \\r) to avoid visible apostrophes in phone numbers."""
    if not v:
        return ""
    return "'" + v if v[:1] in _FORMULA_TRIGGERS else v


def _auto_width(ws) -> None:
    """Manual auto-width — openpyxl's column_dimensions.auto_size doesn't work."""
    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=0)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 60)


def _build_workbook(companies: list[Company]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "Поставщики"

    ws.append(_HEADERS)
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="2F5496")
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill
    ws.freeze_panes = "A2"

    for c in companies:
        ws.append([
            _safe_cell(c.name),
            _TYPE_RU.get(c.type, "—"),             # enum value, safe
            _safe_cell(c.website),
            _safe_cell(c.inn or ""),
            _safe_cell(", ".join(c.phones)),
            _safe_cell(", ".join(c.emails)),
            _safe_cell(c.city or ""),
            _safe_cell(c.address or ""),
            f"{c.confidence:.2f}",                 # numeric format, safe
            _safe_cell(c.reasoning),
            _safe_cell(", ".join(c.source_urls)),
        ])
    _auto_width(ws)
    return wb


class ReportGenerator:
    """Writes .xlsx + debug.json side by side."""

    def write(self, companies: list[Company], ctx: PipelineContext, path: Path) -> None:
        wb = _build_workbook(companies)
        path.parent.mkdir(parents=True, exist_ok=True)
        wb.save(path)

        # Debug JSON sibling
        debug_path = path.parent / f"debug_{ctx.trace_id}.json"
        debug_path.write_text(
            ctx.model_dump_json(indent=2),
            encoding="utf-8",
        )

    def write_to(self, companies: list[Company], target: IO[bytes]) -> None:
        """Write workbook to a file-like target (for HTTP download, tests, etc.).
        Does NOT emit debug.json — caller decides where that goes."""
        _build_workbook(companies).save(target)
