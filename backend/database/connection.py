import os
import sqlite3
from pathlib import Path


def connect(path: str | None = None) -> sqlite3.Connection:
    location = path or os.environ.get("HOSPITAL_DB_PATH", "hospital.db")
    if location != ":memory:":
        Path(location).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(location, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize(path: str | None = None) -> None:
    connection = connect(path)
    try:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS doctors (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, specialty TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS slots (
                id INTEGER PRIMARY KEY, doctor_id INTEGER NOT NULL REFERENCES doctors(id),
                starts_at TEXT NOT NULL, UNIQUE(doctor_id, starts_at)
            );
            CREATE TABLE IF NOT EXISTS appointments (
                id INTEGER PRIMARY KEY, slot_id INTEGER NOT NULL REFERENCES slots(id),
                patient_name TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'booked'
            );
            CREATE UNIQUE INDEX IF NOT EXISTS one_booking_per_slot
                ON appointments(slot_id) WHERE status = 'booked';
        """)
    finally:
        connection.close()
