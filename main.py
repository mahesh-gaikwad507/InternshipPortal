"""Command-line interface for the Internship Document-to-Excel AI Extractor."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from config import settings
from document_processor import DocumentProcessor
from utils import is_supported_file


def _collect_files(paths: list[str]) -> list[Path]:
    collected: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for child in sorted(p.iterdir()):
                if child.is_file() and is_supported_file(child):
                    collected.append(child)
        elif p.is_file():
            collected.append(p)
        else:
            print(f"[WARN] Path not found: {p}", file=sys.stderr)
    return collected


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="internship-extractor",
        description="Local AI-powered Internship Document-to-Excel Extractor CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Check Ollama, OCR engine, and storage status")

    p_proc = sub.add_parser("process", help="Process PDF or image files into Pending Review")
    p_proc.add_argument("paths", nargs="+", help="Files or directories to process")

    p_list = sub.add_parser("list", help="List extracted records")
    p_list.add_argument(
        "--status",
        choices=["Pending Review", "Approved", "Rejected"],
        default=None,
        help="Filter by review status",
    )

    p_app = sub.add_parser("approve", help="Approve a record and append it to Excel")
    p_app.add_argument("record_id", help="Record ID to approve")
    p_app.add_argument(
        "--replace-duplicate",
        action="store_true",
        help="Replace matching row in Excel if duplicate exists",
    )

    p_rej = sub.add_parser("reject", help="Reject a record")
    p_rej.add_argument("record_id", help="Record ID to reject")

    sub.add_parser("export", help="Sync all approved records to output/Internship_Records.xlsx")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    processor = DocumentProcessor()

    if args.command == "status":
        ollama_status = processor.ollama_client.get_status()
        ocr_status = processor.ocr_engine.get_status()
        counts = processor.storage.get_dashboard_counts()
        payload = {
            "ollama": ollama_status,
            "ocr": ocr_status,
            "counts": counts,
            "excel_path": str(settings.excel_path),
            "extracted_data_dir": str(settings.extracted_data_dir),
        }
        print(json.dumps(payload, indent=2))
        return 0 if ollama_status["connected"] else 1

    if args.command == "process":
        files = _collect_files(args.paths)
        if not files:
            print("No supported files found.", file=sys.stderr)
            return 1
        outcomes = processor.process_batch(files)
        failed = 0
        for out in outcomes:
            if out.success and out.record:
                rec = out.record
                print(
                    f"[OK] {out.source_document} -> record_id={rec.record_id} "
                    f"(student={rec.extracted_data.student_name}, "
                    f"company={rec.extracted_data.company_name}, "
                    f"warnings={len(rec.validation_warnings)})"
                )
            else:
                failed += 1
                print(f"[FAILED] {out.source_document}: {out.error}", file=sys.stderr)
        return 0 if failed == 0 else 2

    if args.command == "list":
        records = processor.storage.list_records()
        if args.status:
            records = [r for r in records if r.review_status == args.status]
        output = [
            {
                "record_id": r.record_id,
                "source_document": r.source_document,
                "student_name": r.extracted_data.student_name,
                "company_name": r.extracted_data.company_name,
                "review_status": r.review_status,
                "warnings": len(r.validation_warnings),
            }
            for r in records
        ]
        print(json.dumps(output, indent=2))
        return 0

    if args.command == "approve":
        approved, json_path, excel_path, written = processor.approve_and_save_record(
            args.record_id,
            replace_existing_excel_match=args.replace_duplicate,
        )
        print(
            f"Approved {approved.record_id}. JSON: {json_path} | "
            f"Excel: {excel_path} (written={written})"
        )
        return 0

    if args.command == "reject":
        rejected = processor.reject_record(args.record_id)
        print(f"Rejected {rejected.record_id}.")
        return 0

    if args.command == "export":
        excel_path = processor.sync_excel()
        print(f"Synced approved records to {excel_path}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
