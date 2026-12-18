"""Reusable plain-text and HTML email templates for internship reminders and alerts."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape


@dataclass(frozen=True)
class RenderedEmail:
    """Rendered email payload containing subject, plain-text body, and HTML body."""

    subject: str
    text_body: str
    html_body: str


def _wrap_html(title: str, badge: str, badge_color: str, body_html: str, footer_note: str) -> str:
    """Wrap body content in a clean, portal-themed responsive HTML layout."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{escape(title)}</title>
</head>
<body style="margin:0;padding:0;background-color:#f3f7f6;font-family:Segoe UI,Arial,sans-serif;color:#0f172a;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:24px 12px;">
    <tr>
      <td align="center">
        <table role="presentation" width="600" cellspacing="0" cellpadding="0"
               style="max-width:600px;background:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #d7e5e2;">
          <tr>
            <td style="background:linear-gradient(135deg,#0b2926,#0d9488);padding:20px 28px;color:#ffffff;">
              <div style="font-size:12px;letter-spacing:0.08em;text-transform:uppercase;opacity:0.85;">
                Internship Portal Automation
              </div>
              <h2 style="margin:6px 0 0 0;font-size:20px;font-weight:700;color:#ffffff;">
                {escape(title)}
              </h2>
            </td>
          </tr>
          <tr>
            <td style="padding:24px 28px;">
              <span style="display:inline-block;padding:4px 12px;border-radius:999px;font-size:12px;
                           font-weight:600;background:{badge_color};color:#ffffff;margin-bottom:16px;">
                {escape(badge)}
              </span>
              {body_html}
            </td>
          </tr>
          <tr>
            <td style="background:#f8fafc;padding:16px 28px;border-top:1px solid #e2e8f0;
                       font-size:12px;color:#64748b;">
              {escape(footer_note)}
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def render_upcoming_deadline_email(
    *,
    student_name: str,
    company_name: str,
    internship_role: str,
    deadline_date: str,
    days_remaining: int,
    deadline_label: str = "Internship Start / Onboarding Deadline",
) -> RenderedEmail:
    """Build reminder email for an upcoming internship deadline or start date."""
    safe_student = student_name or "Student"
    safe_company = company_name or "your host organization"
    safe_role = internship_role or "Internship Program"

    if days_remaining <= 0:
        timing_phrase = f"today ({deadline_date})"
    elif days_remaining == 1:
        timing_phrase = f"tomorrow ({deadline_date})"
    else:
        timing_phrase = f"in {days_remaining} days ({deadline_date})"

    subject = f"[Internship Reminder] {deadline_label} — {safe_company} ({deadline_date})"
    text_body = (
        f"Dear {safe_student},\n\n"
        f"This is an automated reminder that your {deadline_label.lower()} with "
        f"{safe_company} ({safe_role}) is scheduled {timing_phrase}.\n\n"
        f"Summary:\n"
        f"- Organization : {safe_company}\n"
        f"- Role / Domain: {safe_role}\n"
        f"- Target Date  : {deadline_date}\n\n"
        f"Please ensure all required onboarding documents and portal submissions are complete.\n\n"
        f"Regards,\nInternship Portal Automation"
    )
    body_html = f"""
      <p style="margin:0 0 12px 0;font-size:15px;">Dear <strong>{escape(safe_student)}</strong>,</p>
      <p style="margin:0 0 16px 0;font-size:14px;line-height:1.6;">
        This is a friendly reminder that your <strong>{escape(deadline_label)}</strong> with
        <strong>{escape(safe_company)}</strong> is coming up <strong>{escape(timing_phrase)}</strong>.
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="8"
             style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;font-size:14px;margin-bottom:16px;">
        <tr><td style="color:#475569;width:40%;">Organization</td><td><strong>{escape(safe_company)}</strong></td></tr>
        <tr><td style="color:#475569;">Role / Domain</td><td>{escape(safe_role)}</td></tr>
        <tr><td style="color:#475569;">Target Date</td><td><strong>{escape(deadline_date)}</strong></td></tr>
      </table>
      <p style="margin:0;font-size:14px;line-height:1.6;color:#334155;">
        Please review your offer details and make sure any required portal documentation is finalized on time.
      </p>
    """
    html_body = _wrap_html(
        title="Upcoming Internship Deadline Reminder",
        badge=f"{days_remaining} Day(s) Remaining" if days_remaining > 0 else "Due Today",
        badge_color="#0d9488",
        body_html=body_html,
        footer_note="Automated reminder generated by the Internship Portal Automation Module.",
    )
    return RenderedEmail(subject=subject, text_body=text_body, html_body=html_body)


