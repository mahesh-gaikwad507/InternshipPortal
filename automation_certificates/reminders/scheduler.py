"""APScheduler-based automation engine for internship reminders and alerts.

Features:
- Thread-safe singleton guard to prevent duplicate scheduler instances.
- Automatic daily recurring reminder checks.
- One-time scheduled reminders at an exact date/time.
- Custom recurring reminders (cron or interval triggers).
- Safe start/stop lifecycle with `atexit` shutdown protection.
- Listeners for missed (`EVENT_JOB_MISSED`), failed (`EVENT_JOB_ERROR`), and
  executed (`EVENT_JOB_EXECUTED`) jobs with persistent audit state.
"""

from __future__ import annotations

import atexit
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from apscheduler.events import (
    EVENT_JOB_ERROR,
    EVENT_JOB_EXECUTED,
    EVENT_JOB_MISSED,
    JobExecutionEvent,
)
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from automation_certificates.config import (
    AutomationSettings,
    automation_settings,
    get_automation_logger,
)
from automation_certificates.reminders.reminder_service import ReminderService
from automation_certificates.storage import AutomationStore, ScheduledJobRecord

logger = get_automation_logger(__name__)

DAILY_REMINDER_JOB_ID = "daily_internship_reminders"


class SchedulerAlreadyRunningError(RuntimeError):
    """Raised if an attempt is made to start a duplicate active scheduler instance."""


