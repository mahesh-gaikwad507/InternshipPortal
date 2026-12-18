"""PDF internship report generator built with ReportLab Platypus."""

from __future__ import annotations

from datetime import date, datetime
from html import escape
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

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


class PDFReportGenerator:
    """Generates downloadable PDF internship reports with styled headings and tables."""

    def __init__(
        self,
        *,
        adapter: InternshipDataAdapter | None = None,
        settings: AutomationSettings | None = None,
    ) -> None:
        self.settings = settings or automation_settings
        self.settings.ensure_directories()
        self.adapter = adapter or InternshipDataAdapter(self.settings)

    def _build_pdf_into(
        self,
        destination,
        records: list[PortalInternshipRecord],
        *,
        title: str = "Internship Portal Analytics & Records Report",
        filters_applied: dict[str, str] | None = None,
        reference_date: date | None = None,
    ) -> None:
        doc = SimpleDocTemplate(
            destination,
            pagesize=landscape(A4),
            leftMargin=14 * mm,
            rightMargin=14 * mm,
            topMargin=18 * mm,
            bottomMargin=16 * mm,
            title=title,
            author=self.settings.issuer_name,
        )

        styles = getSampleStyleSheet()
        teal_dark = colors.HexColor("#0B2926")
        teal_mid = colors.HexColor("#0F766E")
        teal_tint = colors.HexColor("#F0FDFA")
        slate = colors.HexColor("#334155")
        border_gray = colors.HexColor("#CBD5E1")
        zebra_bg = colors.HexColor("#F8FAFC")

        title_style = ParagraphStyle(
            "ReportTitle",
            parent=styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=teal_dark,
            spaceAfter=4,
        )
        subtitle_style = ParagraphStyle(
            "ReportSubtitle",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=9.5,
            textColor=colors.HexColor("#475569"),
            spaceAfter=8,
        )
        section_style = ParagraphStyle(
            "SectionHeading",
            parent=styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            textColor=teal_mid,
            spaceBefore=10,
            spaceAfter=6,
        )
        cell_style = ParagraphStyle(
            "TableCell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10.5,
            textColor=slate,
        )
        header_cell_style = ParagraphStyle(
            "TableHeaderCell",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=10.5,
            textColor=colors.white,
        )

        story = [
            Paragraph(escape(title), title_style),
            Paragraph(
                f"{escape(self.settings.issuer_name)}  |  "
                f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  "
                f"Records Included: {len(records)}",
                subtitle_style,
            ),
        ]

        if filters_applied:
            filter_summary = " &nbsp;•&nbsp; ".join(
                f"<b>{escape(k)}:</b> {escape(v)}" for k, v in filters_applied.items()
            )
            story.append(Paragraph(f"Applied Filters: {filter_summary}", subtitle_style))

        # Executive Summary Metrics Table
        story.append(Paragraph("Executive Summary", section_style))
        approved = sum(1 for r in records if r.review_status == "Approved")
        pending = sum(1 for r in records if r.review_status == "Pending Review")
        rejected = sum(1 for r in records if r.review_status == "Rejected")
        completed = sum(
            1 for r in records if r.compute_internship_status(reference_date) == "Completed"
        )
        ongoing = sum(
            1 for r in records if r.compute_internship_status(reference_date) == "Ongoing"
        )

        kpi_data = [
            ["Total Records", "Approved", "Pending Review", "Rejected", "Completed", "Ongoing"],
            [str(len(records)), str(approved), str(pending), str(rejected), str(completed), str(ongoing)],
        ]
        kpi_table = Table(kpi_data, colWidths=[44 * mm] * 6)
        kpi_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), teal_dark),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, 0), 9),
                    ("BACKGROUND", (0, 1), (-1, 1), teal_tint),
                    ("TEXTCOLOR", (0, 1), (-1, 1), teal_dark),
                    ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 1), (-1, 1), 12),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.5, border_gray),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(kpi_table)
        story.append(Spacer(1, 6 * mm))

        # Internship Records Table
        story.append(Paragraph("Internship Records", section_style))
        if not records:
            story.append(
                Paragraph(
                    "No internship records matched the selected filters.",
                    subtitle_style,
                )
            )
        else:
            headers = [
                "Student Name",
                "Company Name",
                "Role / Domain",
                "Start Date",
                "End Date",
                "Mode",
                "Stipend",
                "Review Status",
                "Internship Status",
            ]
            table_rows = [[Paragraph(escape(h), header_cell_style) for h in headers]]
            for rec in records:
                vals = [
                    rec.student_name or "Not Specified",
                    rec.company_name or "Not Specified",
                    rec.internship_role,
                    rec.start_date or "Not Specified",
                    rec.end_date or "Not Specified",
                    rec.internship_mode or "Not Specified",
                    rec.stipend or "Not Specified",
                    rec.review_status,
                    rec.compute_internship_status(reference_date),
                ]
                table_rows.append([Paragraph(escape(str(v)), cell_style) for v in vals])

            col_widths = [
                36 * mm,  # Student Name
                42 * mm,  # Company Name
                44 * mm,  # Role / Domain
                22 * mm,  # Start Date
                22 * mm,  # End Date
                20 * mm,  # Mode
                28 * mm,  # Stipend
                26 * mm,  # Review Status
                26 * mm,  # Internship Status
            ]
            data_table = Table(table_rows, colWidths=col_widths, repeatRows=1)
            style_cmds = [
                ("BACKGROUND", (0, 0), (-1, 0), teal_dark),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, border_gray),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
            for row_idx in range(1, len(table_rows)):
                if row_idx % 2 == 0:
                    style_cmds.append(("BACKGROUND", (0, row_idx), (-1, row_idx), zebra_bg))
            data_table.setStyle(TableStyle(style_cmds))
            story.append(data_table)

        def _draw_page_footer(canvas_obj, doc_obj) -> None:
            canvas_obj.saveState()
            canvas_obj.setFont("Helvetica", 8)
            canvas_obj.setFillColor(colors.HexColor("#64748B"))
            canvas_obj.drawString(
                14 * mm,
                9 * mm,
                f"{self.settings.issuer_name} — Automated Internship Report",
            )
            canvas_obj.drawRightString(
                landscape(A4)[0] - 14 * mm,
                9 * mm,
                f"Page {doc_obj.page}",
            )
            canvas_obj.restoreState()

        doc.build(story, onFirstPage=_draw_page_footer, onLaterPages=_draw_page_footer)

    def generate_report(
        self,
        *,
        records: list[PortalInternshipRecord] | None = None,
        output_path: Path | None = None,
        title: str = "Internship Portal Analytics & Records Report",
        review_status: str | None = None,
        internship_status: str | None = None,
        internship_mode: str | None = None,
        company_name: str | None = None,
        domain: str | None = None,
        search_query: str | None = None,
        reference_date: date | None = None,
    ) -> Path:
        """Generate a PDF internship report on disk and return its path."""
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

        target_path = (
            Path(output_path)
            if output_path is not None
            else self.settings.reports_dir
            / f"internship_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        )
        target_path.parent.mkdir(parents=True, exist_ok=True)
        self._build_pdf_into(
            str(target_path),
            source,
            title=title,
            filters_applied=filters,
            reference_date=reference_date,
        )
        logger.info("Generated PDF report at %s (%d records)", target_path, len(source))
        return target_path

    def generate_report_bytes(
        self,
        *,
        records: list[PortalInternshipRecord] | None = None,
        title: str = "Internship Portal Analytics & Records Report",
        review_status: str | None = None,
        internship_status: str | None = None,
        internship_mode: str | None = None,
        company_name: str | None = None,
        domain: str | None = None,
        search_query: str | None = None,
        reference_date: date | None = None,
    ) -> bytes:
        """Generate a PDF internship report in memory for direct download."""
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
        buf = BytesIO()
        self._build_pdf_into(
            buf,
            source,
            title=title,
            filters_applied=filters,
            reference_date=reference_date,
        )
        return buf.getvalue()
