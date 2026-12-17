-- Keep device contact separate from the last actual sensor reading.
CREATE TABLE device_sync_state (
    device_id TEXT PRIMARY KEY REFERENCES devices(id),
    state_json TEXT NOT NULL,
    synced_at TEXT NOT NULL
);
-- A settings version is a complete snapshot, not a partial change.
CREATE TABLE device_settings (
    device_id TEXT NOT NULL REFERENCES devices(id),
    version INTEGER NOT NULL CHECK(version > 0),
    settings_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(device_id, version)
);
