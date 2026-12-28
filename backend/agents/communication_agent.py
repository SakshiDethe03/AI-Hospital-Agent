from pydantic import BaseModel

from backend.agents.scheduling_agent import SchedulingResult
from backend.database.connection import SessionLocal
from backend.services.notifications import (
    build_email_content,
    format_slot_time,
    get_appointment_details,
    record_and_send,
)


class CommunicationResult(BaseModel):
    reply: str
    notification: dict | None = None


def _format_slots(slots: list[dict]) -> str:
    lines = []
    for slot in slots:
        when = format_slot_time(slot["starts_at"])
        lines.append(
            f"- **Slot #{slot['id']}** — {slot['doctor']} ({slot['specialty']}) · {when}"
        )
    return "\n".join(lines)


def _format_appointments(appointments: list[dict]) -> str:
    lines = []
    for appt in appointments:
        when = format_slot_time(appt["starts_at"])
        lines.append(
            f"- **Appointment #{appt['id']}** — {appt['doctor']} ({appt['specialty']}) · {when} [{appt['status']}]"
        )
    return "\n".join(lines)


def _format_doctors(doctors: list[dict]) -> str:
    return "\n".join(f"- **{doc['name']}** — {doc['specialty']}" for doc in doctors)


def run_communication_agent(result: SchedulingResult) -> CommunicationResult:
    # 1. Blocked (medical diagnosis / out of scope)
    if result.status == "blocked":
        return CommunicationResult(reply=result.summary)

    # 2. Available slots / alternatives
    if result.status == "options_found":
        slot_lines = _format_slots(result.slots)
        return CommunicationResult(
            reply=(
                f"{result.summary}\n\n"
                f"{slot_lines}\n\n"
                "Reply with the **slot number** and your **full name** (plus email if you'd like reminders)."
            )
        )

    # 3. Needs more information (may include patient's existing appointments to choose from)
    if result.status == "needs_info":
        if result.appointments:
            return CommunicationResult(
                reply=f"{result.summary}\n\n{_format_appointments(result.appointments)}"
            )
        return CommunicationResult(reply=result.summary)

    # 4. Explicit confirmation gate (human-in-the-loop)
    if result.status == "needs_confirmation":
        return CommunicationResult(
            reply=(
                f"{result.summary}\n\n"
                "Please reply **Yes, confirm** to proceed, or tell me what you'd like to change."
            )
        )

    # 5. Informational lists (doctors / patient appointments)
    if result.status == "info":
        if result.doctors:
            return CommunicationResult(
                reply=f"Here are our available doctors:\n\n{_format_doctors(result.doctors)}"
            )
        if result.appointments:
            return CommunicationResult(
                reply=f"Here are your active appointments:\n\n{_format_appointments(result.appointments)}"
            )
        return CommunicationResult(reply=result.summary)

    # 6. Write actions: fetch real details from Postgres, log/send confirmation email!
    if result.status in ("booked", "cancelled", "rescheduled") and result.action_result:
        appt_id = result.action_result["id"]
        with SessionLocal() as db:
            details = get_appointment_details(db, appt_id)
            if details is None:
                return CommunicationResult(reply=result.summary)

            when = format_slot_time(details["starts_at"])
            titles = {
                "booked": ("confirmation", "Appointment Confirmed"),
                "rescheduled": ("reschedule", "Appointment Rescheduled"),
                "cancelled": ("cancellation", "Appointment Cancelled"),
            }
            reminder_type, title = titles[result.status]

            subject, email_body, html_body = build_email_content(
                reminder_type=reminder_type,
                details=details,
            )

            notification = record_and_send(
                db=db,
                appointment_id=details["id"],
                reminder_type=reminder_type,
                subject=subject,
                message=email_body,
                recipient_email=details["patient_email"],
                html_message=html_body,
                extra_data={
                    "patient_name": details["patient_name"],
                    "appointment_id": details["id"],
                    "reminder_type": reminder_type,
                    "doctor": details["doctor"],
                    "specialty": details["specialty"],
                    "date_time": when,
                },
            )

        note = (
            f"A {reminder_type} email has been sent to {details['patient_email']}."
            if notification["status"] == "sent"
            else f"Confirmation logged (#{notification['id']})."
        )
        reply = (
            f"**{title}!**\n\n"
            f"- **Appointment ID:** #{details['id']}\n"
            f"- **Patient:** {details['patient_name']}\n"
            f"- **Doctor:** {details['doctor']} ({details['specialty']})\n"
            f"- **Date & Time:** {when}\n\n"
            f"{note}"
        )
        return CommunicationResult(reply=reply, notification=notification)

    # 7. Errors
    return CommunicationResult(reply=f"Sorry, I couldn't complete that: {result.summary}")