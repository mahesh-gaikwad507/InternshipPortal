"""Document-level (SHA-256) and record-level duplicate detection."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from schemas import DuplicateWarning, ExtractedInternshipData, InternshipRecord


def _norm_text(value: str | None) -> str:
    """Normalize string for fuzzy-safe equality comparison."""
    if not value:
        return ""
    return re.sub(r"\s+", " ", value.strip().lower())


def _parse_date(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str.strip(), "%Y-%m-%d")
    except ValueError:
        return None


def _dates_overlap_or_match(
    start_a: str | None,
    end_a: str | None,
    start_b: str | None,
    end_b: str | None,
) -> tuple[bool, str]:
    """Check whether two internship date windows match or overlap."""
    sa, ea = _parse_date(start_a), _parse_date(end_a)
    sb, eb = _parse_date(start_b), _parse_date(end_b)

    if sa and sb:
        if sa == sb:
            return True, "identical start date"
        eff_ea = ea or sa
        eff_eb = eb or sb
        if sa <= eff_eb and sb <= eff_ea:
            return True, "overlapping internship dates"
        return False, "distinct non-overlapping dates"

    # When one or both records lack dates, cannot prove distinct periods
    if not sa and not sb:
        return True, "both missing dates"
    return True, "partial date information"


def detect_duplicates(
    file_hash: str,
    extracted_data: ExtractedInternshipData,
    existing_records: list[InternshipRecord],
    exclude_record_id: str | None = None,
) -> DuplicateWarning:
    """Detect exact SHA-256 document duplicates and potential internship record duplicates."""
    exact_matches: list[dict[str, Any]] = []
    potential_matches: list[dict[str, Any]] = []

    cand_email = _norm_text(extracted_data.email_id)
    cand_name = _norm_text(extracted_data.student_name)
    cand_company = _norm_text(extracted_data.company_name)

    for rec in existing_records:
        if exclude_record_id and rec.record_id == exclude_record_id:
            continue

        if rec.file_hash == file_hash:
            exact_matches.append(
                {
                    "record_id": rec.record_id,
                    "source_document": rec.source_document,
                    "review_status": rec.review_status,
                    "student_name": rec.extracted_data.student_name,
                    "company_name": rec.extracted_data.company_name,
                    "reason": "Identical SHA-256 file hash",
                }
            )

        rec_email = _norm_text(rec.extracted_data.email_id)
        rec_name = _norm_text(rec.extracted_data.student_name)
        rec_company = _norm_text(rec.extracted_data.company_name)

        same_email = bool(cand_email and rec_email and cand_email == rec_email)
        same_name = bool(cand_name and rec_name and cand_name == rec_name)
        same_company = bool(cand_company and rec_company and cand_company == rec_company)

        # Require matching student identity (email or name) AND matching company
        # so multiple internships by the same student at different companies are NOT flagged.
        if (same_email or same_name) and same_company:
            dates_related, date_reason = _dates_overlap_or_match(
                extracted_data.start_date,
                extracted_data.end_date,
                rec.extracted_data.start_date,
                rec.extracted_data.end_date,
            )
            if dates_related:
                reasons = ["same company"]
                if same_email:
                    reasons.append("same student email")
                if same_name:
                    reasons.append("same student name")
                reasons.append(date_reason)

                potential_matches.append(
                    {
                        "record_id": rec.record_id,
                        "source_document": rec.source_document,
                        "review_status": rec.review_status,
                        "student_name": rec.extracted_data.student_name,
                        "company_name": rec.extracted_data.company_name,
                        "start_date": rec.extracted_data.start_date,
                        "end_date": rec.extracted_data.end_date,
                        "reason": ", ".join(reasons),
                    }
                )

    return DuplicateWarning(
        is_exact_file_duplicate=len(exact_matches) > 0,
        exact_file_matches=exact_matches,
        is_potential_record_duplicate=len(potential_matches) > 0,
        potential_record_matches=potential_matches,
    )
