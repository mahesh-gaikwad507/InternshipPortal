"""Email notification and template services for Member 4."""

from automation_certificates.notifications.email_service import (
    EmailDeliveryResult,
    EmailNotificationService,
)
from automation_certificates.notifications.email_templates import (
    RenderedEmail,
    render_completion_notification_email,
    render_completion_reminder_email,
    render_important_alert_email,
    render_upcoming_deadline_email,
)

__all__ = [
    "EmailDeliveryResult",
    "EmailNotificationService",
    "RenderedEmail",
    "render_completion_notification_email",
    "render_completion_reminder_email",
    "render_important_alert_email",
    "render_upcoming_deadline_email",
]
