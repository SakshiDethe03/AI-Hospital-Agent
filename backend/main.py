import logging
from uuid import uuid4

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.models import Reminder
from backend.services import appointments, notifications
from backend.database.connection import get_db, initialize
from backend.workflows.hospital_graph import chat_turn

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize()
    yield


app = FastAPI(title="AI Hospital Appointment Agent", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
    
class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    thread_id: str | None = Field(default=None, max_length=100)


class ReminderTriggerRequest(BaseModel):
    hours_ahead: int = Field(default=24, ge=1, le=168)


@app.post("/chat")
def chat(request: ChatRequest):
    thread_id = (request.thread_id or "").strip() or str(uuid4())
    try:
        return chat_turn(thread_id=thread_id, user_message=request.message.strip())
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Chat turn failed for thread_id=%s", thread_id)
        raise HTTPException(
            status_code=500, detail="Unable to process chat request right now."
        ) from exc


@app.post("/reminders/send")
def trigger_reminders(
    request: ReminderTriggerRequest = ReminderTriggerRequest(),
    db: Session = Depends(get_db),
):
    sent = notifications.send_due_reminders(db, hours_ahead=request.hours_ahead)
    return {"count": len(sent), "reminders": sent}


@app.get("/reminders")
def list_reminders(limit: int = 20, db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Reminder).order_by(Reminder.created_at.desc()).limit(min(limit, 100))
    ).all()
    return [
        {
            "id": r.id,
            "appointment_id": r.appointment_id,
            "reminder_type": r.reminder_type,
            "recipient_email": r.recipient_email,
            "status": r.status,
            "message": r.message,
            "sent_at": r.sent_at.isoformat() if r.sent_at else None,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]    