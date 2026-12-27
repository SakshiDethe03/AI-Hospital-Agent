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

IST = timezone(timedelta(hours=5, minutes=30), name="IST")
# Realistic Indian clinic hours: 10:00 AM, 2:30 PM, 6:00 PM IST (stored as UTC in Postgres)
SLOT_TIMES_IST = ((10, 0), (14, 30), (18, 0))


def seed() -> None:
    initialize()
    base_day_ist = (datetime.now(IST) + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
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
                for hour, minute in SLOT_TIMES_IST:
                    starts_at_ist = (base_day_ist + timedelta(days=offset)).replace(
                        hour=hour, minute=minute
                    )
                    starts_at = starts_at_ist.astimezone(timezone.utc)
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