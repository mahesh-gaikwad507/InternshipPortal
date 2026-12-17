"""Pydantic-backed domain validation for extracted internship records."""

from __future__ import annotations

import re
from datetime import datetime

from schemas import ExtractedInternshipData, SkillsPayload, ValidationReport

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
GENERIC_COMPANY_PREFIXES = (
    "hr@",
    "careers@",
    "jobs@",
    "recruitment@",
    "talent@",
    "info@",
    "contact@",
    "support@",
    "noreply@",
    "no-reply@",
    "admin@",
    "internship@",
    "internships@",
)

DATE_INPUT_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%Y/%m/%d",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%B %d %Y",
    "%b %d %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
)

MODE_NORMALIZATION = {
    "remote": "Remote",
    "work from home": "Remote",
    "wfh": "Remote",
    "online": "Remote",
    "virtual": "Remote",
    "onsite": "Onsite",
    "on-site": "Onsite",
    "on site": "Onsite",
    "in-office": "Onsite",
    "in office": "Onsite",
    "office": "Onsite",
    "offline": "Onsite",
    "hybrid": "Hybrid",
}

FIELD_LABELS = {
    "student_name": "Student Name",
    "company_name": "Company Name",
    "start_date": "Internship Start Date",
    "end_date": "Internship End Date",
    "stipend": "Stipend",
    "internship_mode": "Internship Mode",
    "domain": "Domain",
    "skills.explicit": "Explicit Skills",
    "skills.inferred": "Inferred Skills",
    "mobile_number": "Student Mobile Number",
    "email_id": "Student Email ID",
}


def _normalize_date(raw_date: str | None, label: str, warnings: list[str]) -> str | None:
    """Normalize a date string to YYYY-MM-DD or record a validation warning."""
    if not raw_date:
        return None
    cleaned = re.sub(r"(\d+)(st|nd|rd|th)\b", r"\1", raw_date.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned)
    for fmt in DATE_INPUT_FORMATS:
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    warnings.append(f"{label} '{raw_date}' is not a valid YYYY-MM-DD date and was cleared for review.")
    return None


def _validate_email(raw_email: str | None, warnings: list[str]) -> str | None:
    """Validate email syntax and flag generic corporate/HR addresses."""
    if not raw_email:
        return None
    email = raw_email.strip().lower()
    if not EMAIL_REGEX.match(email):
        warnings.append(f"Student Email ID '{raw_email}' has an invalid format.")
        return raw_email.strip()
    if email.startswith(GENERIC_COMPANY_PREFIXES):
        warnings.append(
            f"Student Email ID '{email}' looks like a generic company/HR address; please verify."
        )
    return email


def _validate_mobile(raw_mobile: str | None, warnings: list[str]) -> str | None:
    """Normalize and validate mobile number while preserving text format."""
    if not raw_mobile:
        return None
    cleaned = re.sub(r"[^\d+]", "", raw_mobile.strip())
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 7 or len(digits) > 15:
        warnings.append(
            f"Student Mobile Number '{raw_mobile}' has {len(digits)} digits (expected 7-15)."
        )
        return raw_mobile.strip()
    return cleaned


def _validate_mode(raw_mode: str | None, warnings: list[str]) -> str | None:
    """Normalize internship mode to Remote / Onsite / Hybrid when recognized."""
    if not raw_mode:
        return None
    key = re.sub(r"\s+", " ", raw_mode.strip().lower())
    if key in MODE_NORMALIZATION:
        return MODE_NORMALIZATION[key]
    warnings.append(
        f"Internship Mode '{raw_mode}' is non-standard (expected Remote, Onsite, or Hybrid)."
    )
    return raw_mode.strip()


