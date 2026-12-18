"""Configurable SMTP email notification service with graceful error handling.

All SMTP settings and credentials are loaded from environment variables via `SMTPConfig`.
Never hardcodes email passwords, API keys, or secrets.
"""

from __future__ import annotations

import re
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
from typing import Callable

from automation_certificates.config import (
    SMTPConfig,
    automation_settings,
    get_automation_logger,
)
from automation_certificates.notifications.email_templates import (
    RenderedEmail,
    render_completion_notification_email,
    render_completion_reminder_email,
    render_important_alert_email,
    render_upcoming_deadline_email,
)

logger = get_automation_logger(__name__)

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


@dataclass(frozen=True)
class EmailDeliveryResult:
    """Structured outcome of an email send attempt."""

    success: bool
    status: str  # "sent", "dry_run", "failed"
    recipient: str
    subject: str
    error: str | None = None


class EmailNotificationService:
    """Sends templated internship reminders, alerts, and completion notifications via SMTP."""

    def __init__(
        self,
        smtp_config: SMTPConfig | None = None,
        *,
        smtp_factory: Callable[..., smtplib.SMTP] | None = None,
        smtp_ssl_factory: Callable[..., smtplib.SMTP_SSL] | None = None,
    ) -> None:
        self.config = smtp_config or automation_settings.smtp
        self._smtp_factory = smtp_factory or smtplib.SMTP
        self._smtp_ssl_factory = smtp_ssl_factory or smtplib.SMTP_SSL

    @staticmethod
    def is_valid_email(address: str | None) -> bool:
        if not address:
            return False
        return bool(EMAIL_REGEX.match(address.strip()))

    def get_configuration_status(self) -> dict[str, object]:
        """Return non-sensitive diagnostic info about SMTP configuration."""
        return {
            "configured": self.config.is_configured,
            "host": self.config.host or "(not set)",
            "port": self.config.port,
            "use_tls": self.config.use_tls,
            "use_ssl": self.config.use_ssl,
            "sender_email": self.config.sender_email or "(not set)",
            "username_set": bool(self.config.username),
            "password_set": bool(self.config.password),
            "dry_run": self.config.dry_run,
        }

    def _build_message(
        self,
        *,
        to_email: str,
        rendered: RenderedEmail,
        attachments: list[Path] | None = None,
    ) -> EmailMessage:
        msg = EmailMessage()
        sender_addr = self.config.sender_email or "noreply@internship-portal.local"
        msg["From"] = formataddr((self.config.from_name, sender_addr))
        msg["To"] = to_email.strip()
        msg["Subject"] = rendered.subject
        msg.set_content(rendered.text_body)
        msg.add_alternative(rendered.html_body, subtype="html")

        for attachment in attachments or []:
            path = Path(attachment)
            if not path.exists() or not path.is_file():
                logger.warning("Skipping missing email attachment: %s", path)
                continue
            maintype, subtype = ("application", "pdf") if path.suffix.lower() == ".pdf" else (
                "application",
                "octet-stream",
            )
            msg.add_attachment(
                path.read_bytes(),
                maintype=maintype,
                subtype=subtype,
                filename=path.name,
            )
        return msg

    def send_email(
        self,
        *,
        to_email: str,
        rendered: RenderedEmail,
        attachments: list[Path] | None = None,
    ) -> EmailDeliveryResult:
        """Send a rendered email with full error handling and optional dry-run support."""
        recipient = (to_email or "").strip()
        if not self.is_valid_email(recipient):
            err = f"Invalid recipient email address: '{to_email}'"
            logger.warning(err)
            return EmailDeliveryResult(
                success=False,
                status="failed",
                recipient=recipient,
                subject=rendered.subject,
                error=err,
            )

        msg = self._build_message(
            to_email=recipient,
            rendered=rendered,
            attachments=attachments,
        )

        if self.config.dry_run:
            logger.info("[DRY RUN] Email prepared for %s | Subject: %s", recipient, rendered.subject)
            return EmailDeliveryResult(
                success=True,
                status="dry_run",
                recipient=recipient,
                subject=rendered.subject,
            )

        if not self.config.is_configured:
            err = (
                "SMTP is not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, "
                "SMTP_PASSWORD, and SMTP_FROM_EMAIL environment variables."
            )
            logger.warning("Email skipped (%s): %s", recipient, err)
            return EmailDeliveryResult(
                success=False,
                status="failed",
                recipient=recipient,
                subject=rendered.subject,
                error=err,
            )

        try:
            context = ssl.create_default_context()
            if self.config.use_ssl:
                with self._smtp_ssl_factory(
                    self.config.host,
                    self.config.port,
                    timeout=self.config.timeout_seconds,
                    context=context,
                ) as server:
                    if self.config.username and self.config.password:
                        server.login(self.config.username, self.config.password)
                    server.send_message(msg)
            else:
                with self._smtp_factory(
                    self.config.host,
                    self.config.port,
                    timeout=self.config.timeout_seconds,
                ) as server:
                    server.ehlo()
                    if self.config.use_tls:
                        server.starttls(context=context)
                        server.ehlo()
                    if self.config.username and self.config.password:
                        server.login(self.config.username, self.config.password)
                    server.send_message(msg)

            logger.info("Email delivered to %s | Subject: %s", recipient, rendered.subject)
            return EmailDeliveryResult(
                success=True,
                status="sent",
                recipient=recipient,
                subject=rendered.subject,
            )
        except (smtplib.SMTPException, OSError, TimeoutError, ValueError) as exc:
            err_msg = f"SMTP delivery failed for {recipient}: {exc}"
            logger.error(err_msg)
            return EmailDeliveryResult(
                success=False,
                status="failed",
                recipient=recipient,
                subject=rendered.subject,
                error=err_msg,
            )

    def send_upcoming_deadline_reminder(
        self,
        *,
        to_email: str,
        student_name: str,
        company_name: str,
        internship_role: str,
        deadline_date: str,
        days_remaining: int,
        deadline_label: str = "Internship Start / Onboarding Deadline",
    ) -> EmailDeliveryResult:
        rendered = render_upcoming_deadline_email(
            student_name=student_name,
            company_name=company_name,
            internship_role=internship_role,
            deadline_date=deadline_date,
            days_remaining=days_remaining,
            deadline_label=deadline_label,
        )
        return self.send_email(to_email=to_email, rendered=rendered)

    def send_completion_reminder(
        self,
        *,
        to_email: str,
        student_name: str,
        company_name: str,
        internship_role: str,
        end_date: str,
        days_remaining: int,
    ) -> EmailDeliveryResult:
        rendered = render_completion_reminder_email(
            student_name=student_name,
            company_name=company_name,
            internship_role=internship_role,
            end_date=end_date,
            days_remaining=days_remaining,
        )
        return self.send_email(to_email=to_email, rendered=rendered)

    def send_completion_notification(
        self,
        *,
        to_email: str,
        student_name: str,
        company_name: str,
        internship_role: str,
        start_date: str,
        end_date: str,
        certificate_id: str | None = None,
        verification_url: str | None = None,
        certificate_pdf_path: Path | None = None,
    ) -> EmailDeliveryResult:
        rendered = render_completion_notification_email(
            student_name=student_name,
            company_name=company_name,
            internship_role=internship_role,
            start_date=start_date,
            end_date=end_date,
            certificate_id=certificate_id,
            verification_url=verification_url,
        )
        attachments = [certificate_pdf_path] if certificate_pdf_path else None
        return self.send_email(
            to_email=to_email,
            rendered=rendered,
            attachments=attachments,
        )

    def send_important_alert(
        self,
        *,
        to_email: str,
        recipient_name: str,
        alert_title: str,
        alert_message: str,
        severity: str = "Important",
        details: dict[str, str] | None = None,
    ) -> EmailDeliveryResult:
        rendered = render_important_alert_email(
            recipient_name=recipient_name,
            alert_title=alert_title,
            alert_message=alert_message,
            severity=severity,
            details=details,
        )
        return self.send_email(to_email=to_email, rendered=rendered)
