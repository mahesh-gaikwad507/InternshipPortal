"""Excel (.xlsx) report generator with filtering, summary metrics, and styled columns.

Writes strictly to isolated Member 4 report paths and never modifies the existing
portal's `output/Internship_Records.xlsx`.
"""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from automation_certificates.config import (
    AutomationSettings,
    automation_settings,
    get_automation_logger,
)
from automation_certificates.integration.data_adapter import (
    InternshipDataAdapter,
    PortalInternshipRecord,
)

logger = get_automation_logger(__name__)

REPORT_COLUMNS = [
    "Record ID",
    "Student Name",
    "Company Name",
    "Internship Role / Domain",
    "Internship Start Date",
    "Internship End Date",
    "Internship Mode",
    "Stipend",
    "Explicit Skills",
    "Inferred Skills",
    "Student Email ID",
    "Student Mobile Number",
    "Review Status",
    "Internship Status",
    "Source Document",
    "Processing Date",
]


class ExcelReportGenerator:
    """Generates filterable, professionally formatted Excel internship reports."""

    def __init__(
        self,
        *,
        adapter: InternshipDataAdapter | None = None,
        settings: AutomationSettings | None = None,
    ) -> None:
        self.settings = settings or automation_settings
        self.settings.ensure_directories()
        self.adapter = adapter or InternshipDataAdapter(self.settings)

    def _build_workbook(
        self,
        records: list[PortalInternshipRecord],
        *,
        title: str = "Internship Portal Report",
        filters_applied: dict[str, str] | None = None,
        reference_date: date | None = None,
    ) -> openpyxl.Workbook:
        df = self.adapter.to_dataframe(records, reference_date=reference_date)
        wb = openpyxl.Workbook()

        # Sheet 1: Internship Report (organized, filterable table)
        ws = wb.active
        ws.title = "Internship Report"

        header_fill = PatternFill(start_color="0B2926", end_color="0B2926", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        body_font = Font(name="Calibri", size=10, color="0F172A")
        zebra_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
        white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
        thin_side = Side(style="thin", color="CBD5E1")
        border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

        status_fills = {
            "Approved": PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
            "Completed": PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid"),
            "Pending Review": PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
            "Ongoing": PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid"),
            "Upcoming": PatternFill(start_color="CCFBF1", end_color="CCFBF1", fill_type="solid"),
            "Rejected": PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
        }

        ws.append(REPORT_COLUMNS)
        for col_idx in range(1, len(REPORT_COLUMNS) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border
        ws.row_dimensions[1].height = 28

        phone_col_idx = REPORT_COLUMNS.index("Student Mobile Number") + 1
        review_col_idx = REPORT_COLUMNS.index("Review Status") + 1
        status_col_idx = REPORT_COLUMNS.index("Internship Status") + 1

        for row_offset, (_, row_series) in enumerate(df.iterrows(), start=2):
            row_fill = zebra_fill if row_offset % 2 == 1 else white_fill
            for col_idx, col_name in enumerate(REPORT_COLUMNS, start=1):
                val = row_series.get(col_name, "Not Specified")
                cell = ws.cell(row=row_offset, column=col_idx, value=str(val))
                cell.font = body_font
                cell.border = border
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

                if col_idx == phone_col_idx:
                    cell.number_format = "@"
                if col_idx in (review_col_idx, status_col_idx) and str(val) in status_fills:
                    cell.fill = status_fills[str(val)]
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell.fill = row_fill
            ws.row_dimensions[row_offset].height = 22

        ws.freeze_panes = "A2"
        last_col = get_column_letter(len(REPORT_COLUMNS))
        ws.auto_filter.ref = f"A1:{last_col}{max(ws.max_row, 1)}"

        # Auto-fit column widths with sensible caps
        for col_idx, col_name in enumerate(REPORT_COLUMNS, start=1):
            col_letter = get_column_letter(col_idx)
            max_len = len(col_name)
            for row_idx in range(2, ws.max_row + 1):
                val_len = len(str(ws.cell(row=row_idx, column=col_idx).value or ""))
                if val_len > max_len:
                    max_len = val_len
            ws.column_dimensions[col_letter].width = max(14, min(max_len + 4, 34))

        # Sheet 2: Executive Summary
        summary_ws = wb.create_sheet(title="Summary")
        summary_ws["A1"] = title
        summary_ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="0B2926")
        summary_ws["A2"] = f"Generated On: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        summary_ws["A2"].font = Font(name="Calibri", size=10, italic=True, color="475569")

        total = len(records)
        approved = sum(1 for r in records if r.review_status == "Approved")
        pending = sum(1 for r in records if r.review_status == "Pending Review")
        rejected = sum(1 for r in records if r.review_status == "Rejected")
        completed = sum(
            1 for r in records if r.compute_internship_status(reference_date) == "Completed"
        )
        ongoing = sum(
            1 for r in records if r.compute_internship_status(reference_date) == "Ongoing"
        )
        upcoming = sum(
            1 for r in records if r.compute_internship_status(reference_date) == "Upcoming"
        )

        metrics = [
            ("Metric", "Count"),
            ("Total Records in Report", total),
            ("Approved", approved),
            ("Pending Review", pending),
            ("Rejected", rejected),
            ("Completed Internships", completed),
            ("Ongoing Internships", ongoing),
            ("Upcoming Internships", upcoming),
        ]
        start_row = 4
        for offset, (label, value) in enumerate(metrics):
            r_idx = start_row + offset
            c1 = summary_ws.cell(row=r_idx, column=1, value=label)
            c2 = summary_ws.cell(row=r_idx, column=2, value=value)
            c1.border = border
            c2.border = border
            if offset == 0:
                c1.fill = header_fill
                c2.fill = header_fill
                c1.font = header_font
                c2.font = header_font
            else:
                c1.font = body_font
                c2.font = Font(name="Calibri", size=10, bold=True, color="0B2926")
                c2.alignment = Alignment(horizontal="right")

        if filters_applied:
            f_start = start_row + len(metrics) + 2
            summary_ws.cell(row=f_start, column=1, value="Applied Filters").font = Font(
                name="Calibri", size=11, bold=True, color="0B2926"
            )
            for idx, (k, v) in enumerate(filters_applied.items(), start=1):
                summary_ws.cell(row=f_start + idx, column=1, value=k).font = body_font
                summary_ws.cell(row=f_start + idx, column=2, value=v).font = body_font

        summary_ws.column_dimensions["A"].width = 30
        summary_ws.column_dimensions["B"].width = 24

        return wb

    def generate_report(
        self,
        *,
        records: list[PortalInternshipRecord] | None = None,
        output_path: Path | None = None,
        title: str = "Internship Portal Report",
        review_status: str | None = None,
        internship_status: str | None = None,
        internship_mode: str | None = None,
        company_name: str | None = None,
        domain: str | None = None,
        search_query: str | None = None,
        reference_date: date | None = None,
    ) -> Path:
        """Generate a filtered Excel report on disk and return its path."""
        source = (
            self.adapter.filter_records(
                records,
                review_status=review_status,
                internship_status=internship_status,
                internship_mode=internship_mode,
                company_name=company_name,
                domain=domain,
                search_query=search_query,
                reference_date=reference_date,
            )
            if records is not None
            else self.adapter.get_all_records(
                review_status=review_status,
                internship_status=internship_status,
                internship_mode=internship_mode,
                company_name=company_name,
                domain=domain,
                search_query=search_query,
                reference_date=reference_date,
            )
        )

        filters = {
            k: v
            for k, v in {
                "Review Status": review_status,
                "Internship Status": internship_status,
                "Internship Mode": internship_mode,
                "Company": company_name,
                "Domain / Role": domain,
                "Search Query": search_query,
            }.items()
            if v and v.lower() != "all"
        }

        wb = self._build_workbook(
            source,
            title=title,
            filters_applied=filters,
            reference_date=reference_date,
        )

        target_path = (
            Path(output_path)
            if output_path is not None
            else self.settings.reports_dir
            / f"internship_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        )
        target_path.parent.mkdir(parents=True, exist_ok=True)
        wb.save(target_path)
        wb.close()
        logger.info("Generated Excel report at %s (%d records)", target_path, len(source))
        return target_path

    def generate_report_bytes(
        self,
        *,
        records: list[PortalInternshipRecord] | None = None,
        title: str = "Internship Portal Report",
        review_status: str | None = None,
        internship_status: str | None = None,
        internship_mode: str | None = None,
        company_name: str | None = None,
        domain: str | None = None,
        search_query: str | None = None,
        reference_date: date | None = None,
    ) -> bytes:
        """Generate a filtered Excel report in memory for direct browser download."""
        source = (
            self.adapter.filter_records(
                records,
                review_status=review_status,
                internship_status=internship_status,
                internship_mode=internship_mode,
                company_name=company_name,
                domain=domain,
                search_query=search_query,
                reference_date=reference_date,
            )
            if records is not None
            else self.adapter.get_all_records(
                review_status=review_status,
                internship_status=internship_status,
                internship_mode=internship_mode,
                company_name=company_name,
                domain=domain,
                search_query=search_query,
                reference_date=reference_date,
            )
        )
        filters = {
            k: v
            for k, v in {
                "Review Status": review_status,
                "Internship Status": internship_status,
                "Internship Mode": internship_mode,
                "Company": company_name,
                "Domain / Role": domain,
                "Search Query": search_query,
            }.items()
            if v and v.lower() != "all"
        }
        wb = self._build_workbook(
            source,
            title=title,
            filters_applied=filters,
            reference_date=reference_date,
        )
        buf = BytesIO()
        wb.save(buf)
        wb.close()
        return buf.getvalue()
