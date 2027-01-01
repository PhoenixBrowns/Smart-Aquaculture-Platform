# Day 13 — Persistent alert rules (Task 7.4, part 1)

## What changed

- Migration 005 stores pond-specific limits, counters, alert records, transition/evidence history and processed-reading receipts.
- `config/demo_limits.json` holds the requirements document's **unreviewed example test values**, not operational thresholds or species advice. The seeder does not overwrite existing limits.
- The rule worker consumes the existing pending-reading queue transactionally. A reading is marked evaluated and removed from the queue in the same commit as its alert changes. Duplicate uploads do not cause duplicate evaluations.
- Warning after 3 consecutive valid warning readings; Critical after 2 consecutive valid critical readings. Faulty values neither count nor interrupt limit persistence; gaps greater than 3 sampling intervals reset counters. Sensor fault warning after 3 consecutive explicit fault statuses; clear after 3 healthy readings (prototype decision).
- Three qualifying valid recovery readings and hysteresis are required. Critical may downgrade while retaining acknowledgement, or clear directly if warning recovery is also satisfied. Escalation clears acknowledgement.
- Late (sample age exceeding 15 minutes at receipt or evaluation, or behind the live evaluation cursor) uses isolated historical counters and records; older out-of-order historical samples are logged as not replayed. Unknown timestamps wait until reconstructed. Historical recomputation is not implemented.
- Counters and alerts are scoped to pond, device, parameter and live/historical lane. The present project uses a single demo node per pond. No alerts control hardware.

## Windows PowerShell practical work (from project root with activated .venv)

Merge the archive folders into the existing project, preserving frontend files, .git, .venv, .gitignore and your data. Do not delete your existing database. Stop previous backend processes.

Run tests before switching to a fresh demo database:

```powershell
py -m unittest discover -s tests -v
```

Use a fresh isolated test database. If this file already exists choose another unused name in **both** terminals.

Terminal 1:

```powershell
$env:AQUA_DB_PATH = Join-Path $PWD "data\day13-demo.db"
py -m backend.setup_demo
py -m backend.setup_alert_demo
py -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Copy the newly printed token privately. In a second PowerShell terminal, open the same project folder and activate the same .venv, then:

```powershell
$env:AQUA_DB_PATH = Join-Path $PWD "data\day13-demo.db"
$env:AQUA_DEVICE_TOKEN = Read-Host "Enter the demo device token"
py -m experiments.send_alert_demo
py -m backend.rule_worker
py -m experiments.inspect_alerts
```

Expected: first upload 11 accepted, retry 11 duplicates, 11 processed, pending 0, one cleared warning record and four transitions raised warning, escalated critical, downgraded warning, cleared. For continuous local processing use `py -m backend.rule_worker --watch` in a separate terminal pointed at the same database.

Stop the server with Ctrl+C. Clear the temporary environment variables from each terminal that set them, with `Remove-Item Env:AQUA_DB_PATH` and (second terminal) `Remove-Item Env:AQUA_DEVICE_TOKEN`. Migration can be applied to the normal project database separately via `py -m backend.database` after closing other writers and backing up your data. Keep tokens/databases out of source control.

```powershell
git status
git add backend config experiments tests docs
git diff --cached --stat
git commit -m "Day 13: add persistent alert rules"
```

## Scope and verification

109 automated tests (86 regression + 23 new) passed in Linux/Python 3.12. Real loopback HTTP demo verified with a Day 12 database upgraded to migration 005. Windows execution remains to be checked by Phoenix. This is only the first part of Task 7.4. No deployment, dashboard binding, user acknowledgement API, 10-minute reopening, notification delivery, repeat suppression, timer checks, rate rules, manual tests, or species-specific/dynamic thresholds yet. The manual worker is not an always-on service; the 5-second acceptance target has not been certified. Do not deploy the demonstration values to a real pond.