def _validate_stipend(raw_stipend: str | None, warnings: list[str]) -> str | None:
    """Check stipend for accidental salary/CTC/reimbursement confusion."""
    if not raw_stipend:
        return None
    lower = raw_stipend.lower()
    if any(term in lower for term in ("ctc", "per annum", "p.a.", "lpa", "annual salary")):
        warnings.append(
            f"Stipend '{raw_stipend}' mentions annual salary/CTC; confirm it is an internship stipend."
        )
    elif "reimbursement" in lower and "stipend" not in lower:
        warnings.append(
            f"Stipend '{raw_stipend}' mentions reimbursement; confirm whether a stipend is actually paid."
        )
    return raw_stipend.strip()


def _clean_skills_list(
    skills: list[str],
    category: str,
    warnings: list[str],
) -> list[str]:
    """Deduplicate skills and warn/filter overly long responsibility sentences."""
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in skills:
        item = re.sub(r"\s+", " ", str(raw).strip()).strip(".,;:-•")
        if not item:
            continue
        word_count = len(item.split())
        if len(item) > 55 or word_count > 6:
            warnings.append(
                f"Removed sentence-like entry from {category} skills: '{item[:45]}...'."
            )
            continue
        norm_key = item.lower()
        if norm_key not in seen:
            seen.add(norm_key)
            cleaned.append(item)
    return cleaned


def validate_internship_data(data: ExtractedInternshipData) -> ValidationReport:
    """Validate and normalize extracted internship data without rejecting incomplete documents."""
    warnings: list[str] = []

    student_name = data.student_name.strip() if data.student_name and data.student_name.strip() else None
    company_name = data.company_name.strip() if data.company_name and data.company_name.strip() else None
    domain = data.domain.strip() if data.domain and data.domain.strip() else None

    start_date = _normalize_date(data.start_date, "Internship Start Date", warnings)
    end_date = _normalize_date(data.end_date, "Internship End Date", warnings)

    if start_date and end_date:
        dt_start = datetime.strptime(start_date, "%Y-%m-%d")
        dt_end = datetime.strptime(end_date, "%Y-%m-%d")
        if dt_end < dt_start:
            warnings.append(
                f"Internship End Date ({end_date}) is earlier than Start Date ({start_date})."
            )
        elif (dt_end - dt_start).days > 730:
            warnings.append(
                f"Internship duration ({(dt_end - dt_start).days} days) exceeds 2 years; please verify dates."
            )

    stipend = _validate_stipend(data.stipend, warnings)
    internship_mode = _validate_mode(data.internship_mode, warnings)
    mobile_number = _validate_mobile(data.mobile_number, warnings)
    email_id = _validate_email(data.email_id, warnings)

    explicit_skills = _clean_skills_list(data.skills.explicit, "explicit", warnings)
    inferred_skills = _clean_skills_list(data.skills.inferred, "inferred", warnings)
    # Avoid duplicating explicit skills inside inferred skills
    explicit_keys = {s.lower() for s in explicit_skills}
    inferred_skills = [s for s in inferred_skills if s.lower() not in explicit_keys]

    validated = ExtractedInternshipData(
        student_name=student_name,
        company_name=company_name,
        start_date=start_date,
        end_date=end_date,
        stipend=stipend,
        internship_mode=internship_mode,
        domain=domain,
        skills=SkillsPayload(explicit=explicit_skills, inferred=inferred_skills),
        mobile_number=mobile_number,
        email_id=email_id,
    )

    missing_fields: list[str] = []
    for attr in (
        "student_name",
        "company_name",
        "start_date",
        "end_date",
        "stipend",
        "internship_mode",
        "domain",
        "mobile_number",
        "email_id",
    ):
        if getattr(validated, attr) is None:
            missing_fields.append(FIELD_LABELS[attr])

    if not validated.skills.explicit:
        missing_fields.append(FIELD_LABELS["skills.explicit"])
    if not validated.skills.inferred:
        missing_fields.append(FIELD_LABELS["skills.inferred"])

    status = "valid_with_warnings" if warnings else "valid"
    return ValidationReport(
        data=validated,
        validation_status=status,
        warnings=warnings,
        missing_fields=missing_fields,
    )
