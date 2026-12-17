"""Text normalization and OCR artifact cleanup before AI extraction."""

from __future__ import annotations

import re
import unicodedata

from utils import normalize_whitespace


def clean_extracted_text(raw_text: str | None) -> str:
    """Clean extracted PDF or OCR text while preserving dates, emails, numbers, and page markers."""
    if not raw_text:
        return ""

    # Unicode compatibility normalization (fixes ligatures like ﬁ -> fi, fullwidth chars, etc.)
    text = unicodedata.normalize("NFKC", raw_text)

    # Remove zero-width / invisible control characters except newlines and tabs
    text = re.sub(r"[\u200b-\u200f\ufeff\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = text.replace("\u00a0", " ")

    # Join words hyphenated across line breaks (e.g., "intern-\nship" -> "internship")
    # Avoid joining date ranges like "2026-\n05" or bullet lists
    text = re.sub(r"([A-Za-z]{2,})-\n([a-z]{2,})", r"\1\2", text)

    # Remove noisy repeated horizontal rules (e.g., "______" or "======")
    text = re.sub(r"^[_\-=*~]{5,}$", "", text, flags=re.MULTILINE)

    # Fix accidental spaces around '@' inside obvious email tokens from OCR
    text = re.sub(
        r"\b([A-Za-z0-9._%+-]+)\s*@\s*([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b",
        r"\1@\2",
        text,
    )

    return normalize_whitespace(text)


def merge_page_texts(page_texts: list[tuple[int, str]]) -> str:
    """Combine cleaned page texts in page order with explicit page markers."""
    chunks: list[str] = []
    for page_num, text in sorted(page_texts, key=lambda item: item[0]):
        cleaned = clean_extracted_text(text)
        if cleaned:
            chunks.append(f"[Page {page_num}]\n{cleaned}")
    return "\n\n".join(chunks).strip()
