# Day 14 — Alert management and notification planning (Task 7.4, part 2)

## Implementation

- Migration 006 adds notification_settings, notification_outbox, notification_attempts and alert_notes. It keeps all existing readings, credentials and alerts.
- The reading-rule transaction now queues a notification when an alert is raised or escalated, or an eligible alert reopens or clears. Historical alerts never schedule notifications.
- Reopening within 10 minutes of the clearing sample (inclusive) reuses the original record, resets acknowledgement, increments reopen_count, stores the new evidence and retains the history. After 10 minutes a new record is created. A reopening at higher severity bypasses ordinary suppression, to prioritize critical changes.
- Trusted local `backend.alert_admin` CLI records acknowledgement actor/time, prevents duplicate acknowledgement, and permits notes on any alert. These actor labels are not authenticated identities. No operator HTTP endpoint is exposed before real user authentication and authorization are implemented.
- Default 30-minute repeat interval, editable per pond to 5–240 minutes via trusted local CLI. Only Open, live alerts receive ordinary reminders; a pending notice suppresses another reminder. Ordinary logical notification plans capped at 4 per alert (failed attempts count toward the logical-plan budget, while cancelled/unattempted plans do not); severity increases bypass the ordinary cap and window. Suppression after an existing notice uses its latest planned/attempted time. Recovery is a separate message only when a raising/reminder/escalation/reopening notice was simulated successfully in that lifecycle cycle.
- Stale queued notices are cancelled after acknowledgement, clear, severity change or reopening. Clearing an alert and creating its recovery task is atomic.
- The simulator records success/failure in SQLite, retries failed attempts after 30 s, 2 min and 10 min from each failure; after four total attempts the notice remains in the outbox as failed. Restarting the worker does not reset retries. The field notify_count counts simulated successful non-recovery deliveries, never human reads. No real message leaves the computer.
- One-node-per-pond prototype: ordinary reminders use pond/type/parameter suppression, while separate newly raised records are queued independently. Multi-node coordination, real authenticated users, external provider integration, bilingual rendered messages and links, quiet hours, real delivery receipts, fallback channel, secondary contact escalation, disable/mute and device-offline checks remain outstanding. The worker is manual/local and the real delivery SLA is not certified.

## Practical work (Windows PowerShell, existing .venv active, project root)

Merge the archive into the project, preserving frontend, version control, .venv, ignore file and saved databases. Stop previous backend processes first.

```powershell
py -m unittest discover -s tests -v
py -m experiments.day14_lifecycle_demo
```

Expected: 133 tests pass. The lifecycle demo uses a temporary DB and its own virtual clock, no server process, no real device token and no network. It deletes only the temporary DB it created. See two alert IDs in total; the first reopened once, with four simulated ordinary notifications, a recorded acknowledgement, escalation, downgrade, recovery and note.

Optional live local HTTP practice using fresh isolated DB, never an existing database:

Terminal 1:
```powershell
$env:AQUA_DB_PATH = Join-Path $PWD "data\day14-demo.db"
py -m backend.setup_demo
py -m backend.setup_alert_demo
py -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```
Use the new token privately. In terminal 2, activate .venv, select exactly the same DB path, run:
```powershell
$env:AQUA_DB_PATH = Join-Path $PWD "data\day14-demo.db"
$env:AQUA_DEVICE_TOKEN = Read-Host "Enter demo token"
py -m experiments.send_alert_demo --warning-only
py -m backend.rule_worker
py -m backend.notification_worker
py -m backend.alert_admin list
```
Copy the actual ID from the JSON output (not the pond ID):
```powershell
$alertId = Read-Host "Enter alert ID"
py -m backend.alert_admin ack $alertId --actor Phoenix
py -m backend.alert_admin note $alertId --actor Phoenix "Checking pond conditions."
py -m backend.alert_admin list
```
Check state acknowledged. For repeated simulation use a fresh database name (both terminals). Stop server, clear temporary environment variables in the respective terminals, leave data untracked. To migrate the normal saved DB separately, back it up first, then run `py -m backend.database` with no demo DB environment override and no other writers.

```powershell
git status
git add backend config experiments tests docs
git diff --cached --stat
git commit -m "Day 14: manage alert lifecycle and notification outbox"
git push
```

## Verification
133 automated tests passed (109 existing + 24 added), deterministic lifecycle demo passed, real loopback HTTP warning-only upload, simulator and CLI acknowledgement verified against a database upgraded from Day 13. Tested on Linux/Python 3.12 with installed dependencies (FastAPI 0.141.1, Pydantic 2.13.4, httpx 0.28.1, Uvicorn 0.52.1); exact pinned dependencies and Windows still require user verification. TestClient warning in the test environment is a dependency deprecation warning, not a failing test. No deployment or real provider tested. Demonstration water-quality limits remain unreviewed and unsuitable for operating a real pond.
