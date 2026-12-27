from typing import Literal, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from backend.agents.communication_agent import run_communication_agent
from backend.agents.request_agent import ParsedRequest, understand_request
from backend.agents.scheduling_agent import SchedulingResult, run_scheduling_agent


class HospitalState(TypedDict, total=False):
    user_message: str
    history: list[dict[str, str]]
    parsed_request: dict | None
    scheduling_result: dict | None
    reply: str
    notification: dict | None
    handled_locally: bool


_CARRY_OVER_STATUSES = {"needs_info", "needs_confirmation", "options_found"}
_CARRY_OVER_FIELDS = (
    "specialty",
    "doctor_name",
    "target_date",
    "time_window",
    "patient_name",
    "patient_email",
    "slot_id",
    "appointment_id",
)


def _merge_with_previous(
    new_req: ParsedRequest,
    prev_req_data: dict | None,
    prev_result_data: dict | None,
) -> ParsedRequest:
    """Fill missing fields from an unfinished previous turn so replies like 'Yes, confirm' work reliably."""
    if not prev_req_data or not prev_result_data:
        return new_req
    if prev_result_data.get("status") not in _CARRY_OVER_STATUSES:
        return new_req
    if new_req.intent in ("medical_question", "out_of_scope", "list_doctors", "list_appointments"):
        return new_req

    merged = new_req.model_dump()
    # Keep active intent (e.g. 'book' or 'reschedule') if user gave a short confirmation reply
    if new_req.confirmed and prev_req_data.get("intent") in ("book", "cancel", "reschedule"):
        merged["intent"] = prev_req_data["intent"]

    for field in _CARRY_OVER_FIELDS:
        if merged.get(field) is None and prev_req_data.get(field) is not None:
            merged[field] = prev_req_data[field]

    return ParsedRequest(**merged)


_DECLINE_PHRASES = {
    "no",
    "no, let me change that",
    "change",
    "change details",
    "wait",
    "not yet",
    "cancel that",
    "never mind",
    "nevermind",
}


def understand_node(state: HospitalState) -> dict:
    history = state.get("history") or []
    user_message = state["user_message"]
    prev_result = state.get("scheduling_result") or {}

    # Handle explicit "Change details" / decline cleanly without risking an LLM error
    if (
        prev_result.get("status") == "needs_confirmation"
        and user_message.strip().lower().rstrip(".!") in _DECLINE_PHRASES
    ):
        prev_req = dict(state.get("parsed_request") or {})
        prev_req["confirmed"] = False
        reply = (
            "No problem — I haven't booked or changed anything. "
            "Tell me what you'd like to update (slot, date, doctor, name, or email)."
        )
        new_history = list(history)
        new_history.append({"role": "user", "content": user_message})
        new_history.append({"role": "assistant", "content": reply})
        return {
            "parsed_request": prev_req,
            "scheduling_result": {"status": "needs_info", "summary": reply},
            "reply": reply,
            "notification": None,
            "history": new_history,
            "handled_locally": True,
        }

    parsed = understand_request(user_message, history=history)
    parsed = _merge_with_previous(
        parsed,
        state.get("parsed_request"),
        state.get("scheduling_result"),
    )

    return {
        "parsed_request": parsed.model_dump(),
        "notification": None,
        "handled_locally": False,
    }


def route_after_understand(
    state: HospitalState,
) -> Literal["guardrail", "schedule", "done"]:
    if state.get("handled_locally"):
        return "done"
    parsed = state.get("parsed_request") or {}
    if parsed.get("intent") in ("medical_question", "out_of_scope"):
        return "guardrail"
    return "schedule"


def guardrail_node(state: HospitalState) -> dict:
    parsed = state.get("parsed_request") or {}
    reply = parsed.get("guardrail_message") or (
        "I can only help with hospital appointment scheduling. "
        "Please consult a qualified doctor for medical advice."
    )
    history = list(state.get("history") or [])
    history.append({"role": "user", "content": state["user_message"]})
    history.append({"role": "assistant", "content": reply})

    return {
        "reply": reply,
        "scheduling_result": {"status": "blocked", "summary": reply},
        "notification": None,
        "history": history,
    }


def schedule_node(state: HospitalState) -> dict:
    parsed = ParsedRequest(**state["parsed_request"])
    result = run_scheduling_agent(parsed)
    return {"scheduling_result": result.model_dump()}


def communicate_node(state: HospitalState) -> dict:
    sched_result = SchedulingResult(**state["scheduling_result"])
    comm = run_communication_agent(sched_result)

    history = list(state.get("history") or [])
    history.append({"role": "user", "content": state["user_message"]})
    history.append({"role": "assistant", "content": comm.reply})

    return {
        "reply": comm.reply,
        "notification": comm.notification,
        "history": history,
    }


def build_hospital_graph():
    graph = StateGraph(HospitalState)

    graph.add_node("understand", understand_node)
    graph.add_node("guardrail", guardrail_node)
    graph.add_node("schedule", schedule_node)
    graph.add_node("communicate", communicate_node)

    graph.add_edge(START, "understand")
    graph.add_conditional_edges(
        "understand",
        route_after_understand,
        {
            "guardrail": "guardrail",
            "schedule": "schedule",
            "done": END,
        },
    )
    graph.add_edge("guardrail", END)
    graph.add_edge("schedule", "communicate")
    graph.add_edge("communicate", END)

    return graph.compile(checkpointer=MemorySaver())


hospital_graph = build_hospital_graph()


def chat_turn(thread_id: str, user_message: str) -> dict:
    """Run one conversation turn for a given thread_id and return a UI-ready payload."""
    result = hospital_graph.invoke(
        {"user_message": user_message},
        config={"configurable": {"thread_id": thread_id}},
    )
    parsed = result.get("parsed_request") or {}
    sched = result.get("scheduling_result") or {}

    return {
        "thread_id": thread_id,
        "reply": result.get("reply", ""),
        "status": sched.get("status", "unknown"),
        "intent": parsed.get("intent"),
        "slots": sched.get("slots", []),
        "appointments": sched.get("appointments", []),
        "doctors": sched.get("doctors", []),
        "needs_confirmation": sched.get("needs_confirmation", False),
        "notification": result.get("notification"),
    }