class InternshipReminderScheduler:
    """Manages APScheduler background tasks safely with duplicate-instance protection."""

    _instance_lock = threading.RLock()
    _active_instance: "InternshipReminderScheduler | None" = None
    _atexit_registered = False

    def __init__(
        self,
        *,
        reminder_service: ReminderService | None = None,
        store: AutomationStore | None = None,
        settings: AutomationSettings | None = None,
        singleton_guard: bool = True,
    ) -> None:
        self.settings = settings or automation_settings
        self.store = store or AutomationStore(self.settings.db_path)
        self.reminder_service = reminder_service or ReminderService(
            store=self.store,
            settings=self.settings,
        )
        self._singleton_guard = singleton_guard
        self._lock = threading.RLock()
        self._scheduler: BackgroundScheduler | None = None
        self._missed_events: list[dict[str, Any]] = []
        self._error_events: list[dict[str, Any]] = []

    @classmethod
    def get_singleton(
        cls,
        *,
        reminder_service: ReminderService | None = None,
        store: AutomationStore | None = None,
        settings: AutomationSettings | None = None,
    ) -> "InternshipReminderScheduler":
        """Return the process-wide scheduler instance, creating it if needed."""
        with cls._instance_lock:
            if cls._active_instance is None:
                cls._active_instance = cls(
                    reminder_service=reminder_service,
                    store=store,
                    settings=settings,
                    singleton_guard=True,
                )
            return cls._active_instance

    @classmethod
    def reset_singleton(cls) -> None:
        """Stop and clear the global singleton (useful for tests and clean restarts)."""
        with cls._instance_lock:
            if cls._active_instance is not None:
                cls._active_instance.stop(wait=False)
                cls._active_instance = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._scheduler is not None and bool(self._scheduler.running)

    @property
    def missed_events(self) -> list[dict[str, Any]]:
        return list(self._missed_events)

    @property
    def error_events(self) -> list[dict[str, Any]]:
        return list(self._error_events)

    def _build_scheduler(self) -> BackgroundScheduler:
        job_defaults = {
            "coalesce": True,
            "max_instances": 1,
            "misfire_grace_time": self.settings.scheduler_misfire_grace_time,
        }
        scheduler = BackgroundScheduler(
            timezone=self.settings.scheduler_timezone,
            job_defaults=job_defaults,
        )
        scheduler.add_listener(
            self._on_job_event,
            EVENT_JOB_EXECUTED | EVENT_JOB_ERROR | EVENT_JOB_MISSED,
        )
        return scheduler

    def _on_job_event(self, event: JobExecutionEvent) -> None:
        job_id = getattr(event, "job_id", "unknown")
        if event.code == EVENT_JOB_EXECUTED:
            logger.info("Scheduled job '%s' executed successfully.", job_id)
            try:
                self.store.update_scheduled_job_status(job_id, "executed", last_error=None)
            except Exception as exc:  # pragma: no cover
                logger.warning("Failed to persist executed status for %s: %s", job_id, exc)
        elif event.code == EVENT_JOB_ERROR:
            err_text = str(getattr(event, "exception", "Unknown job error"))
            logger.error("Scheduled job '%s' failed: %s", job_id, err_text)
            self._error_events.append({"job_id": job_id, "error": err_text})
            try:
                self.store.update_scheduled_job_status(job_id, "failed", last_error=err_text)
            except Exception as exc:  # pragma: no cover
                logger.warning("Failed to persist error status for %s: %s", job_id, exc)
        elif event.code == EVENT_JOB_MISSED:
            msg = "Scheduled run time was missed beyond misfire_grace_time."
            logger.warning("Scheduled job '%s' missed: %s", job_id, msg)
            self._missed_events.append({"job_id": job_id, "message": msg})
            try:
                self.store.update_scheduled_job_status(job_id, "missed", last_error=msg)
            except Exception as exc:  # pragma: no cover
                logger.warning("Failed to persist missed status for %s: %s", job_id, exc)

    def start(self, *, register_daily_job: bool = True) -> bool:
        """Start the background scheduler safely while preventing duplicate instances.

        Returns True if started in this call, False if this exact instance was already running.
        Raises `SchedulerAlreadyRunningError` if another guarded instance is already running.
        """
        with self._instance_lock:
            if (
                self._singleton_guard
                and self.__class__._active_instance is not None
                and self.__class__._active_instance is not self
                and self.__class__._active_instance.is_running
            ):
                raise SchedulerAlreadyRunningError(
                    "Another InternshipReminderScheduler instance is already running. "
                    "Stop the active scheduler or reuse get_singleton()."
                )

            with self._lock:
                if self.is_running:
                    logger.info("Scheduler is already running; skipping duplicate start.")
                    return False

                self._scheduler = self._build_scheduler()
                self._scheduler.start()
                if self._singleton_guard:
                    self.__class__._active_instance = self

                if not self.__class__._atexit_registered:
                    atexit.register(self.__class__.reset_singleton)
                    self.__class__._atexit_registered = True

                if register_daily_job:
                    self.schedule_daily_automated_reminders()

                logger.info(
                    "InternshipReminderScheduler started (timezone=%s).",
                    self.settings.scheduler_timezone,
                )
                return True

    def stop(self, *, wait: bool = True) -> bool:
        """Shut down the scheduler safely without raising on repeated stops."""
        with self._instance_lock:
            with self._lock:
                if self._scheduler is None:
                    return False
                try:
                    if self._scheduler.running:
                        self._scheduler.shutdown(wait=wait)
                except Exception as exc:
                    logger.warning("Error during scheduler shutdown: %s", exc)
                finally:
                    self._scheduler = None
                    if self._singleton_guard and self.__class__._active_instance is self:
                        self.__class__._active_instance = None
                logger.info("InternshipReminderScheduler stopped cleanly.")
                return True

    def __enter__(self) -> "InternshipReminderScheduler":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop(wait=False)

    def _require_running_scheduler(self) -> BackgroundScheduler:
        if not self.is_running or self._scheduler is None:
            self.start(register_daily_job=False)
        assert self._scheduler is not None
        return self._scheduler

    def _run_daily_checks_wrapper(self) -> dict[str, Any]:
        logger.info("Executing automated daily internship reminder sweep.")
        return self.reminder_service.run_all_automated_checks()

    def schedule_daily_automated_reminders(
        self,
        *,
        hour: int | None = None,
        minute: int | None = None,
        job_id: str = DAILY_REMINDER_JOB_ID,
    ) -> str:
        """Schedule the recurring daily automated check for deadlines, completions, and alerts."""
        scheduler = self._require_running_scheduler()
        run_hour = self.settings.scheduler_daily_hour if hour is None else hour
        run_minute = self.settings.scheduler_daily_minute if minute is None else minute
        trigger = CronTrigger(
            hour=run_hour,
            minute=run_minute,
            timezone=self.settings.scheduler_timezone,
        )
        scheduler.add_job(
            self._run_daily_checks_wrapper,
            trigger=trigger,
            id=job_id,
            name="Daily Internship Reminders & Alerts",
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=self.settings.scheduler_misfire_grace_time,
        )
        self.store.upsert_scheduled_job(
            job_id=job_id,
            reminder_type="daily_automated_sweep",
            cron_expression=f"{run_minute:02d} {run_hour:02d} * * *",
            message="Automated upcoming deadlines, completion reminders, and pending review alerts",
            status="scheduled",
        )
        return job_id

    def schedule_one_time_reminder(
        self,
        *,
        run_at: datetime,
        record_id: str,
        alert_title: str,
        alert_message: str,
        event_key: str | None = None,
        severity: str = "Important",
        job_id: str | None = None,
    ) -> str:
        """Schedule a one-time reminder/alert for a specific record at an exact date & time."""
        scheduler = self._require_running_scheduler()
        resolved_job_id = job_id or f"once_{record_id}_{uuid.uuid4().hex[:8]}"
        resolved_event_key = event_key or resolved_job_id

        def _execute_one_time() -> None:
            record = self.reminder_service.adapter.get_record_by_id(record_id)
            if record is None:
                raise ValueError(f"Internship record '{record_id}' not found when executing job.")
            action = self.reminder_service.send_important_event_alert(
                record=record,
                alert_title=alert_title,
                alert_message=alert_message,
                event_key=resolved_event_key,
                severity=severity,
            )
            if action.outcome == "failed":
                raise RuntimeError(action.error or "Failed to deliver scheduled reminder.")

        trigger = DateTrigger(run_date=run_at, timezone=self.settings.scheduler_timezone)
        scheduler.add_job(
            _execute_one_time,
            trigger=trigger,
            id=resolved_job_id,
            name=f"One-time reminder: {alert_title}",
            replace_existing=True,
            misfire_grace_time=self.settings.scheduler_misfire_grace_time,
        )
        record = self.reminder_service.adapter.get_record_by_id(record_id)
        self.store.upsert_scheduled_job(
            job_id=resolved_job_id,
            record_id=record_id,
            reminder_type="one_time_alert",
            recipient_email=record.email_id if record else None,
            run_at=run_at.isoformat(),
            message=f"{alert_title}: {alert_message}",
            status="scheduled",
        )
        return resolved_job_id

    def schedule_recurring_interval_task(
        self,
        *,
        func: Callable[[], Any],
        job_id: str,
        reminder_type: str = "recurring_interval",
        seconds: int = 0,
        minutes: int = 0,
        hours: int = 0,
        description: str = "",
    ) -> str:
        """Schedule a recurring interval task (useful for periodic checks or custom reminders)."""
        if seconds <= 0 and minutes <= 0 and hours <= 0:
            raise ValueError("Provide a positive interval (seconds, minutes, or hours).")
        scheduler = self._require_running_scheduler()
        trigger = IntervalTrigger(
            seconds=seconds,
            minutes=minutes,
            hours=hours,
            timezone=self.settings.scheduler_timezone,
        )
        scheduler.add_job(
            func,
            trigger=trigger,
            id=job_id,
            name=description or job_id,
            replace_existing=True,
            coalesce=True,
            max_instances=1,
            misfire_grace_time=self.settings.scheduler_misfire_grace_time,
        )
        self.store.upsert_scheduled_job(
            job_id=job_id,
            reminder_type=reminder_type,
            cron_expression=f"every {hours}h {minutes}m {seconds}s",
            message=description or job_id,
            status="scheduled",
        )
        return job_id

    def schedule_custom_callable(
        self,
        *,
        func: Callable[[], Any],
        run_at: datetime,
        job_id: str | None = None,
        reminder_type: str = "custom_task",
        description: str = "",
    ) -> str:
        """Schedule an arbitrary callable at a specific timestamp with failure tracking."""
        scheduler = self._require_running_scheduler()
        resolved_id = job_id or f"task_{uuid.uuid4().hex[:8]}"
        trigger = DateTrigger(run_date=run_at, timezone=self.settings.scheduler_timezone)
        scheduler.add_job(
            func,
            trigger=trigger,
            id=resolved_id,
            name=description or resolved_id,
            replace_existing=True,
            misfire_grace_time=self.settings.scheduler_misfire_grace_time,
        )
        self.store.upsert_scheduled_job(
            job_id=resolved_id,
            reminder_type=reminder_type,
            run_at=run_at.isoformat(),
            message=description or resolved_id,
            status="scheduled",
        )
        return resolved_id

    def remove_job(self, job_id: str) -> bool:
        """Cancel and remove a scheduled job by ID."""
        with self._lock:
            if self._scheduler is None:
                return False
            job = self._scheduler.get_job(job_id)
            if job is None:
                return False
            self._scheduler.remove_job(job_id)
            self.store.update_scheduled_job_status(job_id, "cancelled")
            return True

    def list_active_jobs(self) -> list[dict[str, Any]]:
        """List jobs currently registered in APScheduler."""
        with self._lock:
            if self._scheduler is None:
                return []
            items: list[dict[str, Any]] = []
            for job in self._scheduler.get_jobs():
                next_run = getattr(job, "next_run_time", None)
                items.append(
                    {
                        "job_id": job.id,
                        "name": job.name,
                        "trigger": str(job.trigger),
                        "next_run_time": next_run.isoformat() if next_run else None,
                    }
                )
            return items

    def list_persisted_jobs(self) -> list[ScheduledJobRecord]:
        return self.store.list_scheduled_jobs()

    def trigger_immediate_run(self) -> dict[str, Any]:
        """Manually execute the automated reminder sweep immediately."""
        return self.reminder_service.run_all_automated_checks()

    def get_status(self) -> dict[str, Any]:
        return {
            "running": self.is_running,
            "timezone": self.settings.scheduler_timezone,
            "active_jobs_count": len(self.list_active_jobs()),
            "active_jobs": self.list_active_jobs(),
            "missed_events_count": len(self._missed_events),
            "error_events_count": len(self._error_events),
            "utc_time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
