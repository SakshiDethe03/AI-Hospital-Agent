# MedFlow AI — Hospital Appointment & Follow-Up Agent

An AI scheduling assistant for small hospitals, clinics, and diagnostic centres. It handles booking, checking doctor availability, suggesting alternatives, rescheduling, cancellations, confirmation emails, and 24-hour reminders — while staying strictly administrative (no medical diagnosis).

> **Note:** Administrative scheduling only. This assistant does not give medical advice or diagnose symptoms.

---

## Live Demo

- **Live App:** [Click_here_to_visit_medflow-AI_](https://hospital-ai-agent-01.vercel.app/)

---

## Features

- **Natural-language booking:** Ask things like *"Book a dermatologist tomorrow evening"* and pick from available IST slots.
- **Smart alternatives:** Automatically suggests other doctors or nearby times if your preferred option isn't available.
- **Confirmation before changes:** Always asks for explicit confirmation before booking, rescheduling, or cancelling.
- **Double-booking prevention:** Protects slots in PostgreSQL so two patients can't book the same time.
- **Email confirmations & reminders:** Sends clean HTML emails (with IST timestamps) and logs every notification.
- **Medical safety guardrail:** Politely refuses symptom/medication questions instead of diagnosing.
- **Multi-turn memory:** Remembers details across messages in the same chat thread.

---

## How It Works

The app uses a **3-agent LangGraph workflow**:

1. **Request Understanding Agent** — Understands what the patient wants, extracts details (specialty, doctor, date/time in IST), and blocks medical questions.
2. **Scheduling Agent** — Checks doctor schedules in PostgreSQL, finds alternatives, prevents conflicts, and asks for confirmation.
3. **Communication Agent** — Formats clear replies, logs notifications, and sends confirmation/reminder emails.

---

## Architecture Diagram

![MedFlow AI Architecture Diagram](assets/architecture.jpg)

---

## Screenshots

| Chat & Slot Booking | Email Confirmation | Appointments & Reminders |
| :---: | :---: | :---: |
| ![Home Page](assets/home.png) | ![Email Confirmation](assets/email-confirmation.png) | ![Appointments & Reminders](assets/appointments.png) |

---

## Tech Stack

- **Backend:** Python, FastAPI
- **AI Workflow:** LangGraph, LangChain, OpenRouter
- **Database:** PostgreSQL (Docker), SQLAlchemy
- **Frontend:** React (Vite)
- **Email:** Langflow webhook ([medflow_email_automation.json](langflow/medflow_email_automation.json)), Brevo HTTPS API, or SMTP (with DB log fallback)
- **Testing:** Pytest

---

## Quick Start

### 1. Environment Setup
Copy `.env.example` to `.env` and fill in your PostgreSQL, OpenRouter, and optional SMTP credentials.

### 2. Start PostgreSQL
```powershell
docker compose up -d --wait
```

### 3. Install Backend & Seed Demo Data
```powershell
uv pip install -r requirements.txt
.\.venv\Scripts\python.exe -m backend.database.seed
```

### 4. Run Backend
```powershell
.\.venv\Scripts\uvicorn.exe backend.main:app --reload
```
API docs: `http://127.0.0.1:8000/docs`

### 5. Run Frontend
```powershell
cd frontend
npm install
npm run dev
```
App: `http://localhost:5173`

---

## Run Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Future Improvements

- Persistent chat memory in PostgreSQL across server restarts.
- User login and role-based access for clinic staff.
- Automated background scheduler for 24-hour reminders.
