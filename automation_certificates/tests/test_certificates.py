"""Tests for Part 4 (ReportLab Certificate Generation & Eligibility/Duplicate Controls)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from automation_certificates.certificates.certificate_generator import (
    CertificateGenerator,
    DuplicateCertificateError,
    IneligibleStudentError,
)


def test_generate_certificate_for_eligible_approved_student(isolated_env, reference_date: date):
    settings, store, adapter = isolated_env
    gen = CertificateGenerator(adapter=adapter, store=store, settings=settings)

    result = gen.generate_by_record_id(
        "rec_approved_completed",
        issue_date=reference_date,
        reference_date=reference_date,
    )

    assert result.created is True
    cert = result.certificate
    assert cert.student_name == "Priya Sharma"
    assert cert.company_name == "Acme Analytics Private Limited"
    assert cert.internship_role == "Artificial Intelligence & Data Science"
    assert cert.certificate_id.startswith("CERT-2026-")
    assert cert.verification_id.startswith("VER-")
    assert cert.issue_date == reference_date.isoformat()
    assert cert.status == "Valid"

    pdf_path = Path(cert.pdf_path)
    qr_path = Path(cert.qr_path)
    assert pdf_path.exists()
    assert qr_path.exists()

    pdf_bytes = gen.get_certificate_pdf_bytes(cert.certificate_id)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 2000


def test_unique_ids_and_duplicate_certificate_prevention(isolated_env, reference_date: date):
    settings, store, adapter = isolated_env
    gen = CertificateGenerator(adapter=adapter, store=store, settings=settings)

    res1 = gen.generate_by_record_id("rec_approved_completed", issue_date=reference_date)
    res2 = gen.generate_by_record_id("rec_approved_ending_soon", issue_date=reference_date)

    assert res1.created is True
    assert res2.created is True
    assert res1.certificate.certificate_id != res2.certificate.certificate_id
    assert res1.certificate.verification_id != res2.certificate.verification_id

    # Duplicate attempt without raise_on_duplicate returns existing without creating a second PDF
    dup_skip = gen.generate_by_record_id("rec_approved_completed", issue_date=reference_date)
    assert dup_skip.created is False
    assert dup_skip.certificate.certificate_id == res1.certificate.certificate_id

    # Duplicate attempt with raise_on_duplicate=True raises DuplicateCertificateError
    with pytest.raises(DuplicateCertificateError):
        gen.generate_by_record_id(
            "rec_approved_completed",
            issue_date=reference_date,
            raise_on_duplicate=True,
        )

    assert len(gen.list_issued_certificates()) == 2


def test_ineligible_students_are_rejected(isolated_env, reference_date: date):
    settings, store, adapter = isolated_env
    gen = CertificateGenerator(adapter=adapter, store=store, settings=settings)

    # Pending Review student MUST NOT receive a certificate
    with pytest.raises(IneligibleStudentError) as exc_pending:
        gen.generate_by_record_id("rec_pending_review", issue_date=reference_date)
    assert "Pending Review" in str(exc_pending.value)

    # Rejected student MUST NOT receive a certificate
    with pytest.raises(IneligibleStudentError) as exc_rejected:
        gen.generate_by_record_id("rec_rejected", issue_date=reference_date)
    assert "Rejected" in str(exc_rejected.value)

    # Strict completion-date enforcement rejects an Approved internship that hasn't ended yet
    with pytest.raises(IneligibleStudentError) as exc_future:
        gen.generate_by_record_id(
            "rec_approved_upcoming",
            issue_date=reference_date,
            require_end_date_passed=True,
            reference_date=reference_date,
        )
    assert "has not yet passed" in str(exc_future.value)

    assert len(gen.list_issued_certificates()) == 0
