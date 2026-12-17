"""Pydantic schemas for extracted internship fields, validation metadata, and stored records."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

ReviewStatus = Literal["Pending Review", "Approved", "Rejected"]
ValidationStatus = Literal["valid", "valid_with_warnings"]


class SkillsPayload(BaseModel):
    """Explicitly stated vs. concisely inferred skills."""

    explicit: list[str] = Field(default_factory=list)
    inferred: list[str] = Field(default_factory=list)


class ExtractedInternshipData(BaseModel):
    """Exact 10-field extraction schema returned by Qwen and edited by reviewers."""

    student_name: str | None = None
    company_name: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    stipend: str | None = None
    internship_mode: str | None = None
    domain: str | None = None
    skills: SkillsPayload = Field(default_factory=SkillsPayload)
    mobile_number: str | None = None
    email_id: str | None = None


class ValidationReport(BaseModel):
    """Result of validating extracted fields without rejecting partial records."""

    data: ExtractedInternshipData
    validation_status: ValidationStatus
    warnings: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)


class DuplicateWarning(BaseModel):
    """Details of exact file-level or potential record-level duplicate matches."""

    is_exact_file_duplicate: bool = False
    exact_file_matches: list[dict[str, Any]] = Field(default_factory=list)
    is_potential_record_duplicate: bool = False
    potential_record_matches: list[dict[str, Any]] = Field(default_factory=list)


class InternshipRecord(BaseModel):
    """Persisted record combining extracted data, validation, OCR metadata, and review state."""

    record_id: str
    source_document: str
    file_hash: str
    extraction_timestamp: str
    processing_date: str
    extracted_data: ExtractedInternshipData
    validation_status: ValidationStatus
    validation_warnings: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    review_status: ReviewStatus = "Pending Review"
    ocr_metadata: dict[str, Any] = Field(default_factory=dict)
    duplicate_info: DuplicateWarning = Field(default_factory=DuplicateWarning)
    raw_text_preview: str = ""
    excel_synced: bool = False


class ProcessingHistoryEntry(BaseModel):
    """Audit entry for every uploaded/processed document (including failures)."""

    entry_id: str
    source_document: str
    file_hash: str | None = None
    timestamp: str
    status: Literal["Processed", "Approved", "Rejected", "Failed"]
    document_kind: str = "unknown"
    record_id: str | None = None
    error: str | None = None
    warnings_count: int = 0
