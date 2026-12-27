import { useEffect, useRef, useState } from "react";
import {
  checkHealth,
  fetchDoctors,
  fetchPatientAppointments,
  fetchReminders,
  sendChatMessage,
  triggerDueReminders,
} from "./api";

const STARTER_PROMPTS = [
  {
    label: "Book dermatologist",
    text: "I want to book a dermatologist tomorrow evening",
  },
  {
    label: "Check doctors",
    text: "Which doctors are available?",
  },
  {
    label: "Test guardrail",
    text: "What medicine should I take for a fever?",
  },
];

const STATUS_LABELS = {
  options_found: "Slots found",
  needs_info: "More info needed",
  needs_confirmation: "Confirmation required",
  booked: "Booked",
  cancelled: "Cancelled",
  rescheduled: "Rescheduled",
  blocked: "Administrative only",
  info: "Info",
  error: "Error",
};

const SPECIALTY_TONES = {
  Dermatology: "tone-teal",
  Pediatrics: "tone-blue",
  "General Medicine": "tone-indigo",
};

function formatSlotTime(isoString) {
  const date = new Date(isoString);
  return (
    new Intl.DateTimeFormat("en-IN", {
      weekday: "short",
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
      hour12: true,
      timeZone: "Asia/Kolkata",
    }).format(date) + " IST"
  );
}

function getInitials(name) {
  return name
    .replace(/^Dr\.?\s+/i, "")
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join("");
}

