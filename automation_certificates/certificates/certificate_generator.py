"""Automatic PDF internship certificate generator built with ReportLab.

Only generates certificates for eligible students whose internship approval/completion
status is confirmed in the existing Internship Portal data. Enforces unique certificate
IDs, unique verification IDs, embedded QR codes, and duplicate-certificate prevention.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from automation_certificates.certificates.qr_generator import QRCodeGenerator
from automation_certificates.config import (
    AutomationSettings,
    automation_settings,
    get_automation_logger,
)
from automation_certificates.integration.data_adapter import (
    InternshipDataAdapter,
    PortalInternshipRecord,
)
from automation_certificates.storage import AutomationStore, CertificateRecord, utc_now_iso

logger = get_automation_logger(__name__)


class IneligibleStudentError(ValueError):
    """Raised when a student record does not meet certificate eligibility criteria."""

    def __init__(self, record_id: str, reasons: list[str]) -> None:
        self.record_id = record_id
        self.reasons = reasons
        super().__init__(
            f"Record '{record_id}' is not eligible for a certificate: " + "; ".join(reasons)
        )


class DuplicateCertificateError(ValueError):
    """Raised when attempting to issue a duplicate certificate for an already-certified record."""

    def __init__(self, record_id: str, existing_certificate_id: str) -> None:
        self.record_id = record_id
        self.existing_certificate_id = existing_certificate_id
        super().__init__(
            f"Certificate already exists for record '{record_id}' "
            f"(certificate_id={existing_certificate_id})."
        )


@dataclass(frozen=True)
class CertificateGenerationResult:
    """Outcome of a certificate generation request."""

    certificate: CertificateRecord
    created: bool
    message: str


def _safe_file_stem(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", value.strip()).strip("_")
    return cleaned[:40] or "student"


def _format_human_date(iso_str: str) -> str:
    try:
        return datetime.strptime(iso_str.strip(), "%Y-%m-%d").strftime("%d %B %Y")
    except ValueError:
        return iso_str


def _draw_centered_wrapped_text(
    c: canvas.Canvas,
    text: str,
    center_x: float,
    start_y: float,
    max_width: float,
    font_name: str,
    font_size: float,
    line_height: float,
) -> float:
    """Wrap and draw centered text, returning the y-coordinate after the last line."""
    c.setFont(font_name, font_size)
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if c.stringWidth(trial, font_name, font_size) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)

    y = start_y
    for line in lines:
        c.drawCentredString(center_x, y, line)
        y -= line_height
    return y


class CertificateGenerator:
    """Generates professional ReportLab PDF certificates with embedded verification QR codes."""

    def __init__(
        self,
        *,
        adapter: InternshipDataAdapter | None = None,
        store: AutomationStore | None = None,
        qr_generator: QRCodeGenerator | None = None,
        settings: AutomationSettings | None = None,
    ) -> None:
        self.settings = settings or automation_settings
        self.settings.ensure_directories()
        self.store = store or AutomationStore(self.settings.db_path)
        self.adapter = adapter or InternshipDataAdapter(self.settings)
        self.qr_generator = qr_generator or QRCodeGenerator(
            store=self.store,
            settings=self.settings,
        )

    def _generate_unique_certificate_id(self, issue_date_obj: date) -> str:
        year = issue_date_obj.strftime("%Y")
        for _ in range(20):
            token = secrets.token_hex(4).upper()
            candidate = f"CERT-{year}-{token}"
            if not self.store.certificate_id_exists(candidate):
                return candidate
        raise RuntimeError("Unable to allocate a unique certificate ID.")

    def _render_certificate_pdf(
        self,
        *,
        pdf_path: Path,
        student_name: str,
        company_name: str,
        internship_role: str,
        start_date: str,
        end_date: str,
        certificate_id: str,
        verification_id: str,
        issue_date: str,
        qr_image_path: Path,
    ) -> Path:
        """Render a landscape A4 certificate PDF using ReportLab."""
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        page_w, page_h = landscape(A4)  # 841.89 x 595.28 pt
        c = canvas.Canvas(str(pdf_path), pagesize=landscape(A4))
        c.setTitle(f"Internship Certificate - {student_name} ({certificate_id})")
        c.setAuthor(self.settings.issuer_name)
        c.setSubject(f"Certificate of Internship for {student_name} at {company_name}")

        # Color palette (consistent with existing portal teal & slate theme + classic gold accent)
        teal_dark = colors.HexColor("#0B2926")
        teal_mid = colors.HexColor("#0F766E")
        teal_light = colors.HexColor("#CCFBF1")
        gold = colors.HexColor("#B8860B")
        slate = colors.HexColor("#334155")
        muted = colors.HexColor("#64748B")
        paper_bg = colors.HexColor("#FAFCFB")

        # Soft certificate background
        c.setFillColor(paper_bg)
        c.rect(0, 0, page_w, page_h, stroke=0, fill=1)

        # Top subtle header ribbon
        c.setFillColor(teal_dark)
        c.rect(0, page_h - 14 * mm, page_w, 14 * mm, stroke=0, fill=1)

        # Outer frame border
        margin_outer = 14 * mm
        c.setStrokeColor(teal_dark)
        c.setLineWidth(3.0)
        c.rect(
            margin_outer,
            margin_outer,
            page_w - 2 * margin_outer,
            page_h - 2 * margin_outer,
            stroke=1,
            fill=0,
        )

        # Inner gold accent border
        margin_inner = 18 * mm
        c.setStrokeColor(gold)
        c.setLineWidth(1.2)
        c.rect(
            margin_inner,
            margin_inner,
            page_w - 2 * margin_inner,
            page_h - 2 * margin_inner,
            stroke=1,
            fill=0,
        )

        # Decorative corner diamonds
        c.setFillColor(gold)
        for cx in (margin_inner, page_w - margin_inner):
            for cy in (margin_inner, page_h - margin_inner):
                c.circle(cx, cy, 3.2, stroke=0, fill=1)

        center_x = page_w / 2.0

        # Issuer Header
        c.setFillColor(teal_mid)
        c.setFont("Helvetica-Bold", 11)
        c.drawCentredString(center_x, page_h - 33 * mm, self.settings.issuer_name.upper())

        # Main Certificate Title
        c.setFillColor(teal_dark)
        c.setFont("Times-Bold", 34)
        c.drawCentredString(center_x, page_h - 49 * mm, "CERTIFICATE OF INTERNSHIP")

        # Gold divider under title
        c.setStrokeColor(gold)
        c.setLineWidth(1.5)
        c.line(center_x - 85 * mm, page_h - 54 * mm, center_x + 85 * mm, page_h - 54 * mm)

        # Subtitle
        c.setFillColor(slate)
        c.setFont("Helvetica", 12)
        c.drawCentredString(center_x, page_h - 65 * mm, "THIS IS TO PROUDLY CERTIFY THAT")

        # Student Name (Prominent)
        c.setFillColor(teal_dark)
        name_font_size = 28 if len(student_name) <= 28 else 22
        c.setFont("Times-BoldItalic", name_font_size)
        c.drawCentredString(center_x, page_h - 81 * mm, student_name)

        # Underline beneath student name
        name_w = min(c.stringWidth(student_name, "Times-BoldItalic", name_font_size) + 28, 180 * mm)
        c.setStrokeColor(teal_mid)
        c.setLineWidth(1.0)
        c.line(center_x - name_w / 2, page_h - 84.5 * mm, center_x + name_w / 2, page_h - 84.5 * mm)

        # Narrative body text
        human_start = _format_human_date(start_date)
        human_end = _format_human_date(end_date)
        body_text = (
            f"has successfully undertaken and completed an internship in {internship_role} "
            f"at {company_name} from {human_start} to {human_end}."
        )
        c.setFillColor(slate)
        after_y = _draw_centered_wrapped_text(
            c,
            body_text,
            center_x=center_x,
            start_y=page_h - 97 * mm,
            max_width=page_w - 72 * mm,
            font_name="Helvetica",
            font_size=13,
            line_height=19,
        )

        # Structured highlights box
        box_w = 210 * mm
        box_h = 22 * mm
        box_x = center_x - box_w / 2
        box_y = max(after_y - 25 * mm, 66 * mm)
        c.setFillColor(teal_light)
        c.setStrokeColor(teal_mid)
        c.setLineWidth(0.75)
        c.roundRect(box_x, box_y, box_w, box_h, 6, stroke=1, fill=1)

        col_centers = [
            box_x + box_w * 0.17,
            box_x + box_w * 0.50,
            box_x + box_w * 0.83,
        ]
        headers = ["ORGANIZATION", "INTERNSHIP ROLE / DOMAIN", "DURATION"]
        values = [
            company_name[:34],
            internship_role[:34],
            f"{start_date} to {end_date}",
        ]
        for cx, hdr, val in zip(col_centers, headers, values):
            c.setFillColor(teal_mid)
            c.setFont("Helvetica-Bold", 8)
            c.drawCentredString(cx, box_y + box_h - 7.5 * mm, hdr)
            c.setFillColor(teal_dark)
            c.setFont("Helvetica-Bold", 10)
            c.drawCentredString(cx, box_y + 5.5 * mm, val)

        # Footer section: Left = Certificate Metadata, Center = Signatory, Right = QR Code
        footer_base_y = 26 * mm

        # Left block: Certificate ID, Issue Date, Verification ID
        left_x = 28 * mm
        c.setFillColor(muted)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(left_x, footer_base_y + 22 * mm, "CERTIFICATE DETAILS")
        c.setFillColor(slate)
        c.setFont("Helvetica", 9)
        c.drawString(left_x, footer_base_y + 15.5 * mm, f"Certificate ID : {certificate_id}")
        c.drawString(left_x, footer_base_y + 9.5 * mm, f"Issue Date     : {_format_human_date(issue_date)}")
        c.drawString(left_x, footer_base_y + 3.5 * mm, f"Verification ID: {verification_id}")

        # Center block: Authorized Signatory
        sig_line_w = 56 * mm
        sig_y = footer_base_y + 13 * mm
        c.setStrokeColor(teal_dark)
        c.setLineWidth(0.9)
        c.line(center_x - sig_line_w / 2, sig_y, center_x + sig_line_w / 2, sig_y)
        c.setFillColor(teal_dark)
        c.setFont("Helvetica-Bold", 10.5)
        c.drawCentredString(center_x, sig_y - 5.5 * mm, self.settings.signatory_name)
        c.setFillColor(muted)
        c.setFont("Helvetica", 8.5)
        c.drawCentredString(center_x, sig_y - 10.5 * mm, self.settings.signatory_title)

        # Right block: Embedded QR code for online verification
        qr_size = 28 * mm
        qr_x = page_w - 28 * mm - qr_size
        qr_y = footer_base_y + 5 * mm
        c.setStrokeColor(teal_mid)
        c.setLineWidth(0.8)
        c.rect(qr_x - 1.5 * mm, qr_y - 1.5 * mm, qr_size + 3 * mm, qr_size + 3 * mm, stroke=1, fill=0)
        c.drawImage(
            str(qr_image_path),
            qr_x,
            qr_y,
            width=qr_size,
            height=qr_size,
            preserveAspectRatio=True,
            mask="auto",
        )
        c.setFillColor(muted)
        c.setFont("Helvetica-Bold", 7.5)
        c.drawCentredString(qr_x + qr_size / 2, footer_base_y - 1.5 * mm, "SCAN TO VERIFY")

        c.showPage()
        c.save()
        logger.info("Generated PDF certificate at %s", pdf_path)
        return pdf_path

    def generate_for_record(
        self,
        record: PortalInternshipRecord,
        *,
        issue_date: date | None = None,
        require_end_date_passed: bool | None = None,
        reference_date: date | None = None,
        raise_on_duplicate: bool = False,
    ) -> CertificateGenerationResult:
        """Generate a unique verifiable PDF certificate for a single eligible record.

        - Validates student eligibility (`Approved` status + required fields).
        - Prevents duplicate certificates for the same `record_id`.
        """
        enforce_end = (
            self.settings.require_end_date_passed
            if require_end_date_passed is None
            else require_end_date_passed
        )
        eligible, reasons = record.is_certificate_eligible(
            require_end_date_passed=enforce_end,
            reference_date=reference_date,
        )
        if not eligible:
            raise IneligibleStudentError(record.record_id, reasons)

        existing = self.store.get_certificate_by_record_id(record.record_id)
        if existing is not None:
            if raise_on_duplicate:
                raise DuplicateCertificateError(record.record_id, existing.certificate_id)
            logger.info(
                "Duplicate certificate prevented for record %s; returning existing %s",
                record.record_id,
                existing.certificate_id,
            )
            return CertificateGenerationResult(
                certificate=existing,
                created=False,
                message=f"Certificate already issued ({existing.certificate_id}); duplicate prevented.",
            )

        issue_dt = issue_date or date.today()
        issue_iso = issue_dt.isoformat()
        certificate_id = self._generate_unique_certificate_id(issue_dt)
        qr_artifact = self.qr_generator.create_qr_code()

        filename = f"{certificate_id}_{_safe_file_stem(record.student_name or 'student')}.pdf"
        pdf_path = self.settings.certificates_dir / filename

        self._render_certificate_pdf(
            pdf_path=pdf_path,
            student_name=record.student_name or "",
            company_name=record.company_name or "",
            internship_role=record.internship_role,
            start_date=record.start_date or "",
            end_date=record.end_date or "",
            certificate_id=certificate_id,
            verification_id=qr_artifact.verification_id,
            issue_date=issue_iso,
            qr_image_path=qr_artifact.qr_image_path,
        )

        cert_record = CertificateRecord(
            certificate_id=certificate_id,
            verification_id=qr_artifact.verification_id,
            record_id=record.record_id,
            student_name=record.student_name or "",
            company_name=record.company_name or "",
            internship_role=record.internship_role,
            start_date=record.start_date or "",
            end_date=record.end_date or "",
            issue_date=issue_iso,
            status="Valid",
            pdf_path=str(pdf_path),
            qr_path=str(qr_artifact.qr_image_path),
            verification_url=qr_artifact.verification_url,
            created_at=utc_now_iso(),
        )
        self.store.save_certificate(cert_record)
        return CertificateGenerationResult(
            certificate=cert_record,
            created=True,
            message=f"Issued new certificate {certificate_id}.",
        )

    def generate_by_record_id(
        self,
        record_id: str,
        *,
        issue_date: date | None = None,
        require_end_date_passed: bool | None = None,
        reference_date: date | None = None,
        raise_on_duplicate: bool = False,
    ) -> CertificateGenerationResult:
        """Look up a record from the existing portal and issue a certificate if eligible."""
        record = self.adapter.get_record_by_id(record_id)
        if record is None:
            raise LookupError(f"Internship record '{record_id}' was not found in the portal.")
        return self.generate_for_record(
            record,
            issue_date=issue_date,
            require_end_date_passed=require_end_date_passed,
            reference_date=reference_date,
            raise_on_duplicate=raise_on_duplicate,
        )

    def generate_for_all_eligible(
        self,
        *,
        issue_date: date | None = None,
        require_end_date_passed: bool | None = None,
        reference_date: date | None = None,
    ) -> list[CertificateGenerationResult]:
        """Batch-generate certificates for all eligible students without duplicates."""
        eligible_records = self.adapter.get_eligible_certificate_records(
            require_end_date_passed=require_end_date_passed,
            reference_date=reference_date,
        )
        results: list[CertificateGenerationResult] = []
        for rec in eligible_records:
            results.append(
                self.generate_for_record(
                    rec,
                    issue_date=issue_date,
                    require_end_date_passed=require_end_date_passed,
                    reference_date=reference_date,
                    raise_on_duplicate=False,
                )
            )
        return results

    def get_certificate_pdf_bytes(self, certificate_id: str) -> bytes:
        """Return downloadable PDF bytes for an issued certificate."""
        cert = self.store.get_certificate_by_certificate_id(certificate_id)
        if cert is None:
            raise FileNotFoundError(f"Certificate '{certificate_id}' does not exist.")
        pdf_path = Path(cert.pdf_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"PDF file for '{certificate_id}' is missing at {pdf_path}.")
        return pdf_path.read_bytes()

    def list_issued_certificates(self) -> list[CertificateRecord]:
        return self.store.list_certificates()
