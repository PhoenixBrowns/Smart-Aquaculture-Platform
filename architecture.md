# Aqua Monitor — Software architecture v0.1

**Team 10 · Phoenix · Task 5.3 (design platform data and rules)**  
**Status:** Draft for team review; not an implemented or verified cloud system.  
**Basis:** Product and Prototype Requirements Specification v4.0 (19 October 2026), sections 4.1.1–4.1.5 and Appendix E; Team 10 block diagram; Aqua Monitor UI prototype v0.5.

## 1. Scope and boundaries

- Prototype: one farm, one freshwater pond/tub, one physical node and one account with owner/operator/technician rights.
- Automatic channels: temperature, pH, relative turbidity. Manual: TAN and DO; calculated NH3-N. Relative turbidity is a 0–100 index, not NTU.
- Web interface: English default proposed by Phoenix, with complete Vietnamese support and account language preference. English is a retained Should feature, subject to team confirmation; Vietnamese is mandatory.
- One DC aerator output and one external notification channel. Optional analytics are subject to retained Should features and approved omissions.
- Firmware, physical switching, offline buffering and local safety priorities are owned by the node team, not by the web application. The cloud must not bypass local safety or infer motor operation from a command result.

## 2. Proposed logical architecture

```mermaid
flowchart LR
    S[Water sensors] --> N[Node controller / firmware]
    N --> A[Local aerator output]
    U[Farmer / operator] <--> B[Browser dashboard]
    N -->|HTTPS POST readings, sync, results, events| API[Device API]
    API -->|HTTPS responses: acknowledgements, settings, commands| N
    B <-->|HTTPS: user requests and responses| WEB[Web API]
    subgraph Cloud platform
        API --> V[Authentication and validation]
        WEB --> V
        V --> ING[Ingestion and application services]
        ING <--> DB[(Persistent database)]
        ING --> R[Alert rules and command management]
        R <--> DB
        R --> M[Notification worker]
        ING -.-> AN[Retained analytics]
        AN <--> DB
    end
    M -->|External channel| U
```

The arrows returning to the node represent responses to node-initiated requests, not direct inbound connections to the node. A modular monolith (one deployable backend with separate internal modules and a database) is proposed for the semester prototype. The framework, cloud host, database engine, user-auth implementation and notification provider are not yet selected (Task 6.2).

## 3. Interfaces and ownership

| Block diagram interface | Meaning | Software design implication |
|---|---|---|
| C3 | Node to cloud readings/status | Device API receives uploads and sync state |
| C4 | Cloud to node requests/settings | Return pending commands and newer settings in sync responses |
| C5 | Cloud to dashboard data/status/alerts | Browser reads web API; accepted readings visible within 5 s |
| C6 | Dashboard to cloud requests/limits/manual results | Web API validates user permissions and input |
| C7 | Dashboard and user view/input | Bilingual responsive UI |
| C8 | Cloud to user notifications | External delivery separate from dashboard alert records |

## 4. Fixed node API contract (specification 4.1.2)

All requests are initiated by the node, HTTPS only (TLS 1.2+), JSON UTF-8, Content-Type: application/json, Authorization: Bearer <device token>. The token is unique to one device and stored only as a hash by the cloud. Do not place device credentials in browser files or Git.

| Method and path | Purpose | Default timing |
|---|---|---|
| POST /v1/device/readings | Upload 1–100 readings | Every sampling interval (60 s default), plus backlog |
| POST /v1/device/sync | Send node state; receive settings, commands and time | Every 30 s by default, after boot; 5 s during calibration |
| POST /v1/device/commands/{command_id}/result | Report command outcome | After handling a command |
| POST /v1/device/events | Upload 1–50 events | When events occur |

Firmware image download is future-product-only. See sections 4.1.2.4–7 for all required fields; this document does not redefine them. Body limit 64 KiB; node response timeout 15 s. Unknown optional fields must not cause rejection. Timestamps use UTC RFC 3339 with milliseconds and Z; null indicates unavailable measurement, not zero. Reading uniqueness is (device_id, boot_id, seq), event uniqueness is (device_id, event_id), command identity is command_id. Retries must be idempotent. A machine-readable interface description is a separate required deliverable (API-013).

### Reading example (from specification p.23; sample, not actual data)

```json
{"device_id":"a1b2c3d4e5f6","fw":"1.0.3","readings":[{"boot_id":12,"seq":4801,"ts":"2026-10-15T03:20:15.000Z","uptime_s":288060,"interval_s":60,"values":{"temp_c":28.4,"ph":7.62,"turb_pct":18},"status":{"temp_c":"ok","ph":"ok","turb_pct":"ok"},"cal_id":3,"cal_overdue":[],"outputs":[{"id":1,"requested_state":"on","disconnect_state":"unknown","mode":"auto","source":"auto"}],"flags":[]}]}
```

```json
{"server_time":"2026-10-15T03:20:15.412Z","results":[{"boot_id":12,"seq":4801,"result":"accepted"}]}
```

HTTP 200 means the batch request is valid, not necessarily that every reading was accepted. Each result can be accepted, duplicate or rejected. The cloud stores a reading durably before acknowledging acceptance. See 4.1.2.9 for error and retry contracts.

