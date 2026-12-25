from datetime import datetime, timezone

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database.models import Appointment, Doctor, Slot


class BookingError(ValueError):
    pass


def available_slots(db: Session, specialty: str) -> list[dict]:
    now = datetime.now(timezone.utc)
    already_booked = exists().where(
        Appointment.slot_id == Slot.id,
        Appointment.status == "booked",
    )

    stmt = (
        select(
            Slot.id,
            Slot.starts_at,
            Doctor.name.label("doctor"),
            Doctor.specialty,
        )
        .join(Doctor, Doctor.id == Slot.doctor_id)
        .where(
            func.lower(Doctor.specialty) == specialty.strip().lower(),
            Slot.starts_at > now,
            ~already_booked,
        )
        .order_by(Slot.starts_at)
    )

    rows = db.execute(stmt).mappings().all()
    return [
        {
            "id": row["id"],
            "starts_at": row["starts_at"].isoformat(),
            "doctor": row["doctor"],
            "specialty": row["specialty"],
        }
        for row in rows
    ]


def book(
    db: Session,
    slot_id: int,
    patient_name: str,
    confirmed: bool,
    patient_email: str = "",
) -> dict:
    if not confirmed:
        raise BookingError("Explicit confirmation is required.")

    name = patient_name.strip()
    if not name:
        raise BookingError("Patient name is required.")

    slot = db.scalar(select(Slot).where(Slot.id == slot_id).with_for_update())
    if slot is None:
        raise BookingError("Slot not found.")
    if slot.starts_at <= datetime.now(timezone.utc):
        raise BookingError("Slot is in the past.")

    existing = db.scalar(
        select(Appointment.id).where(
            Appointment.slot_id == slot_id,
            Appointment.status == "booked",
        )
    )
    if existing is not None:
        raise BookingError("Slot is already booked.")

    appointment = Appointment(
        slot_id=slot_id,
        patient_name=name,
        patient_email=patient_email.strip(),
        status="booked",
    )
    db.add(appointment)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise BookingError("Slot is already booked.") from exc

    db.refresh(appointment)
    return {
        "id": appointment.id,
        "slot_id": appointment.slot_id,
        "patient_name": appointment.patient_name,
        "patient_email": appointment.patient_email,
        "status": appointment.status,
    }


def cancel(db: Session, appointment_id: int, confirmed: bool) -> dict:
    if not confirmed:
        raise BookingError("Explicit confirmation is required.")

    appointment = db.scalar(
        select(Appointment)
        .where(
            Appointment.id == appointment_id,
            Appointment.status == "booked",
        )
        .with_for_update()
    )
    if appointment is None:
        raise BookingError("Active appointment not found.")

    appointment.status = "cancelled"
    db.commit()
    return {"id": appointment.id, "status": appointment.status}


def reschedule(
    db: Session, appointment_id: int, slot_id: int, confirmed: bool
) -> dict:
    if not confirmed:
        raise BookingError("Explicit confirmation is required.")

    appointment = db.scalar(
        select(Appointment)
        .where(
            Appointment.id == appointment_id,
            Appointment.status == "booked",
        )
        .with_for_update()
    )
    if appointment is None:
        raise BookingError("Active appointment not found.")

    if appointment.slot_id == slot_id:
        raise BookingError("Appointment is already booked for this slot.")

    slot = db.scalar(select(Slot).where(Slot.id == slot_id).with_for_update())
    if slot is None:
        raise BookingError("Slot not found.")
    if slot.starts_at <= datetime.now(timezone.utc):
        raise BookingError("Slot is in the past.")

    existing = db.scalar(
        select(Appointment.id).where(
            Appointment.slot_id == slot_id,
            Appointment.status == "booked",
        )
    )
    if existing is not None:
        raise BookingError("Slot is already booked.")

    appointment.slot_id = slot_id
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise BookingError("Slot is already booked.") from exc

    return {
        "id": appointment.id,
        "slot_id": appointment.slot_id,
        "status": appointment.status,
    }