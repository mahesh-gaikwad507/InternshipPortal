"""Automated internship reminder and alert service with duplicate prevention."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from automation_certificates.config import (
    AutomationSettings,
    automation_settings,
    get_automation_logger,
)
from automation_certificates.integration.data_adapter import (
    InternshipDataAdapter,
    PortalInternshipRecord,
)
from automation_certificates.notifications.email_service import (
    EmailDeliveryResult,
    EmailNotificationService,
)
from automation_certificates.storage import AutomationStore, ReminderLogEntry

logger = get_automation_logger(__name__)


@dataclass(frozen=True)
class ReminderAction:
    """Single reminder evaluation or dispatch outcome."""

    record_id: str
    student_name: str
    recipient_email: str
    reminder_type: str
    target_date: str
    days_remaining: int
    dedup_key: str
    outcome: str  # "sent", "dry_run", "skipped_duplicate", "skipped_no_email", "failed"
    error: str | None = None


@dataclass
class ReminderDispatchReport:
    """Aggregated summary of a reminder batch run."""

    reference_date: str
    evaluated_records: int = 0
    sent_count: int = 0
    dry_run_count: int = 0
    skipped_duplicate_count: int = 0
    skipped_no_email_count: int = 0
    failed_count: int = 0
    actions: list[ReminderAction] = field(default_factory=list)

    def add_action(self, action: ReminderAction) -> None:
        self.actions.append(action)
        if action.outcome == "sent":
            self.sent_count += 1
        elif action.outcome == "dry_run":
            self.dry_run_count += 1
        elif action.outcome == "skipped_duplicate":
            self.skipped_duplicate_count += 1
        elif action.outcome == "skipped_no_email":
            self.skipped_no_email_count += 1
        elif action.outcome == "failed":
            self.failed_count += 1


class ReminderService:
    """Evaluates internship records and dispatches duplicate-safe reminders and alerts."""

    def __init__(
        self,
        *,
        adapter: InternshipDataAdapter | None = None,
        store: AutomationStore | None = None,
        email_service: EmailNotificationService | None = None,
        settings: AutomationSettings | None = None,
    ) -> None:
        self.settings = settings or automation_settings
        self.adapter = adapter or InternshipDataAdapter(self.settings)
        self.store = store or AutomationStore(self.settings.db_path)
        self.email_service = email_service or EmailNotificationService(self.settings.smtp)

    @staticmethod
    def build_dedup_key(
        record_id: str,
        reminder_type: str,
        target_date: str,
        days_remaining: int | None = None,
    ) -> str:
        """Create a deterministic key that uniquely identifies a single reminder event."""
        suffix = "" if days_remaining is None else f":d{days_remaining}"
        return f"{record_id}:{reminder_type}:{target_date}{suffix}"

    def _dispatch_with_dedup(
        self,
        *,
        record: PortalInternshipRecord,
        reminder_type: str,
        target_date: str,
        days_remaining: int,
        dedup_key: str,
        send_callable,
    ) -> ReminderAction:
        student_name = record.student_name or "Student"
        company_name = record.company_name or "Host Organization"
        recipient = (record.email_id or "").strip()

        if not recipient:
            logger.info(
                "Skipping %s reminder for record %s (%s): no student email recorded.",
                reminder_type,
                record.record_id,
                student_name,
            )
            return ReminderAction(
                record_id=record.record_id,
                student_name=student_name,
                recipient_email="",
                reminder_type=reminder_type,
                target_date=target_date,
                days_remaining=days_remaining,
                dedup_key=dedup_key,
                outcome="skipped_no_email",
                error="Student email address is missing.",
            )

        if self.store.has_sent_reminder(dedup_key):
            logger.debug("Duplicate reminder prevented for key=%s", dedup_key)
            return ReminderAction(
                record_id=record.record_id,
                student_name=student_name,
                recipient_email=recipient,
                reminder_type=reminder_type,
                target_date=target_date,
                days_remaining=days_remaining,
                dedup_key=dedup_key,
                outcome="skipped_duplicate",
            )

        try:
            result: EmailDeliveryResult = send_callable(recipient)
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.exception("Unexpected error dispatching reminder %s", dedup_key)
            result = EmailDeliveryResult(
                success=False,
                status="failed",
                recipient=recipient,
                subject=f"[{reminder_type}] {company_name}",
                error=str(exc),
            )

        self.store.record_reminder_attempt(
            dedup_key=dedup_key,
            record_id=record.record_id,
            recipient_email=recipient,
            student_name=student_name,
            company_name=company_name,
            reminder_type=reminder_type,
            target_date=target_date,
            subject=result.subject,
            status=result.status,
            error_message=result.error,
        )
        return ReminderAction(
            record_id=record.record_id,
            student_name=student_name,
            recipient_email=recipient,
            reminder_type=reminder_type,
            target_date=target_date,
            days_remaining=days_remaining,
            dedup_key=dedup_key,
            outcome=result.status,
            error=result.error,
        )

    def send_upcoming_deadline_reminders(
        self,
        *,
        reference_date: date | None = None,
        window_days: tuple[int, ...] | None = None,
        records: list[PortalInternshipRecord] | None = None,
    ) -> ReminderDispatchReport:
        """Remind students about upcoming internship start/onboarding deadlines."""
        today = reference_date or date.today()
        windows = window_days if window_days is not None else self.settings.upcoming_deadline_days
        target_records = records if records is not None else self.adapter.get_all_records()

        report = ReminderDispatchReport(reference_date=today.isoformat())
        for rec in target_records:
            if rec.review_status == "Rejected":
                continue
            report.evaluated_records += 1
            start_dt = rec.start_date_obj
            if start_dt is None:
                continue
            days_until = (start_dt - today).days
            if days_until not in windows:
                continue

            target_iso = start_dt.isoformat()
            dedup_key = self.build_dedup_key(
                rec.record_id, "upcoming_deadline", target_iso, days_until
            )
            action = self._dispatch_with_dedup(
                record=rec,
                reminder_type="upcoming_deadline",
                target_date=target_iso,
                days_remaining=days_until,
                dedup_key=dedup_key,
                send_callable=lambda email, r=rec, d=days_until, t=target_iso: (
                    self.email_service.send_upcoming_deadline_reminder(
                        to_email=email,
                        student_name=r.student_name or "Student",
                        company_name=r.company_name or "Host Organization",
                        internship_role=r.internship_role,
                        deadline_date=t,
                        days_remaining=d,
                    )
                ),
            )
            report.add_action(action)
        return report

    def send_completion_date_reminders(
        self,
        *,
        reference_date: date | None = None,
        window_days: tuple[int, ...] | None = None,
        records: list[PortalInternshipRecord] | None = None,
    ) -> ReminderDispatchReport:
        """Remind approved students about approaching internship completion dates."""
        today = reference_date or date.today()
        windows = window_days if window_days is not None else self.settings.completion_reminder_days
        target_records = records if records is not None else self.adapter.get_approved_records()

        report = ReminderDispatchReport(reference_date=today.isoformat())
        for rec in target_records:
            if rec.review_status != "Approved":
                continue
            report.evaluated_records += 1
            end_dt = rec.end_date_obj
            if end_dt is None:
                continue
            days_until = (end_dt - today).days
            if days_until not in windows:
                continue

            target_iso = end_dt.isoformat()
            dedup_key = self.build_dedup_key(
                rec.record_id, "completion_reminder", target_iso, days_until
            )
            action = self._dispatch_with_dedup(
                record=rec,
                reminder_type="completion_reminder",
                target_date=target_iso,
                days_remaining=days_until,
                dedup_key=dedup_key,
                send_callable=lambda email, r=rec, d=days_until, t=target_iso: (
                    self.email_service.send_completion_reminder(
                        to_email=email,
                        student_name=r.student_name or "Student",
                        company_name=r.company_name or "Host Organization",
                        internship_role=r.internship_role,
                        end_date=t,
                        days_remaining=d,
                    )
                ),
            )
            report.add_action(action)
        return report

    def send_pending_review_alerts(
        self,
        *,
        reference_date: date | None = None,
        lead_days: int = 5,
        records: list[PortalInternshipRecord] | None = None,
    ) -> ReminderDispatchReport:
        """Send alerts when a Pending Review internship is within `lead_days` of its start date."""
        today = reference_date or date.today()
        target_records = (
            records if records is not None else self.adapter.get_all_records(review_status="Pending Review")
        )

        report = ReminderDispatchReport(reference_date=today.isoformat())
        for rec in target_records:
            if rec.review_status != "Pending Review":
                continue
            report.evaluated_records += 1
            start_dt = rec.start_date_obj
            if start_dt is None:
                continue
            days_until = (start_dt - today).days
            if not (0 <= days_until <= lead_days):
                continue

            target_iso = start_dt.isoformat()
            dedup_key = self.build_dedup_key(
                rec.record_id, "pending_review_alert", target_iso
            )
            action = self._dispatch_with_dedup(
                record=rec,
                reminder_type="pending_review_alert",
                target_date=target_iso,
                days_remaining=days_until,
                dedup_key=dedup_key,
                send_callable=lambda email, r=rec, d=days_until, t=target_iso: (
                    self.email_service.send_important_alert(
                        to_email=email,
                        recipient_name=r.student_name or "Student",
                        alert_title="Internship Record Pending Approval",
                        alert_message=(
                            f"Your internship with {r.company_name or 'your host organization'} "
                            f"starts on {t} ({d} day(s) away), but your document review status is "
                            f"still 'Pending Review'. Please coordinate with the Internship Cell."
                        ),
                        severity="Warning",
                        details={
                            "Record ID": r.record_id,
                            "Company": r.company_name or "Not Specified",
                            "Role / Domain": r.internship_role,
                            "Start Date": t,
                            "Review Status": r.review_status,
                        },
                    )
                ),
            )
            report.add_action(action)
        return report

    def send_important_event_alert(
        self,
        *,
        record: PortalInternshipRecord,
        alert_title: str,
        alert_message: str,
        event_key: str,
        severity: str = "Important",
        target_date: str | None = None,
    ) -> ReminderAction:
        """Send a custom deduplicated alert for an important internship event."""
        resolved_date = target_date or date.today().isoformat()
        dedup_key = self.build_dedup_key(
            record.record_id, f"alert:{event_key.strip().lower()}", resolved_date
        )
        return self._dispatch_with_dedup(
            record=record,
            reminder_type=f"alert:{event_key.strip().lower()}",
            target_date=resolved_date,
            days_remaining=0,
            dedup_key=dedup_key,
            send_callable=lambda email: self.email_service.send_important_alert(
                to_email=email,
                recipient_name=record.student_name or "Student",
                alert_title=alert_title,
                alert_message=alert_message,
                severity=severity,
                details={
                    "Company": record.company_name or "Not Specified",
                    "Role / Domain": record.internship_role,
                    "Internship Dates": f"{record.start_date or 'N/A'} to {record.end_date or 'N/A'}",
                    "Review Status": record.review_status,
                },
            ),
        )

    def send_completion_notification_for_record(
        self,
        *,
        record: PortalInternshipRecord,
        certificate_id: str | None = None,
        verification_url: str | None = None,
        certificate_pdf_path: Path | None = None,
    ) -> ReminderAction:
        """Send a deduplicated internship completion notification email."""
        target_date = record.end_date or date.today().isoformat()
        dedup_key = self.build_dedup_key(
            record.record_id, "completion_notification", target_date
        )
        return self._dispatch_with_dedup(
            record=record,
            reminder_type="completion_notification",
            target_date=target_date,
            days_remaining=0,
            dedup_key=dedup_key,
            send_callable=lambda email: self.email_service.send_completion_notification(
                to_email=email,
                student_name=record.student_name or "Student",
                company_name=record.company_name or "Host Organization",
                internship_role=record.internship_role,
                start_date=record.start_date or "Not Specified",
                end_date=record.end_date or "Not Specified",
                certificate_id=certificate_id,
                verification_url=verification_url,
                certificate_pdf_path=certificate_pdf_path,
            ),
        )

    def run_all_automated_checks(
        self,
        *,
        reference_date: date | None = None,
    ) -> dict[str, ReminderDispatchReport]:
        """Run all standard automated reminder & alert passes in one sweep."""
        today = reference_date or date.today()
        records = self.adapter.get_all_records()
        return {
            "upcoming_deadlines": self.send_upcoming_deadline_reminders(
                reference_date=today, records=records
            ),
            "completion_reminders": self.send_completion_date_reminders(
                reference_date=today, records=records
            ),
            "pending_review_alerts": self.send_pending_review_alerts(
                reference_date=today, records=records
            ),
        }

    def get_reminder_history(self, limit: int = 200) -> list[ReminderLogEntry]:
        return self.store.list_reminder_logs(limit=limit)
