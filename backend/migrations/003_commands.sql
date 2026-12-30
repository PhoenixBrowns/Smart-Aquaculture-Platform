CREATE TABLE commands (
    id TEXT PRIMARY KEY NOT NULL,
    device_id TEXT NOT NULL REFERENCES devices(id),
    pond_id TEXT NOT NULL REFERENCES ponds(id),
    type TEXT NOT NULL CHECK(type='aerator_set'),
    output_id INTEGER NOT NULL CHECK(output_id BETWEEN 1 AND 4),
    params_json TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('queued','delivered','unconfirmed','done','failed','rejected','expired','cancelled')),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    delivered_at TEXT,
    completed_at TEXT,
    reason TEXT,
    superseded_by TEXT REFERENCES commands(id)
);
CREATE INDEX idx_commands_device_state ON commands(device_id,state,created_at,id);
CREATE TABLE command_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    command_id TEXT NOT NULL REFERENCES commands(id),
    recorded_at TEXT NOT NULL,
    from_state TEXT,
    to_state TEXT NOT NULL,
    reason TEXT
);
CREATE TABLE command_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    command_id TEXT NOT NULL REFERENCES commands(id),
    received_at TEXT NOT NULL,
    report_json TEXT NOT NULL,
    report_fingerprint TEXT NOT NULL,
    disposition TEXT NOT NULL CHECK(disposition IN ('applied','late','conflict')),
    UNIQUE(command_id,report_fingerprint)
);
