"""QR-based certificate verification engine.

Verifies certificates using the isolated generated certificate registry and returns
strictly non-confidential public fields (never exposing student email, phone, or stipend).
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from automation_certificates.config import AutomationSettings, automation_settings
from automation_certificates.storage import AutomationStore, CertificateRecord


@dataclass(frozen=True)
class VerificationResult:
    """Public verification response safe for external display."""

    is_valid: bool
    status: str  # "Valid", "Revoked", "Invalid"
    message: str
    certificate_id: str | None = None
    verification_id: str | None = None
    student_name: str | None = None
    company_name: str | None = None
    internship_role: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    issue_date: str | None = None

    def to_public_dict(self) -> dict[str, object]:
        """Return strictly non-confidential fields for JSON/UI display."""
        payload: dict[str, object] = {
            "is_valid": self.is_valid,
            "status": self.status,
            "message": self.message,
        }
        if self.certificate_id is not None:
            payload.update(
                {
                    "certificate_id": self.certificate_id,
                    "verification_id": self.verification_id,
                    "student_name": self.student_name,
                    "company_name": self.company_name,
                    "internship_role": self.internship_role,
                    "start_date": self.start_date,
                    "end_date": self.end_date,
                    "issue_date": self.issue_date,
                }
            )
        return payload


class CertificateVerifier:
    """Validates scanned QR payloads, verification IDs, or certificate IDs."""

    def __init__(
        self,
        *,
        store: AutomationStore | None = None,
        settings: AutomationSettings | None = None,
    ) -> None:
        self.settings = settings or automation_settings
        self.store = store or AutomationStore(self.settings.db_path)

    @staticmethod
    def extract_identifier(raw_input: str | None) -> str:
        """Extract verification ID or certificate ID from a raw code or scanned QR URL."""
        if not raw_input:
            return ""
        cleaned = raw_input.strip()
        if "://" in cleaned or "?" in cleaned:
            parsed = urlparse(cleaned)
            params = parse_qs(parsed.query)
            for key in ("verify", "verification_id", "cert", "certificate_id", "id"):
                vals = params.get(key)
                if vals and vals[0].strip():
                    return vals[0].strip()
        return cleaned

    def _build_result_from_record(self, cert: CertificateRecord) -> VerificationResult:
        if cert.status == "Valid":
            return VerificationResult(
                is_valid=True,
                status="Valid",
                message="Certificate is authentic and currently valid.",
                certificate_id=cert.certificate_id,
                verification_id=cert.verification_id,
                student_name=cert.student_name,
                company_name=cert.company_name,
                internship_role=cert.internship_role,
                start_date=cert.start_date,
                end_date=cert.end_date,
                issue_date=cert.issue_date,
            )
        return VerificationResult(
            is_valid=False,
            status=cert.status,
            message=f"Certificate was found but its status is '{cert.status}'.",
            certificate_id=cert.certificate_id,
            verification_id=cert.verification_id,
            student_name=cert.student_name,
            company_name=cert.company_name,
            internship_role=cert.internship_role,
            start_date=cert.start_date,
            end_date=cert.end_date,
            issue_date=cert.issue_date,
        )

    def verify_by_verification_id(self, raw_verification_id: str | None) -> VerificationResult:
        """Verify a certificate by its unique QR verification ID (or scanned QR URL)."""
        token = self.extract_identifier(raw_verification_id)
        if not token:
            return VerificationResult(
                is_valid=False,
                status="Invalid",
                message="No verification ID provided.",
            )
        cert = self.store.get_certificate_by_verification_id(token)
        if cert is None:
            return VerificationResult(
                is_valid=False,
                status="Invalid",
                message="Invalid verification ID. No matching certificate record was found.",
            )
        return self._build_result_from_record(cert)

    def verify_by_certificate_id(self, raw_certificate_id: str | None) -> VerificationResult:
        """Verify a certificate by its printed Certificate ID."""
        token = self.extract_identifier(raw_certificate_id)
        if not token:
            return VerificationResult(
                is_valid=False,
                status="Invalid",
                message="No certificate ID provided.",
            )
        cert = self.store.get_certificate_by_certificate_id(token)
        if cert is None:
            return VerificationResult(
                is_valid=False,
                status="Invalid",
                message="Invalid certificate ID. No matching certificate record was found.",
            )
        return self._build_result_from_record(cert)

    def verify(self, identifier_or_qr_payload: str | None) -> VerificationResult:
        """Verify using either a scanned QR URL, verification ID, or certificate ID."""
        token = self.extract_identifier(identifier_or_qr_payload)
        if not token:
            return VerificationResult(
                is_valid=False,
                status="Invalid",
                message="Please provide a valid Verification ID, Certificate ID, or QR code URL.",
            )
        cert = self.store.get_certificate_by_verification_id(token)
        if cert is None:
            cert = self.store.get_certificate_by_certificate_id(token)
        if cert is None:
            return VerificationResult(
                is_valid=False,
                status="Invalid",
                message="Certificate not found. The provided ID is invalid or unrecognized.",
            )
        return self._build_result_from_record(cert)

    def revoke_certificate(self, certificate_id: str) -> bool:
        """Mark an issued certificate as Revoked so subsequent scans report it invalid."""
        return self.store.update_certificate_status(certificate_id, "Revoked")

    def reinstate_certificate(self, certificate_id: str) -> bool:
        """Reinstate a previously revoked certificate to Valid status."""
        return self.store.update_certificate_status(certificate_id, "Valid")
