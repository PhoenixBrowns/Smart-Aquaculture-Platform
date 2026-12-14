# Aqua Monitor — Logical data model v0.1

Team 10 · Phoenix · Task 5.3 · Day 6  
Status: proposed design for review; not a deployed database or SQL migration.  
Basis: Team 10 Product and Prototype Requirements Specification v4.0 (19 October 2026), §§4.1.1–4.1.4, Appendix E; architecture.md v0.1.

## 1. Design decisions

- Use a relational logical model. Database engine, physical data types and hosting are deferred to Task 6.2. A table-per-entity mapping is proposed below, with structured fields retained where they carry the fixed node API format.
- The prototype deployment is one farm, freshwater pond/tub, physical device and account with owner/operator/technician rights. The model retains farm ownership and identity relationships rather than hardcoding a single pond or dropping logical entities.
- Ingest one row per reading object (a snapshot of multiple installed channels), not one row per channel. Preserve original values, status, outputs and quality metadata. Keep the pond identity at measurement time even if the device is later paired elsewhere.
- All platform-created records have created_at; mutable records have updated_at and updated_by, per §4.1.4.1. Store UTC to millisecond precision, display local time according to farm timezone (default Asia/Ho_Chi_Minh). Null is unknown/not applicable, never an invented zero.
- Cloud-created entity IDs use UUIDs except specified exceptions; Reading.id is a non-reused 64-bit integer, Device.id a unique 12-character lowercase alphanumeric string. Existing composite-key entities retain their scoped identity. A surrogate ID for history or append-only rows without explicit IDs is a physical-design option, not a protocol change.
- Store only password hashes and device token hashes; encrypt notification addresses at rest with restricted key access. No secrets in audit entries, source code or browser. Enforce farm ownership at each server operation; foreign keys alone do not authorize a user.

## 2. Core relationship diagram

```mermaid
erDiagram
    FARM ||--o{ MEMBERSHIP : includes
    USER ||--o{ MEMBERSHIP : holds
    FARM ||--o{ POND : owns
    FARM ||--o{ DEVICE : owns
    SPECIES_PRESET o|--o{ POND : initializes
    POND ||--o{ LIMIT_SET : defines
    POND o|--o{ DEVICE : pairs
    DEVICE ||--o{ READING : uploads
    POND ||--o{ READING : retains
    DEVICE ||--o| DEVICE_STATE : reports
    DEVICE ||--o{ DEVICE_CREDENTIAL : authenticates
    DEVICE ||--o{ DEVICE_SETTINGS : receives
    DEVICE ||--o{ DEVICE_EVENT : reports
    DEVICE ||--o{ CALIBRATION_RECORD : produces
    POND ||--o{ MANUAL_TEST : records
    USER ||--o{ MANUAL_TEST : enters
    POND ||--o{ ALERT : has
    ALERT ||--o{ ALERT_HISTORY : tracks
    POND ||--o{ COMMAND : targets
    DEVICE ||--o{ COMMAND : receives
    COMMAND ||--o{ COMMAND_RESULT : receives
    USER ||--o{ NOTIFICATION_CHANNEL : links
    ALERT ||--o{ NOTIFICATION_LOG : generates
    NOTIFICATION_CHANNEL ||--o{ NOTIFICATION_LOG : delivers
    FARM ||--o{ AUDIT_LOG : retains
    POND ||--o{ READING_AGGREGATE : summarizes
    POND ||--o{ ANALYTICS_RESULT : evaluates
    POND ||--o{ DAILY_SUMMARY : summarizes
```

The diagram shows major ownership and history relationships, not every optional reference (for example Alert.device_id or acknowledged_by). Zero-or-one pond on Device permits registration before pairing; a paired device must belong to the same farm. Reading.pond_id remains fixed for history. User/System actors may be polymorphic and need explicit server-side validation. Future-product FirmwareRelease is listed below but not connected in the prototype ERD.

## 3. Proposed entity-to-table mapping and field dictionary

Field names follow the specification; table names are proposed snake_case plurals. Common metadata in §1 is implicit. P = prototype; conditional = retain unless appropriately omitted; F = future-only workflow (reserved fields/schema allowed). Some fields within P entities are F-only (e.g. credential rotation, multiple roles, nitrite).

