from datetime import datetime, timedelta, timezone

import pytest

from backend.agents.request_agent import ParsedRequest
from backend.database.connection import SessionLocal, initialize
from backend.database.models import Appointment, Doctor, Reminder, Slot
from backend.services import appointments
from backend.services.notifications import format_slot_time
from backend.workflows import hospital_graph
from backend.workflows.hospital_graph import _merge_with_previous


@pytest.fixture
def test_slots():
    """Create a temporary doctor with 2 future slots in PostgreSQL, then clean up."""
    initialize()
    doctor_name = "Dr. Pytest Temp"
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )
    t1 = tomorrow.replace(hour=10)
    t2 = tomorrow.replace(hour=18)

    with SessionLocal() as db:
        doc = Doctor(name=doctor_name, specialty="TestSpecialty")
        db.add(doc)
        db.flush()

        s1 = Slot(doctor_id=doc.id, starts_at=t1)
        s2 = Slot(doctor_id=doc.id, starts_at=t2)
        db.add_all([s1, s2])
        db.commit()
        ids = {"doctor_id": doc.id, "slot1_id": s1.id, "slot2_id": s2.id}

    try:
        yield ids
    finally:
        with SessionLocal() as db:
            slot_ids = [ids["slot1_id"], ids["slot2_id"]]
            appt_ids = [
                row[0]
                for row in db.query(Appointment.id)
                .filter(Appointment.slot_id.in_(slot_ids))
                .all()
            ]
            if appt_ids:
                db.query(Reminder).filter(
                    Reminder.appointment_id.in_(appt_ids)
                ).delete(synchronize_session=False)
                db.query(Appointment).filter(
                    Appointment.id.in_(appt_ids)
                ).delete(synchronize_session=False)
            db.query(Slot).filter(Slot.id.in_(slot_ids)).delete(
                synchronize_session=False
            )
            db.query(Doctor).filter(Doctor.id == ids["doctor_id"]).delete(
                synchronize_session=False
            )
            db.commit()


def test_booking_requires_explicit_confirmation(test_slots):
    with SessionLocal() as db:
        with pytest.raises(appointments.BookingError, match="confirmation"):
            appointments.book(db, test_slots["slot1_id"], "Priya", confirmed=False)


def test_double_booking_prevented_and_reschedule_cancel_work(test_slots):
    with SessionLocal() as db:
        booked = appointments.book(
            db,
            test_slots["slot1_id"],
            "Priya Test",
            confirmed=True,
            patient_email="priya@example.com",
        )
        assert booked["status"] == "booked"

        # Same slot must fail
        with pytest.raises(appointments.BookingError, match="already booked"):
            appointments.book(db, test_slots["slot1_id"], "Second User", confirmed=True)

        # Reschedule to slot 2
        moved = appointments.reschedule(
            db, booked["id"], test_slots["slot2_id"], confirmed=True
        )
        assert moved["slot_id"] == test_slots["slot2_id"]

        # Cancel requires confirmation
        with pytest.raises(appointments.BookingError, match="confirmation"):
            appointments.cancel(db, booked["id"], confirmed=False)

        cancelled = appointments.cancel(db, booked["id"], confirmed=True)
        assert cancelled["status"] == "cancelled"


def test_suggest_alternatives_when_doctor_missing(test_slots):
    with SessionLocal() as db:
        res = appointments.suggest_alternatives(
            db, specialty="TestSpecialty", doctor_name="Dr. Nobody"
        )
        assert res["exact_matches"] == []
        assert len(res["alternatives"]) == 2
        assert "Dr. Nobody" in res["reason"]


def test_patient_lookup_privacy_guard():
    with SessionLocal() as db:
        with pytest.raises(appointments.BookingError, match="name or email"):
            appointments.list_patient_appointments(db)


def test_format_slot_time_is_human_readable():
    # 12:30 UTC == 6:00 PM IST (UTC+5:30)
    formatted = format_slot_time("2026-12-28T12:30:00+00:00")
    assert "28 Dec 2026" in formatted
    assert "6:00 PM IST" in formatted
    assert "+00:00" not in formatted


def test_context_carry_over_keeps_pending_slot_on_confirm():
    prev_req = {
        "intent": "book",
        "specialty": "Dermatology",
        "slot_id": 6,
        "patient_name": "Priya",
        "patient_email": "priya@example.com",
        "confirmed": False,
    }
    prev_res = {"status": "needs_confirmation"}
    new_req = ParsedRequest(intent="book", confirmed=True)

    merged = _merge_with_previous(new_req, prev_req, prev_res)
    assert merged.confirmed is True
    assert merged.slot_id == 6
    assert merged.patient_name == "Priya"
    assert merged.patient_email == "priya@example.com"


def test_medical_question_routes_to_guardrail_without_db(monkeypatch):
    def fake_understand(msg, history=None):
        return ParsedRequest(
            intent="medical_question",
            guardrail_message="I only handle scheduling. Please consult a doctor.",
        )

    monkeypatch.setattr(hospital_graph, "understand_request", fake_understand)
    monkeypatch.setattr(
        hospital_graph,
        "run_scheduling_agent",
        lambda req: pytest.fail("Guardrail should skip scheduling agent!"),
    )

    out = hospital_graph.chat_turn("test-guardrail-thread", "What pill for fever?")
    assert out["status"] == "blocked"
    assert "scheduling" in out["reply"].lower()


def test_parsed_request_coerces_string_none_values():
    parsed = ParsedRequest(
        intent="book",
        specialty="Dermatology",
        time_window="None",
        appointment_id="None",
        slot_id="24",
        patient_email="null",
    )
    assert parsed.time_window is None
    assert parsed.appointment_id is None
    assert parsed.patient_email is None
    assert parsed.slot_id == 24