def render_completion_reminder_email(
    *,
    student_name: str,
    company_name: str,
    internship_role: str,
    end_date: str,
    days_remaining: int,
) -> RenderedEmail:
    """Build reminder email for an approaching internship completion date."""
    safe_student = student_name or "Student"
    safe_company = company_name or "your host organization"
    safe_role = internship_role or "Internship Program"

    if days_remaining <= 0:
        timing_phrase = f"today ({end_date})"
        badge_text = "Completing Today"
    elif days_remaining == 1:
        timing_phrase = f"tomorrow ({end_date})"
        badge_text = "1 Day Until Completion"
    else:
        timing_phrase = f"in {days_remaining} days ({end_date})"
        badge_text = f"{days_remaining} Days Until Completion"

    subject = f"[Completion Reminder] Internship at {safe_company} ends on {end_date}"
    text_body = (
        f"Dear {safe_student},\n\n"
        f"Your internship with {safe_company} ({safe_role}) is scheduled to conclude {timing_phrase}.\n\n"
        f"Next Steps:\n"
        f"1. Finalize your internship deliverables and mentor sign-off.\n"
        f"2. Ensure your internship record is approved on the Internship Portal.\n"
        f"3. Once confirmed, your verifiable PDF certificate will be available for download.\n\n"
        f"Regards,\nInternship Portal Automation"
    )
    body_html = f"""
      <p style="margin:0 0 12px 0;font-size:15px;">Dear <strong>{escape(safe_student)}</strong>,</p>
      <p style="margin:0 0 16px 0;font-size:14px;line-height:1.6;">
        Your internship at <strong>{escape(safe_company)}</strong> ({escape(safe_role)}) is scheduled to
        conclude <strong>{escape(timing_phrase)}</strong>.
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="8"
             style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;font-size:14px;margin-bottom:16px;">
        <tr><td style="color:#475569;width:40%;">Organization</td><td><strong>{escape(safe_company)}</strong></td></tr>
        <tr><td style="color:#475569;">Role / Domain</td><td>{escape(safe_role)}</td></tr>
        <tr><td style="color:#475569;">Completion Date</td><td><strong>{escape(end_date)}</strong></td></tr>
      </table>
      <p style="margin:0;font-size:14px;line-height:1.6;color:#334155;">
        Please complete your final evaluations and ensure your portal approval status is up to date
        so your official internship certificate can be issued promptly.
      </p>
    """
    html_body = _wrap_html(
        title="Internship Completion Date Reminder",
        badge=badge_text,
        badge_color="#d97706",
        body_html=body_html,
        footer_note="Automated completion reminder generated by the Internship Portal Automation Module.",
    )
    return RenderedEmail(subject=subject, text_body=text_body, html_body=html_body)


