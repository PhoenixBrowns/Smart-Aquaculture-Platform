CREATE TABLE farms (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE ponds (
    id TEXT PRIMARY KEY NOT NULL,
    farm_id TEXT NOT NULL REFERENCES farms(id),
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(farm_id, name), UNIQUE(id, farm_id)
);
CREATE TABLE devices (
    id TEXT PRIMARY KEY NOT NULL CHECK(length(id)=12 AND id NOT GLOB '*[^a-z0-9]*'),
    farm_id TEXT NOT NULL REFERENCES farms(id),
    pond_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active','disabled')),
    token_hash TEXT NOT NULL UNIQUE,
    last_seen_at TEXT,
    last_reading_at TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(pond_id, farm_id) REFERENCES ponds(id, farm_id)
);
CREATE TABLE readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL REFERENCES devices(id),
    pond_id TEXT NOT NULL REFERENCES ponds(id),
    boot_id INTEGER NOT NULL,
    seq INTEGER NOT NULL,
    ts TEXT,
    ts_source TEXT NOT NULL CHECK(ts_source IN ('device','unknown','estimated')),
    received_at TEXT NOT NULL,
    interval_s INTEGER NOT NULL,
    uptime_s INTEGER NOT NULL,
    values_json TEXT NOT NULL,
    status_json TEXT NOT NULL,
    cal_id INTEGER NOT NULL,
    cal_overdue_json TEXT NOT NULL,
    outputs_json TEXT NOT NULL,
    flags_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(device_id, boot_id, seq)
);
CREATE INDEX idx_readings_pond_time ON readings(pond_id, ts, id);
-- Durable pending work for a future alert-engine implementation.
CREATE TABLE pending_rule_work (
    reading_id INTEGER PRIMARY KEY REFERENCES readings(id),
    created_at TEXT NOT NULL
);
