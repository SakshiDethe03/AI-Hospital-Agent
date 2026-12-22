from contextlib import closing
from datetime import datetime, timedelta, timezone

from backend.database.connection import connect, initialize


def seed(path: str | None = None) -> None:
    initialize(path)
    with closing(connect(path)) as db, db:
        db.executemany("INSERT OR IGNORE INTO doctors VALUES (?, ?, ?)", [
            (1, "Dr. Meera Rao", "Dermatology"),
            (2, "Dr. Arjun Shah", "Dermatology"),
            (3, "Dr. Maya Sen", "Pediatrics"),
        ])
        day = (datetime.now(timezone.utc) + timedelta(days=1)).replace(hour=16, minute=0, second=0, microsecond=0)
        for doctor in range(1, 4):
            for offset in range(3):
                start = (day + timedelta(days=offset)).isoformat(timespec="seconds")
                db.execute("INSERT OR IGNORE INTO slots(doctor_id, starts_at) VALUES (?, ?)", (doctor, start))


if __name__ == "__main__":
    seed()
    print("Demo doctors and slots added.")
