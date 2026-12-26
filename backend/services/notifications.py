import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.models import Appointment, Doctor, Reminder, Slot


def format_slot_time(iso_or_dt: str | datetime) -> str:
    """Convert ISO timestamp or datetime into 'Sun, 27 Dec 2026 at 6:00 PM UTC'."""
    dt = (
        datetime.fromisoformat(iso_or_dt)
        if isinstance(iso_or_dt, str)
        else iso_or_dt
    )
    dt = dt.astimezone(timezone.utc)
    time_part = dt.strftime("%I:%M %p").lstrip("0")
    return f"{dt.strftime('%a, %d %b %Y')} at {time_part} UTC"


def _send_via_smtp(to_email: str, subject: str, body: str) -> bool:
    """Send an email if SMTP settings are configured; return True if sent."""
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
    msg.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
    return True


def record_and_send(
    db: Session,
    appointment_id: int,
    reminder_type: str,
    subject: str,
    message: str,
    recipient_email: str = "",
) -> dict:
    """Send email via SMTP when configured, otherwise log cleanly in Postgres."""
    status = "logged"
    sent_at = None

    if recipient_email and settings.smtp_host:
        try:
            if _send_via_smtp(recipient_email, subject, message):
                status = "sent"
                sent_at = datetime.now(timezone.utc)
        except Exception:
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
        when = format_slot_time(row["starts_at"])
        subject = f"Appointment Reminder: {row['doctor']} ({when})"
        body = (
            f"Hello {row['patient_name']},\n\n"
            f"This is a friendly reminder for your upcoming {row['specialty']} appointment:\n"
            f"- Appointment ID: #{row['id']}\n"
            f"- Doctor: {row['doctor']}\n"
            f"- Date & Time: {when}\n\n"
            "If you need to reschedule or cancel, please reply to our clinic assistant."
        )
        results.append(
            record_and_send(
                db=db,
                appointment_id=row["id"],
                reminder_type="reminder_24h",
                subject=subject,
                message=body,
                recipient_email=row["patient_email"],
            )
        )
    return results