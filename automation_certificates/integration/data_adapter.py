"""Read-only data adapter for accessing the existing Internship Portal's records.

Reads from the existing portal's `extracted_data/_review_queue.json`, approved JSON
files (`extracted_data/*.json`), and/or `output/Internship_Records.xlsx` WITHOUT
modifying any existing file, schema, or storage state.

Field mapping to existing `schemas.py` (`InternshipRecord` / `ExtractedInternshipData`):
- `record_id`            -> `record_id`
- `extracted_data.student_name`    -> `student_name`
- `extracted_data.company_name`    -> `company_name`
- `extracted_data.domain`          -> `domain` and `internship_role`
- `extracted_data.start_date`      -> `start_date` (YYYY-MM-DD)
- `extracted_data.end_date`        -> `end_date` (YYYY-MM-DD)
- `extracted_data.stipend`         -> `stipend`
- `extracted_data.internship_mode` -> `internship_mode`
- `extracted_data.skills.explicit` -> `explicit_skills`
- `extracted_data.skills.inferred` -> `inferred_skills`
- `extracted_data.mobile_number`   -> `mobile_number`
- `extracted_data.email_id`        -> `email_id`
- `review_status`                  -> `review_status` ("Pending Review", "Approved", "Rejected")
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from automation_certificates.config import (
    AutomationSettings,
    automation_settings,
    get_automation_logger,
)

logger = get_automation_logger(__name__)

MISSING_VALUES = {"", "not specified", "none", "null", "n/a", "nan"}
DEFAULT_ROLE_FALLBACK = "Internship Program"


def _clean_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    if text.lower() in MISSING_VALUES:
        return None
    return text


def _clean_skills(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if _clean_optional_str(v)]
    text = _clean_optional_str(value)
    if not text:
        return []
    return [part.strip() for part in text.split(",") if part.strip()]


def parse_iso_date(value: str | None) -> date | None:
    """Safely parse YYYY-MM-DD (or common date formats) into a `date` object."""
    cleaned = _clean_optional_str(value)
    if not cleaned:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


@dataclass(frozen=True)
class PortalInternshipRecord:
    """Read-only normalized view of an existing Internship Portal record."""

    record_id: str
    student_name: str | None
    company_name: str | None
    domain: str | None
    start_date: str | None
    end_date: str | None
    stipend: str | None = None
    internship_mode: str | None = None
    explicit_skills: tuple[str, ...] = field(default_factory=tuple)
    inferred_skills: tuple[str, ...] = field(default_factory=tuple)
    mobile_number: str | None = None
    email_id: str | None = None
    source_document: str = ""
    processing_date: str = ""
    review_status: str = "Pending Review"
    validation_status: str = "valid"
    excel_synced: bool = False

    @property
    def internship_role(self) -> str:
        """Map existing `domain` field to the role/domain displayed on certificates & reports."""
        return self.domain or DEFAULT_ROLE_FALLBACK

    @property
    def start_date_obj(self) -> date | None:
        return parse_iso_date(self.start_date)

    @property
    def end_date_obj(self) -> date | None:
        return parse_iso_date(self.end_date)

    def compute_internship_status(self, reference_date: date | None = None) -> str:
        """Derive timeline status purely in memory from existing review_status and dates."""
        today = reference_date or date.today()
        if self.review_status == "Rejected":
            return "Rejected"
        if self.review_status != "Approved":
            return "Pending Review"

        end_dt = self.end_date_obj
        start_dt = self.start_date_obj
        if end_dt is not None and end_dt <= today:
            return "Completed"
        if start_dt is not None and start_dt > today:
            return "Upcoming"
        if start_dt is not None and (end_dt is None or start_dt <= today < end_dt):
            return "Ongoing"
        return "Approved"

    def is_certificate_eligible(
        self,
        *,
        require_end_date_passed: bool = False,
        reference_date: date | None = None,
    ) -> tuple[bool, list[str]]:
        """Check whether this student record is eligible for certificate generation.

        Eligibility rules based on existing portal fields:
        1. `review_status` MUST be `"Approved"`.
        2. Required certificate fields (`student_name`, `company_name`, `start_date`, `end_date`)
           must be present and valid.
        3. `end_date` must not be earlier than `start_date`.
        4. If `require_end_date_passed=True`, `end_date` must be on or before `reference_date`.
        """
        reasons: list[str] = []
        if self.review_status != "Approved":
            reasons.append(
                f"Internship approval status is '{self.review_status}' (must be 'Approved')."
            )
        if not self.student_name:
            reasons.append("Missing student name.")
        if not self.company_name:
            reasons.append("Missing company name.")

        start_dt = self.start_date_obj
        end_dt = self.end_date_obj
        if start_dt is None:
            reasons.append("Missing or invalid internship start date.")
        if end_dt is None:
            reasons.append("Missing or invalid internship end date.")
        if start_dt is not None and end_dt is not None and end_dt < start_dt:
            reasons.append("Internship end date is earlier than start date.")

        if require_end_date_passed and end_dt is not None:
            today = reference_date or date.today()
            if end_dt > today:
                reasons.append(
                    f"Internship completion date ({end_dt.isoformat()}) has not yet passed."
                )

        return (len(reasons) == 0, reasons)

    def to_report_dict(self, reference_date: date | None = None) -> dict[str, Any]:
        """Convert to a flat dictionary aligned with existing portal columns + derived status."""
        return {
            "Record ID": self.record_id,
            "Student Name": self.student_name or "Not Specified",
            "Company Name": self.company_name or "Not Specified",
            "Internship Role / Domain": self.internship_role,
            "Internship Start Date": self.start_date or "Not Specified",
            "Internship End Date": self.end_date or "Not Specified",
            "Internship Mode": self.internship_mode or "Not Specified",
            "Stipend": self.stipend or "Not Specified",
            "Explicit Skills": ", ".join(self.explicit_skills) if self.explicit_skills else "Not Specified",
            "Inferred Skills": ", ".join(self.inferred_skills) if self.inferred_skills else "Not Specified",
            "Student Email ID": self.email_id or "Not Specified",
            "Student Mobile Number": self.mobile_number or "Not Specified",
            "Review Status": self.review_status,
            "Internship Status": self.compute_internship_status(reference_date),
            "Source Document": self.source_document or "Not Specified",
            "Processing Date": self.processing_date or "Not Specified",
        }


class InternshipDataAdapter:
    """Read-only adapter over the existing Internship Portal's JSON & Excel storage."""

    def __init__(
        self,
        settings: AutomationSettings | None = None,
        *,
        extracted_data_dir: Path | None = None,
        excel_path: Path | None = None,
    ) -> None:
        self.settings = settings or automation_settings
        self.extracted_data_dir = (
            Path(extracted_data_dir)
            if extracted_data_dir is not None
            else self.settings.existing_extracted_data_dir
        )
        self.excel_path = (
            Path(excel_path)
            if excel_path is not None
            else self.settings.existing_excel_path
        )

    @property
    def review_queue_path(self) -> Path:
        return self.extracted_data_dir / "_review_queue.json"

    def _from_raw_record_dict(self, item: dict[str, Any]) -> PortalInternshipRecord | None:
        """Parse either a `_review_queue.json` item or an approved individual JSON file."""
        if not isinstance(item, dict):
            return None

        # Existing storage.py uses `extracted_data` in _review_queue.json and
        # `extracted_fields` in individual approved JSON files.
        extracted = item.get("extracted_data") or item.get("extracted_fields") or {}
        if not isinstance(extracted, dict):
            extracted = {}

        skills = extracted.get("skills") or {}
        if not isinstance(skills, dict):
            skills = {}

        record_id = _clean_optional_str(item.get("record_id"))
        if not record_id:
            return None

        return PortalInternshipRecord(
            record_id=record_id,
            student_name=_clean_optional_str(extracted.get("student_name")),
            company_name=_clean_optional_str(extracted.get("company_name")),
            domain=_clean_optional_str(extracted.get("domain")),
            start_date=_clean_optional_str(extracted.get("start_date")),
            end_date=_clean_optional_str(extracted.get("end_date")),
            stipend=_clean_optional_str(extracted.get("stipend")),
            internship_mode=_clean_optional_str(extracted.get("internship_mode")),
            explicit_skills=tuple(_clean_skills(skills.get("explicit"))),
            inferred_skills=tuple(_clean_skills(skills.get("inferred"))),
            mobile_number=_clean_optional_str(extracted.get("mobile_number")),
            email_id=_clean_optional_str(extracted.get("email_id")),
            source_document=_clean_optional_str(
                item.get("source_document") or item.get("original_filename")
            )
            or "",
            processing_date=_clean_optional_str(item.get("processing_date")) or "",
            review_status=_clean_optional_str(item.get("review_status")) or "Pending Review",
            validation_status=_clean_optional_str(item.get("validation_status")) or "valid",
            excel_synced=bool(item.get("excel_synced", False)),
        )

    def _load_from_review_queue(self) -> list[PortalInternshipRecord]:
        if not self.review_queue_path.exists():
            return []
        try:
            raw = json.loads(self.review_queue_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not read %s: %s", self.review_queue_path, exc)
            return []
        if not isinstance(raw, list):
            return []

        records: list[PortalInternshipRecord] = []
        for item in raw:
            parsed = self._from_raw_record_dict(item)
            if parsed is not None:
                records.append(parsed)
        return records

    def _load_from_approved_json_files(self) -> list[PortalInternshipRecord]:
        if not self.extracted_data_dir.exists():
            return []
        records: list[PortalInternshipRecord] = []
        for path in sorted(self.extracted_data_dir.glob("*.json")):
            if path.name.startswith("_"):
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Skipping unreadable approved JSON %s: %s", path, exc)
                continue
            parsed = self._from_raw_record_dict(raw)
            if parsed is not None:
                records.append(parsed)
        return records

    def _load_from_excel_fallback(self) -> list[PortalInternshipRecord]:
        """Read-only fallback to `output/Internship_Records.xlsx` if no JSON records exist."""
        if not self.excel_path.exists():
            return []
        try:
            df = pd.read_excel(
                self.excel_path,
                sheet_name="Internship Records",
                dtype={"Student Mobile Number": str},
            )
        except Exception as exc:
            logger.warning("Could not read fallback Excel %s: %s", self.excel_path, exc)
            return []

        records: list[PortalInternshipRecord] = []
        for idx, row in df.iterrows():
            student = _clean_optional_str(row.get("Student Name"))
            company = _clean_optional_str(row.get("Company Name"))
            start_d = _clean_optional_str(row.get("Internship Start Date"))
            source_doc = _clean_optional_str(row.get("Source Document")) or f"excel_row_{idx}"
            sig = f"{student}|{company}|{start_d}|{source_doc}".lower()
            synthetic_id = "xls_" + hashlib.sha256(sig.encode("utf-8")).hexdigest()[:12]
            records.append(
                PortalInternshipRecord(
                    record_id=synthetic_id,
                    student_name=student,
                    company_name=company,
                    domain=_clean_optional_str(row.get("Domain")),
                    start_date=start_d,
                    end_date=_clean_optional_str(row.get("Internship End Date")),
                    stipend=_clean_optional_str(row.get("Stipend")),
                    internship_mode=_clean_optional_str(row.get("Internship Mode")),
                    explicit_skills=tuple(_clean_skills(row.get("Explicit Skills"))),
                    inferred_skills=tuple(_clean_skills(row.get("Inferred Skills"))),
                    mobile_number=_clean_optional_str(row.get("Student Mobile Number")),
                    email_id=_clean_optional_str(row.get("Student Email ID")),
                    source_document=source_doc,
                    processing_date=_clean_optional_str(row.get("Processing Date")) or "",
                    review_status=_clean_optional_str(row.get("Review Status")) or "Approved",
                    validation_status="valid",
                    excel_synced=True,
                )
            )
        return records

    def get_all_records(
        self,
        *,
        review_status: str | None = None,
        internship_status: str | None = None,
        internship_mode: str | None = None,
        company_name: str | None = None,
        domain: str | None = None,
        search_query: str | None = None,
        reference_date: date | None = None,
    ) -> list[PortalInternshipRecord]:
        """Load and optionally filter records from the existing Internship Portal."""
        by_id: dict[str, PortalInternshipRecord] = {}
        for rec in self._load_from_review_queue():
            by_id[rec.record_id] = rec
        # Merge any standalone approved JSON files not in queue
        for rec in self._load_from_approved_json_files():
            if rec.record_id not in by_id:
                by_id[rec.record_id] = rec

        records = list(by_id.values())
        if not records:
            records = self._load_from_excel_fallback()

        return self.filter_records(
            records,
            review_status=review_status,
            internship_status=internship_status,
            internship_mode=internship_mode,
            company_name=company_name,
            domain=domain,
            search_query=search_query,
            reference_date=reference_date,
        )

    @staticmethod
    def filter_records(
        records: list[PortalInternshipRecord],
        *,
        review_status: str | None = None,
        internship_status: str | None = None,
        internship_mode: str | None = None,
        company_name: str | None = None,
        domain: str | None = None,
        search_query: str | None = None,
        reference_date: date | None = None,
    ) -> list[PortalInternshipRecord]:
        """Apply case-insensitive filters to a list of PortalInternshipRecord items."""
        filtered = list(records)
        if review_status and review_status.lower() != "all":
            filtered = [
                r for r in filtered if r.review_status.lower() == review_status.strip().lower()
            ]
        if internship_status and internship_status.lower() != "all":
            filtered = [
                r
                for r in filtered
                if r.compute_internship_status(reference_date).lower()
                == internship_status.strip().lower()
            ]
        if internship_mode and internship_mode.lower() != "all":
            filtered = [
                r
                for r in filtered
                if (r.internship_mode or "").lower() == internship_mode.strip().lower()
            ]
        if company_name and company_name.lower() != "all":
            needle = company_name.strip().lower()
            filtered = [r for r in filtered if needle in (r.company_name or "").lower()]
        if domain and domain.lower() != "all":
            needle = domain.strip().lower()
            filtered = [r for r in filtered if needle in (r.domain or "").lower()]
        if search_query and search_query.strip():
            q = search_query.strip().lower()
            filtered = [
                r
                for r in filtered
                if any(
                    q in (field_val or "").lower()
                    for field_val in (
                        r.record_id,
                        r.student_name,
                        r.company_name,
                        r.domain,
                        r.email_id,
                        r.internship_mode,
                        r.review_status,
                        r.source_document,
                    )
                )
            ]
        return filtered

    def get_record_by_id(self, record_id: str) -> PortalInternshipRecord | None:
        for rec in self.get_all_records():
            if rec.record_id == record_id:
                return rec
        return None

    def get_approved_records(self) -> list[PortalInternshipRecord]:
        return self.get_all_records(review_status="Approved")

    def get_eligible_certificate_records(
        self,
        *,
        require_end_date_passed: bool | None = None,
        reference_date: date | None = None,
    ) -> list[PortalInternshipRecord]:
        """Return only records confirmed eligible for certificate generation."""
        enforce_end = (
            self.settings.require_end_date_passed
            if require_end_date_passed is None
            else require_end_date_passed
        )
        eligible: list[PortalInternshipRecord] = []
        for rec in self.get_approved_records():
            ok, _ = rec.is_certificate_eligible(
                require_end_date_passed=enforce_end,
                reference_date=reference_date,
            )
            if ok:
                eligible.append(rec)
        return eligible

    def to_dataframe(
        self,
        records: list[PortalInternshipRecord] | None = None,
        *,
        reference_date: date | None = None,
    ) -> pd.DataFrame:
        """Convert records into a structured pandas DataFrame for analytics and reports."""
        source = records if records is not None else self.get_all_records()
        rows = [rec.to_report_dict(reference_date=reference_date) for rec in source]
        if not rows:
            return pd.DataFrame(
                columns=[
                    "Record ID",
                    "Student Name",
                    "Company Name",
                    "Internship Role / Domain",
                    "Internship Start Date",
                    "Internship End Date",
                    "Internship Mode",
                    "Stipend",
                    "Explicit Skills",
                    "Inferred Skills",
                    "Student Email ID",
                    "Student Mobile Number",
                    "Review Status",
                    "Internship Status",
                    "Source Document",
                    "Processing Date",
                ]
            )
        return pd.DataFrame(rows)

    def get_source_diagnostics(self) -> dict[str, Any]:
        """Report read-only connection health with the existing portal's data stores."""
        queue_exists = self.review_queue_path.exists()
        excel_exists = self.excel_path.exists()
        approved_files = (
            [p for p in self.extracted_data_dir.glob("*.json") if not p.name.startswith("_")]
            if self.extracted_data_dir.exists()
            else []
        )
        all_records = self.get_all_records()
        return {
            "extracted_data_dir": str(self.extracted_data_dir),
            "review_queue_exists": queue_exists,
            "approved_json_count": len(approved_files),
            "excel_path": str(self.excel_path),
            "excel_exists": excel_exists,
            "total_records_loaded": len(all_records),
            "approved_records_loaded": sum(1 for r in all_records if r.review_status == "Approved"),
        }
