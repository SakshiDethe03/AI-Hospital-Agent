import html
import json
import logging
import smtplib

logger = logging.getLogger(__name__)
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import parseaddr

import httpx

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.models import Appointment, Doctor, Reminder, Slot

# India has no Daylight Saving Time, so a fixed UTC+05:30 offset works everywhere (incl. Windows)
IST = timezone(timedelta(hours=5, minutes=30), name="IST")

_EMAIL_META = {
    "confirmation": {
        "title": "Appointment Confirmed",
        "badge": "Confirmed",
        "badge_bg": "#dcfce7",
        "badge_color": "#166534",
        "intro": "Your clinic appointment has been scheduled. Please keep these details for your visit.",
        "note": "Please arrive 10 minutes before your scheduled time and carry a valid ID or previous prescriptions if relevant.",
    },
    "reschedule": {
        "title": "Appointment Rescheduled",
        "badge": "Rescheduled",
        "badge_bg": "#e0f2fe",
        "badge_color": "#0369a1",
        "intro": "Your clinic appointment has been moved to the new date and time below.",
        "note": "Please arrive 10 minutes before your updated time. Your previous slot has been released.",
    },
    "cancellation": {
        "title": "Appointment Cancelled",
        "badge": "Cancelled",
        "badge_bg": "#ffe4e6",
        "badge_color": "#9f1239",
        "intro": "As requested, your clinic appointment below has been cancelled.",
        "note": "Need to book a new visit? Just start a chat with the MedFlow Clinic assistant anytime.",
    },
    "reminder_24h": {
        "title": "Upcoming Appointment Reminder",
        "badge": "Reminder",
        "badge_bg": "#fef3c7",
        "badge_color": "#92400e",
        "intro": "This is a friendly reminder about your upcoming visit at MedFlow Clinic.",
        "note": "Please arrive 10 minutes early. If your plans have changed, let us know so we can reschedule your slot.",
    },
}


def format_slot_time(iso_or_dt: str | datetime) -> str:
    """Convert ISO timestamp or datetime into 'Mon, 28 Dec 2026 at 6:00 PM IST'."""
    dt = (
        datetime.fromisoformat(iso_or_dt)
        if isinstance(iso_or_dt, str)
        else iso_or_dt
    )
    dt_ist = dt.astimezone(IST)
    time_part = dt_ist.strftime("%I:%M %p").lstrip("0")
    return f"{dt_ist.strftime('%a, %d %b %Y')} at {time_part} IST"


