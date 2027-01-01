CREATE TABLE pond_limits (
    pond_id TEXT NOT NULL REFERENCES ponds(id),
    parameter TEXT NOT NULL,
    low_crit REAL,
    low_warn REAL,
    high_warn REAL,
    high_crit REAL,
    hysteresis REAL NOT NULL CHECK(hysteresis>0),
    source TEXT NOT NULL,
    review_status TEXT NOT NULL CHECK(review_status IN ('unreviewed','reviewed')),
    created_at TEXT NOT NULL,
    PRIMARY KEY(pond_id,parameter)
);
CREATE TABLE rule_counters (
    device_id TEXT NOT NULL REFERENCES devices(id),
    pond_id TEXT NOT NULL REFERENCES ponds(id),
    parameter TEXT NOT NULL,
    detected_late INTEGER NOT NULL CHECK(detected_late IN (0,1)),
    last_ts TEXT NOT NULL,
    last_reading_id INTEGER NOT NULL REFERENCES readings(id),
    streaks_json TEXT NOT NULL,
    PRIMARY KEY(device_id,pond_id,parameter,detected_late)
);
CREATE TABLE alerts (
    id TEXT PRIMARY KEY NOT NULL,
    pond_id TEXT NOT NULL REFERENCES ponds(id),
    device_id TEXT NOT NULL REFERENCES devices(id),
    type TEXT NOT NULL CHECK(type IN ('limit_breach','sensor_fault')),
    parameter TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('info','warning','critical')),
    state TEXT NOT NULL CHECK(state IN ('open','acknowledged','cleared')),
    raised_at TEXT NOT NULL,
    cleared_at TEXT,
    acknowledged_at TEXT,
    acknowledged_by TEXT,
    detected_late INTEGER NOT NULL CHECK(detected_late IN (0,1)),
    reopen_count INTEGER NOT NULL DEFAULT 0,
    notify_count INTEGER NOT NULL DEFAULT 0,
    last_notified_at TEXT,
    trigger_readings_json TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_alert_active ON alerts(pond_id,device_id,type,parameter,detected_late)
    WHERE state IN ('open','acknowledged');
CREATE TABLE alert_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id TEXT NOT NULL REFERENCES alerts(id),
    at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    from_state TEXT,
    to_state TEXT NOT NULL,
    severity TEXT NOT NULL,
    actor TEXT NOT NULL,
    detail TEXT NOT NULL,
    evidence_json TEXT NOT NULL
);
CREATE TABLE rule_evaluations (
    reading_id INTEGER PRIMARY KEY REFERENCES readings(id),
    processed_at TEXT NOT NULL,
    outcome_json TEXT NOT NULL
);
