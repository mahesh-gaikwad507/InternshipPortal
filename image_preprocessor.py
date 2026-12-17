"""OpenCV and Pillow image preprocessing for robust OCR on noisy, rotated, or low-contrast images."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Union

import cv2
import numpy as np
from PIL import Image, ImageOps

ImageSource = Union[str, Path, bytes, np.ndarray]


@dataclass
class PreprocessedImage:
    """Container for a preprocessed image and diagnostic metadata."""

    image_rgb: np.ndarray
    original_width: int
    original_height: int
    processed_width: int
    processed_height: int
    skew_angle_deg: float
    upscaled: bool
    contrast_enhanced: bool
    denoised: bool

    def to_dict(self) -> dict[str, Any]:
        """Serialize preprocessing metadata."""
        return {
            "original_size": [self.original_width, self.original_height],
            "processed_size": [self.processed_width, self.processed_height],
            "skew_angle_deg": round(self.skew_angle_deg, 2),
            "upscaled": self.upscaled,
            "contrast_enhanced": self.contrast_enhanced,
            "denoised": self.denoised,
        }


def load_image_rgb(source: ImageSource) -> np.ndarray:
    """Load an image from path, bytes, or numpy array as RGB uint8, respecting EXIF orientation."""
    if isinstance(source, np.ndarray):
        if source.ndim == 2:
            return cv2.cvtColor(source, cv2.COLOR_GRAY2RGB)
        if source.shape[2] == 4:
            return cv2.cvtColor(source, cv2.COLOR_RGBA2RGB)
        return np.ascontiguousarray(source)

    if isinstance(source, (bytes, bytearray)):
        pil_img = Image.open(BytesIO(bytes(source)))
    else:
        pil_img = Image.open(Path(source))

    with pil_img:
        pil_img = ImageOps.exif_transpose(pil_img)
        if pil_img.mode != "RGB":
            pil_img = pil_img.convert("RGB")
        return np.ascontiguousarray(np.array(pil_img, dtype=np.uint8))


def _estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate small skew angle (-15 to +15 degrees) of text lines in grayscale image."""
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Dilate horizontally so characters merge into text-line blobs
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
    dilated = cv2.dilate(thresh, kernel, iterations=1)

    coords = np.column_stack(np.where(dilated > 0))
    if len(coords) < 100:
        return 0.0

    # Note: np.where returns (row=y, col=x); convert to (x, y) for minAreaRect
    xy_coords = coords[:, ::-1].astype(np.float32)
    rect = cv2.minAreaRect(xy_coords)
    angle = rect[-1]
    if angle < -45:
        angle = 90 + angle
    elif angle > 45:
        angle = angle - 90

    # Only correct realistic mild skew; ignore 90-degree layout ambiguity
    if abs(angle) < 0.4 or abs(angle) > 15.0:
        return 0.0
    return float(angle)


def _rotate_image(image: np.ndarray, angle_deg: float) -> np.ndarray:
    """Rotate image around its center with white border padding."""
    if abs(angle_deg) < 0.4:
        return image
    height, width = image.shape[:2]
    center = (width / 2.0, height / 2.0)
    matrix = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    cos = abs(matrix[0, 0])
    sin = abs(matrix[0, 1])
    new_w = int((height * sin) + (width * cos))
    new_h = int((height * cos) + (width * sin))
    matrix[0, 2] += (new_w / 2.0) - center[0]
    matrix[1, 2] += (new_h / 2.0) - center[1]
    return cv2.warpAffine(
        image,
        matrix,
        (new_w, new_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(255, 255, 255),
    )


def _enhance_contrast_clahe(rgb: np.ndarray) -> np.ndarray:
    """Apply gentle CLAHE on luminance channel to improve low-contrast or shadowed scans."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)
    merged = cv2.merge((l_enhanced, a_chan, b_chan))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2RGB)


def preprocess_for_ocr(
    source: ImageSource,
    min_side_px: int = 900,
    max_side_px: int = 1280,
    enhance_contrast: bool = True,
    denoise: bool = True,
    deskew: bool = True,
) -> PreprocessedImage:
    """Preprocess an image for PaddleOCR while preserving legibility and speed."""
    rgb = load_image_rgb(source)
    orig_h, orig_w = rgb.shape[:2]
    upscaled = False

    # Upscale small images so OCR does not miss small text; cap large images for speed
    min_dim = min(orig_h, orig_w)
    max_dim = max(orig_h, orig_w)
    if min_dim < min_side_px:
        scale = min(min_side_px / max(min_dim, 1), max_side_px / max(max_dim, 1))
        if scale > 1.05:
            new_w = int(round(orig_w * scale))
            new_h = int(round(orig_h * scale))
            rgb = cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
            upscaled = True
    elif max_dim > max_side_px:
        scale = max_side_px / max_dim
        new_w = int(round(orig_w * scale))
        new_h = int(round(orig_h * scale))
        rgb = cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_AREA)

    # Conditional fast denoising only when high-frequency noise is detected
    denoised_applied = False
    gray_check = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if denoise:
        lap_var = float(cv2.Laplacian(gray_check, cv2.CV_64F).var())
        if lap_var > 1800.0:
            rgb = cv2.bilateralFilter(rgb, d=5, sigmaColor=30, sigmaSpace=30)
            gray_check = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            denoised_applied = True

    # Contrast normalization for uneven lighting / faded ink
    contrast_applied = False
    if enhance_contrast:
        std_dev = float(np.std(gray_check))
        mean_val = float(np.mean(gray_check))
        if std_dev < 65.0 or mean_val < 140.0 or mean_val > 235.0:
            rgb = _enhance_contrast_clahe(rgb)
            contrast_applied = True

    # Mild deskewing for tilted scans/photos
    skew_angle = 0.0
    if deskew:
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        skew_angle = _estimate_skew_angle(gray)
        if abs(skew_angle) >= 0.4:
            rgb = _rotate_image(rgb, skew_angle)

    proc_h, proc_w = rgb.shape[:2]
    return PreprocessedImage(
        image_rgb=np.ascontiguousarray(rgb),
        original_width=orig_w,
        original_height=orig_h,
        processed_width=proc_w,
        processed_height=proc_h,
        skew_angle_deg=skew_angle,
        upscaled=upscaled,
        contrast_enhanced=contrast_applied,
        denoised=denoised_applied,
    )
