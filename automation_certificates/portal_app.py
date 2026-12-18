"""Standalone Streamlit UI & QR Certificate Verification page for Member 4.

Run independently without modifying the existing `app.py`:
    streamlit run automation_certificates/portal_app.py --server.port 8502

When opened with `?verify=<VERIFICATION_ID>` (e.g., from scanning a certificate QR code),
this app displays a clean public verification view showing ONLY non-confidential fields.
"""

from __future__ import annotations

import sys
from datetime import datetime, time, timedelta
from pathlib import Path

# Ensure project root is on sys.path when launched via `streamlit run automation_certificates/portal_app.py`
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from automation_certificates.certificates.certificate_generator import (
    CertificateGenerator,
    DuplicateCertificateError,
    IneligibleStudentError,
)
from automation_certificates.certificates.verification import (
    CertificateVerifier,
    VerificationResult,
)
from automation_certificates.config import AutomationSettings
from automation_certificates.integration.data_adapter import InternshipDataAdapter
from automation_certificates.notifications.email_service import EmailNotificationService
from automation_certificates.reminders.reminder_service import ReminderService
from automation_certificates.reminders.scheduler import (
    InternshipReminderScheduler,
    SchedulerAlreadyRunningError,
)
from automation_certificates.reports.excel_report import ExcelReportGenerator
from automation_certificates.reports.pdf_report import PDFReportGenerator
from automation_certificates.reports.word_report import WordReportGenerator
from automation_certificates.storage import AutomationStore

