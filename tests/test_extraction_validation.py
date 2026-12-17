"""Tests for Qwen structured JSON extraction and Pydantic validation."""

from __future__ import annotations

import pytest

from ai_extractor import AIExtractionError, extract_internship_fields
from schemas import ExtractedInternshipData, SkillsPayload
from tests.conftest import COMPLETE_OFFER_TEXT, INCOMPLETE_OFFER_TEXT
from validators import validate_internship_data


def test_empty_text_not_sent_to_qwen():
    with pytest.raises(AIExtractionError):
        extract_internship_fields("   \n  ")


def test_ai_extraction_complete_and_incomplete_offers():
    complete_out = extract_internship_fields(COMPLETE_OFFER_TEXT)
    assert complete_out.model_used == "qwen2.5:7b"
    c = complete_out.data
    assert c.student_name and "Priya" in c.student_name
    assert c.company_name and "Acme" in c.company_name
    assert c.start_date == "2026-05-15"
    assert c.end_date == "2026-08-15"
    assert c.internship_mode == "Hybrid"
    assert c.email_id == "priya.sharma.student@example.edu"
    assert "hr@acmeanalytics.example.com" not in (c.email_id or "")
    assert len(c.skills.explicit) >= 2

    incomplete_out = extract_internship_fields(INCOMPLETE_OFFER_TEXT)
    inc = incomplete_out.data
    assert inc.student_name and "Rohan" in inc.student_name
    assert inc.company_name and "BlueWave" in inc.company_name
    # Missing fields must remain None rather than hallucinated
    assert inc.stipend is None
    assert inc.internship_mode is None

    report = validate_internship_data(inc)
    assert report.validation_status in {"valid", "valid_with_warnings"}
    assert "Stipend" in report.missing_fields
    assert "Internship Mode" in report.missing_fields


def test_pydantic_validation_rules():
    raw = ExtractedInternshipData(
        student_name="  Jane Doe  ",
        company_name="Tech Corp",
        start_date="15 May 2026",
        end_date="10 May 2026",  # Earlier than start_date -> warning
        stipend="INR 8,00,000 CTC per annum",  # Salary warning
        internship_mode="Work From Home",  # Normalizes to Remote
        domain="Backend Engineering",
        skills=SkillsPayload(
            explicit=[
                "Python",
                "python",  # duplicate
                "Collaborating closely with cross-functional teams to design and deploy scalable microservices across cloud platforms",
            ],
            inferred=["Python", "REST APIs"],
        ),
        mobile_number="+91 98765-43210",
        email_id="hr@techcorp.com",  # HR email warning
    )
    report = validate_internship_data(raw)
    assert report.data.start_date == "2026-05-15"
    assert report.data.end_date == "2026-05-10"
    assert report.data.internship_mode == "Remote"
    assert report.data.mobile_number == "+919876543210"
    assert report.data.skills.explicit == ["Python"]
    assert report.data.skills.inferred == ["REST APIs"]
    assert report.validation_status == "valid_with_warnings"
    assert any("earlier than Start Date" in w for w in report.warnings)
    assert any("CTC" in w for w in report.warnings)
    assert any("generic company/HR" in w for w in report.warnings)
    assert any("sentence-like" in w for w in report.warnings)