def build_email_content(
    reminder_type: str,
    details: dict,
) -> tuple[str, str, str]:
    """Return (subject, plain_text_body, html_body) for a transactional clinic email."""
    meta = _EMAIL_META[reminder_type]
    when_ist = format_slot_time(details["starts_at"])
    patient_name = details["patient_name"]
    doctor_name = details["doctor"]
    specialty = details["specialty"]
    appointment_id = details["id"]

    subject = f"{meta['title']} - {doctor_name} | {when_ist}"

    text_body = (
        f"Hello {patient_name},\n\n"
        f"{meta['intro']}\n\n"
        f"Appointment Details\n"
        f"-------------------\n"
        f"Status         : {meta['badge']}\n"
        f"Appointment ID : #{appointment_id}\n"
        f"Patient        : {patient_name}\n"
        f"Doctor         : {doctor_name}\n"
        f"Department     : {specialty}\n"
        f"Date & Time    : {when_ist} (UTC+5:30)\n\n"
        f"{meta['note']}\n\n"
        f"Warm regards,\n"
        f"MedFlow Clinic — Appointment Desk\n\n"
        f"Note: This is an automated transactional message regarding your appointment."
    )

    safe_patient = html.escape(patient_name)
    safe_doctor = html.escape(doctor_name)
    safe_specialty = html.escape(specialty)
    safe_when = html.escape(when_ist)
    safe_title = html.escape(meta["title"])
    safe_badge = html.escape(meta["badge"])
    safe_intro = html.escape(meta["intro"])
    safe_note = html.escape(meta["note"])

    html_body = f"""<!DOCTYPE html>
<html lang="en">
  <body style="margin:0;padding:0;background-color:#f3f6f8;font-family:'Segoe UI',Arial,sans-serif;color:#152232;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f3f6f8;padding:24px 12px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background-color:#ffffff;border:1px solid #dce5ed;border-radius:12px;overflow:hidden;">
            <tr>
              <td style="background-color:#0f766e;padding:20px 24px;">
                <p style="margin:0;font-size:18px;font-weight:700;color:#ffffff;letter-spacing:-0.01em;">MedFlow Clinic</p>
                <p style="margin:4px 0 0;font-size:12px;color:#ccfbf1;">Patient Appointment &amp; Follow-Up Desk</p>
              </td>
            </tr>
            <tr>
              <td style="padding:24px;">
                <span style="display:inline-block;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:600;background-color:{meta['badge_bg']};color:{meta['badge_color']};">{safe_badge}</span>
                <h2 style="margin:12px 0 8px;font-size:20px;color:#0f1e2e;">{safe_title}</h2>
                <p style="margin:0 0 18px;font-size:14px;line-height:1.5;color:#475569;">
                  Hello <strong>{safe_patient}</strong>,<br />
                  {safe_intro}
                </p>

                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background-color:#f7fafc;border:1px solid #e2e8f0;border-radius:8px;margin-bottom:18px;">
                  <tr>
                    <td style="padding:10px 14px;font-size:13px;color:#64748b;border-bottom:1px solid #e2e8f0;width:40%;">Appointment ID</td>
                    <td style="padding:10px 14px;font-size:13px;font-weight:600;color:#0f1e2e;border-bottom:1px solid #e2e8f0;">#{appointment_id}</td>
                  </tr>
                  <tr>
                    <td style="padding:10px 14px;font-size:13px;color:#64748b;border-bottom:1px solid #e2e8f0;">Doctor</td>
                    <td style="padding:10px 14px;font-size:13px;font-weight:600;color:#0f1e2e;border-bottom:1px solid #e2e8f0;">{safe_doctor}</td>
                  </tr>
                  <tr>
                    <td style="padding:10px 14px;font-size:13px;color:#64748b;border-bottom:1px solid #e2e8f0;">Department</td>
                    <td style="padding:10px 14px;font-size:13px;font-weight:600;color:#0f1e2e;border-bottom:1px solid #e2e8f0;">{safe_specialty}</td>
                  </tr>
                  <tr>
                    <td style="padding:10px 14px;font-size:13px;color:#64748b;">Date &amp; Time</td>
                    <td style="padding:10px 14px;font-size:13px;font-weight:700;color:#0f766e;">{safe_when} <span style="font-weight:400;color:#64748b;">(UTC+5:30)</span></td>
                  </tr>
                </table>

                <p style="margin:0 0 18px;font-size:13px;line-height:1.5;color:#475569;">{safe_note}</p>
                <p style="margin:0;font-size:13px;color:#152232;">Warm regards,<br /><strong>MedFlow Clinic — Appointment Desk</strong></p>
              </td>
            </tr>
            <tr>
              <td style="background-color:#f8fafc;border-top:1px solid #e2e8f0;padding:14px 24px;font-size:11px;line-height:1.45;color:#64748b;">
                You are receiving this transactional message regarding your appointment at MedFlow Clinic. For medical emergencies, please contact local emergency services immediately.
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""

    return subject, text_body, html_body


def _send_via_smtp(
    to_email: str,
    subject: str,
    body: str,
    html_body: str | None = None,
) -> bool:
    """Send a multipart plain-text + HTML email via SMTP if configured."""
    if not (
        settings.smtp_host
        and settings.smtp_user
        and settings.smtp_password
        and to_email
    ):
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.email_from or settings.smtp_user
    msg["To"] = to_email
    msg["Reply-To"] = settings.smtp_user
    msg.set_content(body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
    return True


BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


def _send_via_brevo(
    to_email: str,
    subject: str,
    body: str,
    html_body: str | None = None,
) -> bool:
    """Send a transactional email via Brevo HTTPS API (works on Render Free Tier)."""
    raw_from = settings.email_from or settings.smtp_user
    sender_name, sender_email = parseaddr(raw_from)
    if not (settings.brevo_api_key and sender_email and to_email):
        return False

    payload: dict = {
        "sender": {"name": sender_name or "MedFlow Clinic", "email": sender_email},
        "to": [{"email": to_email}],
        "subject": subject,
        "textContent": body,
    }
    if html_body:
        payload["htmlContent"] = html_body

    headers = {
        "api-key": settings.brevo_api_key,
        "content-type": "application/json",
        "accept": "application/json",
    }
    response = httpx.post(BREVO_API_URL, json=payload, headers=headers, timeout=15.0)
    if response.is_error:
        print(
            f"[EMAIL ERROR] Brevo API {response.status_code}: {response.text}",
            flush=True,
        )
        logger.error("Brevo API error %s: %s", response.status_code, response.text)
    response.raise_for_status()
    return True


def _send_via_langflow(
    to_email: str,
    subject: str,
    body: str,
    html_body: str | None = None,
    extra_data: dict | None = None,
) -> bool:
    """Trigger a Langflow webhook or /api/v1/run/ workflow for email automation."""
    url = settings.langflow_webhook_url
    if not (url and to_email):
        return False

    event_data = {
        "patient_name": (extra_data or {}).get("patient_name", ""),
        "patient_email": to_email,
        "appointment_id": (extra_data or {}).get("appointment_id"),
        "reminder_type": (extra_data or {}).get("reminder_type", ""),
        "doctor": (extra_data or {}).get("doctor", ""),
        "specialty": (extra_data or {}).get("specialty", ""),
        "date_time": (extra_data or {}).get("date_time", ""),
        "subject": subject,
        "message": body,
        "html_message": html_body or "",
    }

    if "/api/v1/run/" in url:
        payload = {
            "input_value": json.dumps(event_data),
            "input_type": "chat",
            "output_type": "chat",
        }
    else:
        payload = event_data

    headers = {"content-type": "application/json", "accept": "application/json"}
    if settings.langflow_api_key:
        headers["x-api-key"] = settings.langflow_api_key

    response = httpx.post(
        url,
        json=payload,
        headers=headers,
        timeout=20.0,
        follow_redirects=True,
    )
    if response.is_error:
        print(
            f"[EMAIL ERROR] Langflow API {response.status_code}: {response.text}",
            flush=True,
        )
        logger.error("Langflow API error %s: %s", response.status_code, response.text)
    response.raise_for_status()
    return True


def record_and_send(
    db: Session,
    appointment_id: int,
    reminder_type: str,
    subject: str,
    message: str,
    recipient_email: str = "",
    html_message: str | None = None,
    extra_data: dict | None = None,
) -> dict:
    """Send email via Langflow (preferred), Brevo API, or SMTP; otherwise log in Postgres."""
    status = "logged"
    sent_at = None

    has_provider = bool(
        settings.langflow_webhook_url or settings.brevo_api_key or settings.smtp_host
    )
    if recipient_email and has_provider:
        try:
            if settings.langflow_webhook_url:
                sent = _send_via_langflow(
                    recipient_email,
                    subject,
                    message,
                    html_body=html_message,
                    extra_data=extra_data,
                )
            elif settings.brevo_api_key:
                sent = _send_via_brevo(
                    recipient_email, subject, message, html_body=html_message
                )
            else:
                sent = _send_via_smtp(
                    recipient_email, subject, message, html_body=html_message
                )
            if sent:
                status = "sent"
                sent_at = datetime.now(timezone.utc)
        except Exception:
            logger.exception(
                "Failed to send %s email for appointment_id=%s",
                reminder_type,
                appointment_id,
            )
            status = "failed"

    reminder = Reminder(
        appointment_id=appointment_id,
        reminder_type=reminder_type,
        recipient_email=recipient_email.strip(),
        message=message,
        status=status,
        sent_at=sent_at,
    )
    db.add(reminder)
    db.commit()
    db.refresh(reminder)

    return {
        "id": reminder.id,
        "appointment_id": reminder.appointment_id,
        "reminder_type": reminder.reminder_type,
        "recipient_email": reminder.recipient_email,
        "status": reminder.status,
        "message": reminder.message,
    }


def get_appointment_details(db: Session, appointment_id: int) -> dict | None:
    """Fetch appointment with doctor name and slot timestamp for messages."""
    stmt = (
        select(
            Appointment.id,
            Appointment.patient_name,
            Appointment.patient_email,
            Appointment.status,
            Slot.starts_at,
            Doctor.name.label("doctor"),
            Doctor.specialty,
        )
        .join(Slot, Slot.id == Appointment.slot_id)
        .join(Doctor, Doctor.id == Slot.doctor_id)
        .where(Appointment.id == appointment_id)
    )
    row = db.execute(stmt).mappings().first()
    if row is None:
        return None
    return {
        "id": row["id"],
        "patient_name": row["patient_name"],
        "patient_email": row["patient_email"],
        "status": row["status"],
        "starts_at": row["starts_at"].isoformat(),
        "doctor": row["doctor"],
        "specialty": row["specialty"],
    }


def send_due_reminders(db: Session, hours_ahead: int = 24) -> list[dict]:
    """Find upcoming booked visits within hours_ahead that have not received a reminder_24h yet."""
    now = datetime.now(timezone.utc)
    cutoff = now + timedelta(hours=hours_ahead)

    already_reminded = exists().where(
        Reminder.appointment_id == Appointment.id,
        Reminder.reminder_type == "reminder_24h",
    )

    stmt = (
        select(
            Appointment.id,
            Appointment.patient_name,
            Appointment.patient_email,
            Slot.starts_at,
            Doctor.name.label("doctor"),
            Doctor.specialty,
        )
        .join(Slot, Slot.id == Appointment.slot_id)
        .join(Doctor, Doctor.id == Slot.doctor_id)
        .where(
            Appointment.status == "booked",
            Slot.starts_at > now,
            Slot.starts_at <= cutoff,
            ~already_reminded,
        )
    )

    results = []
    for row in db.execute(stmt).mappings().all():
        details = {
            "id": row["id"],
            "patient_name": row["patient_name"],
            "doctor": row["doctor"],
            "specialty": row["specialty"],
            "starts_at": row["starts_at"],
        }
        subject, text_body, html_body = build_email_content("reminder_24h", details)
        results.append(
            record_and_send(
                db=db,
                appointment_id=row["id"],
                reminder_type="reminder_24h",
                subject=subject,
                message=text_body,
                recipient_email=row["patient_email"],
                html_message=html_body,
                extra_data={
                    "patient_name": row["patient_name"],
                    "appointment_id": row["id"],
                    "reminder_type": "reminder_24h",
                    "doctor": row["doctor"],
                    "specialty": row["specialty"],
                    "date_time": format_slot_time(row["starts_at"]),
                },
            )
        )
    return results