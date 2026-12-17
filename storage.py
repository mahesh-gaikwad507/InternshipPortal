"""Persistent JSON storage for extracted records, approved JSON files, and processing history."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from config import settings
from schemas import InternshipRecord, ProcessingHistoryEntry
from utils import get_logger, sanitize_filename, utc_now_iso

logger = get_logger(__name__)


class RecordStorage:
    """Manages approved individual JSON records, review queue state, and audit history."""

    def __init__(self, extracted_data_dir: Path | None = None) -> None:
        self.base_dir = extracted_data_dir or settings.extracted_data_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.queue_path = self.base_dir / "_review_queue.json"
        self.history_path = self.base_dir / "_processing_history.json"

    def _read_json_list(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to read JSON file %s: %s", path, exc)
            return []

    def _write_json_atomic(self, path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(path)

    def list_records(self) -> list[InternshipRecord]:
        """Return all tracked records (Pending, Approved, Rejected) ordered newest first."""
        raw_items = self._read_json_list(self.queue_path)
        records: list[InternshipRecord] = []
        for item in raw_items:
            try:
                records.append(InternshipRecord.model_validate(item))
            except Exception as exc:
                logger.warning("Skipping malformed queue record: %s", exc)
        return sorted(records, key=lambda r: r.extraction_timestamp, reverse=True)

    def get_record(self, record_id: str) -> InternshipRecord | None:
        """Retrieve a single record by record_id."""
        for rec in self.list_records():
            if rec.record_id == record_id:
                return rec
        return None

    def upsert_queue_record(self, record: InternshipRecord) -> InternshipRecord:
        """Insert or update a record in the review queue store."""
        records = [r for r in self.list_records() if r.record_id != record.record_id]
        records.append(record)
        serialized = [r.model_dump(mode="json") for r in records]
        self._write_json_atomic(self.queue_path, serialized)
        return record

    def _approved_record_filename(self, record: InternshipRecord) -> str:
        stem = sanitize_filename(Path(record.source_document).stem)[:40]
        short_hash = record.file_hash[:8]
        return f"{stem}_{short_hash}_{record.record_id}.json"

    def find_approved_json_path(self, record_id: str) -> Path | None:
        """Locate an already-saved approved JSON file matching record_id."""
        for path in self.base_dir.glob("*.json"):
            if path.name.startswith("_"):
                continue
            if record_id in path.stem:
                return path
        return None

    def save_approved_record_json(
        self,
        record: InternshipRecord,
        allow_update_same_record: bool = False,
    ) -> Path:
        """Save an approved record separately under extracted_data/ without silent overwrites."""
        if record.review_status != "Approved":
            raise ValueError("Only Approved records can be persisted as approved JSON files.")

        existing_path = self.find_approved_json_path(record.record_id)
        if existing_path and not allow_update_same_record:
            # Never overwrite silently: allocate a fresh suffix if needed
            unique_suffix = uuid.uuid4().hex[:6]
            target_path = self.base_dir / f"{existing_path.stem}_{unique_suffix}.json"
        elif existing_path and allow_update_same_record:
            target_path = existing_path
        else:
            target_path = self.base_dir / self._approved_record_filename(record)
            if target_path.exists():
                unique_suffix = uuid.uuid4().hex[:6]
                target_path = self.base_dir / f"{target_path.stem}_{unique_suffix}.json"

        payload = {
            "record_id": record.record_id,
            "extracted_fields": record.extracted_data.model_dump(mode="json"),
            "original_filename": record.source_document,
            "file_hash": record.file_hash,
            "extraction_timestamp": record.extraction_timestamp,
            "processing_date": record.processing_date,
            "validation_status": record.validation_status,
            "validation_warnings": record.validation_warnings,
            "missing_fields": record.missing_fields,
            "review_status": record.review_status,
            "ocr_metadata": record.ocr_metadata,
        }
        self._write_json_atomic(target_path, payload)
        logger.info("Saved approved record JSON to %s", target_path)
        return target_path

    def list_approved_records(self) -> list[InternshipRecord]:
        """Return all Approved records."""
        return [r for r in self.list_records() if r.review_status == "Approved"]

    def append_history(self, entry: ProcessingHistoryEntry) -> None:
        """Append a document processing event to the history log."""
        entries = self._read_json_list(self.history_path)
        entries.append(entry.model_dump(mode="json"))
        self._write_json_atomic(self.history_path, entries)

    def update_history_status(
        self,
        record_id: str,
        new_status: str,
    ) -> None:
        """Append or update history entry when review status changes."""
        entries = self._read_json_list(self.history_path)
        updated = False
        for item in entries:
            if item.get("record_id") == record_id:
                item["status"] = new_status
                item["timestamp"] = utc_now_iso()
                updated = True
        if updated:
            self._write_json_atomic(self.history_path, entries)

    def list_history(self) -> list[ProcessingHistoryEntry]:
        """Return processing history entries newest first."""
        raw_items = self._read_json_list(self.history_path)
        entries: list[ProcessingHistoryEntry] = []
        for item in raw_items:
            try:
                entries.append(ProcessingHistoryEntry.model_validate(item))
            except Exception:
                continue
        return sorted(entries, key=lambda e: e.timestamp, reverse=True)

    def delete_record(self, record_id: str, delete_approved_json: bool = True) -> InternshipRecord | None:
        """Delete a record from the review queue and optionally its approved JSON file."""
        records = self.list_records()
        target: InternshipRecord | None = None
        remaining: list[InternshipRecord] = []
        for rec in records:
            if rec.record_id == record_id:
                target = rec
            else:
                remaining.append(rec)

        if target is not None:
            self._write_json_atomic(
                self.queue_path,
                [r.model_dump(mode="json") for r in remaining],
            )
            if delete_approved_json:
                approved_json = self.find_approved_json_path(record_id)
                if approved_json and approved_json.exists():
                    approved_json.unlink()

        return target

    def delete_history_entry(self, entry_id: str) -> bool:
        """Delete a single entry from processing history."""
        entries = self._read_json_list(self.history_path)
        filtered = [e for e in entries if e.get("entry_id") != entry_id]
        if len(filtered) == len(entries):
            return False
        self._write_json_atomic(self.history_path, filtered)
        return True

    def delete_history_by_record_id(self, record_id: str) -> int:
        """Delete history entries associated with a record_id."""
        entries = self._read_json_list(self.history_path)
        filtered = [e for e in entries if e.get("record_id") != record_id]
        removed = len(entries) - len(filtered)
        if removed > 0:
            self._write_json_atomic(self.history_path, filtered)
        return removed

    def clear_history(self) -> int:
        """Clear all processing history entries."""
        entries = self._read_json_list(self.history_path)
        count = len(entries)
        self._write_json_atomic(self.history_path, [])
        return count

    def get_dashboard_counts(self) -> dict[str, int]:
        """Compute summary counts for Home dashboard."""
        records = self.list_records()
        history = self.list_history()
        approved = sum(1 for r in records if r.review_status == "Approved")
        pending = sum(1 for r in records if r.review_status == "Pending Review")
        rejected = sum(1 for r in records if r.review_status == "Rejected")
        failed = sum(1 for h in history if h.status == "Failed")
        total_processed = len(records) + failed
        return {
            "total_processed": total_processed,
            "approved": approved,
            "pending": pending,
            "rejected": rejected,
            "failed": failed,
        }
