"""Tests for Part 1 (Reminders & Alerts), Part 2 (APScheduler), and Part 3 (Email Notifications)."""

from __future__ import annotations

import smtplib
import threading
import time
from datetime import date, datetime, timedelta, timezone

import pytest

from automation_certificates.config import SMTPConfig
from automation_certificates.notifications.email_service import EmailNotificationService
from automation_certificates.reminders.reminder_service import ReminderService
from automation_certificates.reminders.scheduler import (
    DAILY_REMINDER_JOB_ID,
    InternshipReminderScheduler,
    SchedulerAlreadyRunningError,
)
from automation_certificates.tests.conftest import FakeSMTPServer


def test_email_notification_works_with_valid_smtp_credentials(isolated_env):
    settings, _, _ = isolated_env
    created_servers: list[FakeSMTPServer] = []

    def smtp_factory(host, port, timeout=15):
        srv = FakeSMTPServer(host, port, timeout=timeout)
        created_servers.append(srv)
        return srv

    email_svc = EmailNotificationService(settings.smtp, smtp_factory=smtp_factory)
    result = email_svc.send_upcoming_deadline_reminder(
        to_email="meera.nair@example.edu",
        student_name="Meera Nair",
        company_name="FinEdge Solutions",
        internship_role="Backend Software Engineering",
        deadline_date="2026-06-04",
        days_remaining=3,
    )

    assert result.success is True
    assert result.status == "sent"
    assert len(created_servers) == 1
    assert created_servers[0].tls_started is True
    assert created_servers[0].logged_in_as == ("portal@mock.local", "mock-secret-password")
    assert len(created_servers[0].sent_messages) == 1
    sent_msg = created_servers[0].sent_messages[0]
    assert sent_msg["To"] == "meera.nair@example.edu"
    assert "FinEdge Solutions" in sent_msg["Subject"]


def test_email_handles_unconfigured_and_smtp_errors_gracefully():
    unconfigured = EmailNotificationService(SMTPConfig(host="", port=587, dry_run=False))
    res = unconfigured.send_important_alert(
        to_email="student@example.edu",
        recipient_name="Student",
        alert_title="Test Alert",
        alert_message="Alert body",
    )
    assert res.success is False
    assert res.status == "failed"
    assert "not configured" in (res.error or "").lower()

    def failing_factory(host, port, timeout=15):
        raise smtplib.SMTPConnectError(421, b"Service unavailable")

    cfg = SMTPConfig(host="smtp.mock.local", port=587, from_email="noreply@mock.local")
    failing_svc = EmailNotificationService(cfg, smtp_factory=failing_factory)
    fail_res = failing_svc.send_important_alert(
        to_email="student@example.edu",
        recipient_name="Student",
        alert_title="Test Alert",
        alert_message="Alert body",
    )
    assert fail_res.success is False
    assert fail_res.status == "failed"
    assert "SMTP delivery failed" in (fail_res.error or "")


def test_reminders_dispatch_and_prevent_duplicates(isolated_env, reference_date: date):
    settings, store, adapter = isolated_env
    sent_capture: list[FakeSMTPServer] = []

    def smtp_factory(host, port, timeout=15):
        srv = FakeSMTPServer(host, port, timeout=timeout)
        sent_capture.append(srv)
        return srv

    email_svc = EmailNotificationService(settings.smtp, smtp_factory=smtp_factory)
    service = ReminderService(
        adapter=adapter,
        store=store,
        email_service=email_svc,
        settings=settings,
    )

    # First automated sweep:
    # - Meera starts in 3 days (upcoming deadline reminder)
    # - Aarav ends in 3 days (completion date reminder)
    # - Rohan is Pending Review and starts in 2 days (pending review alert)
    first_run = service.run_all_automated_checks(reference_date=reference_date)
    assert first_run["upcoming_deadlines"].sent_count == 1
    assert first_run["completion_reminders"].sent_count == 1
    assert first_run["pending_review_alerts"].sent_count == 1
    assert len(sent_capture) == 3

    # Second identical sweep on same date MUST prevent all duplicates!
    second_run = service.run_all_automated_checks(reference_date=reference_date)
    assert second_run["upcoming_deadlines"].sent_count == 0
    assert second_run["upcoming_deadlines"].skipped_duplicate_count == 1
    assert second_run["completion_reminders"].sent_count == 0
    assert second_run["completion_reminders"].skipped_duplicate_count == 1
    assert second_run["pending_review_alerts"].sent_count == 0
    assert second_run["pending_review_alerts"].skipped_duplicate_count == 1
    assert len(sent_capture) == 3  # Zero duplicate emails sent!


def test_scheduler_runs_one_time_and_recurring_and_prevents_duplicates(isolated_env):
    settings, store, adapter = isolated_env
    dry_smtp = SMTPConfig(dry_run=True)
    email_svc = EmailNotificationService(dry_smtp)
    reminder_svc = ReminderService(
        adapter=adapter, store=store, email_service=email_svc, settings=settings
    )

    scheduler = InternshipReminderScheduler(
        reminder_service=reminder_svc,
        store=store,
        settings=settings,
        singleton_guard=True,
    )
    assert scheduler.start(register_daily_job=True) is True
    assert scheduler.is_running is True
    # Starting the same scheduler again is safely ignored
    assert scheduler.start(register_daily_job=True) is False

    # Daily automated job is registered
    job_ids = {j["job_id"] for j in scheduler.list_active_jobs()}
    assert DAILY_REMINDER_JOB_ID in job_ids

    # Preventing duplicate scheduler instances
    second_scheduler = InternshipReminderScheduler(
        reminder_service=reminder_svc,
        store=store,
        settings=settings,
        singleton_guard=True,
    )
    with pytest.raises(SchedulerAlreadyRunningError):
        second_scheduler.start()

    # Schedule a one-time reminder to execute shortly
    executed_event = threading.Event()
    counter = {"runs": 0}

    def sample_task():
        counter["runs"] += 1
        executed_event.set()

    run_at = datetime.now(timezone.utc) + timedelta(milliseconds=350)
    once_job_id = scheduler.schedule_custom_callable(
        func=sample_task,
        run_at=run_at,
        description="Test one-time scheduled task",
    )
    assert executed_event.wait(timeout=5.0) is True
    assert counter["runs"] == 1

    # Give listener a brief moment to persist executed state
    time.sleep(0.15)
    persisted = {j.job_id: j for j in scheduler.list_persisted_jobs()}
    assert persisted[once_job_id].status == "executed"

    # Schedule a failing task and confirm error listener records it without crashing scheduler
    def failing_task():
        raise RuntimeError("Simulated scheduled failure")

    fail_job_id = scheduler.schedule_custom_callable(
        func=failing_task,
        run_at=datetime.now(timezone.utc) + timedelta(milliseconds=200),
        description="Test failed task handling",
    )
    time.sleep(0.7)
    persisted_after = {j.job_id: j for j in scheduler.list_persisted_jobs()}
    assert persisted_after[fail_job_id].status == "failed"
    assert "Simulated scheduled failure" in (persisted_after[fail_job_id].last_error or "")
    assert len(scheduler.error_events) >= 1

    # Safe stop
    assert scheduler.stop(wait=True) is True
    assert scheduler.is_running is False
    assert scheduler.stop(wait=True) is False
