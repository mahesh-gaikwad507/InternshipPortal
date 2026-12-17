"""PaddleOCR engine wrapper with CPU fallback, orientation support, and confidence tracking."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from config import settings
from utils import get_logger

logger = get_logger(__name__)

# Point PaddleX cache inside workspace by default so local/sandbox runs share cached models cleanly
_DEFAULT_WORKSPACE_CACHE = settings.base_dir / ".paddlex_cache"
os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(_DEFAULT_WORKSPACE_CACHE))
if (_DEFAULT_WORKSPACE_CACHE / "official_models").exists():
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")


class OCREngineError(RuntimeError):
    """Raised when PaddleOCR initialization or inference fails."""


@dataclass
class OCRLine:
    """Single recognized text line with bounding box and confidence."""

    text: str
    confidence: float
    bbox: list[list[float]] = field(default_factory=list)


@dataclass
class OCRPageResult:
    """Aggregated OCR output for a single page or image."""

    text: str
    lines: list[OCRLine] = field(default_factory=list)
    average_confidence: float = 0.0
    line_count: int = 0
    detected_angle: int | None = None
    device_used: str = "cpu"


class PaddleOCREngine:
    """Lazy-loaded PaddleOCR wrapper with automatic GPU->CPU fallback."""

    def __init__(
        self,
        lang: str | None = None,
        ocr_version: str | None = None,
        use_gpu: bool | None = None,
    ) -> None:
        self.lang = lang or settings.ocr_lang
        self.ocr_version = ocr_version or settings.ocr_version
        self.requested_gpu = settings.ocr_use_gpu if use_gpu is None else use_gpu
        self.device_used = "cpu"
        self._ocr: Any = None
        self._init_error: str | None = None

    def _initialize(self) -> Any:
        if self._ocr is not None:
            return self._ocr

        try:
            import paddle
            from paddleocr import PaddleOCR
        except Exception as exc:
            self._init_error = f"Failed to import PaddleOCR/PaddlePaddle: {exc}"
            raise OCREngineError(self._init_error) from exc

        cuda_available = False
        try:
            cuda_available = bool(paddle.device.is_compiled_with_cuda())
        except Exception:
            cuda_available = False

        if self.requested_gpu and cuda_available:
            try:
                self._ocr = PaddleOCR(
                    lang=self.lang,
                    ocr_version=self.ocr_version,
                    device="gpu",
                    use_doc_orientation_classify=True,
                    use_doc_unwarping=False,
                    use_textline_orientation=False,
                )
                self.device_used = "gpu"
                self._init_error = None
                logger.info("Initialized PaddleOCR (%s) on GPU (lang=%s).", self.ocr_version, self.lang)
                return self._ocr
            except Exception as gpu_exc:
                logger.warning("GPU OCR init failed (%s); falling back to CPU.", gpu_exc)

        try:
            # enable_mkldnn=False avoids the Paddle 3.3 PIR/oneDNN runtime attribute issue on CPU
            self._ocr = PaddleOCR(
                lang=self.lang,
                ocr_version=self.ocr_version,
                device="cpu",
                enable_mkldnn=False,
                text_det_limit_side_len=960,
                use_doc_orientation_classify=True,
                use_doc_unwarping=False,
                use_textline_orientation=False,
            )
            self.device_used = "cpu"
            self._init_error = None
            logger.info("Initialized PaddleOCR (%s) on CPU (lang=%s).", self.ocr_version, self.lang)
            return self._ocr
        except Exception as cpu_exc:
            self._init_error = f"PaddleOCR CPU initialization failed: {cpu_exc}"
            raise OCREngineError(self._init_error) from cpu_exc

    @staticmethod
    def _sort_lines_reading_order(lines: list[OCRLine]) -> list[OCRLine]:
        """Sort lines top-to-bottom, grouping lines within 12px vertically left-to-right."""
        if not lines:
            return lines

        def _top_left(line: OCRLine) -> tuple[float, float]:
            if line.bbox and len(line.bbox) >= 1:
                xs = [pt[0] for pt in line.bbox]
                ys = [pt[1] for pt in line.bbox]
                return (min(ys), min(xs))
            return (0.0, 0.0)

        sorted_by_y = sorted(lines, key=lambda ln: _top_left(ln)[0])
        rows: list[list[OCRLine]] = []
        for ln in sorted_by_y:
            y, _ = _top_left(ln)
            if not rows:
                rows.append([ln])
                continue
            prev_y = _top_left(rows[-1][0])[0]
            if abs(y - prev_y) <= 14.0:
                rows[-1].append(ln)
            else:
                rows.append([ln])

        ordered: list[OCRLine] = []
        for row in rows:
            row.sort(key=lambda ln: _top_left(ln)[1])
            ordered.extend(row)
        return ordered

    @staticmethod
    def _parse_v3_result(res_item: Any, device_used: str) -> OCRPageResult:
        """Parse PaddleOCR 3.x result object / mapping."""
        data = dict(res_item) if not isinstance(res_item, dict) else res_item
        texts = data.get("rec_texts") or []
        scores = data.get("rec_scores") or []
        polys = data.get("rec_polys") or data.get("dt_polys") or []

        lines: list[OCRLine] = []
        for idx, text in enumerate(texts):
            clean = str(text).strip()
            if not clean:
                continue
            conf = float(scores[idx]) if idx < len(scores) else 0.0
            bbox_raw = polys[idx] if idx < len(polys) else []
            bbox = (
                [[float(p[0]), float(p[1])] for p in bbox_raw]
                if bbox_raw is not None and len(bbox_raw) > 0
                else []
            )
            lines.append(OCRLine(text=clean, confidence=conf, bbox=bbox))

        lines = PaddleOCREngine._sort_lines_reading_order(lines)
        avg_conf = (
            sum(ln.confidence for ln in lines) / len(lines) if lines else 0.0
        )

        doc_pre = data.get("doc_preprocessor_res") or {}
        angle = doc_pre.get("angle") if isinstance(doc_pre, dict) else None

        combined_text = "\n".join(ln.text for ln in lines)
        return OCRPageResult(
            text=combined_text,
            lines=lines,
            average_confidence=round(avg_conf, 4),
            line_count=len(lines),
            detected_angle=int(angle) if angle is not None else None,
            device_used=device_used,
        )

    def run_ocr(self, image_rgb_or_path: np.ndarray | str | Path) -> OCRPageResult:
        """Run OCR on an image array (RGB/BGR) or file path."""
        ocr = self._initialize()

        img_input: Any = image_rgb_or_path
        if isinstance(image_rgb_or_path, Path):
            img_input = str(image_rgb_or_path)

        try:
            if hasattr(ocr, "predict"):
                results = ocr.predict(img_input)
                if not results:
                    return OCRPageResult(text="", device_used=self.device_used)
                return self._parse_v3_result(results[0], self.device_used)

            # Fallback for older 2.x API if ever swapped
            legacy = ocr.ocr(img_input, cls=True)
            lines: list[OCRLine] = []
            if legacy and legacy[0]:
                for entry in legacy[0]:
                    bbox, (txt, conf) = entry[0], entry[1]
                    if str(txt).strip():
                        lines.append(
                            OCRLine(
                                text=str(txt).strip(),
                                confidence=float(conf),
                                bbox=[[float(p[0]), float(p[1])] for p in bbox],
                            )
                        )
            lines = self._sort_lines_reading_order(lines)
            avg_conf = sum(l.confidence for l in lines) / len(lines) if lines else 0.0
            return OCRPageResult(
                text="\n".join(l.text for l in lines),
                lines=lines,
                average_confidence=round(avg_conf, 4),
                line_count=len(lines),
                device_used=self.device_used,
            )
        except OCREngineError:
            raise
        except Exception as exc:
            raise OCREngineError(f"OCR execution failed: {exc}") from exc

    def get_status(self) -> dict[str, Any]:
        """Report OCR engine readiness, device mode, and model cache path."""
        cache_dir = Path(os.environ.get("PADDLE_PDX_CACHE_HOME", _DEFAULT_WORKSPACE_CACHE))
        models_dir = cache_dir / "official_models"
        cached_models = (
            [p.name for p in models_dir.iterdir() if p.is_dir()]
            if models_dir.exists()
            else []
        )
        ready = self._ocr is not None or len(cached_models) > 0
        paddle_version = None
        paddleocr_version = None
        cuda_compiled = False
        try:
            import paddle
            import paddleocr

            paddle_version = paddle.__version__
            paddleocr_version = paddleocr.__version__
            cuda_compiled = bool(paddle.device.is_compiled_with_cuda())
        except Exception as exc:
            self._init_error = str(exc)

        return {
            "ready": ready and self._init_error is None,
            "initialized": self._ocr is not None,
            "lang": self.lang,
            "ocr_version": self.ocr_version,
            "device": self.device_used,
            "cuda_available": cuda_compiled,
            "paddle_version": paddle_version,
            "paddleocr_version": paddleocr_version,
            "cache_dir": str(cache_dir),
            "cached_models": cached_models,
            "error": self._init_error,
        }


_shared_engine: PaddleOCREngine | None = None


def get_ocr_engine() -> PaddleOCREngine:
    """Return a shared PaddleOCREngine singleton."""
    global _shared_engine
    if _shared_engine is None:
        _shared_engine = PaddleOCREngine()
    return _shared_engine
