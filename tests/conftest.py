"""Shared synthetic document generators and test fixtures."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

COMPLETE_OFFER_TEXT = """
ACME ANALYTICS PRIVATE LIMITED
Offer Reference: ACM/INT/2026/104
Date of Issue: 2026-04-10

Dear Priya Sharma,

We are pleased to offer you an internship with Acme Analytics Private Limited
as a Data Science Intern in the Artificial Intelligence & Data Science domain.

Internship Details:
- Start Date: 15 May 2026
- End Date: 15 August 2026
- Internship Mode: Hybrid
- Monthly Stipend: INR 20,000 per month
- Required Skills: Python, SQL, Pandas, Scikit-Learn

Candidate Contact Details Recorded:
Email: priya.sharma.student@example.edu
Mobile: +91 9876543210

Responsibilities include building predictive churn models, preparing dashboards,
and collaborating with product engineers on REST APIs.

For queries contact HR at hr@acmeanalytics.example.com.
"""

INCOMPLETE_OFFER_TEXT = """
BLUEWAVE TECHNOLOGIES
Internship Confirmation Letter

This is to confirm that Rohan Verma has been selected for an internship
with BlueWave Technologies in Web Development.
Additional internship details will be shared in the onboarding packet.
Contact: +91 9123456789
"""


def make_digital_pdf_bytes(pages_text: list[str]) -> bytes:
    """Create a multi-page digital PDF with selectable text."""
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page(width=595, height=842)
        page.insert_textbox(
            pymupdf.Rect(50, 50, 545, 792),
            text.strip(),
            fontsize=11,
            fontname="helv",
        )
    data = doc.tobytes()
    doc.close()
    return data


def _render_text_image_pil(text: str, width: int = 1200, height: int = 1500) -> Image.Image:
    """Render clean high-DPI document text onto a white RGB PIL image."""
    img = Image.new("RGB", (width, height), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
    except OSError:
        font = ImageFont.load_default()

    y = 60
    for line in text.strip().splitlines():
        draw.text((60, y), line, fill=(15, 15, 15), font=font)
        y += 42
    return img


def make_offer_image_bytes(
    text: str,
    fmt: str = "PNG",
    rotate_deg: float = 0.0,
    low_contrast: bool = False,
    add_noise: bool = False,
) -> bytes:
    """Create a synthetic offer letter image (optionally rotated, noisy, or low contrast)."""
    pil_img = _render_text_image_pil(text)
    arr = np.array(pil_img, dtype=np.uint8)

    if low_contrast:
        # Compress contrast into light gray washout
        arr = np.clip(arr * 0.35 + 135, 0, 255).astype(np.uint8)

    if add_noise:
        rng = np.random.default_rng(42)
        noise = rng.normal(0, 12, arr.shape).astype(np.int16)
        arr = np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    if abs(rotate_deg) > 0.1:
        h, w = arr.shape[:2]
        mat = cv2.getRotationMatrix2D((w / 2, h / 2), rotate_deg, 1.0)
        arr = cv2.warpAffine(
            arr,
            mat,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(255, 255, 255),
        )

    out_pil = Image.fromarray(arr)
    buf = BytesIO()
    out_pil.save(buf, format=fmt)
    return buf.getvalue()


def make_scanned_pdf_bytes(pages_text: list[str]) -> bytes:
    """Create a PDF whose pages are embedded raster images with zero selectable text."""
    doc = pymupdf.open()
    for text in pages_text:
        img_bytes = make_offer_image_bytes(text, fmt="PNG")
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=img_bytes)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def complete_digital_pdf() -> bytes:
    return make_digital_pdf_bytes([COMPLETE_OFFER_TEXT])


@pytest.fixture
def incomplete_digital_pdf() -> bytes:
    return make_digital_pdf_bytes([INCOMPLETE_OFFER_TEXT])


@pytest.fixture
def scanned_pdf_sample() -> bytes:
    return make_scanned_pdf_bytes([COMPLETE_OFFER_TEXT])


@pytest.fixture
def offer_png_sample() -> bytes:
    return make_offer_image_bytes(COMPLETE_OFFER_TEXT, fmt="PNG")


@pytest.fixture
def degraded_jpg_sample() -> bytes:
    return make_offer_image_bytes(
        COMPLETE_OFFER_TEXT,
        fmt="JPEG",
        rotate_deg=4.5,
        low_contrast=True,
        add_noise=True,
    )
