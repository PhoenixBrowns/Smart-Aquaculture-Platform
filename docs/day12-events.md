# Day 12 — Device event reporting

Tasks 7.2 / 7.4 | local backend v0.5.0

## Install and verify on Windows PowerShell

Cumulative package includes all Day 8–12 backend files, tests, experiments, docs and unchanged requirements. Stop Uvicorn (Ctrl+C), back up your code and database, then merge the supplied folders into smart-aquaculture-platform. Keep existing frontend, .venv, data, .gitignore and custom edits. No new dependencies.

From the repository root, activate the virtual environment if necessary:
```powershell
.\.venv\Scripts\Activate.ps1
py -m backend.database
py -m uvicorn backend.main:app --reload --port 8001
```
Migration 004 creates three tables. Existing commands, device credentials, settings, and readings are preserved. Reuse your Day 9 token. If the demo device does not yet exist, run py -m backend.setup_demo once (privately save the token), then py -m backend.setup_sync_demo before starting the server.

Second terminal, same working directory and environment:
```powershell
.\.venv\Scripts\Activate.ps1
$env:AQUA_DEVICE_TOKEN = Read-Host "Enter device token"
py -m experiments.send_events
py -m experiments.inspect_events
py -m unittest discover -s tests -v
Remove-Item Env:AQUA_DEVICE_TOKEN
```
Expected: two accepted events (pH fault and recovery), two duplicate acknowledgements after replay, exactly two new stored event records and pending work items per script run. No alert or notification yet. Inspect output includes previous runs, if any.

## Interface and data model

Specification v4.0, sections 4.1.2.7, 4.1.2.9, API-003/004/011, CLD-004/005. POST /v1/device/events accepts 1–50 events with device_id, event_id, boot_id, uptime_s, ts, type, severity, data. Known type-specific fields, severity, timestamp syntax, identity and strict numerical types are validated. Unknown optional fields are ignored. All 15 named event types are recognized, including firmware/credential events for future use; these do not update firmware or rotate credentials. An invalid event rejects the entire batch with 400; this choice follows the specified event response (accepted/duplicate, no per-event rejection schema). Device token authenticates the request; body identity must match; credentials and activation are rechecked at write time. Body limit is the existing 64 KiB local limit.

The response is {"results":[{"event_id":"12-1","result":"accepted"}]}. Result order matches event order. The UNIQUE(device_id,event_id) constraint makes a repeated event ID in the same device return duplicate, regardless of changes to its content; the original is retained. This lesson does not yet audit conflicting event payloads. The event and pending event work are stored in the same SQLite write transaction, before acknowledgment. The pending work has no consumer yet. A successful authenticated event contact updates last_seen_at, not last_reading_at. Events are evidence; arriving late does not overwrite the independent latest sync state.

The new tables are device_events, pending_event_work, device_time_anchors. DeviceEvent stores original_ts, effective ts, ts_source, received_at, data JSON, identity and pond at receipt. Event identifiers are canonical decimal boot-counter with no leading zeros and nonnegative counter up to signed 64-bit. The boot self_test format chosen where unspecified is [{"name":"clock","result":"pass"}]; confirm exact encoding and calibration nullable fields with firmware team. Calibration event parameters are validated structurally, not clinically/chemically approved.

## Time reconstruction

A reliable reported sync time anchor (time_valid, same boot, uncertainty 0–2 s, anchor uptime <= current uptime) can map monotonic uptime to UTC:
estimated_ts = anchor_utc + (event_or_reading_uptime - anchor_uptime).
This implementation additionally ignores anchors whose projected sync time differs from server receipt by more than 5 min (local plausibility guard; not proof of 2s clock accuracy). Anchors are stored per device and boot, retaining latest by anchor uptime. Estimation uses only identical device+boot, refuses overflow or estimates beyond original receipt by >5 min, and never substitutes receipt for sample time. Both new readings and events can be estimated at insertion; a later reliable same-boot anchor repairs previously unknown timestamps. Original event ts stays null; readings retain time_unsynced flag. Existing known and estimated timestamps are not overwritten. Day 10/11 sync snapshots are not retroactively trusted; obtain a new qualifying sync. No anchor history or independent time accuracy/drift measurement yet.

## Test results and boundaries

26 new automated tests + 60 regression tests = 86 passed. Tested all 15 event types, retry/mixed batch, validation, isolation, unknown and same/different boot timestamps, reading estimation and durable enqueue. Live local Uvicorn smoke tested Day 11 -> Day 12 migration, preserved prior settings/token/queued command, and confirmed two accepted then two duplicate responses. Development environment Linux Python 3.12 with FastAPI 0.141.1, Pydantic 2.13.4 and HTTPX 0.28.1. Original requirements pins remain unchanged; verify on Windows.

Local demonstration only. No alert evaluation or external delivery, no user authentication or dashboard integration, no physical deployment or production TLS/rate limiting. No claim of complete specification compliance or hardware acceptance. No background cleanup of event work, retention policy or time-anchor history. Event timestamps supplied by devices are checked structurally; further clock drift and plausibility validation are needed. Offline historical event alert policy remains to be implemented. 
Suggested Git commit: Day 12: add idempotent device event reporting and time anchors
