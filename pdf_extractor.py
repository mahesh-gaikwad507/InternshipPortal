"""PDF text extraction and page rendering using PyMuPDF."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Union

import pymupdf
import numpy as np

from config import settings
from utils import get_logger

logger = get_logger(__name__)

PDFSource = Union[str, Path, bytes]


class PDFExtractionError(RuntimeError):
    """Raised when a PDF cannot be opened or processed."""


@dataclass
class PDFPageText:
    """Extracted text and metadata for a single PDF page."""

    page_number: int
    text: str
    char_count: int
    image_count: int
    needs_ocr: bool


@dataclass
class PDFExtractionResult:
    """Complete text extraction result across all pages of a PDF."""

    total_pages: int
    pages: list[PDFPageText] = field(default_factory=list)
    total_chars: int = 0
    pages_needing_ocr: list[int] = field(default_factory=list)

    @property
    def is_fully_digital(self) -> bool:
        """True if every page has selectable text above threshold."""
        return self.total_pages > 0 and len(self.pages_needing_ocr) == 0

    @property
    def is_scanned(self) -> bool:
        """True if every page requires OCR."""
        return self.total_pages > 0 and len(self.pages_needing_ocr) == self.total_pages

    @property
    def combined_text(self) -> str:
        """Return selectable text combined with page markers."""
        parts: list[str] = []
        for page in self.pages:
            if page.text.strip():
                parts.append(f"[Page {page.page_number}]\n{page.text.strip()}")
        return "\n\n".join(parts)


@dataclass
class RenderedPDFPage:
    """A PDF page rasterized to an RGB image array."""

    page_number: int
    image_rgb: np.ndarray
    dpi: int


def _open_pdf_document(source: PDFSource) -> pymupdf.Document:
    """Open a PDF from a filesystem path or raw bytes."""
    try:
        if isinstance(source, (bytes, bytearray)):
            if len(source) == 0:
                raise PDFExtractionError("PDF file is empty (0 bytes).")
            doc = pymupdf.open(stream=bytes(source), filetype="pdf")
        else:
            path = Path(source)
            if not path.exists():
                raise PDFExtractionError(f"PDF file not found: {path}")
            if path.stat().st_size == 0:
                raise PDFExtractionError(f"PDF file is empty (0 bytes): {path.name}")
            doc = pymupdf.open(str(path))
    except PDFExtractionError:
        raise
    except Exception as exc:
        raise PDFExtractionError(f"Failed to open PDF (corrupted or invalid): {exc}") from exc

    if doc.is_encrypted:
        doc.close()
        raise PDFExtractionError("PDF is password-protected / encrypted and cannot be read.")
    if doc.page_count == 0:
        doc.close()
        raise PDFExtractionError("PDF contains 0 pages.")
    return doc


def extract_pdf_text(
    source: PDFSource,
    min_chars_per_page: int | None = None,
) -> PDFExtractionResult:
    """Extract selectable text per page from a PDF and flag pages needing OCR."""
    threshold = (
        min_chars_per_page
        if min_chars_per_page is not None
        else settings.digital_pdf_min_chars_per_page
    )
    doc = _open_pdf_document(source)
    pages: list[PDFPageText] = []
    pages_needing_ocr: list[int] = []
    total_chars = 0

    try:
        for idx in range(doc.page_count):
            page = doc.load_page(idx)
            raw_text = page.get_text("text") or ""
            stripped = raw_text.strip()
            char_count = len(stripped)
            image_count = len(page.get_images(full=False))
            needs_ocr = char_count < threshold

            page_number = idx + 1
            if needs_ocr:
                pages_needing_ocr.append(page_number)
            total_chars += char_count
            pages.append(
                PDFPageText(
                    page_number=page_number,
                    text=stripped,
                    char_count=char_count,
                    image_count=image_count,
                    needs_ocr=needs_ocr,
                )
            )
    finally:
        doc.close()

    return PDFExtractionResult(
        total_pages=len(pages),
        pages=pages,
        total_chars=total_chars,
        pages_needing_ocr=pages_needing_ocr,
    )


def render_pdf_pages(
    source: PDFSource,
    dpi: int | None = None,
    page_numbers: list[int] | None = None,
) -> list[RenderedPDFPage]:
    """Render selected (or all) 1-based PDF pages into RGB numpy arrays."""
    render_dpi = dpi or settings.pdf_render_dpi
    doc = _open_pdf_document(source)
    rendered: list[RenderedPDFPage] = []

    try:
        target_pages = (
            page_numbers
            if page_numbers is not None
            else list(range(1, doc.page_count + 1))
        )
        for page_num in target_pages:
            if page_num < 1 or page_num > doc.page_count:
                logger.warning("Skipping out-of-range page %s (total=%s)", page_num, doc.page_count)
                continue
            page = doc.load_page(page_num - 1)
            pix = page.get_pixmap(dpi=render_dpi, alpha=False)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
            if pix.n == 4:
                img = img[:, :, :3]
            elif pix.n == 1:
                img = np.repeat(img, 3, axis=2)
            rendered.append(
                RenderedPDFPage(
                    page_number=page_num,
                    image_rgb=np.ascontiguousarray(img),
                    dpi=render_dpi,
                )
            )
    finally:
        doc.close()

    return rendered
