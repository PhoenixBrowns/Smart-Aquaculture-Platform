CREATE TABLE device_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL REFERENCES devices(id),
    pond_id TEXT NOT NULL REFERENCES ponds(id),
    event_id TEXT NOT NULL,
    boot_id INTEGER NOT NULL,
    uptime_s INTEGER NOT NULL,
    original_ts TEXT,
    ts TEXT,
    ts_source TEXT NOT NULL CHECK(ts_source IN ('device','estimated','unknown')),
    received_at TEXT NOT NULL,
    type TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('info','warning','error')),
    data_json TEXT NOT NULL,
    UNIQUE(device_id,event_id)
);
CREATE INDEX idx_events_device_time ON device_events(device_id,ts,id);
CREATE TABLE pending_event_work (
    event_row_id INTEGER PRIMARY KEY REFERENCES device_events(id),
    created_at TEXT NOT NULL
);
CREATE TABLE device_time_anchors (
    device_id TEXT NOT NULL REFERENCES devices(id),
    boot_id INTEGER NOT NULL,
    anchor_utc TEXT NOT NULL,
    anchor_uptime_s INTEGER NOT NULL,
    uncertainty_s REAL NOT NULL CHECK(uncertainty_s BETWEEN 0 AND 2),
    received_at TEXT NOT NULL,
    PRIMARY KEY(device_id,boot_id)
);
