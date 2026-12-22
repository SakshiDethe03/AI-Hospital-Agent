from contextlib import closing
from datetime import datetime, timezone

from backend.database.connection import connect


class BookingError(ValueError):
    pass


def available_slots(specialty: str, path: str | None = None) -> list[dict]:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with closing(connect(path)) as db:
        rows = db.execute("""
            SELECT s.id, s.starts_at, d.name AS doctor, d.specialty
            FROM slots s JOIN doctors d ON d.id = s.doctor_id
            WHERE lower(d.specialty) = lower(?) AND s.starts_at > ?
            AND NOT EXISTS (SELECT 1 FROM appointments a
                WHERE a.slot_id = s.id AND a.status = 'booked')
            ORDER BY s.starts_at
        """, (specialty.strip(), now)).fetchall()
        return [dict(row) for row in rows]


def book(slot_id: int, patient_name: str, confirmed: bool, path: str | None = None) -> dict:
    if not confirmed:
        raise BookingError("Explicit confirmation is required.")
    name = patient_name.strip()
    if not name:
        raise BookingError("Patient name is required.")
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        slot = db.execute("SELECT starts_at FROM slots WHERE id = ?", (slot_id,)).fetchone()
        if slot is None:
            raise BookingError("Slot not found.")
        if datetime.fromisoformat(slot["starts_at"]) <= datetime.now(timezone.utc):
            raise BookingError("Slot is in the past.")
        if db.execute("SELECT 1 FROM appointments WHERE slot_id = ? AND status = 'booked'", (slot_id,)).fetchone():
            raise BookingError("Slot is already booked.")
        cursor = db.execute("INSERT INTO appointments(slot_id, patient_name) VALUES (?, ?)", (slot_id, name))
        return {"id": cursor.lastrowid, "slot_id": slot_id, "patient_name": name, "status": "booked"}


def cancel(appointment_id: int, confirmed: bool, path: str | None = None) -> dict:
    if not confirmed:
        raise BookingError("Explicit confirmation is required.")
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        cursor = db.execute("UPDATE appointments SET status = 'cancelled' WHERE id = ? AND status = 'booked'", (appointment_id,))
        if not cursor.rowcount:
            raise BookingError("Active appointment not found.")
        return {"id": appointment_id, "status": "cancelled"}


def reschedule(appointment_id: int, slot_id: int, confirmed: bool, path: str | None = None) -> dict:
    if not confirmed:
        raise BookingError("Explicit confirmation is required.")
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        appointment = db.execute("SELECT id FROM appointments WHERE id = ? AND status = 'booked'", (appointment_id,)).fetchone()
        slot = db.execute("SELECT starts_at FROM slots WHERE id = ?", (slot_id,)).fetchone()
        if not appointment or not slot:
            raise BookingError("Appointment or slot not found.")
        if datetime.fromisoformat(slot["starts_at"]) <= datetime.now(timezone.utc):
            raise BookingError("Slot is in the past.")
        if db.execute("SELECT 1 FROM appointments WHERE slot_id = ? AND status = 'booked'", (slot_id,)).fetchone():
            raise BookingError("Slot is already booked.")
        db.execute("UPDATE appointments SET slot_id = ? WHERE id = ?", (slot_id, appointment_id))
        return {"id": appointment_id, "slot_id": slot_id, "status": "booked"}