st.set_page_config(
    page_title="Internship Portal — Automation & Certificate Management",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
        .stApp { background-color: #f3f7f6; }
        .block-container { padding-top: 1.25rem; padding-bottom: 2.5rem; max-width: 1280px; }
        section[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0b2926 0%, #13423c 100%);
        }
        section[data-testid="stSidebar"] * { color: #e6f4f1 !important; }
        .hero-banner {
            background: linear-gradient(135deg, #0b2926 0%, #0f524c 52%, #0d9488 100%);
            border-radius: 16px;
            padding: 1.25rem 1.75rem;
            color: #ffffff;
            margin-bottom: 1.25rem;
            box-shadow: 0 10px 25px rgba(11, 41, 38, 0.16);
        }
        .verify-card {
            background: #ffffff;
            border: 1px solid #d7e5e2;
            border-radius: 14px;
            padding: 1.5rem;
            box-shadow: 0 4px 16px rgba(11, 41, 38, 0.08);
        }
        .badge-valid {
            display: inline-block; padding: 4px 14px; border-radius: 999px;
            background: #dcfce7; color: #166534; font-weight: 700; border: 1px solid #86efac;
        }
        .badge-invalid {
            display: inline-block; padding: 4px 14px; border-radius: 999px;
            background: #fee2e2; color: #991b1b; font-weight: 700; border: 1px solid #fca5a5;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _get_services() -> dict[str, object]:
    settings = AutomationSettings.from_env()
    settings.ensure_directories()
    store = AutomationStore(settings.db_path)
    adapter = InternshipDataAdapter(settings)
    email_service = EmailNotificationService(settings.smtp)
    reminder_service = ReminderService(
        adapter=adapter,
        store=store,
        email_service=email_service,
        settings=settings,
    )
    scheduler = InternshipReminderScheduler.get_singleton(
        reminder_service=reminder_service,
        store=store,
        settings=settings,
    )
    cert_gen = CertificateGenerator(adapter=adapter, store=store, settings=settings)
    verifier = CertificateVerifier(store=store, settings=settings)
    return {
        "settings": settings,
        "store": store,
        "adapter": adapter,
        "email_service": email_service,
        "reminder_service": reminder_service,
        "scheduler": scheduler,
        "cert_gen": cert_gen,
        "verifier": verifier,
        "excel_report": ExcelReportGenerator(adapter=adapter, settings=settings),
        "word_report": WordReportGenerator(adapter=adapter, settings=settings),
        "pdf_report": PDFReportGenerator(adapter=adapter, settings=settings),
    }


def _render_verification_result(result: VerificationResult) -> None:
    if result.is_valid:
        st.markdown('<span class="badge-valid">VALID CERTIFICATE</span>', unsafe_allow_html=True)
        st.success(result.message)
    else:
        st.markdown(
            f'<span class="badge-invalid">{result.status.upper()}</span>',
            unsafe_allow_html=True,
        )
        st.error(result.message)

    if result.certificate_id:
        with st.container(border=True):
            c1, c2 = st.columns(2)
            with c1:
                st.write(f"**Student Name:** {result.student_name}")
                st.write(f"**Company Name:** {result.company_name}")
                st.write(f"**Internship Role / Domain:** {result.internship_role}")
                st.write(f"**Certificate Status:** {result.status}")
            with c2:
                st.write(f"**Certificate ID:** `{result.certificate_id}`")
                st.write(f"**Verification ID:** `{result.verification_id}`")
                st.write(f"**Duration:** {result.start_date} to {result.end_date}")
                st.write(f"**Issue Date:** {result.issue_date}")
            st.caption(
                "Privacy Notice: Only non-confidential certificate credentials are shown. "
                "Personal contact details and stipend information are never exposed."
            )


def _render_public_qr_verify_page(verifier: CertificateVerifier, initial_token: str) -> None:
    st.markdown(
        """
        <div class="hero-banner">
            <h2 style="margin:0;color:#fff;">🎓 Official Internship Certificate Verification</h2>
            <p style="margin:0.35rem 0 0 0;color:#ccfbf1;">
                Verify the authenticity of an issued internship certificate via QR code or ID.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    token = st.text_input(
        "Verification ID or Certificate ID",
        value=initial_token,
        placeholder="e.g., VER-A1B2C3D4E5F67890 or CERT-2026-1A2B3C4D",
    )
    if token.strip():
        result = verifier.verify(token.strip())
        _render_verification_result(result)
    st.markdown("---")
    if st.button("Open Full Automation & Certificate Dashboard"):
        st.query_params.clear()
        st.rerun()


def main() -> None:
    _inject_styles()
    services = _get_services()
    verifier: CertificateVerifier = services["verifier"]  # type: ignore[assignment]

    # Public QR verification mode when opened with ?verify=...
    verify_param = st.query_params.get("verify")
    if verify_param:
        _render_public_qr_verify_page(verifier, str(verify_param))
        return

    adapter: InternshipDataAdapter = services["adapter"]  # type: ignore[assignment]
    store: AutomationStore = services["store"]  # type: ignore[assignment]
    email_service: EmailNotificationService = services["email_service"]  # type: ignore[assignment]
    reminder_service: ReminderService = services["reminder_service"]  # type: ignore[assignment]
    scheduler: InternshipReminderScheduler = services["scheduler"]  # type: ignore[assignment]
    cert_gen: CertificateGenerator = services["cert_gen"]  # type: ignore[assignment]
    excel_report: ExcelReportGenerator = services["excel_report"]  # type: ignore[assignment]
    word_report: WordReportGenerator = services["word_report"]  # type: ignore[assignment]
    pdf_report: PDFReportGenerator = services["pdf_report"]  # type: ignore[assignment]

    with st.sidebar:
        st.markdown("### 🎓 Automation & Certs")
        st.caption("Member 4 — Isolated Add-On")
        page = st.radio(
            "Navigation",
            options=[
                "Overview",
                "Reminders & Scheduler",
                "Certificates",
                "QR Verification",
                "Reports (Excel / Word / PDF)",
            ],
            label_visibility="collapsed",
        )
        st.markdown("---")
        sched_state = "Running" if scheduler.is_running else "Stopped"
        st.caption(f"APScheduler: {sched_state}")

    st.markdown(
        """
        <div class="hero-banner">
            <h2 style="margin:0;color:#fff;">🎓 Automation & Certificate Management</h2>
            <p style="margin:0.35rem 0 0 0;color:#ccfbf1;">
                APScheduler Reminders • SMTP Notifications • ReportLab Certificates • QR Verification • Multi-Format Reports
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if page == "Overview":
        diag = adapter.get_source_diagnostics()
        counts = store.get_summary_counts()
        smtp_diag = email_service.get_configuration_status()

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Portal Records (Read-Only)", diag["total_records_loaded"])
        c2.metric("Approved Records", diag["approved_records_loaded"])
        c3.metric("Certificates Issued", counts["certificates_total"])
        c4.metric("Reminders Sent", counts["reminders_sent"])

        left, right = st.columns(2)
        with left:
            st.subheader("Existing Portal Read-Only Integration")
            with st.container(border=True):
                st.write(f"**Extracted Data Dir:** `{diag['extracted_data_dir']}`")
                st.write(f"**Review Queue Found:** `{diag['review_queue_exists']}`")
                st.write(f"**Approved JSON Files:** `{diag['approved_json_count']}`")
                st.write(f"**Portal Excel Found:** `{diag['excel_exists']}`")
        with right:
            st.subheader("SMTP & Scheduler Health")
            with st.container(border=True):
                st.write(f"**SMTP Configured:** `{smtp_diag['configured']}`")
                st.write(f"**SMTP Host:** `{smtp_diag['host']}:{smtp_diag['port']}`")
                st.write(f"**Dry-Run Mode:** `{smtp_diag['dry_run']}`")
                st.write(f"**APScheduler Running:** `{scheduler.is_running}`")

    elif page == "Reminders & Scheduler":
        st.subheader("APScheduler Control")
        col_a, col_b, col_c = st.columns(3)
        with col_a:
            if st.button("Start Daily Scheduler", type="primary", use_container_width=True):
                try:
                    started = scheduler.start(register_daily_job=True)
                    st.success("Scheduler started." if started else "Scheduler is already running.")
                except SchedulerAlreadyRunningError as exc:
                    st.warning(str(exc))
        with col_b:
            if st.button("Stop Scheduler", use_container_width=True):
                stopped = scheduler.stop(wait=False)
                st.info("Scheduler stopped." if stopped else "Scheduler was not running.")
        with col_c:
            if st.button("Run Reminder Sweep Now", use_container_width=True):
                sweep = reminder_service.run_all_automated_checks()
                st.success(
                    f"Sweep completed — Upcoming sent/dry-run: "
                    f"{sweep['upcoming_deadlines'].sent_count + sweep['upcoming_deadlines'].dry_run_count}, "
                    f"Completion sent/dry-run: "
                    f"{sweep['completion_reminders'].sent_count + sweep['completion_reminders'].dry_run_count}, "
                    f"Pending alerts: "
                    f"{sweep['pending_review_alerts'].sent_count + sweep['pending_review_alerts'].dry_run_count}"
                )

        st.markdown("#### Schedule a One-Time Custom Alert")
        records = adapter.get_all_records()
        if not records:
            st.info("No internship records found in the existing portal yet.")
        else:
            options = {
                f"{r.student_name or 'Unknown'} — {r.company_name or 'Unknown'} ({r.record_id})": r.record_id
                for r in records
            }
            with st.form("schedule_one_time_form"):
                selected_label = st.selectbox("Select Student Record", list(options.keys()))
                alert_title = st.text_input("Alert Title", value="Internship Milestone Reminder")
                alert_msg = st.text_area(
                    "Alert Message",
                    value="Please submit your weekly progress report before the upcoming deadline.",
                )
                d_col, t_col = st.columns(2)
                run_date = d_col.date_input("Run Date", value=datetime.now().date())
                run_time = t_col.time_input(
                    "Run Time", value=(datetime.now() + timedelta(minutes=2)).time().replace(second=0, microsecond=0)
                )
                submitted = st.form_submit_button("Schedule Alert")
                if submitted:
                    run_dt = datetime.combine(run_date, run_time if isinstance(run_time, time) else time(9, 0))
                    job_id = scheduler.schedule_one_time_reminder(
                        run_at=run_dt,
                        record_id=options[selected_label],
                        alert_title=alert_title,
                        alert_message=alert_msg,
                    )
                    st.success(f"Scheduled job `{job_id}` for `{run_dt.isoformat()}`.")

        st.markdown("#### Active Scheduled Jobs")
        active_jobs = scheduler.list_active_jobs()
        if active_jobs:
            st.dataframe(active_jobs, use_container_width=True, hide_index=True)
        else:
            st.caption("No active jobs currently in memory.")

        st.markdown("#### Reminder Audit History")
        logs = reminder_service.get_reminder_history(limit=100)
        if logs:
            st.dataframe([entry.__dict__ for entry in logs], use_container_width=True, hide_index=True)
        else:
            st.caption("No reminders have been logged yet.")

    elif page == "Certificates":
        st.subheader("Eligible Approved Students")
        all_records = adapter.get_all_records()
        eligible_records = adapter.get_eligible_certificate_records()

        top_l, top_r = st.columns([2, 1])
        top_l.caption(
            f"Eligible for certificate generation: **{len(eligible_records)}** of **{len(all_records)}** records "
            "(only `Approved` records with complete student, company, start date, and end date)."
        )
        if top_r.button("Generate All Missing Certificates", type="primary", use_container_width=True):
            results = cert_gen.generate_for_all_eligible()
            created = sum(1 for r in results if r.created)
            skipped = sum(1 for r in results if not r.created)
            st.success(f"Generated {created} new certificate(s); skipped {skipped} existing.")

        for rec in eligible_records:
            existing_cert = store.get_certificate_by_record_id(rec.record_id)
            with st.container(border=True):
                c1, c2 = st.columns([3, 1.5])
                with c1:
                    st.markdown(
                        f"**{rec.student_name}** — {rec.company_name} "
                        f"(`{rec.internship_role}`)"
                    )
                    st.caption(
                        f"Record: `{rec.record_id}` | Duration: {rec.start_date} to {rec.end_date} | "
                        f"Status: {rec.review_status}"
                    )
                with c2:
                    if existing_cert is None:
                        if st.button(f"Issue Certificate", key=f"gen_{rec.record_id}", use_container_width=True):
                            try:
                                res = cert_gen.generate_for_record(rec)
                                st.success(res.message)
                                st.rerun()
                            except (IneligibleStudentError, DuplicateCertificateError) as exc:
                                st.error(str(exc))
                    else:
                        pdf_bytes = cert_gen.get_certificate_pdf_bytes(existing_cert.certificate_id)
                        st.download_button(
                            label=f"Download {existing_cert.certificate_id}",
                            data=pdf_bytes,
                            file_name=Path(existing_cert.pdf_path).name,
                            mime="application/pdf",
                            key=f"dl_{existing_cert.certificate_id}",
                            use_container_width=True,
                        )

        st.markdown("#### Issued Certificates Registry")
        issued = cert_gen.list_issued_certificates()
        if not issued:
            st.info("No certificates have been issued yet.")
        else:
            st.dataframe(
                [c.to_public_dict() for c in issued],
                use_container_width=True,
                hide_index=True,
            )

    elif page == "QR Verification":
        st.subheader("Verify Internship Certificate")
        query = st.text_input(
            "Enter Verification ID, Certificate ID, or Scanned QR URL",
            placeholder="VER-XXXXXXXXXXXXXXXX or CERT-2026-XXXXXXXX",
        )
        if st.button("Verify Certificate", type="primary") or query.strip():
            if query.strip():
                res = verifier.verify(query.strip())
                _render_verification_result(res)

    elif page == "Reports (Excel / Word / PDF)":
        st.subheader("Generate Filtered Internship Reports")
        all_records = adapter.get_all_records()

        f1, f2, f3, f4 = st.columns(4)
        review_filter = f1.selectbox("Review Status", ["All", "Approved", "Pending Review", "Rejected"])
        status_filter = f2.selectbox(
            "Internship Status", ["All", "Completed", "Ongoing", "Upcoming", "Pending Review", "Rejected"]
        )
        modes = ["All"] + sorted({r.internship_mode for r in all_records if r.internship_mode})
        mode_filter = f3.selectbox("Internship Mode", modes)
        search_q = f4.text_input("Search (Student / Company / Domain)")

        filtered = adapter.filter_records(
            all_records,
            review_status=review_filter,
            internship_status=status_filter,
            internship_mode=mode_filter,
            search_query=search_q,
        )
        st.caption(f"Matched **{len(filtered)}** record(s).")

        b1, b2, b3 = st.columns(3)
        b1.download_button(
            label="Download Excel Report (.xlsx)",
            data=excel_report.generate_report_bytes(
                records=filtered,
                review_status=review_filter,
                internship_status=status_filter,
                internship_mode=mode_filter,
                search_query=search_q,
            ),
            file_name="Internship_Automation_Report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            use_container_width=True,
        )
        b2.download_button(
            label="Download Word Report (.docx)",
            data=word_report.generate_report_bytes(
                records=filtered,
                review_status=review_filter,
                internship_status=status_filter,
                internship_mode=mode_filter,
                search_query=search_q,
            ),
            file_name="Internship_Automation_Report.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            use_container_width=True,
        )
        b3.download_button(
            label="Download PDF Report (.pdf)",
            data=pdf_report.generate_report_bytes(
                records=filtered,
                review_status=review_filter,
                internship_status=status_filter,
                internship_mode=mode_filter,
                search_query=search_q,
            ),
            file_name="Internship_Automation_Report.pdf",
            mime="application/pdf",
            use_container_width=True,
        )

        st.dataframe(adapter.to_dataframe(filtered), use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
