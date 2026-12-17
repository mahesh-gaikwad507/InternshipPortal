"""End-to-end document processing orchestration (OCR/PDF -> AI extraction -> validation -> review/export)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Union

from ai_extractor import AIExtractionError, extract_internship_fields
from config import settings
from document_classifier import DocumentInspection, classify_document
from duplicate_detector import detect_duplicates
from excel_exporter import (
    append_approved_record,
    remove_record_from_excel,
    sync_approved_records_to_excel,
)
from image_preprocessor import preprocess_for_ocr
from ocr_engine import OCREngineError, PaddleOCREngine, get_ocr_engine
from ollama_client import OllamaClient
from pdf_extractor import PDFExtractionError, render_pdf_pages
from schemas import (
    ExtractedInternshipData,
    InternshipRecord,
    ProcessingHistoryEntry,
)
from storage import RecordStorage
from text_cleaner import merge_page_texts
from utils import (
    compute_sha256_bytes,
    get_logger,
    local_today_str,
    sanitize_filename,
    utc_now_iso,
)
from validators import validate_internship_data

logger = get_logger(__name__)

DocumentInput = Union[str, Path, bytes]


@dataclass
class ProcessingOutcome:
    """Result of processing a single document."""

    success: bool
    source_document: str
    record: InternshipRecord | None = None
    history_entry: ProcessingHistoryEntry | None = None
    error: str | None = None


class DocumentProcessor:
    """Coordinates document ingestion, OCR/PDF text extraction, Qwen extraction, validation, and approval."""

    def __init__(
        self,
        storage: RecordStorage | None = None,
        ollama_client: OllamaClient | None = None,
        ocr_engine: PaddleOCREngine | None = None,
        excel_path: Path | None = None,
        upload_dir: Path | None = None,
    ) -> None:
        self.storage = storage or RecordStorage()
        self.ollama_client = ollama_client or OllamaClient()
        self.ocr_engine = ocr_engine or get_ocr_engine()
        self.excel_path = excel_path or settings.excel_path
        self.upload_dir = upload_dir or settings.temp_upload_dir
        self.upload_dir.mkdir(parents=True, exist_ok=True)

    def _read_input_bytes(self, source: DocumentInput, filename: str | None) -> tuple[bytes, str]:
        if isinstance(source, (bytes, bytearray)):
            return bytes(source), filename or "uploaded_document"
        path = Path(source)
        return path.read_bytes(), filename or path.name

    def _extract_text_with_metadata(
        self,
        raw_bytes: bytes,
        inspection: DocumentInspection,
    ) -> tuple[str, dict[str, Any]]:
        """Extract text from digital PDF, scanned PDF, hybrid PDF, or image."""
        page_texts: list[tuple[int, str]] = []
        page_details: list[dict[str, Any]] = []
        confidences: list[float] = []

        if inspection.kind in {"digital_pdf", "hybrid_pdf", "scanned_pdf"}:
            pdf_res = inspection.pdf_extraction
            if pdf_res is None:
                raise PDFExtractionError("Missing PDF extraction metadata.")

            ocr_pages_needed = set(pdf_res.pages_needing_ocr)
            rendered_map = {}
            if ocr_pages_needed:
                rendered_pages = render_pdf_pages(
                    raw_bytes,
                    dpi=settings.pdf_render_dpi,
                    page_numbers=sorted(ocr_pages_needed),
                )
                rendered_map = {rp.page_number: rp for rp in rendered_pages}

            for page in pdf_res.pages:
                if page.page_number not in ocr_pages_needed:
                    page_texts.append((page.page_number, page.text))
                    confidences.append(1.0)
                    page_details.append(
                        {
                            "page": page.page_number,
                            "method": "pymupdf",
                            "char_count": page.char_count,
                            "confidence": 1.0,
                        }
                    )
                else:
                    rendered = rendered_map.get(page.page_number)
                    if rendered is None:
                        continue
                    prep = preprocess_for_ocr(rendered.image_rgb, deskew=True)
                    ocr_res = self.ocr_engine.run_ocr(prep.image_rgb)
                    # If PyMuPDF had partial text and OCR got text, prefer richer OCR output
                    chosen_text = ocr_res.text if len(ocr_res.text) >= len(page.text) else page.text
                    page_texts.append((page.page_number, chosen_text))
                    if ocr_res.line_count > 0:
                        confidences.append(ocr_res.average_confidence)
                    page_details.append(
                        {
                            "page": page.page_number,
                            "method": "paddleocr",
                            "char_count": len(chosen_text),
                            "line_count": ocr_res.line_count,
                            "confidence": ocr_res.average_confidence,
                            "detected_angle": ocr_res.detected_angle,
                            "preprocessing": prep.to_dict(),
                        }
                    )

        elif inspection.kind == "image":
            prep = preprocess_for_ocr(raw_bytes, deskew=True)
            ocr_res = self.ocr_engine.run_ocr(prep.image_rgb)
            page_texts.append((1, ocr_res.text))
            if ocr_res.line_count > 0:
                confidences.append(ocr_res.average_confidence)
            page_details.append(
                {
                    "page": 1,
                    "method": "paddleocr",
                    "char_count": len(ocr_res.text),
                    "line_count": ocr_res.line_count,
                    "confidence": ocr_res.average_confidence,
                    "detected_angle": ocr_res.detected_angle,
                    "preprocessing": prep.to_dict(),
                }
            )

        cleaned_text = merge_page_texts(page_texts)
        avg_conf = round(sum(confidences) / len(confidences), 4) if confidences else 0.0
        ocr_meta = {
            "document_kind": inspection.kind,
            "page_count": inspection.page_count,
            "average_confidence": avg_conf,
            "ocr_device": self.ocr_engine.device_used,
            "extracted_char_count": len(cleaned_text),
            "pages": page_details,
        }
        return cleaned_text, ocr_meta

    def process_document(
        self,
        source: DocumentInput,
        filename: str | None = None,
    ) -> ProcessingOutcome:
        """Process a single document end-to-end into Pending Review state."""
        doc_name = filename or (Path(source).name if not isinstance(source, (bytes, bytearray)) else "uploaded_document")
        timestamp = utc_now_iso()
        entry_id = uuid.uuid4().hex[:12]

        try:
            raw_bytes, resolved_name = self._read_input_bytes(source, filename)
            doc_name = resolved_name
        except Exception as exc:
            err = f"Failed to read '{doc_name}': {exc}"
            history_entry = ProcessingHistoryEntry(
                entry_id=entry_id,
                source_document=doc_name,
                timestamp=timestamp,
                status="Failed",
                error=err,
            )
            self.storage.append_history(history_entry)
            return ProcessingOutcome(
                success=False,
                source_document=doc_name,
                history_entry=history_entry,
                error=err,
            )

        file_hash = compute_sha256_bytes(raw_bytes)
        inspection = classify_document(raw_bytes, filename=doc_name)
        if not inspection.is_valid:
            err = inspection.error or f"Invalid document '{doc_name}'."
            history_entry = ProcessingHistoryEntry(
                entry_id=entry_id,
                source_document=doc_name,
                file_hash=file_hash,
                timestamp=timestamp,
                status="Failed",
                document_kind=inspection.kind,
                error=err,
            )
            self.storage.append_history(history_entry)
            return ProcessingOutcome(
                success=False,
                source_document=doc_name,
                history_entry=history_entry,
                error=err,
            )

        try:
            cleaned_text, ocr_meta = self._extract_text_with_metadata(raw_bytes, inspection)
            if not cleaned_text or len(cleaned_text.strip()) < 10:
                raise ValueError(
                    "Extracted text is empty or too short; skipping AI extraction to avoid hallucination."
                )

            ai_output = extract_internship_fields(cleaned_text, client=self.ollama_client)
            ocr_meta["model_used"] = ai_output.model_used
            validation = validate_internship_data(ai_output.data)
            existing_records = self.storage.list_records()
            duplicate_info = detect_duplicates(
                file_hash=file_hash,
                extracted_data=validation.data,
                existing_records=existing_records,
            )

            record_id = uuid.uuid4().hex[:10]
            # Persist original upload bytes so user can reprocess from source anytime
            saved_upload_path = self.upload_dir / f"{record_id}_{sanitize_filename(doc_name)}"
            saved_upload_path.write_bytes(raw_bytes)
            ocr_meta["stored_upload_path"] = str(saved_upload_path)

            record = InternshipRecord(
                record_id=record_id,
                source_document=doc_name,
                file_hash=file_hash,
                extraction_timestamp=timestamp,
                processing_date=local_today_str(),
                extracted_data=validation.data,
                validation_status=validation.validation_status,
                validation_warnings=validation.warnings,
                missing_fields=validation.missing_fields,
                review_status="Pending Review",
                ocr_metadata=ocr_meta,
                duplicate_info=duplicate_info,
                raw_text_preview=cleaned_text,
                excel_synced=False,
            )
            self.storage.upsert_queue_record(record)

            history_entry = ProcessingHistoryEntry(
                entry_id=entry_id,
                source_document=doc_name,
                file_hash=file_hash,
                timestamp=timestamp,
                status="Processed",
                document_kind=inspection.kind,
                record_id=record_id,
                warnings_count=len(validation.warnings),
            )
            self.storage.append_history(history_entry)
            return ProcessingOutcome(
                success=True,
                source_document=doc_name,
                record=record,
                history_entry=history_entry,
            )

        except (PDFExtractionError, OCREngineError, AIExtractionError, ValueError, Exception) as exc:
            err = str(exc)
            logger.exception("Processing failed for %s: %s", doc_name, err)
            history_entry = ProcessingHistoryEntry(
                entry_id=entry_id,
                source_document=doc_name,
                file_hash=file_hash,
                timestamp=timestamp,
                status="Failed",
                document_kind=inspection.kind,
                error=err,
            )
            self.storage.append_history(history_entry)
            return ProcessingOutcome(
                success=False,
                source_document=doc_name,
                history_entry=history_entry,
                error=err,
            )

    def process_batch(
        self,
        documents: list[tuple[str, bytes]] | list[Path],
        progress_callback: Callable[[int, int, str, ProcessingOutcome], None] | None = None,
    ) -> list[ProcessingOutcome]:
        """Process multiple documents safely so one failure never interrupts the batch."""
        outcomes: list[ProcessingOutcome] = []
        total = len(documents)
        for idx, item in enumerate(documents, start=1):
            if isinstance(item, tuple):
                name, data = item
                outcome = self.process_document(data, filename=name)
            else:
                name = Path(item).name
                outcome = self.process_document(item, filename=name)
            outcomes.append(outcome)
            if progress_callback:
                progress_callback(idx, total, outcome.source_document, outcome)
        return outcomes

    def update_record_edits(
        self,
        record_id: str,
        edited_data: ExtractedInternshipData,
    ) -> InternshipRecord:
        """Apply human edits to an extracted record, re-validate, and update duplicate checks."""
        record = self.storage.get_record(record_id)
        if record is None:
            raise KeyError(f"Record '{record_id}' not found.")

        validation = validate_internship_data(edited_data)
        existing = self.storage.list_records()
        dup_info = detect_duplicates(
            file_hash=record.file_hash,
            extracted_data=validation.data,
            existing_records=existing,
            exclude_record_id=record_id,
        )

        updated = record.model_copy(
            update={
                "extracted_data": validation.data,
                "validation_status": validation.validation_status,
                "validation_warnings": validation.warnings,
                "missing_fields": validation.missing_fields,
                "duplicate_info": dup_info,
            }
        )
        self.storage.upsert_queue_record(updated)
        return updated

    def approve_and_save_record(
        self,
        record_id: str,
        edited_data: ExtractedInternshipData | None = None,
        replace_existing_excel_match: bool = False,
    ) -> tuple[InternshipRecord, Path, Path, bool]:
        """Approve a record, save its JSON under extracted_data/, and write to Excel."""
        record = self.storage.get_record(record_id)
        if record is None:
            raise KeyError(f"Record '{record_id}' not found.")

        if edited_data is not None:
            record = self.update_record_edits(record_id, edited_data)

        approved = record.model_copy(
            update={
                "review_status": "Approved",
                "processing_date": local_today_str(),
            }
        )
        json_path = self.storage.save_approved_record_json(
            approved, allow_update_same_record=True
        )
        excel_path, excel_written = append_approved_record(
            approved,
            excel_path=self.excel_path,
            replace_existing_match=replace_existing_excel_match,
        )
        approved = approved.model_copy(update={"excel_synced": True})
        self.storage.upsert_queue_record(approved)
        self.storage.update_history_status(record_id, "Approved")
        return approved, json_path, excel_path, excel_written

    def reject_record(self, record_id: str) -> InternshipRecord:
        """Mark a record as Rejected so it is excluded from Excel export."""
        record = self.storage.get_record(record_id)
        if record is None:
            raise KeyError(f"Record '{record_id}' not found.")
        rejected = record.model_copy(update={"review_status": "Rejected"})
        self.storage.upsert_queue_record(rejected)
        self.storage.update_history_status(record_id, "Rejected")
        return rejected

    def reprocess_record(self, record_id: str) -> ProcessingOutcome:
        """Reprocess a document from stored upload file or extracted text."""
        record = self.storage.get_record(record_id)
        if record is None:
            raise KeyError(f"Record '{record_id}' not found.")

        upload_path_str = record.ocr_metadata.get("stored_upload_path")
        if upload_path_str and Path(upload_path_str).exists():
            raw_bytes = Path(upload_path_str).read_bytes()
            inspection = classify_document(raw_bytes, filename=record.source_document)
            if not inspection.is_valid:
                return ProcessingOutcome(
                    success=False,
                    source_document=record.source_document,
                    error=inspection.error or "Invalid stored document.",
                )
            cleaned_text, ocr_meta = self._extract_text_with_metadata(raw_bytes, inspection)
            ocr_meta["stored_upload_path"] = upload_path_str
        else:
            cleaned_text = record.raw_text_preview
            ocr_meta = dict(record.ocr_metadata)

        if not cleaned_text or len(cleaned_text.strip()) < 10:
            return ProcessingOutcome(
                success=False,
                source_document=record.source_document,
                error="No readable text available for reprocessing.",
            )

        try:
            ai_output = extract_internship_fields(cleaned_text, client=self.ollama_client)
            ocr_meta["model_used"] = ai_output.model_used
            validation = validate_internship_data(ai_output.data)
            dup_info = detect_duplicates(
                file_hash=record.file_hash,
                extracted_data=validation.data,
                existing_records=self.storage.list_records(),
                exclude_record_id=record_id,
            )
            refreshed = record.model_copy(
                update={
                    "extraction_timestamp": utc_now_iso(),
                    "processing_date": local_today_str(),
                    "extracted_data": validation.data,
                    "validation_status": validation.validation_status,
                    "validation_warnings": validation.warnings,
                    "missing_fields": validation.missing_fields,
                    "review_status": "Pending Review",
                    "ocr_metadata": ocr_meta,
                    "duplicate_info": dup_info,
                    "raw_text_preview": cleaned_text,
                    "excel_synced": False,
                }
            )
            self.storage.upsert_queue_record(refreshed)
            self.storage.update_history_status(record_id, "Processed")
            return ProcessingOutcome(
                success=True,
                source_document=record.source_document,
                record=refreshed,
            )
        except Exception as exc:
            return ProcessingOutcome(
                success=False,
                source_document=record.source_document,
                error=str(exc),
            )

    def sync_excel(self) -> Path:
        """Sync all approved records to output/Internship_Records.xlsx."""
        approved = self.storage.list_approved_records()
        return sync_approved_records_to_excel(approved, excel_path=self.excel_path)

    def list_stored_uploads(self) -> list[dict[str, Any]]:
        """List persisted uploaded files in uploads/ with size and modified timestamp."""
        if not self.upload_dir.exists():
            return []
        records_by_path: dict[str, str] = {}
        for rec in self.storage.list_records():
            p = rec.ocr_metadata.get("stored_upload_path")
            if p:
                records_by_path[str(Path(p).resolve())] = rec.record_id

        files: list[dict[str, Any]] = []
        for path in sorted(
            self.upload_dir.iterdir(),
            key=lambda item: item.stat().st_mtime if item.exists() else 0,
            reverse=True,
        ):
            if not path.is_file():
                continue
            stat = path.stat()
            files.append(
                {
                    "filename": path.name,
                    "path": str(path),
                    "size_kb": round(stat.st_size / 1024, 1),
                    "modified_ts": stat.st_mtime,
                    "record_id": records_by_path.get(str(path.resolve())),
                }
            )
        return files

    def delete_uploaded_file_by_path(self, file_path: str | Path) -> bool:
        """Delete a stored uploaded file safely inside upload_dir and unlink record metadata."""
        target = Path(file_path).resolve()
        root = self.upload_dir.resolve()
        if root not in target.parents or not target.is_file():
            return False

        target.unlink()
        for rec in self.storage.list_records():
            stored = rec.ocr_metadata.get("stored_upload_path")
            if stored and Path(stored).resolve() == target:
                new_meta = dict(rec.ocr_metadata)
                new_meta["stored_upload_path"] = None
                self.storage.upsert_queue_record(
                    rec.model_copy(update={"ocr_metadata": new_meta})
                )
        return True

    def delete_all_uploaded_files(self) -> int:
        """Delete all stored files inside uploads/."""
        deleted = 0
        for item in self.list_stored_uploads():
            if self.delete_uploaded_file_by_path(item["path"]):
                deleted += 1
        return deleted

    def delete_record_completely(
        self,
        record_id: str,
        remove_from_excel: bool = True,
    ) -> dict[str, Any]:
        """Delete a record, its uploaded file, approved JSON, history entry, and Excel row."""
        record = self.storage.get_record(record_id)
        if record is None:
            return {"deleted": False, "reason": "Record not found"}

        upload_deleted = False
        upload_path = record.ocr_metadata.get("stored_upload_path")
        if upload_path:
            upload_deleted = self.delete_uploaded_file_by_path(upload_path)

        excel_removed = False
        if remove_from_excel and record.review_status == "Approved":
            excel_removed = remove_record_from_excel(record, excel_path=self.excel_path)

        self.storage.delete_record(record_id, delete_approved_json=True)
        self.storage.delete_history_by_record_id(record_id)
        return {
            "deleted": True,
            "record_id": record_id,
            "upload_deleted": upload_deleted,
            "excel_removed": excel_removed,
        }
