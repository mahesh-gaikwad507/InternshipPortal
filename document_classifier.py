"""Document type inspection and classification (digital PDF, scanned PDF, hybrid PDF, image)."""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Literal, Union

from PIL import Image, UnidentifiedImageError

from pdf_extractor import PDFExtractionError, PDFExtractionResult, extract_pdf_text
from utils import is_image_file, is_pdf_file, is_supported_file

DocumentKind = Literal["digital_pdf", "scanned_pdf", "hybrid_pdf", "image", "invalid"]
DocumentSource = Union[str, Path, bytes]


@dataclass
class DocumentInspection:
    """Result of validating and classifying an input document."""

    filename: str
    is_valid: bool
    kind: DocumentKind
    page_count: int = 0
    pages_needing_ocr: list[int] = field(default_factory=list)
    pdf_extraction: PDFExtractionResult | None = None
    error: str | None = None


def _read_bytes(source: DocumentSource) -> tuple[bytes, str]:
    """Read raw bytes and determine filename from path or bytes."""
    if isinstance(source, (bytes, bytearray)):
        return bytes(source), "uploaded_document"
    path = Path(source)
    if not path.exists():
        raise FileNotFoundError(f"File does not exist: {path}")
    return path.read_bytes(), path.name


def classify_document(
    source: DocumentSource,
    filename: str | None = None,
) -> DocumentInspection:
    """Validate an uploaded document and classify its processing strategy."""
    try:
        raw_bytes, inferred_name = _read_bytes(source)
    except Exception as exc:
        return DocumentInspection(
            filename=filename or "unknown",
            is_valid=False,
            kind="invalid",
            error=f"Could not read file: {exc}",
        )

    doc_name = filename or inferred_name
    if not is_supported_file(doc_name):
        return DocumentInspection(
            filename=doc_name,
            is_valid=False,
            kind="invalid",
            error=f"Unsupported file format for '{doc_name}'. Supported: PDF, JPG, JPEG, PNG.",
        )

    if len(raw_bytes) == 0:
        return DocumentInspection(
            filename=doc_name,
            is_valid=False,
            kind="invalid",
            error=f"File '{doc_name}' is empty (0 bytes).",
        )

    if is_pdf_file(doc_name):
        try:
            pdf_result = extract_pdf_text(raw_bytes)
        except PDFExtractionError as exc:
            return DocumentInspection(
                filename=doc_name,
                is_valid=False,
                kind="invalid",
                error=str(exc),
            )

        if pdf_result.is_fully_digital:
            kind: DocumentKind = "digital_pdf"
        elif pdf_result.is_scanned:
            kind = "scanned_pdf"
        else:
            kind = "hybrid_pdf"

        return DocumentInspection(
            filename=doc_name,
            is_valid=True,
            kind=kind,
            page_count=pdf_result.total_pages,
            pages_needing_ocr=pdf_result.pages_needing_ocr,
            pdf_extraction=pdf_result,
        )

    if is_image_file(doc_name):
        try:
            with Image.open(BytesIO(raw_bytes)) as img:
                img.verify()
            with Image.open(BytesIO(raw_bytes)) as img:
                width, height = img.size
            if width < 10 or height < 10:
                return DocumentInspection(
                    filename=doc_name,
                    is_valid=False,
                    kind="invalid",
                    error=f"Image '{doc_name}' dimensions ({width}x{height}) are too small.",
                )
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            return DocumentInspection(
                filename=doc_name,
                is_valid=False,
                kind="invalid",
                error=f"Corrupted or unreadable image '{doc_name}': {exc}",
            )

        return DocumentInspection(
            filename=doc_name,
            is_valid=True,
            kind="image",
            page_count=1,
            pages_needing_ocr=[1],
        )

    return DocumentInspection(
        filename=doc_name,
        is_valid=False,
        kind="invalid",
        error=f"Unsupported document type for '{doc_name}'.",
    )
