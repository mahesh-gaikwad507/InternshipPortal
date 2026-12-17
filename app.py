"""Streamlit interface for Internship Document Intelligence - OCR & AI Extractor."""

from __future__ import annotations

import re
from datetime import datetime
from io import BytesIO
from pathlib import Path

import streamlit as st
from PIL import Image

from config import settings
from document_classifier import classify_document
from document_processor import DocumentProcessor
from excel_exporter import get_workbook_bytes, read_excel_dataframe
from schemas import ExtractedInternshipData, InternshipRecord, SkillsPayload
from utils import MISSING_DISPLAY, compute_sha256_bytes, format_display_value

PAGE_TITLE = "Internship Document Intelligence – OCR & AI Extractor"
NAV_PAGES = [
    "Home",
    "Upload Documents",
    "Extraction Results",
    "Extraction History",
    "Excel Records",
    "Settings",
]
NAV_LABELS = {
    "Home": "🏠  Home",
    "Upload Documents": "📤  Upload Documents",
    "Extraction Results": "📝  Extraction Results",
    "Extraction History": "📜  Extraction History",
    "Excel Records": "📊  Excel Records",
    "Settings": "⚙️  Settings",
}

st.set_page_config(
    page_title=PAGE_TITLE,
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def get_processor() -> DocumentProcessor:
    """Create a cached DocumentProcessor so PaddleOCR stays warm across reruns."""
    return DocumentProcessor()


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background-color: #f3f7f6;
        }
        .block-container {
            padding-top: 1.25rem;
            padding-bottom: 2.5rem;
            max-width: 1280px;
        }
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0b2926 0%, #13423c 100%);
        }
        section[data-testid="stSidebar"] * {
            color: #e6f4f1 !important;
        }
        section[data-testid="stSidebar"] .stRadio > div {
            gap: 0.35rem;
        }
        section[data-testid="stSidebar"] label[data-baseweb="radio"] {
            background: rgba(255, 255, 255, 0.06);
            border: 1px solid rgba(255, 255, 255, 0.10);
            border-radius: 10px;
            padding: 0.45rem 0.75rem;
            transition: all 0.15s ease;
        }
        section[data-testid="stSidebar"] label[data-baseweb="radio"]:hover {
            background: rgba(20, 184, 166, 0.24);
            border-color: rgba(94, 234, 212, 0.55);
        }
        .hero-banner {
            background: linear-gradient(135deg, #0b2926 0%, #0f524c 52%, #0d9488 100%);
            border-radius: 16px;
            padding: 1.35rem 1.75rem;
            color: #ffffff;
            margin-bottom: 1.25rem;
            box-shadow: 0 10px 25px rgba(11, 41, 38, 0.16);
        }
        .hero-title {
            font-size: 1.6rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            margin: 0;
            color: #ffffff;
        }
        .hero-sub {
            font-size: 0.92rem;
            color: #ccfbf1;
            margin-top: 0.35rem;
            margin-bottom: 0;
        }
        .kpi-card {
            background: #ffffff;
            border: 1px solid #d7e5e2;
            border-radius: 14px;
            padding: 1rem 1.2rem;
            box-shadow: 0 2px 8px rgba(11, 41, 38, 0.05);
        }
        .kpi-label {
            font-size: 0.78rem;
            color: #4b635e;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }
        .kpi-value {
            font-size: 1.9rem;
            font-weight: 700;
            color: #0b2926;
            margin-top: 0.2rem;
            line-height: 1.1;
        }
        .kpi-sub {
            font-size: 0.78rem;
            color: #5f7570;
            margin-top: 0.35rem;
        }
        .status-badge {
            display: inline-block;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 600;
            margin-right: 6px;
        }
        .badge-ok { background: #dcfce7; color: #166534; border: 1px solid #bbf7d0; }
        .badge-warn { background: #fef3c7; color: #92400e; border: 1px solid #fde68a; }
        .badge-err { background: #fee2e2; color: #991b1b; border: 1px solid #fecaca; }
        .badge-info { background: #ccfbf1; color: #115e59; border: 1px solid #99f6e4; }
        .pill-missing {
            display: inline-block;
            background: #fef3c7;
            color: #92400e;
            border: 1px solid #fde68a;
            border-radius: 999px;
            padding: 2px 10px;
            font-size: 0.78rem;
            margin: 2px 4px 2px 0;
        }
        .pill-skill {
            display: inline-block;
            background: #ecfdf5;
            color: #047857;
            border: 1px solid #a7f3d0;
            border-radius: 999px;
            padding: 2px 10px;
            font-size: 0.78rem;
            margin: 2px 4px 2px 0;
        }
        .pill-inferred {
            display: inline-block;
            background: #f0fdfa;
            color: #0f766e;
            border: 1px solid #99f6e4;
            border-radius: 999px;
            padding: 2px 10px;
            font-size: 0.78rem;
            margin: 2px 4px 2px 0;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _parse_skills_text(raw: str) -> list[str]:
    """Parse comma- or newline-separated skills from an editor input."""
    if not raw or raw.strip().lower() == MISSING_DISPLAY.lower():
        return []
    parts = re.split(r"[,\n;]+", raw)
    return [p.strip() for p in parts if p.strip()]


def _opt_input_to_none(val: str) -> str | None:
    cleaned = (val or "").strip()
    if not cleaned or cleaned.lower() == MISSING_DISPLAY.lower():
        return None
    return cleaned


def _render_kpi_card(label: str, value: str | int, accent: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="kpi-card" style="border-top: 4px solid {accent};">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            <div class="kpi-sub">{subtitle}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_hero_banner() -> None:
    st.markdown(
        f"""
        <div class="hero-banner">
            <div class="hero-title">📄 {PAGE_TITLE}</div>
            <p class="hero-sub">
                Local PyMuPDF + PaddleOCR ({settings.ocr_version}) + Ollama ({settings.ollama_primary_model})
                with human-in-the-loop review and Excel export.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_home(processor: DocumentProcessor) -> None:
    counts = processor.storage.get_dashboard_counts()
    ollama_status = processor.ollama_client.get_status()
    stored_uploads = processor.list_stored_uploads()

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        _render_kpi_card("Total Processed", counts["total_processed"], "#0d9488", "Documents ingested")
    with c2:
        _render_kpi_card("Approved Records", counts["approved"], "#16a34a", "Synced to Excel")
    with c3:
        _render_kpi_card("Pending Reviews", counts["pending"], "#d97706", "Awaiting verification")
    with c4:
        _render_kpi_card("Failed Documents", counts["failed"], "#dc2626", "Corrupt or unreadable")

    st.markdown("<br>", unsafe_allow_html=True)
    left, right = st.columns([1.2, 1])

    with left:
        st.markdown("#### System & Model Health")
        with st.container(border=True):
            if ollama_status["connected"]:
                model_state = (
                    "Ready"
                    if ollama_status["primary_available"]
                    else "Not found on server"
                )
                st.markdown(
                    f'<span class="status-badge badge-ok">Ollama Connected</span>'
                    f'<span class="status-badge badge-info">{ollama_status["primary_model"]} ({model_state})</span>',
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"Server: `{ollama_status['base_url']}` | "
                    f"Secondary fallback: `{ollama_status['secondary_model']}`"
                )
            else:
                st.markdown(
                    '<span class="status-badge badge-err">Ollama Offline</span>',
                    unsafe_allow_html=True,
                )
                st.error(ollama_status["message"])

            ocr_status = processor.ocr_engine.get_status()
            st.markdown(
                f"**OCR Engine:** PaddleOCR `{ocr_status.get('ocr_version', settings.ocr_version)}` "
                f"on `{ocr_status['device'].upper()}` | "
                f"**Stored Upload Files:** `{len(stored_uploads)}`"
            )

    with right:
        st.markdown("#### Quick Workflow")
        with st.container(border=True):
            st.markdown(
                """
                1. **Upload Documents** — Stage PDFs or offer letter photos (`PDF/JPG/PNG`).
                2. **Review & Edit** — Inspect OCR/AI fields, warnings, and duplicates in **Extraction Results**.
                3. **Approve & Export** — Save approved JSONs and download `Internship_Records.xlsx`.
                """
            )

    st.markdown("#### Recent Activity")
    history = processor.storage.list_history()[:6]
    if not history:
        st.info("No documents processed yet. Head to **Upload Documents** to get started.")
    else:
        rows = [
            {
                "Document": h.source_document,
                "Type": h.document_kind,
                "Status": h.status,
                "Warnings": h.warnings_count,
                "Timestamp": h.timestamp,
                "Details": h.error or (f"Record {h.record_id}" if h.record_id else ""),
            }
            for h in history
        ]
        st.dataframe(rows, use_container_width=True, hide_index=True)


def _render_upload(processor: DocumentProcessor) -> None:
    st.subheader("Upload & Manage Internship Documents")
    st.caption(
        "Supports digital PDFs, scanned PDFs, and offer letter photographs (PDF, JPG, JPEG, PNG)."
    )

    if "staged_uploads" not in st.session_state:
        st.session_state["staged_uploads"] = {}
    if "last_batch_outcomes" not in st.session_state:
        st.session_state["last_batch_outcomes"] = []

    uploaded_files = st.file_uploader(
        "Drop or select documents to stage for extraction",
        type=["pdf", "jpg", "jpeg", "png"],
        accept_multiple_files=True,
        key="doc_uploader",
    )

    if uploaded_files:
        for uf in uploaded_files:
            raw = uf.getvalue()
            file_key = f"{uf.name}::{compute_sha256_bytes(raw)[:12]}"
            if file_key not in st.session_state["staged_uploads"]:
                inspection = classify_document(raw, filename=uf.name)
                st.session_state["staged_uploads"][file_key] = {
                    "name": uf.name,
                    "bytes": raw,
                    "size_kb": round(len(raw) / 1024, 1),
                    "inspection": inspection,
                }

    staged: dict[str, dict] = st.session_state["staged_uploads"]
    if staged:
        st.markdown(f"#### Staged Queue ({len(staged)} file(s))")
        keys_to_remove: list[str] = []

        for key, item in staged.items():
            inspection = item["inspection"]
            with st.container(border=True):
                col_info, col_preview, col_action = st.columns([3, 2, 1])
                with col_info:
                    st.markdown(f"**{item['name']}**")
                    st.caption(f"Size: {item['size_kb']} KB")
                    if inspection.is_valid:
                        st.markdown(
                            f'<span class="status-badge badge-ok">Valid</span>'
                            f'<span class="status-badge badge-info">{inspection.kind}</span>'
                            f'<span class="status-badge badge-info">{inspection.page_count} page(s)</span>',
                            unsafe_allow_html=True,
                        )
                    else:
                        st.error(f"Validation failed: {inspection.error}")

                with col_preview:
                    if inspection.is_valid and inspection.kind == "image":
                        try:
                            img = Image.open(BytesIO(item["bytes"]))
                            st.image(img, width=150, caption="Preview")
                        except Exception:
                            st.caption("Preview unavailable")
                    elif inspection.is_valid:
                        st.caption(
                            f"Selectable text pages: {inspection.page_count - len(inspection.pages_needing_ocr)} | "
                            f"OCR pages: {len(inspection.pages_needing_ocr)}"
                        )

                with col_action:
                    if st.button("Remove", key=f"rm_{key}", use_container_width=True):
                        keys_to_remove.append(key)

        if keys_to_remove:
            for k in keys_to_remove:
                st.session_state["staged_uploads"].pop(k, None)
            st.rerun()

        act1, act2, _ = st.columns([2, 1.3, 2.7])
        with act1:
            process_clicked = st.button(
                "Process Documents",
                type="primary",
                use_container_width=True,
            )
        with act2:
            if st.button("Clear Staged", use_container_width=True):
                st.session_state["staged_uploads"] = {}
                st.rerun()

        if process_clicked:
            batch_items = [(item["name"], item["bytes"]) for item in staged.values()]
            progress_bar = st.progress(0.0, text="Initializing processing...")
            status_container = st.container()
            outcomes = []
            total = len(batch_items)

            for idx, (doc_name, doc_bytes) in enumerate(batch_items, start=1):
                progress_bar.progress(
                    (idx - 1) / max(total, 1),
                    text=f"Processing ({idx}/{total}): {doc_name}...",
                )
                outcome = processor.process_document(doc_bytes, filename=doc_name)
                outcomes.append(outcome)
                with status_container:
                    if outcome.success and outcome.record:
                        st.success(
                            f"✅ **{doc_name}** processed (`{outcome.record.record_id}`) "
                            f"— Ready for review under **Extraction Results**."
                        )
                    else:
                        st.error(f"❌ **{doc_name}** failed: {outcome.error}")

            progress_bar.progress(1.0, text="Processing complete.")
            st.session_state["last_batch_outcomes"] = [
                {
                    "name": o.source_document,
                    "success": o.success,
                    "record_id": o.record.record_id if o.record else None,
                    "error": o.error,
                }
                for o in outcomes
            ]
            st.session_state["staged_uploads"] = {}
    else:
        st.info("No documents currently staged. Upload PDF, JPG, JPEG, or PNG files above.")

    if st.session_state["last_batch_outcomes"]:
        with st.expander("Latest Batch Summary", expanded=True):
            for res in st.session_state["last_batch_outcomes"]:
                if res["success"]:
                    st.write(f"- ✅ `{res['name']}` → Record `{res['record_id']}` (Pending Review)")
                else:
                    st.write(f"- ❌ `{res['name']}` → Failed: {res['error']}")

    st.markdown("---")
    st.markdown("#### Stored Uploaded Data Files (`uploads/`)")
    stored_files = processor.list_stored_uploads()
    if not stored_files:
        st.caption("No stored uploaded files on disk.")
        return

    top_left, top_right = st.columns([3, 1.3])
    with top_left:
        st.caption(
            f"{len(stored_files)} stored file(s) used for reprocessing and preview. "
            "You can delete individual files or clear all uploaded files below."
        )
    with top_right:
        if st.button("Delete All Uploaded Files", use_container_width=True):
            removed_count = processor.delete_all_uploaded_files()
            st.success(f"Deleted {removed_count} uploaded file(s) from disk.")
            st.rerun()

    for f_item in stored_files:
        mod_str = datetime.fromtimestamp(f_item["modified_ts"]).strftime("%Y-%m-%d %H:%M")
        with st.container(border=True):
            fc1, fc2, fc3 = st.columns([3.2, 1.8, 1])
            with fc1:
                st.write(f"**{f_item['filename']}**")
            with fc2:
                rec_tag = f"Record: `{f_item['record_id']}`" if f_item["record_id"] else "Unlinked"
                st.caption(f"{f_item['size_kb']} KB • {mod_str} • {rec_tag}")
            with fc3:
                if st.button(
                    "Delete File",
                    key=f"del_up_{f_item['filename']}",
                    use_container_width=True,
                ):
                    processor.delete_uploaded_file_by_path(f_item["path"])
                    st.success(f"Deleted `{f_item['filename']}`.")
                    st.rerun()


def _render_record_editor(processor: DocumentProcessor, record: InternshipRecord) -> None:
    data = record.extracted_data
    rec_id = record.record_id

    status_class = (
        "badge-ok"
        if record.review_status == "Approved"
        else ("badge-err" if record.review_status == "Rejected" else "badge-warn")
    )
    doc_kind = record.ocr_metadata.get("document_kind", "unknown")
    avg_conf = record.ocr_metadata.get("average_confidence")
    conf_label = f"{round(avg_conf * 100, 1)}%" if isinstance(avg_conf, (int, float)) else "N/A"
    model_used = record.ocr_metadata.get("model_used", settings.ollama_primary_model)

    st.markdown(
        f'<span class="status-badge {status_class}">{record.review_status}</span>'
        f'<span class="status-badge badge-info">{doc_kind}</span>'
        f'<span class="status-badge badge-info">Confidence: {conf_label}</span>'
        f'<span class="status-badge badge-info">Model: {model_used}</span>',
        unsafe_allow_html=True,
    )

    if record.duplicate_info.is_exact_file_duplicate:
        matches = record.duplicate_info.exact_file_matches
        match_desc = ", ".join(
            f"{m['source_document']} ({m['review_status']})" for m in matches
        )
        st.warning(
            f"**Exact File Duplicate (SHA-256):** Matches previously uploaded file(s): {match_desc}."
        )

    if record.duplicate_info.is_potential_record_duplicate:
        matches = record.duplicate_info.potential_record_matches
        details = "; ".join(
            f"{m.get('student_name') or 'Unknown'} @ {m.get('company_name') or 'Unknown'} "
            f"[{m.get('start_date') or '?'} to {m.get('end_date') or '?'}] ({m['reason']})"
            for m in matches
        )
        st.warning(
            f"**Potential Duplicate Internship Record:** {details}. "
            "Review before approving to update or skip."
        )

    col_warn, col_miss = st.columns(2)
    with col_warn:
        if record.validation_warnings:
            st.warning(
                "**Validation Warnings:**\n"
                + "\n".join(f"- {w}" for w in record.validation_warnings)
            )
        else:
            st.success("Validation passed with zero warnings.")

    with col_miss:
        if record.missing_fields:
            pills = "".join(
                f'<span class="pill-missing">{fld}: Not Specified</span>'
                for fld in record.missing_fields
            )
            st.markdown(f"**Missing Fields (`Not Specified`):**<br>{pills}", unsafe_allow_html=True)
        else:
            st.success("All 10 fields populated.")

    stored_path_str = record.ocr_metadata.get("stored_upload_path")
    has_image_preview = bool(
        stored_path_str
        and Path(stored_path_str).exists()
        and Path(stored_path_str).suffix.lower() in settings.image_extensions
    )

    if has_image_preview:
        form_col, img_col = st.columns([2.2, 1])
    else:
        form_col, img_col = st.container(), None

    if img_col is not None and stored_path_str:
        with img_col:
            st.markdown("**Uploaded Document**")
            st.image(stored_path_str, use_container_width=True)

    with form_col:
        with st.form(key=f"edit_form_{rec_id}"):
            c1, c2 = st.columns(2)
            with c1:
                student_name = st.text_input(
                    "1. Student Name",
                    value=data.student_name or "",
                    placeholder=MISSING_DISPLAY,
                )
                start_date = st.text_input(
                    "3. Internship Start Date (YYYY-MM-DD)",
                    value=data.start_date or "",
                    placeholder=MISSING_DISPLAY,
                )
                stipend = st.text_input(
                    "5. Stipend",
                    value=data.stipend or "",
                    placeholder=MISSING_DISPLAY,
                )
                domain = st.text_input(
                    "7. Domain",
                    value=data.domain or "",
                    placeholder=MISSING_DISPLAY,
                )
                mobile_number = st.text_input(
                    "9. Student Mobile Number",
                    value=data.mobile_number or "",
                    placeholder=MISSING_DISPLAY,
                )

            with c2:
                company_name = st.text_input(
                    "2. Company Name",
                    value=data.company_name or "",
                    placeholder=MISSING_DISPLAY,
                )
                end_date = st.text_input(
                    "4. Internship End Date (YYYY-MM-DD)",
                    value=data.end_date or "",
                    placeholder=MISSING_DISPLAY,
                )
                mode_options = ["", "Remote", "Onsite", "Hybrid"]
                current_mode = data.internship_mode or ""
                if current_mode not in mode_options:
                    mode_options.append(current_mode)
                internship_mode = st.selectbox(
                    "6. Internship Mode",
                    options=mode_options,
                    index=mode_options.index(current_mode),
                    format_func=lambda x: MISSING_DISPLAY if x == "" else x,
                )
                email_id = st.text_input(
                    "10. Student Email ID",
                    value=data.email_id or "",
                    placeholder=MISSING_DISPLAY,
                )

            sk1, sk2 = st.columns(2)
            with sk1:
                explicit_skills_raw = st.text_area(
                    "8a. Explicit Skills (comma or newline separated)",
                    value=", ".join(data.skills.explicit),
                    height=85,
                    placeholder=MISSING_DISPLAY,
                )
                if data.skills.explicit:
                    st.markdown(
                        "".join(f'<span class="pill-skill">{s}</span>' for s in data.skills.explicit),
                        unsafe_allow_html=True,
                    )
            with sk2:
                inferred_skills_raw = st.text_area(
                    "8b. Inferred Skills (comma or newline separated)",
                    value=", ".join(data.skills.inferred),
                    height=85,
                    placeholder=MISSING_DISPLAY,
                )
                if data.skills.inferred:
                    st.markdown(
                        "".join(f'<span class="pill-inferred">{s}</span>' for s in data.skills.inferred),
                        unsafe_allow_html=True,
                    )

            replace_dup = False
            if (
                record.duplicate_info.is_exact_file_duplicate
                or record.duplicate_info.is_potential_record_duplicate
            ):
                replace_dup = st.checkbox(
                    "Update existing matching row in Excel if duplicate exists (unchecked = skip duplicate row)",
                    value=False,
                )

            b1, b2, b3, b4 = st.columns(4)
            save_edits_btn = b1.form_submit_button("Save Edits", use_container_width=True)
            approve_btn = b2.form_submit_button(
                "Approve and Save",
                type="primary",
                use_container_width=True,
            )
            reject_btn = b3.form_submit_button("Reject", use_container_width=True)
            reprocess_btn = b4.form_submit_button("Reprocess", use_container_width=True)

    edited_payload = ExtractedInternshipData(
        student_name=_opt_input_to_none(student_name),
        company_name=_opt_input_to_none(company_name),
        start_date=_opt_input_to_none(start_date),
        end_date=_opt_input_to_none(end_date),
        stipend=_opt_input_to_none(stipend),
        internship_mode=_opt_input_to_none(internship_mode),
        domain=_opt_input_to_none(domain),
        skills=SkillsPayload(
            explicit=_parse_skills_text(explicit_skills_raw),
            inferred=_parse_skills_text(inferred_skills_raw),
        ),
        mobile_number=_opt_input_to_none(mobile_number),
        email_id=_opt_input_to_none(email_id),
    )

    if save_edits_btn:
        processor.update_record_edits(rec_id, edited_payload)
        st.success("Edits saved and re-validated.")
        st.rerun()

    if approve_btn:
        approved, json_path, excel_path, excel_written = processor.approve_and_save_record(
            rec_id,
            edited_data=edited_payload,
            replace_existing_excel_match=replace_dup,
        )
        msg = f"Approved and saved JSON to `{json_path.name}`."
        if excel_written:
            msg += f" Excel workbook updated at `{excel_path}`."
        else:
            msg += " Duplicate row already present in Excel (skipped insertion)."
        st.success(msg)
        st.rerun()

    if reject_btn:
        processor.reject_record(rec_id)
        st.warning(f"Record `{rec_id}` rejected. It will not be saved to Excel.")
        st.rerun()

    if reprocess_btn:
        with st.spinner(f"Reprocessing {record.source_document}..."):
            outcome = processor.reprocess_record(rec_id)
        if outcome.success:
            st.success("Document reprocessed successfully.")
            st.rerun()
        else:
            st.error(f"Reprocessing failed: {outcome.error}")

    with st.expander("Delete Record / Uploaded Data File", expanded=False):
        d1, d2 = st.columns(2)
        with d1:
            has_upload = bool(stored_path_str and Path(stored_path_str).exists())
            if st.button(
                "Delete Raw Uploaded File Only",
                key=f"del_raw_{rec_id}",
                disabled=not has_upload,
                use_container_width=True,
            ):
                if stored_path_str and processor.delete_uploaded_file_by_path(stored_path_str):
                    st.success("Raw uploaded file deleted; extracted record preserved.")
                    st.rerun()
        with d2:
            if st.button(
                "Delete Entire Record & Uploaded File",
                key=f"del_all_{rec_id}",
                use_container_width=True,
            ):
                processor.delete_record_completely(rec_id, remove_from_excel=True)
                st.success(f"Deleted record `{rec_id}` and associated files.")
                st.rerun()

    with st.expander("OCR & Document Metadata / Extracted Text Preview", expanded=False):
        st.json(
            {
                "record_id": record.record_id,
                "source_document": record.source_document,
                "file_hash": record.file_hash,
                "extraction_timestamp": record.extraction_timestamp,
                "review_status": record.review_status,
                "validation_status": record.validation_status,
                "ocr_metadata": record.ocr_metadata,
            }
        )
        st.text_area(
            "Cleaned Text Sent to Qwen",
            value=record.raw_text_preview,
            height=220,
            disabled=True,
        )


def _render_extraction_results(processor: DocumentProcessor) -> None:
    st.subheader("Extraction Results & Human Review")
    records = processor.storage.list_records()
    if not records:
        st.info("No extracted records available yet. Upload and process documents first.")
        return

    status_filter = st.radio(
        "Filter by Review Status",
        options=["Pending Review", "Approved", "Rejected", "All"],
        horizontal=True,
    )
    filtered = (
        records
        if status_filter == "All"
        else [r for r in records if r.review_status == status_filter]
    )

    if not filtered:
        st.info(f"No records with status '{status_filter}'.")
        return

    labels = {
        r.record_id: (
            f"[{r.review_status}] {r.source_document} — "
            f"{format_display_value(r.extracted_data.student_name)} / "
            f"{format_display_value(r.extracted_data.company_name)} "
            f"({r.record_id})"
        )
        for r in filtered
    }
    selected_id = st.selectbox(
        "Select Record to Review / Edit",
        options=list(labels.keys()),
        format_func=lambda rid: labels[rid],
    )
    selected_record = next(r for r in filtered if r.record_id == selected_id)
    _render_record_editor(processor, selected_record)


def _render_history(processor: DocumentProcessor) -> None:
    st.subheader("Extraction History")
    history = processor.storage.list_history()
    if not history:
        st.info("No document processing history recorded yet.")
        return

    c1, c2, c3 = st.columns([2.2, 1, 1])
    with c1:
        query = st.text_input("Search filename or error", value="")
    with c2:
        status_opt = st.selectbox(
            "Status",
            options=["All", "Processed", "Approved", "Rejected", "Failed"],
        )
    with c3:
        st.write("")
        st.write("")
        if st.button("Clear History", use_container_width=True):
            removed = processor.storage.clear_history()
            st.success(f"Cleared {removed} history entry/entries.")
            st.rerun()

    rows = []
    for h in history:
        if status_opt != "All" and h.status != status_opt:
            continue
        if query.strip():
            q = query.strip().lower()
            if q not in h.source_document.lower() and q not in (h.error or "").lower():
                continue
        rows.append(
            {
                "Timestamp": h.timestamp,
                "Source Document": h.source_document,
                "Document Kind": h.document_kind,
                "Status": h.status,
                "Warnings": h.warnings_count,
                "Record ID": h.record_id or MISSING_DISPLAY,
                "File Hash": (h.file_hash[:12] + "...") if h.file_hash else MISSING_DISPLAY,
                "Error": h.error or "",
            }
        )

    if not rows:
        st.info("No matching history entries.")
    else:
        st.dataframe(rows, use_container_width=True, hide_index=True)


def _render_excel_records(processor: DocumentProcessor) -> None:
    st.subheader("Consolidated Excel Records")
    approved_records = processor.storage.list_approved_records()

    top1, top2, top3 = st.columns([3, 1, 2])
    with top1:
        search_text = st.text_input(
            "Search records",
            placeholder="Filter by student, company, domain, skills, email, or file...",
        )
    with top2:
        st.write("")
        st.write("")
        if st.button("Refresh", use_container_width=True):
            processor.sync_excel()
            st.rerun()
    with top3:
        st.write("")
        st.write("")
        excel_bytes = get_workbook_bytes(
            approved_records=approved_records,
            excel_path=processor.excel_path,
        )
        st.download_button(
            label="Download Latest Excel Workbook",
            data=excel_bytes,
            file_name="Internship_Records.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            use_container_width=True,
        )

    df = read_excel_dataframe(processor.excel_path)
    if df.empty:
        st.info(
            "No approved records in `output/Internship_Records.xlsx` yet. "
            "Approve records under **Extraction Results** to populate the workbook."
        )
        return

    f1, f2 = st.columns(2)
    with f1:
        modes = ["All"] + sorted(df["Internship Mode"].astype(str).unique().tolist())
        mode_filter = st.selectbox("Filter by Internship Mode", options=modes)
    with f2:
        statuses = ["All"] + sorted(df["Review Status"].astype(str).unique().tolist())
        status_filter = st.selectbox("Filter by Review Status", options=statuses)

    filtered_df = df.copy()
    if mode_filter != "All":
        filtered_df = filtered_df[filtered_df["Internship Mode"].astype(str) == mode_filter]
    if status_filter != "All":
        filtered_df = filtered_df[filtered_df["Review Status"].astype(str) == status_filter]
    if search_text.strip():
        q = search_text.strip().lower()
        mask = filtered_df.apply(
            lambda row: any(q in str(val).lower() for val in row.values),
            axis=1,
        )
        filtered_df = filtered_df[mask]

    st.caption(f"Showing {len(filtered_df)} of {len(df)} record(s) from `{processor.excel_path}`")
    st.dataframe(filtered_df, use_container_width=True, hide_index=True)


def _render_settings(processor: DocumentProcessor) -> None:
    st.subheader("System Settings & Diagnostics")

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("#### Ollama Configuration")
        with st.container(border=True):
            if st.button("Test Ollama Connection"):
                st.rerun()
            status = processor.ollama_client.get_status()
            if status["connected"]:
                st.success(f"Server reachable at `{status['base_url']}`")
            else:
                st.error(status["message"])
            st.write(f"**Primary Model:** `{status['primary_model']}`")
            st.write(f"**Secondary Model:** `{status['secondary_model']}`")
            st.write(f"**Installed Models:** {', '.join(status['available_models']) or 'None'}")

    with col2:
        st.markdown("#### OCR Engine Status")
        with st.container(border=True):
            ocr_status = processor.ocr_engine.get_status()
            if ocr_status["ready"]:
                st.success(
                    f"PaddleOCR `{ocr_status.get('ocr_version', settings.ocr_version)}` ready "
                    f"(device: `{ocr_status['device']}`)"
                )
            else:
                st.warning(f"OCR status: {ocr_status.get('error') or 'Not initialized'}")
            st.write(f"**PaddleOCR Version:** `{ocr_status['paddleocr_version']}`")
            st.write(f"**PaddlePaddle Version:** `{ocr_status['paddle_version']}`")
            st.write(f"**Render DPI:** `{settings.pdf_render_dpi}` | **CUDA:** `{ocr_status['cuda_available']}`")
            st.write(f"**Cache Directory:** `{ocr_status['cache_dir']}`")
            st.write(f"**Cached Models:** {', '.join(ocr_status['cached_models']) or 'None yet'}")

    st.markdown("#### Output & Storage Locations")
    st.code(
        "\n".join(
            [
                f"Excel Output   : {settings.excel_path}",
                f"Approved JSONs : {settings.extracted_data_dir}",
                f"Stored Uploads : {settings.temp_upload_dir}",
                f"History Log    : {settings.history_path}",
            ]
        ),
        language="text",
    )


def main() -> None:
    _inject_styles()
    processor = get_processor()

    with st.sidebar:
        st.markdown("### 📄 DocIntel AI")
        st.caption("Internship Offer Extractor")
        selected_page = st.radio(
            "Navigation",
            options=NAV_PAGES,
            format_func=lambda p: NAV_LABELS.get(p, p),
            label_visibility="collapsed",
        )
        st.markdown("---")
        counts = processor.storage.get_dashboard_counts()
        uploads_count = len(processor.list_stored_uploads())
        st.caption(
            f"Pending: {counts['pending']}  •  Approved: {counts['approved']}\n\n"
            f"Failed: {counts['failed']}  •  Uploads: {uploads_count}"
        )

    _render_hero_banner()

    if selected_page == "Home":
        _render_home(processor)
    elif selected_page == "Upload Documents":
        _render_upload(processor)
    elif selected_page == "Extraction Results":
        _render_extraction_results(processor)
    elif selected_page == "Extraction History":
        _render_history(processor)
    elif selected_page == "Excel Records":
        _render_excel_records(processor)
    elif selected_page == "Settings":
        _render_settings(processor)


if __name__ == "__main__":
    main()
