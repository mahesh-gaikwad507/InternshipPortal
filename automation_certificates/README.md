# Member 4 — Automation & Certificate Management

This self-contained package adds **automated reminders (APScheduler), SMTP email notifications, ReportLab PDF internship certificates, QR-based certificate verification, and Excel/Word/PDF reporting** to the existing Internship Portal **without modifying any teammate file or existing database schema**.

---

## Architecture & Isolation Guarantees

- **Zero edits to existing files:** All code lives strictly inside `automation_certificates/` (plus the separate dependency file `requirements-automation.txt`).
- **Read-only integration:** `automation_certificates/integration/data_adapter.py` reads the existing portal's `extracted_data/_review_queue.json`, approved JSON files (`extracted_data/*.json`), and fallback `output/Internship_Records.xlsx` without ever writing to them.
- **Actual existing fields mapped:** Uses the existing `schemas.py` (`InternshipRecord` / `ExtractedInternshipData`) fields directly (`student_name`, `company_name`, `domain` → `internship_role`, `start_date`, `end_date`, `stipend`, `internship_mode`, `skills`, `mobile_number`, `email_id`, `review_status`).
- **Isolated storage:** Reminder deduplication logs, scheduled job state, and issued certificate/verification records are persisted in an isolated SQLite database under `automation_certificates/data/automation_certificates.db`.

---

## Folder Structure

```text
automation_certificates/
├── __init__.py
├── config.py                     # Environment-driven config (no hardcoded secrets)
├── storage.py                    # Isolated SQLite persistence & uniqueness constraints
├── portal_app.py                 # Standalone Streamlit dashboard + public ?verify= page
├── cli.py                        # Command-line runner for reminders, certs, & reports
├── .env.automation.example       # Sample environment variable template
├── integration/
│   ├── __init__.py
│   └── data_adapter.py           # Read-only adapter over existing portal records
├── notifications/
│   ├── __init__.py
│   ├── email_service.py          # Configurable SMTP delivery + error handling + dry-run
│   └── email_templates.py        # Reusable plain-text + HTML email templates
├── reminders/
│   ├── __init__.py
│   ├── reminder_service.py       # Deadline, completion & alert logic + dedup prevention
│   └── scheduler.py              # APScheduler background engine + singleton guard
├── certificates/
│   ├── __init__.py
│   ├── certificate_generator.py  # ReportLab landscape A4 PDF certificate generator
│   ├── qr_generator.py           # Unique verification ID & QR code PNG generator
│   └── verification.py           # Public QR/ID verification (no confidential data leaked)
├── reports/
│   ├── __init__.py
│   ├── excel_report.py           # Filterable styled Excel (.xlsx) reports + summary sheet
│   ├── word_report.py            # Styled Word (.docx) reports
│   └── pdf_report.py             # Styled ReportLab PDF reports
├── tests/
│   ├── __init__.py
│   ├── conftest.py               # Synthetic mock fixtures (never touches real data)
│   ├── test_reminders.py         # Reminder, dedup, SMTP & APScheduler tests
│   ├── test_certificates.py      # Eligibility, ReportLab PDF & duplicate prevention tests
│   ├── test_qr_verification.py   # QR generation, valid/invalid/revoked & privacy tests
│   └── test_reports.py           # Excel, Word & PDF report generation + filter tests
└── README.md
```

---

## Installation

From the project root (`InternshipPortal-main/InternshipPortal-main`):

```bash
pip install -r requirements-automation.txt
```

---

## Configuring Email Credentials Safely

Never hardcode SMTP passwords or API keys in code.

1. Copy `automation_certificates/.env.automation.example` to `automation_certificates/.env.automation` (or set variables in your OS environment).
2. Populate your SMTP provider details:

```env
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-account@gmail.com
SMTP_PASSWORD=your-16-char-app-password
SMTP_USE_TLS=true
SMTP_FROM_EMAIL=your-account@gmail.com
SMTP_FROM_NAME=Internship Portal Automation
```

For safe local testing without sending real emails, set `SMTP_DRY_RUN=true`.

---

## Running the Module

### 1. Launch Standalone Streamlit Dashboard & QR Verification Page

```bash
streamlit run automation_certificates/portal_app.py --server.port 8502
```

- **Full Dashboard:** `http://localhost:8502`
- **Public QR Verification Link:** `http://localhost:8502/?verify=<VERIFICATION_ID>` (automatically rendered when scanning a certificate QR code).

### 2. Run via CLI

```bash
# Check integration & config status
python -m automation_certificates.cli status

# Run one automated reminder & alert sweep
python -m automation_certificates.cli remind run

# Start continuous APScheduler background loop
python -m automation_certificates.cli remind start-scheduler

# Generate certificates for all eligible approved students
python -m automation_certificates.cli cert generate --all

# Verify a certificate by Verification ID, Certificate ID, or scanned QR URL
python -m automation_certificates.cli cert verify VER-XXXXXXXXXXXXXXXX

# Export Excel, Word, and PDF reports
python -m automation_certificates.cli report --format all
```

---

## Running Tests

```bash
pytest automation_certificates/tests -v
```

All tests use isolated temporary directories and synthetic mock records so existing project data is never touched.

---

## Optional Integration into Existing `app.py` (Requires Teammate Permission)

Because `app.py` manages navigation with a hardcoded `NAV_PAGES` sidebar radio list, connecting Member 4 inside `app.py` was **not** done automatically to preserve existing code strictly. If your team approves editing `app.py` later, you can add a sidebar link or tab invoking the Member 4 services (`automation_certificates.portal_app`) or run `portal_app.py` alongside `app.py` on port `8502`.
