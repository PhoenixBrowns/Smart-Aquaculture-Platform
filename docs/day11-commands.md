# Day 11 — Remote command management

Task 7.2 / Task 7.4 | Aero command path | local backend v0.4.0

## Install and verify (Windows PowerShell)

This cumulative package contains backend, experiments, tests, documentation and requirements from Days 8–11. Stop Uvicorn with Ctrl+C and back up your code and database before replacing overlapping code files. Merge folders; preserve frontend files, .venv, data, .gitignore and any user edits. There are no new dependencies. If necessary, activate .venv and install requirements-dev.txt.

From the project root:
```powershell
py -m backend.database
py -m backend.setup_sync_demo
py -m uvicorn backend.main:app --reload --port 8001
```

The first command applies schema migration 003. The second is safe to repeat and preserves existing settings. If the demo device does not exist yet, use the Day 9 setup instructions once, privately save its token and then run the settings setup again. Reuse existing tokens. Never delete the old database to upgrade it.

In a second activated terminal (same project root and AQUA_DB_PATH if customized):
```powershell
$env:AQUA_DEVICE_TOKEN = Read-Host "Enter device token"
py -m experiments.queue_command create manual_on --duration 900
py -m experiments.inspect_commands
py -m experiments.simulate_commands
py -m experiments.inspect_commands
py -m experiments.queue_command create manual_off --duration 900
py -m experiments.simulate_commands --reject
py -m unittest discover -s tests -v
Remove-Item Env:AQUA_DEVICE_TOKEN
```

Expected: queued -> delivered -> done, then a separate rejected command; repeated sync returns the same outstanding command ID; identical result retries return 200 and retain one report per command. The simulator stores a separate node-local demonstration ledger under data/ by default; no actuator is connected or controlled. Do not commit data/ or tokens. The simulation's reported mode and expiry are illustrative; its durable effect counter tracks a simulated application, not a running motor.

## Design and requirements mapping

Specification v4.0, sections 4.1.2.5–6 and 4.1.3.6. New migration 003 creates commands, command_history, command_results. Original migrations are unchanged. A local, trusted CLI stands in for a future authenticated web user; it checks active device and configured output and records a local actor name. No public user command endpoint is introduced.

Only aerator_set is supported. Creation generates a UUID, records parameters and a 10-minute start deadline, then cancels older queued commands for the same device/output, retaining the superseded_by link. Manual duration is 60–86400 s or null (default 86400 s); auto requires null in this implementation. Queued-only cancellation is supported by experiments.queue_command cancel COMMAND_ID. Sync marks first delivery and sends queued/delivered/unconfirmed commands oldest first, retrying until terminal or expiry. State and history commit before response; delivery means server offered the command, not device receipt. Timed transitions are evaluated on queue creation, cancellation, sync, result, or inspection: after 90 s without result delivered becomes unconfirmed; unresolved commands become expired at the start deadline. No background scheduler yet.

Authenticated result endpoint POST /v1/device/commands/{command_id}/result validates identity, ownership, schema and credential; original validated result, received time and disposition are retained. Identical canonical report fingerprints return their original status (200 or 409). First late result on expired/cancelled command is retained without changing terminal state. Different later result is logged as conflict before returning 409. A result for an undelivered queued command is rejected. A command belonging to another device is reported as not found. Result records capture reported completion time separately from receipt; unknown UTC requires boot_id and uptime_s. Report claims are not proof of motor operation.

The simulator sends sync twice before acknowledging, applies a simulated effect once using a durable local SQLite ledger, then reports and retries the same result. It rejects at/after the start deadline, calculates a simulated manual expiry from successful application time, and optionally reports a simulated safety refusal. It is not firmware and does not implement actual scheduling, local overrides, default ON or fail-safe hardware, clock synchronization, or crash-consistent real-world actuator control.

## Testing and limitations

60 automated tests passed (20 new plus 40 prior). Live loopback smoke test ran a Day 10 -> Day 11 upgrade, verified token hash and settings preserved, exercised successful simulated application and safety rejection, and checked duplicate result handling and durable simulator counter. Tests use temporary databases. Tested in Linux Python 3.12 with FastAPI 0.141.1, Pydantic 2.13.4, HTTPX 0.28.1; dependency pins from Day 8 remain unchanged. Verify on Windows.

Local demonstration only. No public deployment or physical pond use. Production user roles/authorization and rate limits, authenticated user identity/audit, automatic deadline scheduler, real node durable effects and safety priorities, device event endpoint, calibration/reboot commands, monitoring of command timing and 60-second hardware acceptance, retention policy, UI, TLS, alerts and secure deployment remain pending. The simulator is an operator-driven test, not a periodic controller. Existing demo thresholds and schedules are not approved pond settings. No actuator operation is inferred from a command result.

Suggested commit: Day 11: add durable aerator command lifecycle
