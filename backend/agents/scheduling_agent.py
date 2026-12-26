from typing import Literal

from pydantic import BaseModel, Field

from backend.agents.request_agent import ParsedRequest
from backend.agents.tools import (
    book_appointment_tool,
    cancel_appointment_tool,
    find_slots_tool,
    list_doctors_tool,
    list_patient_appointments_tool,
    reschedule_appointment_tool,
)

SchedulingStatus = Literal[
    "options_found",
    "needs_info",
    "needs_confirmation",
    "booked",
    "cancelled",
    "rescheduled",
    "info",
    "error",
    "blocked",
]


class SchedulingResult(BaseModel):
    status: SchedulingStatus
    summary: str
    doctors: list[dict] = Field(default_factory=list)
    slots: list[dict] = Field(default_factory=list)
    appointments: list[dict] = Field(default_factory=list)
    action_result: dict | None = None
    needs_confirmation: bool = False
    missing_fields: list[str] = Field(default_factory=list)


def _search_slots(request: ParsedRequest) -> SchedulingResult:
    if not request.specialty:
        return SchedulingResult(
            status="needs_info",
            summary="Which specialty would you like to book (e.g. Dermatology, Pediatrics, or General Medicine)?",
            missing_fields=["specialty"],
        )

    result = find_slots_tool.invoke(
        {
            "specialty": request.specialty,
            "doctor_name": request.doctor_name,
            "target_date": request.target_date,
            "time_window": request.time_window,
        }
    )
    if "error" in result:
        return SchedulingResult(status="error", summary=result["error"])

    exact = result.get("exact_matches", [])
    alternatives = result.get("alternatives", [])

    if exact:
        return SchedulingResult(
            status="options_found",
            summary=f"Found {len(exact)} available {request.specialty} slot(s). Ask the patient to choose a slot ID.",
            slots=exact,
        )
    if alternatives:
        reason = result.get("reason", "No exact match found.")
        return SchedulingResult(
            status="options_found",
            summary=f"{reason} Present these alternatives and ask the patient to choose a slot ID.",
            slots=alternatives,
        )
    return SchedulingResult(
        status="info",
        summary=f"No open slots are currently available for {request.specialty}.",
    )


def _lookup_patient_appointments(request: ParsedRequest) -> SchedulingResult:
    if not request.patient_name and not request.patient_email:
        return SchedulingResult(
            status="needs_info",
            summary="Please share your full name or email so I can look up your appointments.",
            missing_fields=["patient_name or patient_email"],
        )

    result = list_patient_appointments_tool.invoke(
        {
            "patient_name": request.patient_name,
            "patient_email": request.patient_email,
        }
    )
    if "error" in result:
        return SchedulingResult(status="error", summary=result["error"])

    rows = result.get("appointments", [])
    if not rows:
        return SchedulingResult(
            status="info",
            summary="I couldn't find any active booked appointments matching those details.",
        )
    return SchedulingResult(
        status="info",
        summary=f"Found {len(rows)} active appointment(s).",
        appointments=rows,
    )


def run_scheduling_agent(request: ParsedRequest) -> SchedulingResult:
    if request.intent in ("medical_question", "out_of_scope"):
        return SchedulingResult(
            status="blocked",
            summary=request.guardrail_message
            or "I can only assist with hospital appointment scheduling.",
        )

    if request.intent == "list_doctors":
        doctors = list_doctors_tool.invoke({"specialty": request.specialty})
        if not doctors:
            return SchedulingResult(
                status="info",
                summary=f"No doctors found for specialty: {request.specialty}.",
            )
        return SchedulingResult(
            status="info",
            summary=f"Found {len(doctors)} doctor(s).",
            doctors=doctors,
        )

    if request.intent == "list_appointments":
        return _lookup_patient_appointments(request)

    if request.intent == "check_availability":
        return _search_slots(request)

    if request.intent == "book":
        if request.slot_id is None:
            return _search_slots(request)
        if not request.patient_name:
            return SchedulingResult(
                status="needs_info",
                summary=f"Great choice! To book slot #{request.slot_id}, please share the patient's full name (and email for reminders).",
                missing_fields=["patient_name"],
            )
        if not request.confirmed:
            email_note = f" ({request.patient_email})" if request.patient_email else ""
            return SchedulingResult(
                status="needs_confirmation",
                summary=(
                    f"Please confirm: book appointment slot #{request.slot_id} "
                    f"for {request.patient_name}{email_note}?"
                ),
                needs_confirmation=True,
            )

        res = book_appointment_tool.invoke(
            {
                "slot_id": request.slot_id,
                "patient_name": request.patient_name,
                "patient_email": request.patient_email or "",
                "confirmed": True,
            }
        )
        if "error" in res:
            return SchedulingResult(status="error", summary=res["error"])
        return SchedulingResult(
            status="booked",
            summary=f"Appointment #{res['id']} booked for {res['patient_name']} on slot #{res['slot_id']}.",
            action_result=res,
        )

    if request.intent == "cancel":
        if request.appointment_id is None:
            lookup = _lookup_patient_appointments(request)
            if lookup.appointments:
                return SchedulingResult(
                    status="needs_info",
                    summary="Which appointment ID would you like to cancel?",
                    appointments=lookup.appointments,
                    missing_fields=["appointment_id"],
                )
            return SchedulingResult(
                status="needs_info",
                summary="Please provide your appointment ID (or your name/email so I can find it).",
                missing_fields=["appointment_id"],
            )
        if not request.confirmed:
            return SchedulingResult(
                status="needs_confirmation",
                summary=f"Please confirm: cancel appointment #{request.appointment_id}?",
                needs_confirmation=True,
            )

        res = cancel_appointment_tool.invoke(
            {"appointment_id": request.appointment_id, "confirmed": True}
        )
        if "error" in res:
            return SchedulingResult(status="error", summary=res["error"])
        return SchedulingResult(
            status="cancelled",
            summary=f"Appointment #{res['id']} has been cancelled.",
            action_result=res,
        )

    if request.intent == "reschedule":
        if request.appointment_id is None:
            lookup = _lookup_patient_appointments(request)
            if lookup.appointments:
                return SchedulingResult(
                    status="needs_info",
                    summary="Which appointment ID would you like to reschedule?",
                    appointments=lookup.appointments,
                    missing_fields=["appointment_id"],
                )
            return SchedulingResult(
                status="needs_info",
                summary="Please provide the appointment ID you'd like to reschedule (or your name/email).",
                missing_fields=["appointment_id"],
            )
        if request.slot_id is None:
            if request.specialty:
                return _search_slots(request)
            return SchedulingResult(
                status="needs_info",
                summary="Which specialty/date or new slot ID would you like to move the appointment to?",
                missing_fields=["slot_id"],
            )
        if not request.confirmed:
            return SchedulingResult(
                status="needs_confirmation",
                summary=(
                    f"Please confirm: reschedule appointment #{request.appointment_id} "
                    f"to slot #{request.slot_id}?"
                ),
                needs_confirmation=True,
            )

        res = reschedule_appointment_tool.invoke(
            {
                "appointment_id": request.appointment_id,
                "slot_id": request.slot_id,
                "confirmed": True,
            }
        )
        if "error" in res:
            return SchedulingResult(status="error", summary=res["error"])
        return SchedulingResult(
            status="rescheduled",
            summary=f"Appointment #{res['id']} moved to slot #{res['slot_id']}.",
            action_result=res,
        )

    return SchedulingResult(
        status="error", summary=f"Unsupported intent: {request.intent}"
    )