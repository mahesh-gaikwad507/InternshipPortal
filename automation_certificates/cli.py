"""Command-line interface for Member 4 (Automation & Certificate Management)."""

from __future__ import annotations

import argparse
import json
import time

from automation_certificates.certificates.certificate_generator import CertificateGenerator
from automation_certificates.certificates.verification import CertificateVerifier
from automation_certificates.config import AutomationSettings
from automation_certificates.integration.data_adapter import InternshipDataAdapter
from automation_certificates.notifications.email_service import EmailNotificationService
from automation_certificates.reminders.reminder_service import ReminderService
from automation_certificates.reminders.scheduler import InternshipReminderScheduler
from automation_certificates.reports.excel_report import ExcelReportGenerator
from automation_certificates.reports.pdf_report import PDFReportGenerator
from automation_certificates.reports.word_report import WordReportGenerator
from automation_certificates.storage import AutomationStore


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="automation-certificates",
        description="Member 4 CLI — Internship Reminders, Certificates, QR Verification & Reports",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Inspect portal integration, SMTP config, and store counts")

    p_rem = sub.add_parser("remind", help="Run reminders or start APScheduler")
    rem_sub = p_rem.add_subparsers(dest="remind_cmd", required=True)
    rem_sub.add_parser("run", help="Run automated deadline/completion/alert reminder sweep once")
    rem_sub.add_parser("start-scheduler", help="Start APScheduler background loop until Ctrl+C")

    p_cert = sub.add_parser("cert", help="Generate or verify internship certificates")
    cert_sub = p_cert.add_subparsers(dest="cert_cmd", required=True)
    p_gen = cert_sub.add_parser("generate", help="Generate PDF certificate(s) with QR codes")
    p_gen.add_argument("--record-id", default=None, help="Specific portal record_id to certify")
    p_gen.add_argument("--all", action="store_true", help="Generate for all eligible records")
    p_ver = cert_sub.add_parser("verify", help="Verify a certificate ID, verification ID, or QR URL")
    p_ver.add_argument("identifier", help="Verification ID, Certificate ID, or QR verification URL")

    p_rep = sub.add_parser("report", help="Generate Excel, Word, and/or PDF internship reports")
    p_rep.add_argument(
        "--format",
        choices=["excel", "word", "pdf", "all"],
        default="all",
        help="Report format to generate",
    )
    p_rep.add_argument("--review-status", default=None, help="Filter by Review Status")
    p_rep.add_argument("--mode", default=None, help="Filter by Internship Mode")
    p_rep.add_argument("--company", default=None, help="Filter by Company Name")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    settings = AutomationSettings.from_env()
    settings.ensure_directories()
    store = AutomationStore(settings.db_path)
    adapter = InternshipDataAdapter(settings)

    if args.command == "status":
        payload = {
            "portal_source": adapter.get_source_diagnostics(),
            "smtp": EmailNotificationService(settings.smtp).get_configuration_status(),
            "store_counts": store.get_summary_counts(),
            "automation_data_dir": str(settings.data_dir),
        }
        print(json.dumps(payload, indent=2))
        return 0

    if args.command == "remind":
        service = ReminderService(adapter=adapter, store=store, settings=settings)
        if args.remind_cmd == "run":
            results = service.run_all_automated_checks()
            summary = {
                k: {
                    "evaluated": v.evaluated_records,
                    "sent": v.sent_count,
                    "dry_run": v.dry_run_count,
                    "skipped_duplicate": v.skipped_duplicate_count,
                    "skipped_no_email": v.skipped_no_email_count,
                    "failed": v.failed_count,
                }
                for k, v in results.items()
            }
            print(json.dumps(summary, indent=2))
            return 0

        if args.remind_cmd == "start-scheduler":
            scheduler = InternshipReminderScheduler.get_singleton(
                reminder_service=service, store=store, settings=settings
            )
            scheduler.start(register_daily_job=True)
            print("APScheduler running. Press Ctrl+C to stop safely.")
            try:
                while scheduler.is_running:
                    time.sleep(1)
            except KeyboardInterrupt:
                scheduler.stop(wait=True)
                print("Scheduler stopped cleanly.")
            return 0

    if args.command == "cert":
        if args.cert_cmd == "generate":
            gen = CertificateGenerator(adapter=adapter, store=store, settings=settings)
            if args.record_id:
                res = gen.generate_by_record_id(args.record_id)
                print(json.dumps({"created": res.created, **res.certificate.to_public_dict()}, indent=2))
                return 0
            if args.all:
                results = gen.generate_for_all_eligible()
                print(
                    json.dumps(
                        [{"created": r.created, **r.certificate.to_public_dict()} for r in results],
                        indent=2,
                    )
                )
                return 0
            parser.error("Provide either --record-id <ID> or --all.")

        if args.cert_cmd == "verify":
            verifier = CertificateVerifier(store=store, settings=settings)
            res = verifier.verify(args.identifier)
            print(json.dumps(res.to_public_dict(), indent=2))
            return 0 if res.is_valid else 1

    if args.command == "report":
        generated: dict[str, str] = {}
        kwargs = {
            "review_status": args.review_status,
            "internship_mode": args.mode,
            "company_name": args.company,
        }
        if args.format in ("excel", "all"):
            generated["excel"] = str(ExcelReportGenerator(adapter=adapter, settings=settings).generate_report(**kwargs))
        if args.format in ("word", "all"):
            generated["word"] = str(WordReportGenerator(adapter=adapter, settings=settings).generate_report(**kwargs))
        if args.format in ("pdf", "all"):
            generated["pdf"] = str(PDFReportGenerator(adapter=adapter, settings=settings).generate_report(**kwargs))
        print(json.dumps(generated, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
