# Day 10 — Device synchronization milestone

Task 7.2 | Aqua Monitor backend 0.3.0 | local development only

## Install (Windows, VS Code PowerShell)

Stop the running local Uvicorn server with Ctrl+C. Before replacing code, commit or back up your current code, and if the default database exists back it up offline (if using a custom AQUA_DB_PATH, back up that database instead). Never commit data/ or .venv/.

This archive is a cumulative Day 8–10 backend package. Merge its backend/, experiments/, tests/, docs/ into the existing repository, replacing files supplied by this archive; keep the frontend, .gitignore, .venv, data and other files. If you customized overlapping files, compare and merge the changes rather than blindly replacing. requirements.txt and requirements-dev.txt are unchanged from Day 8, supplied for recovery.

Open the terminal in smart-aquaculture-platform, activate .venv if needed, and run:
```powershell
py -m pip install -r requirements-dev.txt
py -m backend.setup_sync_demo
```
The second command runs migrations 001 and 002 when absent, then adds simulation-only settings version 1 to the existing demo device. It does not regenerate the token, replace existing settings, or delete readings. If there is no demo device, run py -m backend.setup_demo once, save the token privately, then run py -m backend.setup_sync_demo again. If your device exists but you lost the token, ask for safe recovery; do not delete your database.

Start the server (loopback only):
```powershell
py -m uvicorn backend.main:app --reload --port 8001
```
In another activated terminal, from the same repo root (and same AQUA_DB_PATH if customized):
```powershell
$env:AQUA_DEVICE_TOKEN = Read-Host "Enter device token"
py -m experiments.send_sync
py -m experiments.inspect_sync
py -m experiments.send_reading
py -m experiments.inspect_readings
py -m unittest discover -s tests -v
Remove-Item Env:AQUA_DEVICE_TOKEN
```

Expected: first sync receives settings version 1, second sync reports that version and receives settings null. Both return next_poll_s=30, commands=[], firmware=null. Inspector shows status and both timestamps, which are separate: last_seen_at is authenticated device contact, last_reading_at is when the most recent accepted reading upload arrived. If never uploaded, last_reading_at is null. The script sends two requests immediately, not every 30 seconds; the firmware will be responsible for polling and actually applying settings.

## Implementation

- Specification v4.0, 4.1.2.5 and CLD-004. Sync request fields validated with Pydantic, including required nullable fields, missing-vs-null tracking, output/channel uniqueness, mode/expiry rules and same-boot time anchor consistency.
- Shared request authentication and bounded JSON parsing extracted from the reading endpoint. A valid active credential updates last_seen_at before parsing; unauthorized or disabled requests do not. Both endpoints recheck credentials in the transaction before writing state. Reading ingestion still has separate receipt time.
- Migration 002 creates device_sync_state (latest sync JSON snapshot plus receipt time) and device_settings (versioned whole settings snapshots). The original migration is unchanged. New migrations execute transactionally in order; existing data and token hashes are preserved.
- State merges validated fields actually supplied; absent optional results_pending does not clear an existing list, while an explicit empty list does. Required null calibration_progress clears the active session indicator. Reading-only requests do not erase sync state.
- The demo settings version is 1: 60s sample, 30s poll, 120s fail-safe delay, +420 min local time. Demo channels temp_c/ph/turb_pct have sample calibration limits 14d. All critical limits null and schedules empty; these are placeholders, NOT approved pond settings. No output is actuated. Sync sends the latest settings only if the reported version is older, with the server's configured poll interval or 30s without settings, temporarily 5s during reported active calibration.
- Tests include 21 new tests and 19 earlier tests (40 total), including real SQLite migration upgrade, identity rejection, repeat sync, version comparison and independent timestamps. Also tested CLI tools against a live local Uvicorn server.

## Known boundaries

Local demo only, no real-device deployment. Commands always empty; result/event endpoints, command lifecycle and timing tests, alert engine, account authentication, cloud deployment, hardware integration and dashboard integration remain pending. No settings edit API, full validation of administrator-authored settings, actual settings application acknowledgement beyond reported version, proper calibration session tracking/permissions or display latency testing. Time-anchor snapshot is validated but NOT used to repair historical timestamps; no anchor history or stale/out-of-order status handling yet. Reading requests preserve the sync snapshot; they do not yet update all reported status fields from readings. Additional CLD-004 device endpoints remain unimplemented. Calibration result structure and timestamp validation are local subset interpretations; confirm with firmware team. No TLS, gzip, rate-limiting or production security/availability checks. No real motor operation feedback inferred from the requested output state. Do not use these demo settings for live pond operation.

Git suggested message: Day 10: add authenticated device sync and versioned settings
