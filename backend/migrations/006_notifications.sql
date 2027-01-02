CREATE TABLE notification_settings (
    pond_id TEXT PRIMARY KEY REFERENCES ponds(id),
    repeat_minutes INTEGER NOT NULL DEFAULT 30 CHECK(repeat_minutes BETWEEN 5 AND 240)
);
CREATE TABLE notification_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id TEXT NOT NULL REFERENCES alerts(id),
    cycle INTEGER NOT NULL CHECK(cycle>=0),
    kind TEXT NOT NULL CHECK(kind IN ('raised','escalated','reopened','reminder','recovery')),
    severity TEXT NOT NULL CHECK(severity IN ('info','warning','critical')),
    created_at TEXT NOT NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','simulated_sent','failed','cancelled')),
    completed_at TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count BETWEEN 0 AND 4),
    cancel_reason TEXT,
    payload_json TEXT NOT NULL
);
CREATE INDEX idx_notices_due ON notification_outbox(status,due_at,id);
CREATE INDEX idx_notices_alert ON notification_outbox(alert_id,id);
CREATE TABLE notification_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    notice_id INTEGER NOT NULL REFERENCES notification_outbox(id),
    attempted_at TEXT NOT NULL,
    channel TEXT NOT NULL CHECK(channel='local_simulator'),
    outcome TEXT NOT NULL CHECK(outcome IN ('simulated_success','simulated_failure')),
    response TEXT NOT NULL
);
CREATE TABLE alert_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id TEXT NOT NULL REFERENCES alerts(id),
    actor TEXT NOT NULL,
    created_at TEXT NOT NULL,
    text TEXT NOT NULL
);
