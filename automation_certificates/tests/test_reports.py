"""Tests for Part 6 (Excel, Word DOCX, and PDF Report Generation)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import openpyxl
from docx import Document

from automation_certificates.reports.excel_report import ExcelReportGenerator
from automation_certificates.reports.pdf_report import PDFReportGenerator
from automation_certificates.reports.word_report import WordReportGenerator


def test_excel_report_generation_and_filtering(isolated_env, reference_date: date):
    settings, _, adapter = isolated_env
    excel_gen = ExcelReportGenerator(adapter=adapter, settings=settings)

    # Full report
    full_path = excel_gen.generate_report(reference_date=reference_date)
    assert full_path.exists()
    wb = openpyxl.load_workbook(full_path)
    assert "Internship Report" in wb.sheetnames
    assert "Summary" in wb.sheetnames
    ws = wb["Internship Report"]
    # Header + 5 mock records
    assert ws.max_row == 6
    assert ws.auto_filter.ref is not None
    wb.close()

    # Filtered report (Approved + Remote -> only Aarav Mehta)
    filtered_path = excel_gen.generate_report(
        output_path=settings.reports_dir / "filtered_approved_remote.xlsx",
        review_status="Approved",
        internship_mode="Remote",
        reference_date=reference_date,
    )
    wb_f = openpyxl.load_workbook(filtered_path)
    ws_f = wb_f["Internship Report"]
    assert ws_f.max_row == 2
    assert ws_f.cell(row=2, column=2).value == "Aarav Mehta"
    wb_f.close()

    # Downloadable bytes
    raw_bytes = excel_gen.generate_report_bytes(review_status="Approved")
    assert len(raw_bytes) > 1000


def test_word_report_generation_and_filtering(isolated_env, reference_date: date):
    settings, _, adapter = isolated_env
    word_gen = WordReportGenerator(adapter=adapter, settings=settings)

    docx_path = word_gen.generate_report(
        review_status="Approved",
        reference_date=reference_date,
    )
    assert docx_path.exists()

    doc = Document(str(docx_path))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    assert "Internship Portal Summary Report" in full_text
    assert "Priya Sharma" in full_text
    assert "Aarav Mehta" in full_text
    assert "Meera Nair" in full_text
    # Pending/Rejected records excluded by Approved filter
    assert "Rohan Verma" not in full_text
    assert "Kabir Das" not in full_text
    # Executive KPI table + Records table both present
    assert len(doc.tables) == 2

    docx_bytes = word_gen.generate_report_bytes(company_name="Acme")
    assert docx_bytes[:2] == b"PK"  # Valid OOXML zip archive


def test_pdf_report_generation_and_downloadable_bytes(isolated_env, reference_date: date):
    settings, _, adapter = isolated_env
    pdf_gen = PDFReportGenerator(adapter=adapter, settings=settings)

    pdf_path = pdf_gen.generate_report(reference_date=reference_date)
    assert pdf_path.exists()
    content = Path(pdf_path).read_bytes()
    assert content.startswith(b"%PDF-")
    assert len(content) > 2000

    # Filtered PDF bytes + empty match handled cleanly
    filtered_bytes = pdf_gen.generate_report_bytes(
        review_status="Approved",
        reference_date=reference_date,
    )
    assert filtered_bytes.startswith(b"%PDF-")

    empty_bytes = pdf_gen.generate_report_bytes(
        company_name="NonExistentCompanyXYZ",
        reference_date=reference_date,
    )
    assert empty_bytes.startswith(b"%PDF-")
