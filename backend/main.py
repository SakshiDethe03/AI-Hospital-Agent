from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.database.connection import get_db, initialize
from backend.services import appointments


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize()
    yield


app = FastAPI(title="AI Hospital Appointment Agent", version="0.1.0", lifespan=lifespan)


class BookingRequest(BaseModel):
    slot_id: int
    patient_name: str = Field(min_length=1, max_length=120)
    patient_email: str = Field(default="", max_length=255)
    confirmed: bool = False


class Confirmation(BaseModel):
    confirmed: bool = False


class RescheduleRequest(Confirmation):
    slot_id: int


def perform(operation, *args, error_status: int = 409):
    try:
        return operation(*args)
    except appointments.BookingError as exc:
        raise HTTPException(status_code=error_status, detail=str(exc)) from exc


@app.get("/")
def home():
    return {"message": "AI Hospital Appointment Agent API"}


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "healthy", "database": "connected"}


@app.get("/doctors")
def doctors(specialty: str | None = None, db: Session = Depends(get_db)):
    return appointments.list_doctors(db, specialty)


@app.get("/slots")
def slots(
    specialty: str,
    doctor_name: str | None = None,
    target_date: str | None = None,
    time_window: str | None = None,
    db: Session = Depends(get_db),
):
    return perform(
        appointments.available_slots,
        db,
        specialty,
        doctor_name,
        target_date,
        time_window,
        error_status=400,
    )


@app.get("/slots/alternatives")
def slot_alternatives(
    specialty: str,
    doctor_name: str | None = None,
    target_date: str | None = None,
    time_window: str | None = None,
    limit: int = 5,
    db: Session = Depends(get_db),
):
    return perform(
        appointments.suggest_alternatives,
        db,
        specialty,
        doctor_name,
        target_date,
        time_window,
        limit,
        error_status=400,
    )


@app.get("/appointments")
def list_appointments(
    patient_name: str | None = None,
    patient_email: str | None = None,
    status: str | None = "booked",
    db: Session = Depends(get_db),
):
    return perform(
        appointments.list_patient_appointments,
        db,
        patient_name,
        patient_email,
        status,
        error_status=400,
    )

@app.post("/appointments", status_code=201)
def create_appointment(request: BookingRequest, db: Session = Depends(get_db)):
    return perform(
        appointments.book,
        db,
        request.slot_id,
        request.patient_name,
        request.confirmed,
        request.patient_email,
    )


@app.post("/appointments/{appointment_id}/cancel")
def cancel_appointment(
    appointment_id: int, request: Confirmation, db: Session = Depends(get_db)
):
    return perform(appointments.cancel, db, appointment_id, request.confirmed)


@app.post("/appointments/{appointment_id}/reschedule")
def reschedule_appointment(
    appointment_id: int, request: RescheduleRequest, db: Session = Depends(get_db)
):
    return perform(
        appointments.reschedule, db, appointment_id, request.slot_id, request.confirmed
    )