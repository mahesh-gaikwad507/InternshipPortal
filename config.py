"""Centralized configuration for the Internship Document-to-Excel AI Application."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    """Parse boolean environment strings safely."""
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    """Parse integer environment strings safely."""
    if value is None:
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables and defaults."""

    base_dir: Path = BASE_DIR
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    ollama_primary_model: str = os.getenv("OLLAMA_PRIMARY_MODEL", "qwen2.5:7b")
    ollama_secondary_model: str = os.getenv("OLLAMA_SECONDARY_MODEL", "civime-qwen2.5:7b")
    ollama_timeout: int = _parse_int(os.getenv("OLLAMA_TIMEOUT"), 120)

    ocr_lang: str = os.getenv("OCR_LANG", "en")
    ocr_version: str = os.getenv("OCR_VERSION", "PP-OCRv4")
    ocr_use_gpu: bool = _parse_bool(os.getenv("OCR_USE_GPU"), False)
    pdf_render_dpi: int = _parse_int(os.getenv("PDF_RENDER_DPI"), 180)
    digital_pdf_min_chars_per_page: int = _parse_int(
        os.getenv("DIGITAL_PDF_MIN_CHARS_PER_PAGE"), 40
    )

    output_dir: Path = BASE_DIR / os.getenv("OUTPUT_DIR", "output")
    excel_filename: str = os.getenv("EXCEL_FILENAME", "Internship_Records.xlsx")
    extracted_data_dir: Path = BASE_DIR / os.getenv("EXTRACTED_DATA_DIR", "extracted_data")
    temp_upload_dir: Path = BASE_DIR / os.getenv("TEMP_UPLOAD_DIR", "uploads")

    supported_extensions: tuple[str, ...] = (".pdf", ".jpg", ".jpeg", ".png")
    image_extensions: tuple[str, ...] = (".jpg", ".jpeg", ".png")

    excel_columns: list[str] = field(
        default_factory=lambda: [
            "Student Name",
            "Company Name",
            "Internship Start Date",
            "Internship End Date",
            "Stipend",
            "Internship Mode",
            "Domain",
            "Explicit Skills",
            "Inferred Skills",
            "Student Mobile Number",
            "Student Email ID",
            "Source Document",
            "Processing Date",
            "Review Status",
        ]
    )

    @property
    def excel_path(self) -> Path:
        """Full path to the consolidated Excel workbook."""
        return self.output_dir / self.excel_filename

    @property
    def history_path(self) -> Path:
        """Path to the persistent document processing history log."""
        return self.extracted_data_dir / "_processing_history.json"

    def ensure_directories(self) -> None:
        """Ensure required workspace directories exist."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.extracted_data_dir.mkdir(parents=True, exist_ok=True)
        self.temp_upload_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_directories()
