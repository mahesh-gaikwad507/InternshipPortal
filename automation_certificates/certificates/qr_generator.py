"""QR code generator for unique, scannable certificate verification links."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

import qrcode
from qrcode.constants import ERROR_CORRECT_H

from automation_certificates.config import (
    AutomationSettings,
    automation_settings,
    get_automation_logger,
)
from automation_certificates.storage import AutomationStore

logger = get_automation_logger(__name__)


@dataclass(frozen=True)
class QRCodeArtifact:
    """Generated QR code metadata and file location."""

    verification_id: str
    verification_url: str
    qr_image_path: Path


class QRCodeGenerator:
    """Generates collision-free verification IDs and high-contrast PNG QR codes."""

    def __init__(
        self,
        *,
        store: AutomationStore | None = None,
        settings: AutomationSettings | None = None,
    ) -> None:
        self.settings = settings or automation_settings
        self.settings.ensure_directories()
        self.store = store or AutomationStore(self.settings.db_path)

    def generate_unique_verification_id(self, *, max_attempts: int = 20) -> str:
        """Generate a unique cryptographic verification ID (e.g., VER-A1B2C3D4E5F67890)."""
        for _ in range(max_attempts):
            token = secrets.token_hex(8).upper()
            candidate = f"VER-{token}"
            if not self.store.verification_id_exists(candidate):
                return candidate
        raise RuntimeError("Unable to allocate a unique verification ID after maximum retries.")

    def build_verification_url(self, verification_id: str) -> str:
        """Build the scannable verification URL pointing to the verification view."""
        base = self.settings.verify_base_url.rstrip("/")
        query = urlencode({"verify": verification_id})
        return f"{base}/?{query}"

    def create_qr_code(
        self,
        *,
        verification_id: str | None = None,
        output_dir: Path | None = None,
        box_size: int = 8,
        border: int = 2,
    ) -> QRCodeArtifact:
        """Create a high-error-correction QR code PNG for a certificate verification ID."""
        if verification_id is None:
            ver_id = self.generate_unique_verification_id()
        else:
            ver_id = verification_id.strip().upper()
            if not ver_id:
                raise ValueError("verification_id cannot be empty.")
            if self.store.verification_id_exists(ver_id):
                raise ValueError(f"Duplicate verification_id detected: '{ver_id}' already exists.")

        verification_url = self.build_verification_url(ver_id)

        target_dir = Path(output_dir) if output_dir is not None else self.settings.qr_codes_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        qr_path = target_dir / f"qr_{ver_id}.png"

        qr = qrcode.QRCode(
            version=None,
            error_correction=ERROR_CORRECT_H,
            box_size=box_size,
            border=border,
        )
        qr.add_data(verification_url)
        qr.make(fit=True)

        img = qr.make_image(fill_color="#0b2926", back_color="#ffffff").convert("RGB")
        img.save(qr_path, format="PNG")
        logger.info("Generated QR code at %s for %s", qr_path, ver_id)

        return QRCodeArtifact(
            verification_id=ver_id,
            verification_url=verification_url,
            qr_image_path=qr_path,
        )