| Entity → proposed table | Core fields and keys | Notes |
|---|---|---|
| Farm → farms | id PK, name, timezone, locale | Farm defaults as above |
| User → users | id PK, email (case-insensitive UNIQUE), email_verified_at, password_hash, display_name, locale, status, last_login_at, failed_login_count, locked_until | locale vi/en, prototype English default for first browser visit proposed by Phoenix; account preference remembered |
| Membership → memberships | id PK, farm_id FK, user_id FK, role, assigned_pond_ids, status, invited_by, invite_expires_at | UNIQUE(farm_id,user_id); prototype account rights as Appendix E, future multi-user invitation workflow deferred |
| Pond → ponds | id PK, farm_id FK, name, species_preset_id FK nullable per logical schema, water_type, volume_m3, notes, status | UNIQUE(farm_id,name); creation requires preset; archive rather than delete |
| LimitSet → limit_sets | id PK, pond_id FK, parameter, low_crit, low_warn, high_warn, high_crit, hysteresis | UNIQUE(pond_id,parameter); ordered non-null limits, hysteresis >0; pond owns copy |
| SpeciesPreset → species_presets | id PK, name_vi, name_en, water_type, limits, source_text, source_date, reviewed_by, reviewed_at, status | Seed unreviewed example and parameter list; source required; expert review before use with live fish |
| Device → devices | id PK, farm_id FK, pond_id FK nullable, hw_revision, label, status | registered/active/disabled; 12-character ID; retain history |
| DeviceCredential → device_credentials | device_id FK, token_hash, kind, valid_until, revoked_at | One active current credential; previous/rotation reserved for F; choose physical key preserving history and revocation |
| DeviceState → device_states | device_id PK/FK, last_seen_at, last_reading_at, mode, fw, hw, rssi_dbm, supply, batt_pct, buffer_pending, buffer_lost, time_valid, outputs, channels | One row per device, preserve fields not present in partial updates; store calibration progress and time-anchor state as required by sync contract (proposed additional fields) |
| DeviceSettings → device_settings | device_id FK, version, settings, created_by, applied_at | PK(device_id,version) proposed; monotonic version; applied time from event |
| FirmwareRelease → firmware_releases | version, hw_revisions, sha256, signature, size_bytes, notes, status | F-only workflow; no implementation needed for prototype |
| Reading → readings | id PK, device_id FK, pond_id FK, boot_id, seq, ts, ts_source, received_at, interval_s, uptime_s, values, status, cal_id, flags, cal_overdue, outputs | UNIQUE(device_id,boot_id,seq); ts nullable, same-boot estimated timestamp only; raw quality retained |
| ReadingAggregate → reading_aggregates | pond_id FK, parameter, period, period_start, count, fault_count, min, max, mean, median | proposed PK(pond_id,parameter,period,period_start); hour/day, conditional |
| ManualTest → manual_tests | id PK, pond_id FK, tested_at, entered_at, entered_by FK, parameter, value, method_note, note, temp_c_used, ph_used, nh3_mgl, input_source | TAN and DO P, nitrite F; retain provenance and sample time |
| Alert → alerts | id PK, pond_id FK, device_id FK nullable, type, parameter, severity, state, raised_at, cleared_at, acknowledged_at, acknowledged_by FK nullable, trigger_readings, detected_late, reopen_count, notify_count, last_notified_at, notes | Open/acknowledged/cleared; evidence and history preserved |
| AlertHistory → alert_history | alert_id FK, at, from_state, to_state, severity, actor, detail | One row per transition; physical row identity TBD |
| NotificationChannel → notification_channels | id PK, user_id FK, kind, address (encrypted), verified_at, status, min_severity, quiet_h, language | One external channel for prototype; provider TBD |
| NotificationLog → notification_logs | id PK, alert_id FK, channel_id FK, attempt, sent_at, outcome, error_code | Delivery attempts, independent from alert state |
| Command → commands | id PK, pond_id FK, device_id FK, type, params, state, created_by, created_at, expires_at, delivered_at, completed_at, result_code, result_message, details, superseded_by | UUID; start deadline differs from manual mode expiry; created_by may be system; self-reference for supersession |
| CommandResult → command_results | id PK, command_id FK, received_at, reported_status, code, message, completed_at, details, disposition, report_fingerprint | UNIQUE(command_id,report_fingerprint); append-only; late/conflict reports never overwrite prior terminal state |
| CalibrationRecord → calibration_records | id PK, device_id FK, channel, cal_id, procedure, accepted, reason, slope, offset, references, temp_c, at, by_user_id nullable FK | Preserve rejected attempts and prior valid calibration |
| DeviceEvent → device_events | device_id FK, event_id, ts, received_at, type, severity, data | PK(device_id,event_id) proposed; preserve boot_id, uptime_s and time provenance per API contract |
| AnalyticsResult → analytics_results | id PK, pond_id FK, kind, parameter, computed_at, valid_until, model_version, inputs_window, payload | conditional; estimates labelled |
| DailySummary → daily_summaries | pond_id FK, local_date, content, generated_by, generated_at | PK(pond_id,local_date) proposed; conditional |
| AuditLog → audit_logs | id PK, at, farm_id FK, actor_type, actor_id, action, target_type, target_id, before, after, request_id | Append-only; no secrets; audit authorisation and configuration changes |

