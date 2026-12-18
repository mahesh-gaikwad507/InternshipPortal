"""Isolated SQLite persistence for Member 4 reminders, scheduled jobs, and certificates.

This database lives exclusively inside `automation_certificates/data/` (or a custom path
configured via `AUTOMATION_DATA_DIR`) so it never touches existing portal storage.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from automation_certificates.config import get_automation_logger

logger = get_automation_logger(__name__)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class CertificateRecord:
    """Persisted metadata for an issued internship certificate.

    Note: Confidential student attributes (email, phone, stipend) are intentionally
    omitted so QR verification never exposes private data.
    """

    certificate_id: str
    verification_id: str
    record_id: str
    student_name: str
    company_name: str
    internship_role: str
    start_date: str
    end_date: str
    issue_date: str
    status: str  # "Valid" or "Revoked"
    pdf_path: str
    qr_path: str
    verification_url: str
    created_at: str

    def to_public_dict(self) -> dict[str, str]:
        """Return only non-confidential fields safe for public QR verification."""
        return {
            "certificate_id": self.certificate_id,
            "verification_id": self.verification_id,
            "student_name": self.student_name,
            "company_name": self.company_name,
            "internship_role": self.internship_role,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "issue_date": self.issue_date,
            "status": self.status,
        }


@dataclass(frozen=True)
class ReminderLogEntry:
    """Audit record for a reminder or alert notification."""

    id: int
    dedup_key: str
    record_id: str
    recipient_email: str
    student_name: str
    company_name: str
    reminder_type: str
    target_date: str
    subject: str
    status: str
    error_message: str | None
    sent_at: str


@dataclass(frozen=True)
class ScheduledJobRecord:
    """Persistent state of a scheduled reminder task."""

    job_id: str
    record_id: str | None
    reminder_type: str
    recipient_email: str | None
    run_at: str | None
    cron_expression: str | None
    message: str | None
    status: str
    last_run_at: str | None
    last_error: str | None
    created_at: str


class AutomationStore:
    """Thread-safe SQLite storage enforcing uniqueness for reminders and certificates."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS reminder_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dedup_key TEXT NOT NULL UNIQUE,
                    record_id TEXT NOT NULL,
                    recipient_email TEXT NOT NULL,
                    student_name TEXT NOT NULL DEFAULT '',
                    company_name TEXT NOT NULL DEFAULT '',
                    reminder_type TEXT NOT NULL,
                    target_date TEXT NOT NULL DEFAULT '',
                    subject TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    sent_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scheduled_reminders (
                    job_id TEXT PRIMARY KEY,
                    record_id TEXT,
                    reminder_type TEXT NOT NULL,
                    recipient_email TEXT,
                    run_at TEXT,
                    cron_expression TEXT,
                    message TEXT,
                    status TEXT NOT NULL,
                    last_run_at TEXT,
                    last_error TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS certificates (
                    certificate_id TEXT PRIMARY KEY,
                    verification_id TEXT NOT NULL UNIQUE,
                    record_id TEXT NOT NULL UNIQUE,
                    student_name TEXT NOT NULL,
                    company_name TEXT NOT NULL,
                    internship_role TEXT NOT NULL,
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    issue_date TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Valid',
                    pdf_path TEXT NOT NULL,
                    qr_path TEXT NOT NULL,
                    verification_url TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    # ------------------------------------------------------------------
    # Reminder Logs (duplicate prevention)
    # ------------------------------------------------------------------
    def has_sent_reminder(self, dedup_key: str) -> bool:
        """Return True if a reminder with this deduplication key was already sent/dry-run."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status FROM reminder_logs WHERE dedup_key = ?",
                (dedup_key,),
            ).fetchone()
            return row is not None and row["status"] in {"sent", "dry_run"}

    def record_reminder_attempt(
        self,
        *,
        dedup_key: str,
        record_id: str,
        recipient_email: str,
        student_name: str,
        company_name: str,
        reminder_type: str,
        target_date: str,
        subject: str,
        status: str,
        error_message: str | None = None,
    ) -> bool:
        """Insert or update a reminder attempt.

        Returns True if recorded, False if already sent (duplicate blocked).
        Allows retrying previously failed attempts while blocking duplicates of sent ones.
        """
        now = utc_now_iso()
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT status FROM reminder_logs WHERE dedup_key = ?",
                (dedup_key,),
            ).fetchone()
            if existing is not None:
                if existing["status"] in {"sent", "dry_run"}:
                    return False
                # Update previous failed attempt with new outcome
                conn.execute(
                    """
                    UPDATE reminder_logs
                    SET status = ?, error_message = ?, sent_at = ?, subject = ?
                    WHERE dedup_key = ?
                    """,
                    (status, error_message, now, subject, dedup_key),
                )
                return True

            conn.execute(
                """
                INSERT INTO reminder_logs (
                    dedup_key, record_id, recipient_email, student_name, company_name,
                    reminder_type, target_date, subject, status, error_message, sent_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dedup_key,
                    record_id,
                    recipient_email,
                    student_name,
                    company_name,
                    reminder_type,
                    target_date,
                    subject,
                    status,
                    error_message,
                    now,
                ),
            )
            return True

    def list_reminder_logs(self, limit: int = 200) -> list[ReminderLogEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM reminder_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            ReminderLogEntry(
                id=row["id"],
                dedup_key=row["dedup_key"],
                record_id=row["record_id"],
                recipient_email=row["recipient_email"],
                student_name=row["student_name"],
                company_name=row["company_name"],
                reminder_type=row["reminder_type"],
                target_date=row["target_date"],
                subject=row["subject"],
                status=row["status"],
                error_message=row["error_message"],
                sent_at=row["sent_at"],
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Scheduled Jobs Persistence
    # ------------------------------------------------------------------
    def upsert_scheduled_job(
        self,
        *,
        job_id: str,
        reminder_type: str,
        record_id: str | None = None,
        recipient_email: str | None = None,
        run_at: str | None = None,
        cron_expression: str | None = None,
        message: str | None = None,
        status: str = "scheduled",
        last_run_at: str | None = None,
        last_error: str | None = None,
    ) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO scheduled_reminders (
                    job_id, record_id, reminder_type, recipient_email, run_at,
                    cron_expression, message, status, last_run_at, last_error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status = excluded.status,
                    last_run_at = COALESCE(excluded.last_run_at, scheduled_reminders.last_run_at),
                    last_error = excluded.last_error
                """,
                (
                    job_id,
                    record_id,
                    reminder_type,
                    recipient_email,
                    run_at,
                    cron_expression,
                    message,
                    status,
                    last_run_at,
                    last_error,
                    now,
                ),
            )

    def update_scheduled_job_status(
        self,
        job_id: str,
        status: str,
        *,
        last_error: str | None = None,
    ) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE scheduled_reminders
                SET status = ?, last_run_at = ?, last_error = ?
                WHERE job_id = ?
                """,
                (status, now, last_error, job_id),
            )

    def list_scheduled_jobs(self) -> list[ScheduledJobRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM scheduled_reminders ORDER BY created_at DESC"
            ).fetchall()
        return [
            ScheduledJobRecord(
                job_id=row["job_id"],
                record_id=row["record_id"],
                reminder_type=row["reminder_type"],
                recipient_email=row["recipient_email"],
                run_at=row["run_at"],
                cron_expression=row["cron_expression"],
                message=row["message"],
                status=row["status"],
                last_run_at=row["last_run_at"],
                last_error=row["last_error"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Certificates & QR Verification Registry
    # ------------------------------------------------------------------
    def _row_to_certificate(self, row: sqlite3.Row | None) -> CertificateRecord | None:
        if row is None:
            return None
        return CertificateRecord(
            certificate_id=row["certificate_id"],
            verification_id=row["verification_id"],
            record_id=row["record_id"],
            student_name=row["student_name"],
            company_name=row["company_name"],
            internship_role=row["internship_role"],
            start_date=row["start_date"],
            end_date=row["end_date"],
            issue_date=row["issue_date"],
            status=row["status"],
            pdf_path=row["pdf_path"],
            qr_path=row["qr_path"],
            verification_url=row["verification_url"],
            created_at=row["created_at"],
        )

    def get_certificate_by_record_id(self, record_id: str) -> CertificateRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM certificates WHERE record_id = ?",
                (record_id,),
            ).fetchone()
        return self._row_to_certificate(row)

    def get_certificate_by_certificate_id(self, certificate_id: str) -> CertificateRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM certificates WHERE UPPER(certificate_id) = UPPER(?)",
                (certificate_id.strip(),),
            ).fetchone()
        return self._row_to_certificate(row)

    def get_certificate_by_verification_id(self, verification_id: str) -> CertificateRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM certificates WHERE UPPER(verification_id) = UPPER(?)",
                (verification_id.strip(),),
            ).fetchone()
        return self._row_to_certificate(row)

    def verification_id_exists(self, verification_id: str) -> bool:
        return self.get_certificate_by_verification_id(verification_id) is not None

    def certificate_id_exists(self, certificate_id: str) -> bool:
        return self.get_certificate_by_certificate_id(certificate_id) is not None

    def save_certificate(self, cert: CertificateRecord) -> CertificateRecord:
        """Persist a new certificate; enforces unique certificate_id, verification_id, record_id."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO certificates (
                    certificate_id, verification_id, record_id, student_name,
                    company_name, internship_role, start_date, end_date,
                    issue_date, status, pdf_path, qr_path, verification_url, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cert.certificate_id,
                    cert.verification_id,
                    cert.record_id,
                    cert.student_name,
                    cert.company_name,
                    cert.internship_role,
                    cert.start_date,
                    cert.end_date,
                    cert.issue_date,
                    cert.status,
                    cert.pdf_path,
                    cert.qr_path,
                    cert.verification_url,
                    cert.created_at,
                ),
            )
        return cert

    def update_certificate_status(self, certificate_id: str, status: str) -> bool:
        """Update certificate status ('Valid' or 'Revoked')."""
        if status not in {"Valid", "Revoked"}:
            raise ValueError(f"Unsupported certificate status: {status}")
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE certificates SET status = ? WHERE certificate_id = ?",
                (status, certificate_id),
            )
            return cursor.rowcount > 0

    def list_certificates(self) -> list[CertificateRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM certificates ORDER BY created_at DESC"
            ).fetchall()
        certs: list[CertificateRecord] = []
        for row in rows:
            item = self._row_to_certificate(row)
            if item is not None:
                certs.append(item)
        return certs

    def get_summary_counts(self) -> dict[str, Any]:
        with self._connect() as conn:
            cert_total = conn.execute("SELECT COUNT(*) FROM certificates").fetchone()[0]
            cert_valid = conn.execute(
                "SELECT COUNT(*) FROM certificates WHERE status = 'Valid'"
            ).fetchone()[0]
            rem_sent = conn.execute(
                "SELECT COUNT(*) FROM reminder_logs WHERE status IN ('sent', 'dry_run')"
            ).fetchone()[0]
            rem_failed = conn.execute(
                "SELECT COUNT(*) FROM reminder_logs WHERE status = 'failed'"
            ).fetchone()[0]
            jobs_scheduled = conn.execute(
                "SELECT COUNT(*) FROM scheduled_reminders WHERE status = 'scheduled'"
            ).fetchone()[0]
        return {
            "certificates_total": cert_total,
            "certificates_valid": cert_valid,
            "reminders_sent": rem_sent,
            "reminders_failed": rem_failed,
            "jobs_scheduled": jobs_scheduled,
        }
