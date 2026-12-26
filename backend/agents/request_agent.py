from datetime import datetime, timezone
from typing import Literal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from backend.agents.llm import get_llm

IntentType = Literal[
    "book",
    "check_availability",
    "reschedule",
    "cancel",
    "list_appointments",
    "list_doctors",
    "medical_question",
    "out_of_scope",
]

TimeWindowType = Literal["morning", "afternoon", "evening"]


class ParsedRequest(BaseModel):
    intent: IntentType = Field(description="Primary user intent.")
    specialty: str | None = Field(
        default=None,
        description="Normalized specialty: Dermatology, Pediatrics, or General Medicine.",
    )
    doctor_name: str | None = Field(
        default=None, description="Doctor name if explicitly mentioned."
    )
    target_date: str | None = Field(
        default=None, description="Resolved appointment date in YYYY-MM-DD format."
    )
    time_window: TimeWindowType | None = Field(
        default=None,
        description="Preferred time window: morning, afternoon, or evening.",
    )
    patient_name: str | None = Field(default=None)
    patient_email: str | None = Field(default=None)
    slot_id: int | None = Field(
        default=None, description="Selected slot ID if explicitly stated."
    )
    appointment_id: int | None = Field(
        default=None, description="Existing appointment ID if explicitly stated."
    )
    confirmed: bool = Field(
        default=False,
        description=(
            "True ONLY when the user explicitly confirms executing a booking, "
            "cancellation, or reschedule. False for initial requests."
        ),
    )
    guardrail_message: str | None = Field(
        default=None,
        description=(
            "Polite refusal message if intent is medical_question or out_of_scope."
        ),
    )


def _build_system_prompt() -> str:
    now = datetime.now(timezone.utc)
    today_str = now.date().isoformat()
    weekday_str = now.strftime("%A")

    return f"""You are the Request Understanding Agent for a small clinic's administrative appointment system.

Today's UTC date is {today_str} ({weekday_str}).
Available clinic specialties: Dermatology, Pediatrics, General Medicine.

Your job is to extract structured appointment details from the user's message:
1. Resolve relative dates ("tomorrow", "next Monday", "day after tomorrow") into YYYY-MM-DD using today's date.
2. Map common specialty phrases to exact clinic names:
   - "dermatologist", "skin doctor" -> "Dermatology"
   - "pediatrician", "child doctor", "kids doctor" -> "Pediatrics"
   - "general physician", "GP", "family doctor" -> "General Medicine"
3. Set confirmed=True ONLY when the user clearly confirms an action (e.g. "yes, confirm", "go ahead and book slot 3"). An initial request like "book a dermatologist tomorrow" MUST have confirmed=False.
4. SAFETY GUARDRAIL: You must NEVER provide medical diagnosis, symptom evaluation, treatment plans, or medication advice.
   - If the user asks for medical advice/diagnosis (e.g. "what medicine for my rash?", "do I have flu?"), set intent="medical_question" and write a polite guardrail_message stating you only handle appointment scheduling and recommending they consult a qualified doctor (or emergency services if urgent).
   - If the request is unrelated to clinic appointments, set intent="out_of_scope" with a brief guardrail_message.
5. Do not invent details that were not stated in the conversation."""


def understand_request(
    user_message: str,
    history: list[dict[str, str]] | None = None,
) -> ParsedRequest:
    messages: list[BaseMessage] = [SystemMessage(content=_build_system_prompt())]

    for turn in history or []:
        role = turn.get("role")
        content = turn.get("content", "")
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))

    messages.append(HumanMessage(content=user_message))

    structured_llm = get_llm(temperature=0.0).with_structured_output(ParsedRequest)
    return structured_llm.invoke(messages)