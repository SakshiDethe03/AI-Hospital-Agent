from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from backend.database.connection import initialize
from backend.services import appointments


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize()
    yield


app = FastAPI(title="AI Hospital Appointment Agent", version="0.1.0", lifespan=lifespan)


class BookingRequest(BaseModel):
    slot_id: int
    patient_name: str = Field(min_length=1, max_length=120)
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
def health():
    return {"status": "healthy"}


@app.get("/slots")
def slots(specialty: str):
    return appointments.available_slots(specialty)


@app.post("/appointments", status_code=201)
def create_appointment(request: BookingRequest):
    return perform(appointments.book, request.slot_id, request.patient_name, request.confirmed)


@app.post("/appointments/{appointment_id}/cancel")
def cancel_appointment(appointment_id: int, request: Confirmation):
    return perform(appointments.cancel, appointment_id, request.confirmed)


@app.post("/appointments/{appointment_id}/reschedule")
def reschedule_appointment(appointment_id: int, request: RescheduleRequest):
    return perform(appointments.reschedule, appointment_id, request.slot_id, request.confirmed)