function makeThreadId() {
  return crypto.randomUUID
    ? crypto.randomUUID()
    : `thread-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function FormattedText({ text }) {
  return text.split("\n").map((line, lineIdx) => (
    <p key={lineIdx} className="msg-line">
      {line.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
        part.startsWith("**") && part.endsWith("**") ? (
          <strong key={i}>{part.slice(2, -2)}</strong>
        ) : (
          part
        )
      )}
    </p>
  ));
}

function BrandMark() {
  return (
    <div className="brand-mark" aria-hidden="true">
      <svg viewBox="0 0 24 24" width="22" height="22" fill="none">
        <path
          d="M12 5v14M5 12h14"
          stroke="currentColor"
          strokeWidth="2.6"
          strokeLinecap="round"
        />
      </svg>
    </div>
  );
}

function AgentPipeline({ lastStatus, loading }) {
  const blocked = lastStatus === "blocked";
  const stages = blocked
    ? [
      { key: "understand", label: "1. Understand", state: "done" },
      { key: "guardrail", label: "Guardrail", state: "blocked" },
    ]
    : [
      {
        key: "understand",
        label: "1. Understand",
        state: loading ? "active" : lastStatus ? "done" : "idle",
      },
      {
        key: "schedule",
        label: "2. Schedule",
        state: loading ? "active" : lastStatus ? "done" : "idle",
      },
      {
        key: "communicate",
        label: "3. Communicate",
        state: loading ? "idle" : lastStatus ? "done" : "idle",
      },
    ];

  return (
    <div className="pipeline" aria-label="Agent workflow status">
      {stages.map((stage, idx) => (
        <div key={stage.key} className="pipeline-item">
          <span className={`pipe-pill pipe-${stage.state}`}>
            <span className="pipe-dot" />
            {stage.label}
          </span>
          {idx < stages.length - 1 && <span className="pipe-arrow">→</span>}
        </div>
      ))}
    </div>
  );
}

export default function App() {
  const [activeTab, setActiveTab] = useState("assistant");
  const [apiHealthy, setApiHealthy] = useState(null);

  const [threadId, setThreadId] = useState(makeThreadId);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [doctors, setDoctors] = useState([]);
  const [reminders, setReminders] = useState([]);
  const [expandedReminderId, setExpandedReminderId] = useState(null);
  const [reminderNotice, setReminderNotice] = useState("");
  const [sendingReminders, setSendingReminders] = useState(false);

  const [searchName, setSearchName] = useState("");
  const [searchEmail, setSearchEmail] = useState("");
  const [searchStatus, setSearchStatus] = useState("booked");
  const [searchResults, setSearchResults] = useState(null);
  const [searchError, setSearchError] = useState("");
  const [searching, setSearching] = useState(false);

  const chatEndRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    bootstrap();
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function bootstrap() {
    try {
      await checkHealth();
      setApiHealthy(true);
      const [docsData, remData] = await Promise.all([
        fetchDoctors(),
        fetchReminders(20),
      ]);
      setDoctors(docsData);
      setReminders(remData);
    } catch {
      setApiHealthy(false);
      setError("Could not reach backend API at http://127.0.0.1:8000.");
    }
  }

  async function handleSend(rawText) {
    const text = (rawText ?? input).trim();
    if (!text || loading) return;

    setActiveTab("assistant");
    setError("");
    setInput("");
    setMessages((prev) => [...prev, { role: "user", text }]);
    setLoading(true);

    try {
      const data = await sendChatMessage(text, threadId);
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: data.reply,
          status: data.status,
          slots: data.slots || [],
          needsConfirmation: Boolean(data.needs_confirmation),
        },
      ]);

      if (["booked", "cancelled", "rescheduled"].includes(data.status)) {
        const updated = await fetchReminders(20);
        setReminders(updated);
      }
    } catch (err) {
      setError(err.message || "Something went wrong.");
    } finally {
      setLoading(false);
    }
  }

  function handleSlotPick(slot) {
    setInput(`I want to book slot ${slot.id}`);
    inputRef.current?.focus();
  }

  function handleDoctorClick(doc) {
    handleSend(`Show available ${doc.specialty} slots with ${doc.name}`);
  }

  function handleNewChat() {
    setThreadId(makeThreadId());
    setMessages([]);
    setInput("");
    setError("");
    setActiveTab("assistant");
  }

  async function handleSendDueReminders() {
    setSendingReminders(true);
    setReminderNotice("");
    try {
      const res = await triggerDueReminders(24);
      setReminderNotice(
        res.count === 0
          ? "No due reminders in the next 24 hours."
          : `Processed ${res.count} reminder(s).`
      );
      setReminders(await fetchReminders(20));
    } catch (err) {
      setReminderNotice(err.message || "Failed to send reminders.");
    } finally {
      setSendingReminders(false);
    }
  }

  async function handleSearchAppointments(e) {
    e.preventDefault();
    setSearchError("");
    if (!searchName.trim() && !searchEmail.trim()) {
      setSearchError("Enter a patient name or email to search.");
      return;
    }

    setSearching(true);
    try {
      const rows = await fetchPatientAppointments({
        patientName: searchName,
        patientEmail: searchEmail,
        status: searchStatus,
      });
      setSearchResults(rows);
    } catch (err) {
      setSearchError(err.message || "Could not load appointments.");
    } finally {
      setSearching(false);
    }
  }

  const lastAssistant = [...messages]
    .reverse()
    .find((m) => m.role === "assistant");
  const lastMessage = messages[messages.length - 1];
  const awaitingConfirmation =
    lastMessage?.role === "assistant" &&
    lastMessage?.needsConfirmation &&
    !loading;

  return (
    <div className="app-shell">
      {/* Top Header */}
      <header className="hero-bar">
        <div className="brand">
          <BrandMark />
          <div>
            <h1>MedFlow AI</h1>
            <p className="subtitle">
              Hospital Appointment &amp; Follow-Up Assistant · Non-diagnostic
            </p>
          </div>
        </div>

        <nav className="tab-nav" aria-label="Workspace views">
          {[
            { id: "assistant", label: "Assistant" },
            { id: "appointments", label: "Appointments" },
            { id: "reminders", label: `Reminders (${reminders.length})` },
          ].map((tab) => (
            <button
              key={tab.id}
              className={`tab-btn ${activeTab === tab.id ? "active" : ""}`}
              onClick={() => setActiveTab(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </nav>

        <div className="header-actions">
          <span
            className={`health-pill ${apiHealthy === true
                ? "online"
                : apiHealthy === false
                  ? "offline"
                  : ""
              }`}
          >
            <span className="status-dot" />
            {apiHealthy === true
              ? "API Online"
              : apiHealthy === false
                ? "Offline"
                : "Checking"}
          </span>
          <button className="btn-secondary" onClick={handleNewChat}>
            + New Chat
          </button>
        </div>
      </header>

      {/* Main Content */}
      {activeTab === "assistant" && (
        <main className="layout">
          <section className="panel chat-panel">
            <div className="chat-toolbar">
              <div>
                <strong>Scheduling Conversation</strong>
                <span className="thread-tag">
                  Thread: {threadId.slice(0, 8)}
                </span>
              </div>
              <AgentPipeline
                lastStatus={lastAssistant?.status}
                loading={loading}
              />
            </div>

            <div className="messages">
              {messages.length === 0 && (
                <div className="empty-state">
                  <div className="empty-icon">✦</div>
                  <h2>How can I help schedule your visit?</h2>
                  <p>
                    I check real doctor availability in PostgreSQL, suggest
                    alternatives when busy, ask before confirming, and log
                    follow-up reminders.
                  </p>
                  <div className="starter-grid">
                    {STARTER_PROMPTS.map((item) => (
                      <button
                        key={item.label}
                        className="starter-card"
                        onClick={() => handleSend(item.text)}
                      >
                        <span className="starter-label">{item.label}</span>
                        <span className="starter-text">“{item.text}”</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((msg, idx) => (
                <div key={idx} className={`bubble-row ${msg.role}`}>
                  <div className={`bubble ${msg.role}`}>
                    {msg.role === "assistant" && msg.status && (
                      <span className={`badge badge-${msg.status}`}>
                        {STATUS_LABELS[msg.status] || msg.status}
                      </span>
                    )}
                    <FormattedText text={msg.text} />

                    {msg.slots && msg.slots.length > 0 && (
                      <div className="slot-grid">
                        {msg.slots.map((slot) => (
                          <button
                            key={slot.id}
                            className="slot-card"
                            onClick={() => handleSlotPick(slot)}
                          >
                            <div className="slot-top">
                              <span className="slot-id">Slot #{slot.id}</span>
                              <span className="slot-cta">Select →</span>
                            </div>
                            <strong>{slot.doctor}</strong>
                            <span className="slot-time">
                              {formatSlotTime(slot.starts_at)}
                            </span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}

              {loading && (
                <div className="bubble-row assistant">
                  <div className="bubble assistant typing-bubble">
                    <span className="typing-dots">
                      <i />
                      <i />
                      <i />
                    </span>
                    Working through agents…
                  </div>
                </div>
              )}

              {awaitingConfirmation && (
                <div className="confirm-bar">
                  <span className="confirm-label">Ready to proceed?</span>
                  <button
                    className="btn-primary"
                    onClick={() => handleSend("Yes, confirm")}
                  >
                    Yes, confirm
                  </button>
                  <button
                    className="btn-secondary"
                    onClick={() => handleSend("No, let me change that")}
                  >
                    Change details
                  </button>
                </div>
              )}

              <div ref={chatEndRef} />
            </div>

            {error && <div className="error-banner">{error}</div>}

            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault();
                handleSend();
              }}
            >
              <input
                ref={inputRef}
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask to book, check slots, reschedule, or cancel..."
                disabled={loading}
              />
              <button
                className="btn-primary"
                type="submit"
                disabled={loading || !input.trim()}
              >
                Send
              </button>
            </form>
          </section>

          <aside className="sidebar">
            <section className="panel">
              <div className="panel-head">
                <h2>Clinic Doctors</h2>
                <span className="count-pill">{doctors.length}</span>
              </div>
              <p className="panel-hint">Click a doctor to check open slots</p>
              <ul className="doctor-list">
                {doctors.map((doc) => (
                  <li key={doc.id}>
                    <button
                      className="doctor-btn"
                      onClick={() => handleDoctorClick(doc)}
                    >
                      <span
                        className={`avatar ${SPECIALTY_TONES[doc.specialty] || "tone-teal"
                          }`}
                      >
                        {getInitials(doc.name)}
                      </span>
                      <div className="doc-info">
                        <strong>{doc.name}</strong>
                        <span
                          className={`specialty-tag ${SPECIALTY_TONES[doc.specialty] || "tone-teal"
                            }`}
                        >
                          {doc.specialty}
                        </span>
                      </div>
                    </button>
                  </li>
                ))}
                {doctors.length === 0 && (
                  <li className="muted">No doctors loaded yet.</li>
                )}
              </ul>
            </section>

            <section className="panel">
              <div className="panel-head">
                <h2>Recent Notifications</h2>
                <button
                  className="btn-small"
                  onClick={handleSendDueReminders}
                  disabled={sendingReminders}
                >
                  {sendingReminders ? "Sending…" : "Send 24h"}
                </button>
              </div>
              {reminderNotice && <p className="notice">{reminderNotice}</p>}
              <ul className="reminder-list">
                {reminders.slice(0, 4).map((rem) => (
                  <li key={rem.id} className="reminder-card">
                    <button
                      className="reminder-toggle"
                      onClick={() =>
                        setExpandedReminderId(
                          expandedReminderId === rem.id ? null : rem.id
                        )
                      }
                    >
                      <div className="reminder-meta">
                        <span className="rem-type">{rem.reminder_type}</span>
                        <span className={`rem-status rem-${rem.status}`}>
                          {rem.status}
                        </span>
                      </div>
                      <p className="rem-sub">
                        Appointment #{rem.appointment_id}
                        {rem.recipient_email ? ` · ${rem.recipient_email}` : ""}
                      </p>
                    </button>
                    {expandedReminderId === rem.id && (
                      <pre className="rem-preview">{rem.message}</pre>
                    )}
                  </li>
                ))}
                {reminders.length === 0 && (
                  <li className="muted">
                    Confirmations and reminders will appear here.
                  </li>
                )}
              </ul>
            </section>
          </aside>
        </main>
      )}

      {/* Appointments Lookup Tab */}
      {activeTab === "appointments" && (
        <main className="panel full-panel">
          <div className="panel-head">
            <div>
              <h2>Patient Appointments Lookup</h2>
              <p className="panel-hint">
                Search by patient name or email (protected — requires at least
                one field)
              </p>
            </div>
          </div>

          <form className="search-bar" onSubmit={handleSearchAppointments}>
            <input
              type="text"
              placeholder="Patient name (e.g. Priya)"
              value={searchName}
              onChange={(e) => setSearchName(e.target.value)}
            />
            <input
              type="email"
              placeholder="Patient email"
              value={searchEmail}
              onChange={(e) => setSearchEmail(e.target.value)}
            />
            <select
              value={searchStatus}
              onChange={(e) => setSearchStatus(e.target.value)}
            >
              <option value="booked">Booked</option>
              <option value="cancelled">Cancelled</option>
              <option value="">All statuses</option>
            </select>
            <button className="btn-primary" type="submit" disabled={searching}>
              {searching ? "Searching…" : "Search"}
            </button>
          </form>

          {searchError && <div className="error-banner inline">{searchError}</div>}

          {searchResults && searchResults.length === 0 && (
            <p className="muted pad-top">No matching appointments found.</p>
          )}

          {searchResults && searchResults.length > 0 && (
            <div className="appt-grid">
              {searchResults.map((appt) => (
                <div key={appt.id} className="appt-card">
                  <div className="reminder-meta">
                    <strong>Appointment #{appt.id}</strong>
                    <span className={`badge badge-${appt.status}`}>
                      {appt.status}
                    </span>
                  </div>
                  <p className="appt-main">
                    {appt.doctor} · <span>{appt.specialty}</span>
                  </p>
                  <p className="rem-sub">{formatSlotTime(appt.starts_at)}</p>
                  <p className="rem-sub">
                    {appt.patient_name}
                    {appt.patient_email ? ` (${appt.patient_email})` : ""}
                  </p>
                  {appt.status === "booked" && (
                    <div className="appt-actions">
                      <button
                        className="btn-small"
                        onClick={() =>
                          handleSend(
                            `I want to reschedule appointment ${appt.id} to another ${appt.specialty} slot`
                          )
                        }
                      >
                        Reschedule
                      </button>
                      <button
                        className="btn-small danger"
                        onClick={() =>
                          handleSend(`I want to cancel appointment ${appt.id}`)
                        }
                      >
                        Cancel
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </main>
      )}

      {/* Full Reminders Tab */}
      {activeTab === "reminders" && (
        <main className="panel full-panel">
          <div className="panel-head">
            <div>
              <h2>Confirmations &amp; Reminders Audit Log</h2>
              <p className="panel-hint">
                Every message prepared by Agent 3 is stored in PostgreSQL
              </p>
            </div>
            <button
              className="btn-primary"
              onClick={handleSendDueReminders}
              disabled={sendingReminders}
            >
              {sendingReminders ? "Sending…" : "Send 24h Reminders"}
            </button>
          </div>
          {reminderNotice && <p className="notice">{reminderNotice}</p>}

          <div className="reminder-full-grid">
            {reminders.map((rem) => (
              <article key={rem.id} className="appt-card">
                <div className="reminder-meta">
                  <span className="rem-type">{rem.reminder_type}</span>
                  <span className={`rem-status rem-${rem.status}`}>
                    {rem.status}
                  </span>
                </div>
                <p className="rem-sub">
                  Appointment #{rem.appointment_id}
                  {rem.recipient_email ? ` · ${rem.recipient_email}` : " · No email provided"}
                </p>
                <pre className="rem-preview">{rem.message}</pre>
              </article>
            ))}
            {reminders.length === 0 && (
              <p className="muted">No confirmations or reminders logged yet.</p>
            )}
          </div>
        </main>
      )}
    </div>
  );
}