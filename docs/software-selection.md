# Task 6.2 — Software selection and development setup (draft v0.1)
Date: 2026-12-14. Owner: Phoenix. Status: local selections proposed; deployment and notification candidates pending approval and verification.

## Requirements and constraints
Basis: Team 10 specification v4.0, 19 Oct 2026. API-001–005 and API-013 require versioned HTTPS device endpoints, validation, retry safety and machine-readable interface documentation. DAT-001–010 govern persistent data, uniqueness, UTC timestamps, migrations, credentials and seed data. CLD-015 requires minute-based timer checks; CLD-021 requires a chat-app notification channel; CLD-022 requires proof of channel ownership. CLD-068 disallows evading provider restrictions. NFR-021 and Appendix E target no recurring cost. TST-029 requires a 72-hour integrated run. Appendix A and blockers B3/B4 require comparative evidence and actual suitability checks before integration.

## Local stack (proposed for implementation)
- Vanilla HTML/CSS/JS: reuse v0.5; English default with Vietnamese required. No new frontend framework.
- Python 3.11+ and FastAPI with Pydantic validation and Uvicorn. Flask is lightweight but needs additional validation/schema tooling; Django provides ORM/auth but is heavier for this API-first learning project. FastAPI's OpenAPI support helps API-013 but does not itself establish contract compliance. Authentication and permissions remain to implement using maintained mechanisms.
- SQLite file for local development, foreign keys enabled, transactions and versioned migrations. PostgreSQL is the cloud database candidate; SQLite SQL is not automatically portable. Adopt portable repository functions and migrations; verify integration and integrity on actual PostgreSQL before deployment. Do not store SQLite on ephemeral cloud disk.
- Git and VS Code; Python venv; pinned direct dependencies and test dependencies. No real secrets in Git. Commit reproducible migration scripts; store credentials server-side with appropriate hashes/encryption per specification.

## Cloud comparison (provider pages checked 2026-12-14)
| Candidate | Benefits | Constraints / verification |
|---|---|---|
| Render Free web service + external PostgreSQL | Simple Python deployment, managed HTTPS, 750 shared instance-hours/month | Sleeps after 15 min of no inbound traffic; local filesystem ephemeral; free Render PostgreSQL expires after 30 days. Not selected for unattended monitoring without a permitted, tested scheduling solution. |
| Google Cloud Run request-based + Cloud Scheduler + Supabase PostgreSQL Free | Managed HTTPS, external minute timer possible, three free Scheduler jobs per billing account/month, PostgreSQL separated from compute | Billing account and possible overage charges; cold starts, Scheduler jitter, failed deliveries, quotas, region, privacy, database reachability and auth still need validation. No deployment/billing action taken. Candidate only. |
| Neon Free PostgreSQL | Managed PostgreSQL and 1 GB/project, 100 CU-hours/project/month as published | Sustained polls can prevent idle suspension; illustrative 0.25 CU x 720 h = 180 CU-hours >100. Not primary candidate without a measured budget. |
| Supabase Free PostgreSQL | 500 MB database, two free projects, dedicated PostgreSQL | Pauses after insufficient activity over a week, finite resource quotas; verify actual growth and connection limits. Candidate only. |

Projected single-node default traffic: 43,200 reading uploads + 86,400 sync calls per 30 days, plus 43,200 minute scheduler calls = 172,800 baseline HTTP requests, excluding browser, calibration, retries, events and other jobs. Raw readings estimated 6–13 MB/month in specification, not measured storage; indexes and all other tables add overhead. Request count alone cannot prove zero cost. Select a region near deployment after actual tests, evaluate data handling, confirm licensing/terms and one-year ownership costs, record approved spending limits and actual provider allowance before deploying. Cloud Run + Scheduler + Supabase is a candidate, not a commitment or verified free solution. A permitted scheduler must genuinely evaluate offline conditions, not artificially keep a service awake. If no suitable free hosted configuration is approved, use local controlled lab testing and escalate the hosting decision rather than silently waive mandatory targets.

## Chat-app selection
Telegram Bot API is a technical candidate: ordinary bot messaging is free subject to rate limits; users must initiate interaction first. Vietnam had documented access restrictions in 2025; present reachability and legal suitability must be checked with team and intended users before selection. Evaluate a locally accessible alternative (e.g. Zalo OA or another approved chat app), including pricing, onboarding, ownership verification and delivery success. No bot or account created. Email alone does not satisfy CLD-021. Never send real tokens to source control or the browser.

## Local milestone
The /health and /demo/reading endpoints are explicitly teaching endpoints, not the mandatory device API. POST validates plausible ranges and echoes a preview without storing or controlling anything. Default FastAPI validation response is 422, not the device API error contract. Bind locally only; no real device traffic, public deployment or credentials. Future chapters implement the exact /v1/device/* contract, persistent storage, auth, timers, alerting and command handling. Automated local tests cover health, sample, valid/invalid preview and OpenAPI only.

## Official references / evidence
- https://fastapi.tiangolo.com/tutorial/first-steps/
- https://flask.palletsprojects.com/en/stable/
- https://render.com/docs/free
- https://cloud.google.com/run/pricing
- https://cloud.google.com/scheduler/pricing
- https://supabase.com/pricing
- https://supabase.com/kb/faqs/platform/free-postgres-for-side-projects
- https://neon.com/faqs
- https://core.telegram.org/bots/api
- https://core.telegram.org/bots
- https://explorer.ooni.org/findings/2025-vietnam-blocked-telegram
