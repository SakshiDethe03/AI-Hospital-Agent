const API_BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

async function request(path, options = {}) {
    const response = await fetch(`${API_BASE}${path}`, {
        headers: { "Content-Type": "application/json", ...options.headers },
        ...options,
    });

    if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.detail || `Request failed (${response.status})`);
    }
    return response.json();
}

export function sendChatMessage(message, threadId) {
    return request("/chat", {
        method: "POST",
        body: JSON.stringify({ message, thread_id: threadId }),
    });
}

export function fetchDoctors() {
    return request("/doctors");
}

export function fetchReminders(limit = 10) {
    return request(`/reminders?limit=${limit}`);
}

export function triggerDueReminders(hoursAhead = 24) {
    return request("/reminders/send", {
        method: "POST",
        body: JSON.stringify({ hours_ahead: hoursAhead }),
    });
}

export function checkHealth() {
    return request("/health");
}

export function fetchPatientAppointments({
    patientName = "",
    patientEmail = "",
    status = "booked",
}) {
    const params = new URLSearchParams();
    if (patientName.trim()) params.set("patient_name", patientName.trim());
    if (patientEmail.trim()) params.set("patient_email", patientEmail.trim());
    if (status) params.set("status", status);
    return request(`/appointments?${params.toString()}`);
}