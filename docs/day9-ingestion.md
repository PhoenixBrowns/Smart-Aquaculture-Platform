# Day 9 — Local reading ingestion milestone

Task 7.2 | Aqua Monitor backend 0.2.0 (local development only)

## Setup (Windows PowerShell, from repository root)

Keep Day 8 requirements and all frontend files. Extract this ZIP into the existing repository, replacing backend/main.py only; other packaged files are additions. Activate `.venv` if needed. Add `data/` to .gitignore (the DB contains credential hashes and data). Do not expose the development server to the LAN or internet.

1. `python -m backend.setup_demo` — creates the database, applies migration 001, registers one demo farm/pond/device, prints a random token once. Keep it private. If already provisioned, reuse the previously saved token; no automatic rotation or reset is provided. For a disposable fresh database, set `AQUA_DB_PATH` in both terminals to a new file path before provisioning. Never delete a database containing wanted records.
2. `python -m uvicorn backend.main:app --reload --port 8001` — defaults to loopback; leave running.
3. In another terminal activate the same environment. Set `$env:AQUA_DEVICE_TOKEN = '<token from step 1>'` (replace placeholder; avoid sharing terminal history or screenshots). `python -m experiments.send_reading` sends a simulated batch and retries it unchanged. Expect accepted then duplicate. Remove the environment variable when finished: `Remove-Item Env:AQUA_DEVICE_TOKEN`.
4. `python -m experiments.inspect_readings` — prints count and five most recently inserted records. Restart the server and run the inspector again: data remains. The sender creates a new random boot ID each run to represent a simulated reboot; two sends within one run share the same identity.
5. `python -m unittest discover -s tests -v` — Day 9 has 14 tests; with original Day 8 tests, 19. Tests use temporary databases for Day 9; no physical device needed.

## Design and mapping

Specification v4.0 sections 4.1.2.2–4.1.2.4, 4.1.3.1 and 4.1.4. The local API accepts uncompressed UTF-8 JSON up to 64 KiB, up to 100 reading objects. Authenticated device ID must match the body. Per-reading outcomes retain order. Validated readings insert using the composite unique constraint. A transaction inserts a reading and pending_rule_work atomically and commits before responding accepted. Retry of a valid identical reading returns duplicate and creates no additional work. Foreign keys are enabled on every connection; paired device belongs to its pond's farm. UTC timestamps use milliseconds, NULL time stays unknown. Data and metadata remain in JSON columns. The device token is generated with 32 random bytes, SHA-256 hashed in the DB (appropriate for high-entropy machine tokens, NOT passwords). The demo registration is CLI-only.

Migration 001 creates farms, ponds, devices (temporary combined credential and state fields), readings and pending_rule_work, plus a pond/time index. The migration ledger records applied version 1; running migrate again is a no-op. No historical reading id reuse via AUTOINCREMENT. Never edit a migration already applied; future changes go into a new numbered migration and runner update. To reverse this initial migration: for an empty disposable development database only, stop the app and use a new path (or delete the old empty DB after confirming path). For any valuable DB, back up with SQLite's backup API and use a tested reverse migration or restore the pre-migration backup offline. No destructive rollback command is shipped.

## Boundaries and known gaps

- Local HTTP only; production TLS 1.2+, device credential lifecycle, permissions, full schema, account authentication and secure deployment are not implemented. Never use for live pond operations.
- Only readings endpoint implemented; sync, results, events, command lifecycle and notification engine remain pending. Pending work has no consumer yet; no alerts are actually evaluated and no timing guarantee is made. No stale-data logic, same-boot timestamp reconstruction or historical-alert handling yet. Last-seen updates on valid authenticated batches (not all requests). Last-reading time currently represents most recent accepted upload receipt, not sample freshness. Firmware field validated but not retained in device state. Full output/channel invariants, gzip, rate limits, conflict handling on changed duplicate payloads, calibration semantics and device settings are not complete. Default FastAPI OpenAPI does not yet fully describe the manually parsed device body, security and response contract. Error responses for unhandled server faults also need normalization. No production performance or durability/power-loss qualification. Local DB access is synchronous; production concurrency and deployment architecture must be revisited.
- Pending work table is a proposed implementation choice, not a spec entity. Credential/state combined in devices for this milestone; future migration will expand these to meet logical model. Example IDs and simulated measurements do not imply approved species limits.
- No frontend changes; dashboard still simulated. Inspector is a local operator tool, not a browser API. The local environment's dependency versions are those from Day 8.
