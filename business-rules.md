# Aqua Monitor — Platform business rules v0.1

Task 5.3 | Phoenix | Draft for team review

Source: Team 10 Product and Prototype Requirements Specification v4.0 (19 October 2026), sections 4.1.1, 4.1.2, 4.1.3 and Appendix E. This document is a design companion, not a replacement for the specification or evidence of verification. Scope: cloud platform; local aerator priorities remain with firmware. No species limits are approved here.

## 1. Reading ingestion and display

1. Authenticate device, check permissions and validate schema and values.
2. Durably store accepted readings with device/boot/sequence identity and quality flags. Duplicate retries must not duplicate alerts.
3. Evaluate alerts within 5 seconds of acceptance; launch retained analytics without waiting for them. Display accepted data within 5 seconds.
4. Track last_seen_at independently from last_reading_at. Reconstruct unknown timestamps only from a reliable same-device, same-boot UTC/uptime anchor. Otherwise retain unknown measurement time and separate receipt time.
5. If measurement arrives more than 15 minutes after sampling, store it in chronological history, mark any detected historical alert as late, and do not send a new push notification for it (CLD-006).

Classification (DOM-008/009; section 4.1.1.5): critical at or beyond critical bounds, warning at or beyond warning bounds inside critical bounds, good strictly inside warning bounds. Faulty, missing or stale values must not appear as normal measurements. Automatic stale age is greater than max(5 minutes, 3 sampling intervals); manual samples use a configurable age, default 24 hours. Overall display priority: critical, warning, missing/stale required data, good. Optional missing channels are separate. Limits and positive hysteresis are per pond and parameter; reject incorrectly ordered bounds (ignore null limits). The prototype example preset must be labelled unreviewed; obtain expert review before live fish use.

## 2. Alert rules (CLD-010–018)

| Rule | Trigger / persistence | Severity |
|---|---|---|
| limit_breach | 3 consecutive valid warning readings | warning |
| limit_breach | 2 consecutive valid critical readings | critical |
| sensor_fault | 3 consecutive faulty channel reports | warning |
| device_offline | no reading and no sync for default 15 min; timer checks at least each minute; clears on next reading or sync | warning, critical after 60 min |
| calibration_overdue | daily evaluation while flagged | info, warning after 7 more days |
| manual_test_limit | limit breach at manual entry or calculation | warning or critical |
| rate_of_change | retained Should feature; compare newest reading within 60 min against catalogue thresholds | warning |
| anomaly / forecast_breach / do_risk_high | conditional on retained analytics, follow section 4.1.6 and the alert catalogue | per catalogue |
| time_unsynced | Could feature; clock invalid >1 h | info |

Limit persistence counts only valid readings. Faulty readings neither count nor break a limit streak; reset on a gap greater than three sampling intervals. The sensor-fault rule separately counts fault reports. Do not count duplicate messages. Recovery from a low limit requires value >= limit + hysteresis; from a high limit requires value <= limit - hysteresis. Require three consecutive valid readings for recovery. Downgrade critical to warning when all breached critical limits recover but warning recovery is incomplete; preserve acknowledgement. Clear directly if all warning recovery conditions are satisfied. A new critical breach must satisfy critical persistence again.

Store rule evaluation state and triggering reading values/times. Proposed implementation: persistent per-pond/per-parameter state, transactional updates, a periodic timer for absence-based rules, and separate historical evaluation for delayed data. Confirm interpretation of gaps, simultaneous opposite-side breaches and timestamp-unknown/backfilled interactions with Lam before coding.

## 3. Alert lifecycle

- No active record -> open on satisfied rule; create banner and attempt notification.
- Open -> acknowledged by permitted user; keep banner, stop repeats, record actor/time.
- Open or acknowledged -> open with higher severity after escalation; notify again.
- Critical -> warning on recovery; keep open/acknowledged state, log downgrade, no immediate downgrade message.
- Open/acknowledged -> cleared when recovery is satisfied; remove banner and send recovery if a raising notification was sent.
- Cleared -> open on return within 10 minutes (same record; respect repeat suppression); later recurrence creates a new record. Preserve historical records.

Repeat suppression default 30 min; severity rise is an exception. Only open unacknowledged alerts repeat after the window, up to four total notifications. Quiet hours apply to info/warning, not critical. External channel must include at least one chat-app integration (CLD-021); verify ownership, record outcomes, retry failures after 30 s, 2 min and 10 min per CLD-025, expose failure locally, and retain pending record. Provider acceptance does not prove user read the alert. Channel warning after three consecutive failures is Should. Use spec-defined severity, pond, parameter/value/unit, limit, Vietnam local time and pond link in messages where applicable; agree wording for non-numeric faults.

## 4. Command lifecycle (CLD-030–038; API section 4.1.2)

| State | Allowed next states |
|---|---|
| queued | delivered, expired, cancelled |
| delivered | unconfirmed, done, failed, rejected, expired |
| unconfirmed | done, failed, rejected, expired |
| done, failed, rejected, expired, cancelled | terminal; no normal transition |

Create only after server permission check; store actor, device, pond, type, parameters, creation time and start deadline. New aerator_set cancels earlier queued command(s) for same output with superseded reason; do not silently cancel a delivered command. The node initiates sync (default every 30 s); return queued/delivered/unconfirmed commands until terminal or expiry. Node deduplicates durably by ID. Mark unconfirmed after 90 seconds from delivery without final result; expire unresolved at start deadline (10 min for aerator_set, 30 min for calibration commands). Deadline is not the manual-mode expiry: duration starts on actual application. Node must not start at or after deadline. Never imply motor operation from command result or output request alone. Local physical/safety priorities remain authoritative. Authorized aerator execution target <=60 s with normal connection/default polling unless higher-priority safety prevents execution.

Report handling: identical retries return original status with no duplicate audit records; first valid result in delivered/unconfirmed sets terminal state. Retain late results for expired/cancelled separately without replacing terminal state or relaunch. A conflicting result after accepted device terminal result is retained for audit and returns 409. Show uncertainty for expired previously delivered commands. Support ordered calibration start/capture/finish with same session ID; one active session, 15-minute inactivity timeout, stable fresh progress only (<=15 s). Manual cancellation of queued commands and user rate limit of 20/output/hour are Should features.

## 5. Verification plan draft

- Boundary classification, null/fault/stale data and overall status order.
- Warning 3/critical 2 persistence; valid nonbreach resets, fault skip, long-gap reset, duplicate retries.
- Low/high hysteresis, 3-reading recovery, critical downgrade and acknowledged state retention; recurrence within/outside 10 min.
- Offline timer vs measurement freshness; delayed backfill without push; notifications repeat/quiet-hours/retry/acknowledgement.
- Command permissions, queued supersession, replay, 90-second timeout, exact start deadline, late/conflicting result, separate manual expiry, local safety overrides and offline recovery.
- Confirm notification provider and storage/timer mechanism in Chapter 04. Measure connected timing during integration; no physical tests claimed here.

The accompanying rules_demo.py is an intentionally small in-memory exercise: classification, low-warning persistence/recovery for regular samples, and allowed state transitions only. It is not a production alert engine, does not implement critical escalation or timers or remote control, and must not be used for live ponds.