def render_completion_notification_email(
    *,
    student_name: str,
    company_name: str,
    internship_role: str,
    start_date: str,
    end_date: str,
    certificate_id: str | None = None,
    verification_url: str | None = None,
) -> RenderedEmail:
    """Build congratulations & completion notification email (optionally with certificate info)."""
    safe_student = student_name or "Student"
    safe_company = company_name or "your host organization"
    safe_role = internship_role or "Internship Program"

    subject = f"[Internship Completed] Congratulations, {safe_student} — {safe_company}"
    cert_lines = ""
    cert_html = ""
    if certificate_id:
        cert_lines = (
            f"\nCertificate Details:\n"
            f"- Certificate ID   : {certificate_id}\n"
            + (f"- Verification URL : {verification_url}\n" if verification_url else "")
        )
        verify_row = (
            f'<tr><td style="color:#475569;">Verification Link</td>'
            f'<td><a href="{escape(verification_url)}" style="color:#0d9488;">{escape(verification_url)}</a></td></tr>'
            if verification_url
            else ""
        )
        cert_html = f"""
        <table role="presentation" width="100%" cellspacing="0" cellpadding="8"
               style="background:#ecfdf5;border:1px solid #a7f3d0;border-radius:8px;font-size:14px;margin-top:14px;">
          <tr><td style="color:#065f46;width:40%;">Certificate ID</td><td><strong>{escape(certificate_id)}</strong></td></tr>
          {verify_row}
        </table>
        """

    text_body = (
        f"Dear {safe_student},\n\n"
        f"Congratulations on completing your internship at {safe_company}!\n\n"
        f"Internship Summary:\n"
        f"- Organization : {safe_company}\n"
        f"- Role / Domain: {safe_role}\n"
        f"- Duration     : {start_date} to {end_date}\n"
        f"{cert_lines}\n"
        f"Best wishes for your future career!\n\n"
        f"Regards,\nInternship Portal Administration"
    )
    body_html = f"""
      <p style="margin:0 0 12px 0;font-size:15px;">Dear <strong>{escape(safe_student)}</strong>,</p>
      <p style="margin:0 0 16px 0;font-size:14px;line-height:1.6;">
        Congratulations on successfully completing your internship with
        <strong>{escape(safe_company)}</strong>!
      </p>
      <table role="presentation" width="100%" cellspacing="0" cellpadding="8"
             style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;font-size:14px;">
        <tr><td style="color:#475569;width:40%;">Organization</td><td><strong>{escape(safe_company)}</strong></td></tr>
        <tr><td style="color:#475569;">Role / Domain</td><td>{escape(safe_role)}</td></tr>
        <tr><td style="color:#475569;">Duration</td><td>{escape(start_date)} to {escape(end_date)}</td></tr>
      </table>
      {cert_html}
    """
    html_body = _wrap_html(
        title="Internship Completion Notification",
        badge="Completed",
        badge_color="#16a34a",
        body_html=body_html,
        footer_note="Official completion notification from the Internship Portal.",
    )
    return RenderedEmail(subject=subject, text_body=text_body, html_body=html_body)


def render_important_alert_email(
    *,
    recipient_name: str,
    alert_title: str,
    alert_message: str,
    severity: str = "Important",
    details: dict[str, str] | None = None,
) -> RenderedEmail:
    """Build an alert email for important internship-related events."""
    safe_name = recipient_name or "Student"
    severity_clean = (severity or "Important").strip().title()
    badge_color = {
        "Critical": "#dc2626",
        "High": "#dc2626",
        "Warning": "#d97706",
        "Important": "#0f766e",
        "Info": "#2563eb",
    }.get(severity_clean, "#0f766e")

    subject = f"[Internship Alert - {severity_clean}] {alert_title}"
    detail_lines = ""
    detail_rows = ""
    if details:
        detail_lines = "\nDetails:\n" + "\n".join(f"- {k}: {v}" for k, v in details.items()) + "\n"
        rows_html = "".join(
            f'<tr><td style="color:#475569;width:40%;">{escape(str(k))}</td>'
            f'<td>{escape(str(v))}</td></tr>'
            for k, v in details.items()
        )
        detail_rows = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="8" '
            'style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;'
            f'font-size:14px;margin-top:14px;">{rows_html}</table>'
        )

    text_body = (
        f"Dear {safe_name},\n\n"
        f"{alert_title}\n\n"
        f"{alert_message}\n"
        f"{detail_lines}\n"
        f"Regards,\nInternship Portal Automation"
    )
    body_html = f"""
      <p style="margin:0 0 12px 0;font-size:15px;">Dear <strong>{escape(safe_name)}</strong>,</p>
      <h3 style="margin:0 0 10px 0;font-size:16px;color:#0f172a;">{escape(alert_title)}</h3>
      <p style="margin:0;font-size:14px;line-height:1.6;color:#334155;">{escape(alert_message)}</p>
      {detail_rows}
    """
    html_body = _wrap_html(
        title="Important Internship Alert",
        badge=severity_clean,
        badge_color=badge_color,
        body_html=body_html,
        footer_note="Automated alert issued by the Internship Portal Automation Module.",
    )
    return RenderedEmail(subject=subject, text_body=text_body, html_body=html_body)
