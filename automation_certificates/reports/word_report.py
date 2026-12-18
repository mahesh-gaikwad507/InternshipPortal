"""Word (.docx) internship report generator built with python-docx."""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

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


def _shade_cell(cell, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top: int = 80, bottom: int = 80, left: int = 110, right: int = 110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for edge, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


class WordReportGenerator:
    """Generates professionally styled DOCX internship reports."""

    def __init__(
        self,
        *,
        adapter: InternshipDataAdapter | None = None,
        settings: AutomationSettings | None = None,
    ) -> None:
        self.settings = settings or automation_settings
        self.settings.ensure_directories()
        self.adapter = adapter or InternshipDataAdapter(self.settings)

    def _build_document(
        self,
        records: list[PortalInternshipRecord],
        *,
        title: str = "Internship Portal Summary Report",
        filters_applied: dict[str, str] | None = None,
        reference_date: date | None = None,
    ) -> Document:
        doc = Document()

        # Use landscape layout so internship tables read cleanly without cramped columns
        section = doc.sections[0]
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width, section.page_height = section.page_height, section.page_width
        section.top_margin = Inches(0.65)
        section.bottom_margin = Inches(0.65)
        section.left_margin = Inches(0.65)
        section.right_margin = Inches(0.65)

        # Base typography
        normal_style = doc.styles["Normal"]
        normal_style.font.name = "Calibri"
        normal_style.font.size = Pt(10)
        normal_style.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

        # Header & Footer
        header_para = section.header.paragraphs[0]
        header_para.text = f"{self.settings.issuer_name} — Internship Report"
        header_para.runs[0].font.size = Pt(8.5)
        header_para.runs[0].font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

        footer_para = section.footer.paragraphs[0]
        footer_para.text = f"Generated on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        footer_para.runs[0].font.size = Pt(8.5)
        footer_para.runs[0].font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

        # Title Heading
        title_p = doc.add_paragraph()
        title_run = title_p.add_run(title)
        title_run.bold = True
        title_run.font.size = Pt(20)
        title_run.font.color.rgb = RGBColor(0x0B, 0x29, 0x26)

        subtitle_p = doc.add_paragraph()
        sub_run = subtitle_p.add_run(
            f"Prepared by {self.settings.issuer_name}  |  "
            f"Report Date: {datetime.now().strftime('%d %B %Y')}  |  "
            f"Total Records: {len(records)}"
        )
        sub_run.font.size = Pt(10)
        sub_run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

        if filters_applied:
            filter_text = "  •  ".join(f"{k}: {v}" for k, v in filters_applied.items())
            fp = doc.add_paragraph()
            fr = fp.add_run(f"Filters Applied: {filter_text}")
            fr.italic = True
            fr.font.size = Pt(9.5)
            fr.font.color.rgb = RGBColor(0x0F, 0x76, 0x6E)

        # Executive Summary Table
        h_summary = doc.add_heading("Executive Overview", level=2)
        for run in h_summary.runs:
            run.font.color.rgb = RGBColor(0x0F, 0x76, 0x6E)

        approved = sum(1 for r in records if r.review_status == "Approved")
        pending = sum(1 for r in records if r.review_status == "Pending Review")
        rejected = sum(1 for r in records if r.review_status == "Rejected")
        completed = sum(
            1 for r in records if r.compute_internship_status(reference_date) == "Completed"
        )

        kpi_table = doc.add_table(rows=2, cols=5)
        kpi_table.alignment = WD_TABLE_ALIGNMENT.CENTER
        kpi_table.style = "Table Grid"
        kpi_headers = ["Total Records", "Approved", "Pending Review", "Rejected", "Completed"]
        kpi_values = [len(records), approved, pending, rejected, completed]

        for idx, (label, val) in enumerate(zip(kpi_headers, kpi_values)):
            hc = kpi_table.rows[0].cells[idx]
            _shade_cell(hc, "0B2926")
            _set_cell_margins(hc)
            hp = hc.paragraphs[0]
            hr = hp.add_run(label)
            hr.bold = True
            hr.font.size = Pt(9.5)
            hr.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

            vc = kpi_table.rows[1].cells[idx]
            _shade_cell(vc, "F0FDFA")
            _set_cell_margins(vc)
            vp = vc.paragraphs[0]
            vr = vp.add_run(str(val))
            vr.bold = True
            vr.font.size = Pt(13)
            vr.font.color.rgb = RGBColor(0x0B, 0x29, 0x26)

        doc.add_paragraph("")

        # Detailed Internship Records Table
        h_details = doc.add_heading("Student Internship Details", level=2)
        for run in h_details.runs:
            run.font.color.rgb = RGBColor(0x0F, 0x76, 0x6E)

        if not records:
            empty_p = doc.add_paragraph("No internship records matched the selected report criteria.")
            empty_p.runs[0].italic = True
            return doc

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
        table = doc.add_table(rows=1, cols=len(headers))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.style = "Table Grid"

        hdr_cells = table.rows[0].cells
        for idx, text in enumerate(headers):
            _shade_cell(hdr_cells[idx], "0B2926")
            _set_cell_margins(hdr_cells[idx])
            p = hdr_cells[idx].paragraphs[0]
            r = p.add_run(text)
            r.bold = True
            r.font.size = Pt(9)
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

        for row_idx, rec in enumerate(records):
            row_cells = table.add_row().cells
            row_vals = [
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
            bg = "F8FAFC" if row_idx % 2 == 1 else "FFFFFF"
            for col_idx, val in enumerate(row_vals):
                _shade_cell(row_cells[col_idx], bg)
                _set_cell_margins(row_cells[col_idx])
                p = row_cells[col_idx].paragraphs[0]
                run = p.add_run(str(val))
                run.font.size = Pt(9)

        # Skills & Contact Highlights Section
        doc.add_paragraph("")
        h_notes = doc.add_heading("Skills & Record Highlights", level=2)
        for run in h_notes.runs:
            run.font.color.rgb = RGBColor(0x0F, 0x76, 0x6E)

        for rec in records:
            p = doc.add_paragraph(style="List Bullet")
            lead = p.add_run(
                f"{rec.student_name or 'Unknown Student'} — {rec.company_name or 'Unknown Company'} "
                f"({rec.internship_role})"
            )
            lead.bold = True
            lead.font.size = Pt(9.5)
            skills_str = ", ".join(rec.explicit_skills) if rec.explicit_skills else "Not Specified"
            tail = p.add_run(
                f" | Status: {rec.compute_internship_status(reference_date)} "
                f"({rec.review_status}) | Skills: {skills_str}"
            )
            tail.font.size = Pt(9)
            tail.font.color.rgb = RGBColor(0x33, 0x41, 0x55)

        return doc

    def generate_report(
        self,
        *,
        records: list[PortalInternshipRecord] | None = None,
        output_path: Path | None = None,
        title: str = "Internship Portal Summary Report",
        review_status: str | None = None,
        internship_status: str | None = None,
        internship_mode: str | None = None,
        company_name: str | None = None,
        domain: str | None = None,
        search_query: str | None = None,
        reference_date: date | None = None,
    ) -> Path:
        """Generate a DOCX report file and return its path."""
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

        doc = self._build_document(
            source,
            title=title,
            filters_applied=filters,
            reference_date=reference_date,
        )
        target_path = (
            Path(output_path)
            if output_path is not None
            else self.settings.reports_dir
            / f"internship_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
        )
        target_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(target_path))
        logger.info("Generated Word report at %s (%d records)", target_path, len(source))
        return target_path

    def generate_report_bytes(
        self,
        *,
        records: list[PortalInternshipRecord] | None = None,
        title: str = "Internship Portal Summary Report",
        review_status: str | None = None,
        internship_status: str | None = None,
        internship_mode: str | None = None,
        company_name: str | None = None,
        domain: str | None = None,
        search_query: str | None = None,
        reference_date: date | None = None,
    ) -> bytes:
        """Generate a DOCX report in memory for direct download."""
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
        doc = self._build_document(
            source,
            title=title,
            filters_applied=filters,
            reference_date=reference_date,
        )
        buf = BytesIO()
        doc.save(buf)
        return buf.getvalue()
