"""Tests for duplicate detection, JSON storage, Excel generation, append, and download."""

from __future__ import annotations

import json
from pathlib import Path

import openpyxl

from duplicate_detector import detect_duplicates
from excel_exporter import (
    SHEET_NAME,
    append_approved_record,
    get_workbook_bytes,
    read_excel_dataframe,
)
from schemas import ExtractedInternshipData, InternshipRecord, SkillsPayload
from storage import RecordStorage
from utils import MISSING_DISPLAY


def _make_record(
    record_id: str,
    file_hash: str,
    source_document: str,
    student_name: str | None = "Priya Sharma",
    company_name: str | None = "Acme Analytics",
    start_date: str | None = "2026-05-15",
    end_date: str | None = "2026-08-15",
    email_id: str | None = "priya@example.edu",
    mobile_number: str | None = "+919876543210",
    review_status: str = "Approved",
) -> InternshipRecord:
    return InternshipRecord(
        record_id=record_id,
        source_document=source_document,
        file_hash=file_hash,
        extraction_timestamp="2026-12-14T10:00:00+00:00",
        processing_date="2026-12-14",
        extracted_data=ExtractedInternshipData(
            student_name=student_name,
            company_name=company_name,
            start_date=start_date,
            end_date=end_date,
            stipend="INR 20,000/month" if student_name == "Priya Sharma" else None,
            internship_mode="Hybrid" if student_name == "Priya Sharma" else None,
            domain="Data Science",
            skills=SkillsPayload(explicit=["Python", "SQL"], inferred=["Data Analysis"]),
            mobile_number=mobile_number,
            email_id=email_id,
        ),
        validation_status="valid",
        review_status=review_status,  # type: ignore[arg-type]
        ocr_metadata={"document_kind": "digital_pdf", "page_count": 1},
    )


def test_duplicate_detection_rules():
    existing = [_make_record("rec1", "hash_aaa", "offer1.pdf")]

    # 1. Exact SHA-256 duplicate
    dup_exact = detect_duplicates(
        "hash_aaa",
        existing[0].extracted_data,
        existing,
    )
    assert dup_exact.is_exact_file_duplicate is True
    assert dup_exact.is_potential_record_duplicate is True

    # 2. Same student, DIFFERENT company -> NOT a duplicate
    diff_company = ExtractedInternshipData(
        student_name="Priya Sharma",
        company_name="Beta Robotics",
        start_date="2026-05-15",
        end_date="2026-08-15",
        email_id="priya@example.edu",
    )
    res_diff_company = detect_duplicates("hash_bbb", diff_company, existing)
    assert res_diff_company.is_exact_file_duplicate is False
    assert res_diff_company.is_potential_record_duplicate is False

    # 3. Same student, SAME company, NON-OVERLAPPING dates -> NOT a duplicate
    diff_dates = ExtractedInternshipData(
        student_name="Priya Sharma",
        company_name="Acme Analytics",
        start_date="2026-12-01",
        end_date="2027-02-28",
        email_id="priya@example.edu",
    )
    res_diff_dates = detect_duplicates("hash_ccc", diff_dates, existing)
    assert res_diff_dates.is_potential_record_duplicate is False


def test_json_storage_never_overwrites_silently(tmp_path: Path):
    storage = RecordStorage(extracted_data_dir=tmp_path / "extracted_data")
    rec = _make_record("rec100", "abcdef123456", "offer.pdf", review_status="Approved")

    p1 = storage.save_approved_record_json(rec, allow_update_same_record=False)
    p2 = storage.save_approved_record_json(rec, allow_update_same_record=False)
    assert p1.exists()
    assert p2.exists()
    assert p1 != p2

    loaded = json.loads(p1.read_text(encoding="utf-8"))
    assert loaded["original_filename"] == "offer.pdf"
    assert loaded["file_hash"] == "abcdef123456"
    assert loaded["review_status"] == "Approved"


def test_excel_creation_append_formatting_and_download(tmp_path: Path):
    excel_path = tmp_path / "output" / "Internship_Records.xlsx"
    rec1 = _make_record("rec1", "h1", "offer1.pdf")
    rec2 = _make_record(
        "rec2",
        "h2",
        "offer2.pdf",
        student_name="Rohan Verma",
        company_name="BlueWave Tech",
        start_date=None,
        end_date=None,
        email_id=None,
        mobile_number="9123456789",
    )

    _, inserted1 = append_approved_record(rec1, excel_path=excel_path)
    assert inserted1 is True

    # Re-appending identical record must NOT duplicate row
    _, inserted_dup = append_approved_record(rec1, excel_path=excel_path)
    assert inserted_dup is False

    # Appending second distinct record preserves first row
    _, inserted2 = append_approved_record(rec2, excel_path=excel_path)
    assert inserted2 is True

    wb = openpyxl.load_workbook(excel_path)
    ws = wb[SHEET_NAME]
    assert ws.max_row == 3  # header + 2 rows
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:N3"
    assert ws.cell(row=1, column=1).value == "Student Name"
    assert ws.cell(row=1, column=14).value == "Review Status"

    # Phone number stored as text
    phone_cell = ws.cell(row=2, column=10)
    assert phone_cell.data_type == "s"
    assert phone_cell.value == "+919876543210"

    # Missing values rendered as Not Specified
    assert ws.cell(row=3, column=3).value == MISSING_DISPLAY
    assert ws.cell(row=3, column=5).value == MISSING_DISPLAY
    wb.close()

    # Download bytes include latest approved records and parse cleanly
    raw_xlsx = get_workbook_bytes([rec1, rec2], excel_path=excel_path)
    assert len(raw_xlsx) > 1000
    assert raw_xlsx[:2] == b"PK"

    df = read_excel_dataframe(excel_path)
    assert len(df) == 2
    assert list(df["Student Name"]) == ["Priya Sharma", "Rohan Verma"]
