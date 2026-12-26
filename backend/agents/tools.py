from langchain_core.tools import tool

from backend.database.connection import SessionLocal
from backend.services import appointments


@tool
def list_doctors_tool(specialty: str | None = None) -> list[dict]:
    """List clinic doctors, optionally filtered by specialty (e.g. Dermatology)."""
    with SessionLocal() as db:
        return appointments.list_doctors(db, specialty=specialty)


@tool
def find_slots_tool(
    specialty: str,
    doctor_name: str | None = None,
    target_date: str | None = None,
    time_window: str | None = None,
    limit: int = 5,
) -> dict:
    """Find available appointment slots for a specialty and suggest alternatives if unavailable."""
    with SessionLocal() as db:
        try:
            return appointments.suggest_alternatives(
                db,
                specialty=specialty,
                doctor_name=doctor_name,
                target_date=target_date,
                time_window=time_window,
                limit=limit,
            )
        except appointments.BookingError as exc:
            return {"error": str(exc), "exact_matches": [], "alternatives": []}


@tool
def list_patient_appointments_tool(
    patient_name: str | None = None,
    patient_email: str | None = None,
    status: str | None = "booked",
) -> dict:
    """Look up a patient's appointments by patient name and/or email."""
    with SessionLocal() as db:
        try:
            rows = appointments.list_patient_appointments(
                db,
                patient_name=patient_name,
                patient_email=patient_email,
                status=status,
            )
            return {"appointments": rows}
        except appointments.BookingError as exc:
            return {"error": str(exc), "appointments": []}


@tool
def book_appointment_tool(
    slot_id: int,
    patient_name: str,
    confirmed: bool,
    patient_email: str = "",
) -> dict:
    """Book an appointment slot. Requires confirmed=True from the patient."""
    with SessionLocal() as db:
        try:
            return appointments.book(
                db,
                slot_id=slot_id,
                patient_name=patient_name,
                confirmed=confirmed,
                patient_email=patient_email,
            )
        except appointments.BookingError as exc:
            return {"error": str(exc)}


@tool
def cancel_appointment_tool(appointment_id: int, confirmed: bool) -> dict:
    """Cancel an active appointment. Requires confirmed=True from the patient."""
    with SessionLocal() as db:
        try:
            return appointments.cancel(
                db, appointment_id=appointment_id, confirmed=confirmed
            )
        except appointments.BookingError as exc:
            return {"error": str(exc)}


@tool
def reschedule_appointment_tool(
    appointment_id: int, slot_id: int, confirmed: bool
) -> dict:
    """Move an active appointment to a new slot. Requires confirmed=True from the patient."""
    with SessionLocal() as db:
        try:
            return appointments.reschedule(
                db,
                appointment_id=appointment_id,
                slot_id=slot_id,
                confirmed=confirmed,
            )
        except appointments.BookingError as exc:
            return {"error": str(exc)}


ALL_SCHEDULING_TOOLS = [
    list_doctors_tool,
    find_slots_tool,
    list_patient_appointments_tool,
    book_appointment_tool,
    cancel_appointment_tool,
    reschedule_appointment_tool,
]