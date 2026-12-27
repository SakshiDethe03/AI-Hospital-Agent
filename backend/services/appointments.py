from datetime import datetime, timezone, timedelta, date

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database.models import Appointment, Doctor, Slot

IST = timezone(timedelta(hours=5, minutes=30), name="IST")

TIME_WINDOWS: dict[str, tuple[int, int]] = {
    "morning": (6, 12),    # 06:00 - 11:59 IST (matches seeded 10:00 AM IST)
    "afternoon": (12, 17), # 12:00 - 16:59 IST (matches seeded 2:30 PM IST)
    "evening": (17, 22),   # 17:00 - 21:59 IST (matches seeded 6:00 PM IST)
}

class BookingError(ValueError):
    pass


def list_doctors(db: Session, specialty: str | None = None) -> list[dict]:
    stmt = select(Doctor).order_by(Doctor.specialty, Doctor.name)
    if specialty and specialty.strip():
        stmt = stmt.where(func.lower(Doctor.specialty) == specialty.strip().lower())
    doctors = db.scalars(stmt).all()
    return [
        {"id": doc.id, "name": doc.name, "specialty": doc.specialty}
        for doc in doctors
    ]


def available_slots(
    db: Session,
    specialty: str,
    doctor_name: str | None = None,
    target_date: str | None = None,
    time_window: str | None = None,
) -> list[dict]:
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
    )

    if doctor_name and doctor_name.strip():
        # ilike = case-insensitive partial match ("Meera" matches "Dr. Meera Rao")
        stmt = stmt.where(Doctor.name.ilike(f"%{doctor_name.strip()}%"))

    if target_date and target_date.strip():
        try:
            day = date.fromisoformat(target_date.strip())
        except ValueError as exc:
            raise BookingError("Invalid date format. Use YYYY-MM-DD.") from exc
        day_start = datetime(day.year, day.month, day.day, tzinfo=IST)
        day_end = day_start + timedelta(days=1)
        stmt = stmt.where(
            Slot.starts_at >= day_start.astimezone(timezone.utc),
            Slot.starts_at < day_end.astimezone(timezone.utc),
        )

    window_bounds = None
    if time_window and time_window.strip():
        key = time_window.strip().lower()
        if key not in TIME_WINDOWS:
            raise BookingError("time_window must be morning, afternoon, or evening.")
        window_bounds = TIME_WINDOWS[key]

    rows = db.execute(stmt.order_by(Slot.starts_at)).mappings().all()

    results = []
    for row in rows:
        starts_at: datetime = row["starts_at"].astimezone(IST)
        if window_bounds is not None:
            start_hour, end_hour = window_bounds
            if not (start_hour <= starts_at.hour < end_hour):
                continue
        results.append(
            {
                "id": row["id"],
                "starts_at": row["starts_at"].astimezone(timezone.utc).isoformat(),
                "doctor": row["doctor"],
                "specialty": row["specialty"],
            }
        )
    return results


def suggest_alternatives(
    db: Session,
    specialty: str,
    doctor_name: str | None = None,
    target_date: str | None = None,
    time_window: str | None = None,
    limit: int = 5,
) -> dict:
    exact = available_slots(db, specialty, doctor_name, target_date, time_window)
    if exact:
        return {"exact_matches": exact[:limit], "alternatives": [], "reason": ""}

    # 1. Same date & time window, any doctor in the same specialty
    if doctor_name:
        other_doctors = available_slots(db, specialty, None, target_date, time_window)
        if other_doctors:
            return {
                "exact_matches": [],
                "alternatives": other_doctors[:limit],
                "reason": f"{doctor_name} has no matching slot; showing other {specialty} doctors.",
            }

    # 2. Same date, any time window in the same specialty
    if target_date:
        same_day = available_slots(db, specialty, None, target_date, None)
        if same_day:
            return {
                "exact_matches": [],
                "alternatives": same_day[:limit],
                "reason": f"No {time_window or 'matching'} slot on {target_date}; showing other times that day.",
            }

    # 3. Any upcoming open slot in the same specialty
    upcoming = available_slots(db, specialty)
    return {
        "exact_matches": [],
        "alternatives": upcoming[:limit],
        "reason": f"No exact match found; showing next available {specialty} slots.",
    }


def list_patient_appointments(
    db: Session,
    patient_name: str | None = None,
    patient_email: str | None = None,
    status: str | None = "booked",
) -> list[dict]:
    name = (patient_name or "").strip()
    email = (patient_email or "").strip()
    if not name and not email:
        raise BookingError("Provide patient name or email to look up appointments.")

    stmt = (
        select(
            Appointment.id,
            Appointment.slot_id,
            Appointment.patient_name,
            Appointment.patient_email,
            Appointment.status,
            Slot.starts_at,
            Doctor.name.label("doctor"),
            Doctor.specialty,
        )
        .join(Slot, Slot.id == Appointment.slot_id)
        .join(Doctor, Doctor.id == Slot.doctor_id)
    )
    if name:
        stmt = stmt.where(Appointment.patient_name.ilike(f"%{name}%"))
    if email:
        stmt = stmt.where(func.lower(Appointment.patient_email) == email.lower())
    if status:
        stmt = stmt.where(Appointment.status == status)

    rows = db.execute(stmt.order_by(Slot.starts_at)).mappings().all()
    return [
        {
            "id": row["id"],
            "slot_id": row["slot_id"],
            "patient_name": row["patient_name"],
            "patient_email": row["patient_email"],
            "status": row["status"],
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