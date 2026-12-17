"""Shared utility functions for hashing, file inspection, and formatting."""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import settings

MISSING_DISPLAY = "Not Specified"


def get_logger(name: str) -> logging.Logger:
    """Return a consistently configured logger."""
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


def compute_sha256_bytes(data: bytes) -> str:
    """Compute hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(file_path: str | Path, chunk_size: int = 65536) -> str:
    """Compute hex SHA-256 digest of a file."""
    hasher = hashlib.sha256()
    with Path(file_path).open("rb") as fh:
        while chunk := fh.read(chunk_size):
            hasher.update(chunk)
    return hasher.hexdigest()


def is_supported_file(filename: str | Path) -> bool:
    """Check if filename has a supported document extension."""
    return Path(filename).suffix.lower() in settings.supported_extensions


def is_image_file(filename: str | Path) -> bool:
    """Check if filename has a supported image extension."""
    return Path(filename).suffix.lower() in settings.image_extensions


def is_pdf_file(filename: str | Path) -> bool:
    """Check if filename is a PDF."""
    return Path(filename).suffix.lower() == ".pdf"


def sanitize_filename(filename: str) -> str:
    """Sanitize an uploaded filename to prevent path traversal and invalid chars."""
    base = Path(filename).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base).strip("._")
    return cleaned or "document"


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def local_today_str() -> str:
    """Return local date formatted as YYYY-MM-DD."""
    return datetime.now().strftime("%Y-%m-%d")


def format_display_value(value: Any) -> str:
    """Convert missing or empty field values to 'Not Specified'."""
    if value is None:
        return MISSING_DISPLAY
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else MISSING_DISPLAY
    if isinstance(value, (list, tuple, set)):
        items = [str(item).strip() for item in value if str(item).strip()]
        return ", ".join(items) if items else MISSING_DISPLAY
    return str(value)


def normalize_whitespace(text: str | None) -> str:
    """Collapse excessive whitespace while preserving readable line breaks."""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    collapsed = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", collapsed).strip()