## 4. Integrity, persistence and performance

| Requirement | Proposed implementation approach |
|---|---|
| DAT-001 | Preserve all logical fields and semantics; maintain this mapping as physical schema evolves |
| DAT-002, API-004 | Database UNIQUE constraints; transactionally check/insert; retries return duplicate without new side effects |
| DAT-003 | Foreign keys with restricted operational deletion; archive pond/device history; enforce same-farm references and ownership separately |
| DAT-004 | UTC millisecond timestamps; distinguish measured ts, receipt time and inferred time |
| DAT-005 | Append-only audit writes and restricted database privileges; controlled retention process only |
| DAT-006 (Should) | Index readings by pond and measurement time with tie-breaker id; test latest <=100 ms and 24h <=500 ms with 500,000 records |
| DAT-007 (Should) | 7/30-day charts from aggregates; <=1,000 points per series |
| DAT-008 | Versioned repeatable migrations with rollback/recovery instructions in repository |
| DAT-009 | Appropriate salted memory-hard password hashing; token hashes only; address encryption |
| DAT-010 | Seed parameter definitions and labelled unreviewed example preset |

Store reading durably before returning accepted (CLD-002). Atomic insertion plus durable pending rule work (proposed transactional outbox or equivalent) should prevent a crash or retry from losing alert processing or duplicating it; detailed rule processing and retry strategy next session. Faulty values are null and excluded from calculations while their records remain. Late backfill >15 minutes may create historical alerts but not new push notifications. Store actual data gaps; no fake interpolated measurements. Candidate additional indexes: alerts(pond_id,state,raised_at), commands(device_id,state,created_at), manual_tests(pond_id,parameter,tested_at). Measure rather than assume index performance.

## 5. Retention (prototype defaults, §4.1.4.3)

| Data | Default |
|---|---|
| Raw readings | 90 days; remove only after required aggregates exist |
| Hourly aggregates | 1 year |
| Daily aggregates | Kept |
| Alerts/history, commands/results, device events, manual tests, calibration | 2 years |
| Audit log | 1 year |
| Notification log | 90 days |
| Analytics results | 30 days |
| Daily summaries | Kept |
| Backups | Weekly off-service exports if retained; each >=14 days and latest two successful copies |

If aggregation is waived with required approval, retain raw data through the course and document capacity plan. At 60 s sampling: 1,440 records/day, 43,200/30 days. Specification estimate 150–300 bytes per reading gives approximately 6–13 MB/month before actual storage/index/backup measurement. No retention purge has been implemented.

## 6. Open decisions and next work

- Confirm Lam's pairing, device ID, timestamp anchor and calibration/event contracts; ensure history remains correctly attributed after re-pairing or delayed upload.
- Confirm Appendix E conditional feature decisions and preset review; no unreviewed limits for real fish safety. Confirm prototype one-account permission mapping.
- Choose actual engine/hosting in Task 6.2. Map structured fields to JSON or related tables; define data types, constraints, migration strategy, archive/erasure behavior, security policies and atomic processing. The document does not constitute executable SQL or compliance proof.
- Design detailed rules/command state machine, time-based processing and Web API next. Validate data model with team and test against real contract before implementation.
