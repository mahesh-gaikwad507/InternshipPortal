"""Shared mock fixtures for Member 4 tests.

All tests run against temporary directories and synthetic mock records matching the
existing Internship Portal's `schemas.py` JSON format, so real project data is never touched.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from automation_certificates.config import AutomationSettings, SMTPConfig
from automation_certificates.integration.data_adapter import InternshipDataAdapter
from automation_certificates.reminders.scheduler import InternshipReminderScheduler
from automation_certificates.storage import AutomationStore


def build_mock_portal_queue(reference_date: date) -> list[dict[str, Any]]:
    """Build synthetic records matching existing `extracted_data/_review_queue.json`."""
    upcoming_start = (reference_date + timedelta(days=3)).isoformat()
    upcoming_end = (reference_date + timedelta(days=93)).isoformat()

    ending_soon_start = (reference_date - timedelta(days=87)).isoformat()
    ending_soon_end = (reference_date + timedelta(days=3)).isoformat()

    completed_start = (reference_date - timedelta(days=120)).isoformat()
    completed_end = (reference_date - timedelta(days=30)).isoformat()

    pending_start = (reference_date + timedelta(days=2)).isoformat()
    pending_end = (reference_date + timedelta(days=62)).isoformat()

    return [
        {
            "record_id": "rec_approved_completed",
            "source_document": "priya_offer.pdf",
            "file_hash": "a1b2c3d4e5f60001",
            "extraction_timestamp": "2026-04-10T10:00:00+00:00",
            "processing_date": "2026-04-10",
            "extracted_data": {
                "student_name": "Priya Sharma",
                "company_name": "Acme Analytics Private Limited",
                "start_date": completed_start,
                "end_date": completed_end,
                "stipend": "INR 20,000 per month",
                "internship_mode": "Hybrid",
                "domain": "Artificial Intelligence & Data Science",
                "skills": {
                    "explicit": ["Python", "SQL", "Pandas"],
                    "inferred": ["Machine Learning", "REST APIs"],
                },
                "mobile_number": "+919876543210",
                "email_id": "priya.sharma@example.edu",
            },
            "validation_status": "valid",
            "validation_warnings": [],
            "missing_fields": [],
            "review_status": "Approved",
            "ocr_metadata": {"source": "digital_pdf"},
            "duplicate_info": {},
            "raw_text_preview": "",
            "excel_synced": True,
        },
        {
            "record_id": "rec_approved_ending_soon",
            "source_document": "aarav_offer.pdf",
            "file_hash": "a1b2c3d4e5f60002",
            "extraction_timestamp": "2026-04-12T10:00:00+00:00",
            "processing_date": "2026-04-12",
            "extracted_data": {
                "student_name": "Aarav Mehta",
                "company_name": "NovaCloud Systems",
                "start_date": ending_soon_start,
                "end_date": ending_soon_end,
                "stipend": "INR 25,000 per month",
                "internship_mode": "Remote",
                "domain": "Cloud & DevOps Engineering",
                "skills": {
                    "explicit": ["Docker", "Kubernetes", "Python"],
                    "inferred": ["CI/CD"],
                },
                "mobile_number": "+919811122233",
                "email_id": "aarav.mehta@example.edu",
            },
            "validation_status": "valid",
            "validation_warnings": [],
            "missing_fields": [],
            "review_status": "Approved",
            "ocr_metadata": {"source": "digital_pdf"},
            "duplicate_info": {},
            "raw_text_preview": "",
            "excel_synced": True,
        },
        {
            "record_id": "rec_approved_upcoming",
            "source_document": "meera_offer.pdf",
            "file_hash": "a1b2c3d4e5f60003",
            "extraction_timestamp": "2026-04-15T10:00:00+00:00",
            "processing_date": "2026-04-15",
            "extracted_data": {
                "student_name": "Meera Nair",
                "company_name": "FinEdge Solutions",
                "start_date": upcoming_start,
                "end_date": upcoming_end,
                "stipend": "INR 18,000 per month",
                "internship_mode": "Onsite",
                "domain": "Backend Software Engineering",
                "skills": {
                    "explicit": ["Java", "PostgreSQL"],
                    "inferred": ["Microservices"],
                },
                "mobile_number": "+919800011122",
                "email_id": "meera.nair@example.edu",
            },
            "validation_status": "valid",
            "validation_warnings": [],
            "missing_fields": [],
            "review_status": "Approved",
            "ocr_metadata": {"source": "digital_pdf"},
            "duplicate_info": {},
            "raw_text_preview": "",
            "excel_synced": True,
        },
        {
            "record_id": "rec_pending_review",
            "source_document": "rohan_offer.pdf",
            "file_hash": "a1b2c3d4e5f60004",
            "extraction_timestamp": "2026-04-16T10:00:00+00:00",
            "processing_date": "2026-04-16",
            "extracted_data": {
                "student_name": "Rohan Verma",
                "company_name": "BlueWave Technologies",
                "start_date": pending_start,
                "end_date": pending_end,
                "stipend": None,
                "internship_mode": "Remote",
                "domain": "Web Development",
                "skills": {"explicit": ["React", "TypeScript"], "inferred": []},
                "mobile_number": "+919123456789",
                "email_id": "rohan.verma@example.edu",
            },
            "validation_status": "valid_with_warnings",
            "validation_warnings": ["Stipend missing"],
            "missing_fields": ["Stipend"],
            "review_status": "Pending Review",
            "ocr_metadata": {"source": "image_ocr"},
            "duplicate_info": {},
            "raw_text_preview": "",
            "excel_synced": False,
        },
        {
            "record_id": "rec_rejected",
            "source_document": "kabir_offer.pdf",
            "file_hash": "a1b2c3d4e5f60005",
            "extraction_timestamp": "2026-04-17T10:00:00+00:00",
            "processing_date": "2026-04-17",
            "extracted_data": {
                "student_name": "Kabir Das",
                "company_name": "Invalid Corp",
                "start_date": completed_start,
                "end_date": completed_end,
                "stipend": "Unpaid",
                "internship_mode": "Onsite",
                "domain": "Marketing",
                "skills": {"explicit": [], "inferred": []},
                "mobile_number": None,
                "email_id": "kabir.das@example.edu",
            },
            "validation_status": "valid_with_warnings",
            "validation_warnings": [],
            "missing_fields": [],
            "review_status": "Rejected",
            "ocr_metadata": {},
            "duplicate_info": {},
            "raw_text_preview": "",
            "excel_synced": False,
        },
    ]


class FakeSMTPServer:
    """In-memory mock SMTP server capturing sent messages and verifying TLS/login flow."""

    def __init__(self, host: str, port: int, timeout: int = 15, context=None) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.context = context
        self.tls_started = False
        self.logged_in_as: tuple[str, str] | None = None
        self.sent_messages: list[Any] = []

    def __enter__(self) -> "FakeSMTPServer":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        return None

    def ehlo(self) -> tuple[int, bytes]:
        return (250, b"OK")

    def starttls(self, context=None) -> tuple[int, bytes]:
        self.tls_started = True
        return (220, b"Ready")

    def login(self, username: str, password: str) -> tuple[int, bytes]:
        self.logged_in_as = (username, password)
        return (235, b"Authenticated")

    def send_message(self, msg: Any) -> dict[str, Any]:
        self.sent_messages.append(msg)
        return {}


@pytest.fixture
def reference_date() -> date:
    return date(2026, 6, 1)


@pytest.fixture
def isolated_env(tmp_path: Path, reference_date: date):
    """Create an isolated portal directory, Member 4 settings, store, and adapter."""
    portal_extracted = tmp_path / "portal_extracted_data"
    portal_extracted.mkdir(parents=True, exist_ok=True)
    queue_file = portal_extracted / "_review_queue.json"
    queue_file.write_text(
        json.dumps(build_mock_portal_queue(reference_date), indent=2),
        encoding="utf-8",
    )

    automation_data = tmp_path / "automation_data"
    smtp_cfg = SMTPConfig(
        host="smtp.mock.local",
        port=587,
        username="portal@mock.local",
        password="mock-secret-password",
        use_tls=True,
        use_ssl=False,
        from_email="portal@mock.local",
        from_name="Internship Portal Test",
        dry_run=False,
    )
    settings = AutomationSettings.from_env(
        data_dir=automation_data,
        existing_extracted_data_dir=portal_extracted,
        existing_excel_path=tmp_path / "portal_output" / "Internship_Records.xlsx",
        smtp=smtp_cfg,
    )
    settings.ensure_directories()
    store = AutomationStore(settings.db_path)
    adapter = InternshipDataAdapter(settings)
    yield settings, store, adapter
    InternshipReminderScheduler.reset_singleton()