## 5. Browser API — proposed, not a specification contract

The browser API is separate from the device API and uses user authentication, not the device token. The exact paths below are candidates for review. Final schemas, permissions and error formats are to be designed in later sessions.

| Candidate method/path | Use |
|---|---|
| GET /v1/web/ponds/{pond_id}/overview | Current readings, status, alerts and output request |
| GET /v1/web/ponds/{pond_id}/readings | History by parameter and period |
| GET /v1/web/ponds/{pond_id}/alerts | Alert list |
| POST /v1/web/alerts/{alert_id}/acknowledge | Acknowledge alert |
| POST /v1/web/ponds/{pond_id}/manual-tests | Enter TAN or DO |
| PATCH /v1/web/ponds/{pond_id}/limits | Update authorized limits |
| POST /v1/web/ponds/{pond_id}/commands | Create authorized command |
| GET /v1/web/commands/{command_id} | Command lifecycle and late results |
| GET /v1/web/devices/{device_id} | Device status, events and calibration progress |

Authentication, account, farm, calibration and notification endpoints still require design. Proposed frontend updates: polling at a suitable interval or a push mechanism; measure the accepted-reading-to-open-dashboard target of 5 s before selecting the final approach. A server-side permission check is required for every action.

## 6. Data flow A — sensor reading

1. Node samples and locally records the reading, including identity, time, values, quality and output request.
2. Node uploads a batch. Cloud authenticates device, validates schema and values, and checks for duplicates.
3. Cloud durably stores valid new readings, evaluates alert rules, then starts retained analytics without waiting for them (CLD-001/002). A duplicate must not generate duplicate alerts.
4. Cloud returns per-reading results; node removes accepted, duplicate and permanently rejected records from the pending queue and records permanent rejections.
5. Browser obtains updated readings via web API; new accepted readings must be visible within 5 s.
6. Notification worker delivers eligible alert notifications independently; notification failures must not erase the alert or reading.

Track last_seen_at separately from last_reading_at. Store actual measurement time separately from receipt time. For unsynchronised time, only reconstruct from a reliable same-device, same-boot anchor; otherwise keep null. Backfilled readings arriving more than 15 minutes late are retained and may create historical alerts marked late, but no new push notification.

## 7. Data flow B — aerator request

1. Farmer selects On/Off and confirms 1, 4, 12 or 24 hours, or selects Auto.
2. Browser sends a user-authenticated request. Backend checks permissions, parameters and target device, records the command with a unique ID and queued state.
3. Node initiates its next sync. Backend returns eligible commands (oldest first, not expired) with settings if newer.
4. Node checks local safety priorities and command expiry before applying the request. Physical disconnect takes precedence. Node reports result to the result endpoint.
5. Backend records lifecycle and result; UI displays status, mode and output request without claiming physical motor operation when feedback is unknown.

Default sync interval: 30 s. Authorised connected command application target: 60 s under default settings subject to safety. Aerator command start deadline: 10 min. Manual duration is separate from that start deadline. Handle late and conflicting results without overwriting terminal history (4.1.2.6). Never expose device tokens to the browser.

## 8. Logical data groups (design overview)

The full logical model in section 4.1.4 governs implementation; this grouping is not a complete schema.

| Group | Entities |
|---|---|
| Ownership and identity | Farm, User, Membership, Pond, SpeciesPreset, LimitSet |
| Node identity and state | Device, DeviceCredential, DeviceState, DeviceSettings, DeviceEvent |
| Measurements | Reading, ManualTest, ReadingAggregate (if retained) |
| Alerts | Alert, AlertHistory |
| Remote actions | Command, CommandResult, CalibrationRecord |
| External messages | NotificationChannel, NotificationLog |
| Accountability | AuditLog |
| Conditional analytics | AnalyticsResult, DailySummary |

Use database uniqueness constraints and foreign keys or equivalent enforcement; preserve farm ownership, timestamps, quality flags and input provenance. Store passwords as appropriate salted adaptive/memory-hard hashes, never plaintext. Raw prototype readings retention default 90 days, subject to aggregate prerequisite and approved omission plan. Detailed schema and rules are next session's work.

## 9. Open decisions / integration questions

- Confirm with Lam the v4.0 device contract, firmware identifiers, credential provisioning, sample and sync defaults, command expiry, retry semantics and calibration data.
- Confirm with project lead the retained Should features, reviewed species preset and approved prototype scope. Do not treat illustrative thresholds as verified biological safety limits.
- Choose hosting, database, backend framework, user authentication and one external notification provider at Task 6.2; check free-tier limits and availability then.
- Choose browser update strategy and design complete web API contract. Keep device and browser credentials separate.
- Verify deployment HTTPS, actual latency, fault handling, recovery and 72-hour operation in later tasks. Local HTTP is only for isolated development with simulated data, not a compliant node deployment.
- Confirm final account language behavior and native-speaker review of Vietnamese labels.

## 10. Completion status

Architecture draft only. No changes to v0.5 frontend files; no physical testing or cloud deployment performed. Task 5.3 remains in progress until detailed data model, rules and interface review are complete.
