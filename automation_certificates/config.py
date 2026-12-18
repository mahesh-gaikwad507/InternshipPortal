"""Isolated configuration for Member 4 (Automation & Certificate Management).

All sensitive credentials (SMTP username, password, etc.) are read exclusively from
environment variables and never hardcoded.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional fallback if dotenv is not installed
    load_dotenv = None

MODULE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = MODULE_DIR.parent

if load_dotenv is not None:
    # Load existing project .env if present, then module-specific .env.automation
    # without overriding already-set process environment variables.
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    load_dotenv(MODULE_DIR / ".env.automation", override=False)


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None:
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def _parse_int_tuple(value: str | None, default: tuple[int, ...]) -> tuple[int, ...]:
    if not value or not value.strip():
        return default
    parsed: list[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            parsed.append(int(part))
        except ValueError:
            continue
    return tuple(parsed) if parsed else default


def get_automation_logger(name: str) -> logging.Logger:
    """Return a consistently formatted logger for Member 4 components."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


@dataclass(frozen=True)
class SMTPConfig:
    """SMTP configuration loaded strictly from environment variables."""

    host: str = ""
    port: int = 587
    username: str = ""
    password: str = ""
    use_tls: bool = True
    use_ssl: bool = False
    from_email: str = ""
    from_name: str = "Internship Portal Automation"
    timeout_seconds: int = 15
    dry_run: bool = False

    @property
    def sender_email(self) -> str:
        """Resolved sender address (falls back to username if SMTP_FROM_EMAIL is unset)."""
        return (self.from_email or self.username).strip()

    @property
    def is_configured(self) -> bool:
        """Return True when minimum SMTP parameters required for delivery are set."""
        return bool(self.host.strip() and self.port > 0 and self.sender_email)

    @classmethod
    def from_env(cls) -> "SMTPConfig":
        """Build SMTPConfig from current environment variables."""
        return cls(
            host=os.getenv("SMTP_HOST", "").strip(),
            port=_parse_int(os.getenv("SMTP_PORT"), 587),
            username=os.getenv("SMTP_USERNAME", "").strip(),
            password=os.getenv("SMTP_PASSWORD", ""),
            use_tls=_parse_bool(os.getenv("SMTP_USE_TLS"), True),
            use_ssl=_parse_bool(os.getenv("SMTP_USE_SSL"), False),
            from_email=os.getenv("SMTP_FROM_EMAIL", "").strip(),
            from_name=os.getenv("SMTP_FROM_NAME", "Internship Portal Automation").strip(),
            timeout_seconds=_parse_int(os.getenv("SMTP_TIMEOUT"), 15),
            dry_run=_parse_bool(os.getenv("SMTP_DRY_RUN"), False),
        )


@dataclass(frozen=True)
class AutomationSettings:
    """Centralized settings for Member 4 Automation & Certificate Management."""

    project_root: Path
    module_dir: Path
    data_dir: Path

    # Read-only pointers to existing Internship Portal data locations
    existing_extracted_data_dir: Path
    existing_excel_path: Path

    # SMTP settings
    smtp: SMTPConfig

    # Certificate & QR verification settings
    verify_base_url: str = "http://localhost:8502"
    issuer_name: str = "Internship Portal Administration"
    signatory_name: str = "Program Coordinator"
    signatory_title: str = "Internship & Placement Cell"
    require_end_date_passed: bool = False

    # Reminder & APScheduler settings
    upcoming_deadline_days: tuple[int, ...] = (7, 3, 1)
    completion_reminder_days: tuple[int, ...] = (7, 3, 1, 0)
    scheduler_daily_hour: int = 9
    scheduler_daily_minute: int = 0
    scheduler_timezone: str = "UTC"
    scheduler_misfire_grace_time: int = 3600

    @property
    def db_path(self) -> Path:
        return self.data_dir / "automation_certificates.db"

    @property
    def certificates_dir(self) -> Path:
        return self.data_dir / "certificates"

    @property
    def qr_codes_dir(self) -> Path:
        return self.data_dir / "qr_codes"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"

    def ensure_directories(self) -> None:
        """Create only isolated Member 4 directories (never mutates existing folders)."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.certificates_dir.mkdir(parents=True, exist_ok=True)
        self.qr_codes_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(
        cls,
        *,
        data_dir: Path | None = None,
        existing_extracted_data_dir: Path | None = None,
        existing_excel_path: Path | None = None,
        smtp: SMTPConfig | None = None,
    ) -> "AutomationSettings":
        """Construct settings from environment variables with optional test overrides."""
        resolved_data_dir = (
            Path(data_dir)
            if data_dir is not None
            else Path(os.getenv("AUTOMATION_DATA_DIR", str(MODULE_DIR / "data")))
        )

        ext_dir = (
            Path(existing_extracted_data_dir)
            if existing_extracted_data_dir is not None
            else PROJECT_ROOT / os.getenv("EXTRACTED_DATA_DIR", "extracted_data")
        )
        excel_path = (
            Path(existing_excel_path)
            if existing_excel_path is not None
            else (
                PROJECT_ROOT
                / os.getenv("OUTPUT_DIR", "output")
                / os.getenv("EXCEL_FILENAME", "Internship_Records.xlsx")
            )
        )

        instance = cls(
            project_root=PROJECT_ROOT,
            module_dir=MODULE_DIR,
            data_dir=resolved_data_dir,
            existing_extracted_data_dir=ext_dir,
            existing_excel_path=excel_path,
            smtp=smtp if smtp is not None else SMTPConfig.from_env(),
            verify_base_url=os.getenv("CERT_VERIFY_BASE_URL", "http://localhost:8502").rstrip("/"),
            issuer_name=os.getenv("CERT_ISSUER_NAME", "Internship Portal Administration").strip(),
            signatory_name=os.getenv("CERT_SIGNATORY_NAME", "Program Coordinator").strip(),
            signatory_title=os.getenv("CERT_SIGNATORY_TITLE", "Internship & Placement Cell").strip(),
            require_end_date_passed=_parse_bool(os.getenv("CERT_REQUIRE_END_DATE_PASSED"), False),
            upcoming_deadline_days=_parse_int_tuple(
                os.getenv("REMINDER_UPCOMING_DAYS"), (7, 3, 1)
            ),
            completion_reminder_days=_parse_int_tuple(
                os.getenv("REMINDER_COMPLETION_DAYS"), (7, 3, 1, 0)
            ),
            scheduler_daily_hour=_parse_int(os.getenv("REMINDER_DAILY_HOUR"), 9),
            scheduler_daily_minute=_parse_int(os.getenv("REMINDER_DAILY_MINUTE"), 0),
            scheduler_timezone=os.getenv("SCHEDULER_TIMEZONE", "UTC").strip() or "UTC",
            scheduler_misfire_grace_time=_parse_int(
                os.getenv("SCHEDULER_MISFIRE_GRACE_TIME"), 3600
            ),
        )
        return instance


automation_settings = AutomationSettings.from_env()
