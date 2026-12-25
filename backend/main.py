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


def perform(operation, *args):
    try:
        return operation(*args)
    except appointments.BookingError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/")
def home():
    return {"message": "AI Hospital Appointment Agent API"}


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "healthy", "database": "connected"}


@app.get("/slots")
def slots(specialty: str, db: Session = Depends(get_db)):
    return appointments.available_slots(db, specialty)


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