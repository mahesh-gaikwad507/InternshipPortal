"""Tests for Part 5 (QR Code Generation & QR-Based Certificate Verification)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from automation_certificates.certificates.certificate_generator import CertificateGenerator
from automation_certificates.certificates.qr_generator import QRCodeGenerator
from automation_certificates.certificates.verification import CertificateVerifier


def test_qr_code_generation_and_duplicate_verification_id_rejection(
    isolated_env, reference_date: date
):
    settings, store, adapter = isolated_env
    qr_gen = QRCodeGenerator(store=store, settings=settings)
    cert_gen = CertificateGenerator(
        adapter=adapter, store=store, qr_generator=qr_gen, settings=settings
    )

    gen_result = cert_gen.generate_by_record_id("rec_approved_completed", issue_date=reference_date)
    cert = gen_result.certificate

    qr_path = Path(cert.qr_path)
    assert qr_path.exists()
    with Image.open(qr_path) as img:
        assert img.format == "PNG"
        assert img.width >= 100 and img.height >= 100

    # Reusing an existing verification ID must be rejected
    with pytest.raises(ValueError, match="Duplicate verification_id"):
        qr_gen.create_qr_code(verification_id=cert.verification_id)


def test_verify_valid_certificate_via_id_and_scanned_qr_url_without_confidential_data(
    isolated_env, reference_date: date
):
    settings, store, adapter = isolated_env
    cert_gen = CertificateGenerator(adapter=adapter, store=store, settings=settings)
    verifier = CertificateVerifier(store=store, settings=settings)

    cert = cert_gen.generate_by_record_id(
        "rec_approved_completed", issue_date=reference_date
    ).certificate

    # 1. Verify directly via verification ID
    by_ver = verifier.verify_by_verification_id(cert.verification_id)
    assert by_ver.is_valid is True
    assert by_ver.status == "Valid"
    assert by_ver.student_name == "Priya Sharma"
    assert by_ver.company_name == "Acme Analytics Private Limited"
    assert by_ver.internship_role == "Artificial Intelligence & Data Science"

    # 2. Verify via scanned QR URL (`http://localhost:8502/?verify=VER-...`)
    by_url = verifier.verify(cert.verification_url)
    assert by_url.is_valid is True
    assert by_url.certificate_id == cert.certificate_id

    # 3. Verify via Certificate ID
    by_cert_id = verifier.verify_by_certificate_id(cert.certificate_id)
    assert by_cert_id.is_valid is True
    assert by_cert_id.verification_id == cert.verification_id

    # 4. Verify NO confidential student info is exposed in public payload
    public_payload = by_url.to_public_dict()
    serialized = str(public_payload).lower()
    assert "priya.sharma@example.edu" not in serialized
    assert "9876543210" not in serialized
    assert "20,000" not in serialized
    assert "email" not in public_payload
    assert "mobile_number" not in public_payload
    assert "stipend" not in public_payload


def test_invalid_and_revoked_certificates_are_rejected(isolated_env, reference_date: date):
    settings, store, adapter = isolated_env
    cert_gen = CertificateGenerator(adapter=adapter, store=store, settings=settings)
    verifier = CertificateVerifier(store=store, settings=settings)

    # Unknown / fake IDs rejected
    unknown = verifier.verify("VER-DOESNOTEXIST1234")
    assert unknown.is_valid is False
    assert unknown.status == "Invalid"
    assert unknown.student_name is None

    empty = verifier.verify("   ")
    assert empty.is_valid is False
    assert empty.status == "Invalid"

    # Revoked certificate reports invalid
    cert = cert_gen.generate_by_record_id(
        "rec_approved_completed", issue_date=reference_date
    ).certificate
    assert verifier.revoke_certificate(cert.certificate_id) is True

    revoked_res = verifier.verify(cert.verification_id)
    assert revoked_res.is_valid is False
    assert revoked_res.status == "Revoked"

    # Reinstating restores validity
    assert verifier.reinstate_certificate(cert.certificate_id) is True
    reinstated_res = verifier.verify(cert.verification_id)
    assert reinstated_res.is_valid is True
    assert reinstated_res.status == "Valid"
