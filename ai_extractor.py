"""Structured internship data extraction using local Qwen2.5:7B via Ollama."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ollama_client import OllamaClient, OllamaError
from schemas import ExtractedInternshipData
from utils import get_logger

logger = get_logger(__name__)

SYSTEM_PROMPT = (
    "You are an expert document information extraction AI specializing in internship offer letters "
    "and internship confirmation documents. You extract factual fields strictly from the provided text "
    "and return ONLY valid JSON matching the requested schema."
)

EXTRACTION_PROMPT_TEMPLATE = """Extract internship details into valid JSON matching this schema:
{{"student_name":null,"company_name":null,"start_date":null,"end_date":null,"stipend":null,"internship_mode":null,"domain":null,"skills":{{"explicit":[],"inferred":[]}},"mobile_number":null,"email_id":null}}

RULES:
- Never invent missing info; use null (or []) when absent.
- Use student/intern email_id and mobile_number only (never company/HR/support contacts).
- Use actual internship start_date and end_date in YYYY-MM-DD (never offer issue date); null if absent/ambiguous.
- Extract explicit internship stipend only (not salary/CTC or reimbursement). Use "Unpaid" only if explicitly stated unpaid; if omitted/not specified, use null.
- Use internship_mode only if stated ("Remote", "Onsite", "Hybrid"); otherwise null.
- skills.explicit: explicitly named skills; skills.inferred: concise 1-3 word implied skills. Never copy responsibility sentences.
- Return valid JSON only.

DOCUMENT TEXT:
\"\"\"
{document_text}
\"\"\""""


class AIExtractionError(RuntimeError):
    """Raised when AI extraction fails or input text is empty."""


@dataclass
class AIExtractionOutput:
    """Raw structured extraction result from Ollama."""

    data: ExtractedInternshipData
    raw_json: dict[str, Any]
    model_used: str


def _coerce_raw_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize minor LLM JSON formatting quirks before Pydantic parsing."""
    skills_raw = raw.get("skills")
    if isinstance(skills_raw, list):
        skills_norm = {"explicit": [str(s) for s in skills_raw if s], "inferred": []}
    elif isinstance(skills_raw, dict):
        explicit = skills_raw.get("explicit") or []
        inferred = skills_raw.get("inferred") or []
        skills_norm = {
            "explicit": [str(s).strip() for s in explicit if str(s).strip()]
            if isinstance(explicit, list)
            else [],
            "inferred": [str(s).strip() for s in inferred if str(s).strip()]
            if isinstance(inferred, list)
            else [],
        }
    else:
        skills_norm = {"explicit": [], "inferred": []}

    def _clean_opt_str(val: Any) -> str | None:
        if val is None:
            return None
        s = str(val).strip()
        if s.lower() in {"", "null", "none", "n/a", "na", "not specified", "unknown"}:
            return None
        return s

    return {
        "student_name": _clean_opt_str(raw.get("student_name")),
        "company_name": _clean_opt_str(raw.get("company_name")),
        "start_date": _clean_opt_str(raw.get("start_date")),
        "end_date": _clean_opt_str(raw.get("end_date")),
        "stipend": _clean_opt_str(raw.get("stipend")),
        "internship_mode": _clean_opt_str(raw.get("internship_mode")),
        "domain": _clean_opt_str(raw.get("domain")),
        "skills": skills_norm,
        "mobile_number": _clean_opt_str(raw.get("mobile_number")),
        "email_id": _clean_opt_str(raw.get("email_id")),
    }


def extract_internship_fields(
    document_text: str,
    client: OllamaClient | None = None,
    model: str | None = None,
) -> AIExtractionOutput:
    """Send cleaned non-empty document text to Ollama and parse the 10-field schema."""
    if not document_text or not document_text.strip():
        raise AIExtractionError("Cannot run AI extraction on empty text.")

    ollama = client or OllamaClient()
    prompt = EXTRACTION_PROMPT_TEMPLATE.format(document_text=document_text.strip())

    try:
        raw_json, model_used = ollama.generate_json(
            prompt=prompt,
            system_prompt=SYSTEM_PROMPT,
            model=model,
            temperature=0.0,
        )
    except OllamaError as exc:
        raise AIExtractionError(f"AI extraction failed: {exc}") from exc

    coerced = _coerce_raw_payload(raw_json)
    data = ExtractedInternshipData.model_validate(coerced)
    logger.info("Extracted fields with model '%s' for student=%s", model_used, data.student_name)
    return AIExtractionOutput(data=data, raw_json=raw_json, model_used=model_used)
