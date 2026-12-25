from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from backend.database.connection import SessionLocal, initialize
from backend.database.models import Doctor, Slot

DEMO_DOCTORS = [
    ("Dr. Meera Rao", "Dermatology"),
    ("Dr. Arjun Shah", "Dermatology"),
    ("Dr. Maya Sen", "Pediatrics"),
    ("Dr. Rohan Kulkarni", "General Medicine"),
]

SLOT_HOURS_UTC = (10, 14, 18)  # morning, afternoon, evening


def seed() -> None:
    initialize()
    base_day = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )

    with SessionLocal() as db:
        for name, specialty in DEMO_DOCTORS:
            doctor = db.scalar(
                select(Doctor).where(
                    Doctor.name == name,
                    Doctor.specialty == specialty,
                )
            )
            if doctor is None:
                doctor = Doctor(name=name, specialty=specialty)
                db.add(doctor)
                db.flush()  # assigns doctor.id now, before committing

            for offset in range(3):
                for hour in SLOT_HOURS_UTC:
                    starts_at = (base_day + timedelta(days=offset)).replace(hour=hour)
                    exists = db.scalar(
                        select(Slot).where(
                            Slot.doctor_id == doctor.id,
                            Slot.starts_at == starts_at,
                        )
                    )
                    if exists is None:
                        db.add(Slot(doctor_id=doctor.id, starts_at=starts_at))

        db.commit()


if __name__ == "__main__":
    seed()
    print("Demo doctors and slots added.")