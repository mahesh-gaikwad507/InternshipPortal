"""Tests for PyMuPDF extraction, OpenCV preprocessing, and PaddleOCR."""

from __future__ import annotations

from document_classifier import classify_document
from image_preprocessor import preprocess_for_ocr
from ocr_engine import get_ocr_engine
from pdf_extractor import PDFExtractionError, extract_pdf_text, render_pdf_pages
from tests.conftest import make_digital_pdf_bytes


def test_digital_pdf_extraction(complete_digital_pdf):
    res = extract_pdf_text(complete_digital_pdf)
    assert res.total_pages == 1
    assert res.is_fully_digital is True
    assert res.pages_needing_ocr == []
    assert "Priya Sharma" in res.combined_text
    assert "Acme Analytics" in res.combined_text


def test_multipage_digital_pdf():
    pdf_bytes = make_digital_pdf_bytes(
        [
            "Page one internship details for Student One at Company Alpha with Python skills.",
            "Page two stipend INR 15000 per month from 2026-06-01 to 2026-08-31 Remote.",
        ]
    )
    res = extract_pdf_text(pdf_bytes)
    assert res.total_pages == 2
    assert "[Page 1]" in res.combined_text
    assert "[Page 2]" in res.combined_text


def test_corrupted_and_empty_documents():
    empty_insp = classify_document(b"", filename="empty.pdf")
    assert empty_insp.is_valid is False
    assert "empty" in (empty_insp.error or "").lower()

    corrupt_pdf = classify_document(b"%PDF-corrupt-bytes", filename="bad.pdf")
    assert corrupt_pdf.is_valid is False

    corrupt_img = classify_document(b"not-an-image", filename="bad.png")
    assert corrupt_img.is_valid is False

    unsupported = classify_document(b"hello", filename="notes.docx")
    assert unsupported.is_valid is False


def test_image_ocr_clean_and_degraded(offer_png_sample, degraded_jpg_sample):
    engine = get_ocr_engine()

    prep_clean = preprocess_for_ocr(offer_png_sample)
    res_clean = engine.run_ocr(prep_clean.image_rgb)
    assert res_clean.line_count > 5
    assert res_clean.average_confidence > 0.7
    assert "Priya Sharma" in res_clean.text
    assert "Acme Analytics" in res_clean.text

    prep_deg = preprocess_for_ocr(degraded_jpg_sample)
    assert prep_deg.contrast_enhanced is True
    res_deg = engine.run_ocr(prep_deg.image_rgb)
    assert res_deg.line_count > 3
    assert "Priya" in res_deg.text or "Acme" in res_deg.text


def test_scanned_pdf_ocr(scanned_pdf_sample):
    insp = classify_document(scanned_pdf_sample, filename="scanned_offer.pdf")
    assert insp.is_valid is True
    assert insp.kind == "scanned_pdf"
    assert insp.pages_needing_ocr == [1]

    rendered = render_pdf_pages(scanned_pdf_sample, page_numbers=[1])
    assert len(rendered) == 1
    engine = get_ocr_engine()
    prep = preprocess_for_ocr(rendered[0].image_rgb)
    ocr_res = engine.run_ocr(prep.image_rgb)
    assert "Priya Sharma" in ocr_res.text
    assert "Python" in ocr_res.text
