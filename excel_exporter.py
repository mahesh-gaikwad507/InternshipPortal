"""Excel workbook generation, appending, formatting, and duplicate-safe syncing."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from config import settings
from schemas import InternshipRecord
from utils import MISSING_DISPLAY, format_display_value, get_logger

logger = get_logger(__name__)

SHEET_NAME = "Internship Records"
RECORD_ID_COL_HEADER = "_Record_ID"


def _parse_iso_date(value: str | None) -> date | str:
    """Convert YYYY-MM-DD strings into Excel date objects, else 'Not Specified'."""
    if not value or not value.strip():
        return MISSING_DISPLAY
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        return value.strip()


def _record_to_row_values(record: InternshipRecord) -> list[Any]:
    """Map an approved InternshipRecord into the 14 required Excel columns."""
    data = record.extracted_data
    phone_text = format_display_value(data.mobile_number)
    return [
        format_display_value(data.student_name),
        format_display_value(data.company_name),
        _parse_iso_date(data.start_date),
        _parse_iso_date(data.end_date),
        format_display_value(data.stipend),
        format_display_value(data.internship_mode),
        format_display_value(data.domain),
        format_display_value(data.skills.explicit),
        format_display_value(data.skills.inferred),
        phone_text,
        format_display_value(data.email_id),
        format_display_value(record.source_document),
        _parse_iso_date(record.processing_date),
        format_display_value(record.review_status),
    ]


def _row_signature(values: list[Any]) -> tuple[str, ...]:
    """Build normalized deduplication signature for a workbook row."""
    # Indices: 0=Student Name, 1=Company, 2=Start Date, 10=Email, 11=Source Document
    def _norm(v: Any) -> str:
        if isinstance(v, (date, datetime)):
            return v.strftime("%Y-%m-%d")
        return str(v or "").strip().lower()

    return (
        _norm(values[0]),
        _norm(values[1]),
        _norm(values[2]),
        _norm(values[10]),
        _norm(values[11]),
    )


def _style_workbook(ws: openpyxl.worksheet.worksheet.Worksheet) -> None:
    """Apply readable header styling, filters, frozen pane, wrapping, and column widths."""
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="111827")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    thin_border_side = Side(style="thin", color="D1D5DB")
    cell_border = Border(
        left=thin_border_side,
        right=thin_border_side,
        top=thin_border_side,
        bottom=thin_border_side,
    )

    num_cols = len(settings.excel_columns)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(num_cols)}{max(ws.max_row, 1)}"

    for col_idx in range(1, num_cols + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
    ws.row_dimensions[1].height = 28

    date_cols = {3, 4, 13}  # Start Date, End Date, Processing Date
    phone_col = 10  # Student Mobile Number
    wrap_cols = {8, 9, 12}  # Explicit Skills, Inferred Skills, Source Document

    for row_idx in range(2, ws.max_row + 1):
        row_fill = zebra_fill if row_idx % 2 == 1 else white_fill
        max_lines = 1
        for col_idx in range(1, num_cols + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = body_font
            cell.fill = row_fill
            cell.border = cell_border

            if col_idx in date_cols and isinstance(cell.value, (date, datetime)):
                cell.number_format = "yyyy-mm-dd"
                cell.alignment = Alignment(horizontal="center", vertical="top")
            elif col_idx == phone_col:
                cell.value = str(cell.value) if cell.value is not None else MISSING_DISPLAY
                cell.data_type = "s"
                cell.number_format = "@"
                cell.alignment = Alignment(horizontal="left", vertical="top")
            elif col_idx in wrap_cols:
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                text_val = str(cell.value or "")
                estimated_lines = max(1, (len(text_val) // 32) + 1)
                max_lines = max(max_lines, estimated_lines)
            else:
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

        ws.row_dimensions[row_idx].height = max(20, min(max_lines * 15, 90))

    # Auto-adjust column widths cleanly
    fixed_caps = {
        8: 36,  # Explicit Skills
        9: 36,  # Inferred Skills
        12: 28,  # Source Document
    }
    for col_idx in range(1, num_cols + 1):
        col_letter = get_column_letter(col_idx)
        max_len = len(str(ws.cell(row=1, column=col_idx).value or ""))
        for row_idx in range(2, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if isinstance(val, (date, datetime)):
                text_len = 10
            else:
                text_len = len(str(val or ""))
            if text_len > max_len:
                max_len = text_len
        cap = fixed_caps.get(col_idx, 30)
        ws.column_dimensions[col_letter].width = max(15, min(max_len + 4, cap))


def _load_or_create_workbook(excel_path: Path) -> tuple[openpyxl.Workbook, openpyxl.worksheet.worksheet.Worksheet]:
    """Open an existing workbook preserving rows, or initialize a new one with headers."""
    if excel_path.exists():
        wb = openpyxl.load_workbook(excel_path)
        if SHEET_NAME in wb.sheetnames:
            ws = wb[SHEET_NAME]
        else:
            ws = wb.active
            ws.title = SHEET_NAME
        # Ensure headers exist if sheet was empty
        if ws.max_row == 0 or ws.cell(row=1, column=1).value != settings.excel_columns[0]:
            if ws.max_row == 1 and ws.cell(row=1, column=1).value is None:
                for idx, col_name in enumerate(settings.excel_columns, start=1):
                    ws.cell(row=1, column=idx, value=col_name)
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = SHEET_NAME
        ws.append(settings.excel_columns)
    return wb, ws


def _save_workbook_atomic(wb: openpyxl.Workbook, excel_path: Path) -> Path:
    excel_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = excel_path.with_suffix(".tmp.xlsx")
    wb.save(tmp_path)
    tmp_path.replace(excel_path)
    return excel_path


def append_approved_record(
    record: InternshipRecord,
    excel_path: Path | None = None,
    replace_existing_match: bool = False,
) -> tuple[Path, bool]:
    """Append an approved record to Internship_Records.xlsx while preserving existing rows.

    Returns (path, inserted_or_updated).
    """
    if record.review_status != "Approved":
        raise ValueError("Only Approved records can be written to Excel.")

    target_path = excel_path or settings.excel_path
    wb, ws = _load_or_create_workbook(target_path)

    new_values = _record_to_row_values(record)
    new_sig = _row_signature(new_values)

    matched_row_idx: int | None = None
    for row_idx in range(2, ws.max_row + 1):
        existing_values = [ws.cell(row=row_idx, column=c).value for c in range(1, len(settings.excel_columns) + 1)]
        if _row_signature(existing_values) == new_sig:
            matched_row_idx = row_idx
            break

    if matched_row_idx is not None:
        if not replace_existing_match:
            _style_workbook(ws)
            _save_workbook_atomic(wb, target_path)
            wb.close()
            logger.info("Skipped duplicate row insertion for %s", record.source_document)
            return target_path, False
        for col_idx, val in enumerate(new_values, start=1):
            ws.cell(row=matched_row_idx, column=col_idx, value=val)
    else:
        next_row = ws.max_row + 1
        for col_idx, val in enumerate(new_values, start=1):
            ws.cell(row=next_row, column=col_idx, value=val)

    _style_workbook(ws)
    _save_workbook_atomic(wb, target_path)
    wb.close()
    return target_path, True


def sync_approved_records_to_excel(
    approved_records: list[InternshipRecord],
    excel_path: Path | None = None,
) -> Path:
    """Ensure all approved records are present in the Excel workbook without losing existing rows."""
    target_path = excel_path or settings.excel_path
    wb, ws = _load_or_create_workbook(target_path)

    existing_sigs: dict[tuple[str, ...], int] = {}
    for row_idx in range(2, ws.max_row + 1):
        row_vals = [ws.cell(row=row_idx, column=c).value for c in range(1, len(settings.excel_columns) + 1)]
        existing_sigs[_row_signature(row_vals)] = row_idx

    for record in approved_records:
        if record.review_status != "Approved":
            continue
        values = _record_to_row_values(record)
        sig = _row_signature(values)
        if sig not in existing_sigs:
            next_row = ws.max_row + 1
            for col_idx, val in enumerate(values, start=1):
                ws.cell(row=next_row, column=col_idx, value=val)
            existing_sigs[sig] = next_row

    _style_workbook(ws)
    _save_workbook_atomic(wb, target_path)
    wb.close()
    return target_path


def remove_record_from_excel(
    record: InternshipRecord,
    excel_path: Path | None = None,
) -> bool:
    """Remove a matching record row from the Excel workbook if present."""
    target_path = excel_path or settings.excel_path
    if not target_path.exists():
        return False

    wb, ws = _load_or_create_workbook(target_path)
    target_sig = _row_signature(_record_to_row_values(record))
    removed = False
    for row_idx in range(ws.max_row, 1, -1):
        row_vals = [
            ws.cell(row=row_idx, column=c).value
            for c in range(1, len(settings.excel_columns) + 1)
        ]
        if _row_signature(row_vals) == target_sig:
            ws.delete_rows(row_idx, 1)
            removed = True

    if removed:
        _style_workbook(ws)
        _save_workbook_atomic(wb, target_path)
    wb.close()
    return removed


def read_excel_dataframe(excel_path: Path | None = None) -> pd.DataFrame:
    """Read the Excel workbook into a pandas DataFrame for UI preview and filtering."""
    target_path = excel_path or settings.excel_path
    if not target_path.exists():
        return pd.DataFrame(columns=settings.excel_columns)

    df = pd.read_excel(target_path, sheet_name=SHEET_NAME, dtype={"Student Mobile Number": str})
    for col in ("Internship Start Date", "Internship End Date", "Processing Date"):
        if col in df.columns:
            df[col] = df[col].apply(
                lambda x: x.strftime("%Y-%m-%d")
                if isinstance(x, (datetime, date, pd.Timestamp)) and not pd.isna(x)
                else (MISSING_DISPLAY if pd.isna(x) else str(x))
            )
    return df.fillna(MISSING_DISPLAY)


def get_workbook_bytes(
    approved_records: list[InternshipRecord] | None = None,
    excel_path: Path | None = None,
) -> bytes:
    """Sync latest approved records (if provided) and return Excel file bytes for download."""
    target_path = excel_path or settings.excel_path
    if approved_records is not None:
        sync_approved_records_to_excel(approved_records, excel_path=target_path)
    elif not target_path.exists():
        sync_approved_records_to_excel([], excel_path=target_path)
    return target_path.read_bytes()
