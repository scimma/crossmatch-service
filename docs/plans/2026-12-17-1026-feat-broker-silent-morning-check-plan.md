---
title: BrokerSilent as a morning-after check - Plan
type: feat
date: 2026-12-17
topic: broker-silent-morning-check
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# BrokerSilent as a morning-after check - Plan

## Goal Capsule

- **Objective:** A broker that stops delivering because of a problem on our side is reported to the maintainer by the morning after the first Rubin night it misses. A broker that is merely slow within its normal first-Delivery lag, or quiet while another broker trickles in late deliveries, never triggers the alert.
- **Means:** replace the intraday BrokerSilent rule with a once-a-day verdict computed from the database by two cached postgres-exporter queries and judged by a PrometheusRule in the gitops monitoring chart (KTD1, KTD2).
- **Product authority:** the maintainer, in the brainstorm of 2026-12-17.
- **Open blockers:** none.
- **Execution profile:** two changes in two repositories. First, one gitops MR on ncsa-caps-rse/crossmatch-service-k8s-gitops (U1-U5: exporter grants, queries, rule, rule tests, history replay), live on DEV first, then PROD through the promotion runbook. Second, one docs PR on scimma/crossmatch-service (U6, plus this plan and the `CONCEPTS.md` edit), opened after the MR. No app release.
- **Stop conditions:** stop and report if either query takes more than 2 s on PROD, if the replay in U5 flags any broker-night other than Lasair on dayObs 2026-12-13 and 2026-12-14, or if the cluster's Prometheus rejects `keep_firing_for`.
- **Who finishes:** the implementer opens a ready MR from the `bot` fork and the docs PR from the `bot` fork; the maintainer merges both, watches the first DEV morning, and promotes to PROD.

---

## Product Contract

### Summary

BrokerSilent becomes a morning check. Once a day, after the Rubin night ends, it asks whether Rubin observed last night and whether each deployed broker delivered anything during it. A broker that delivered nothing after an observed night produces one firing email that morning, followed by Alertmanager's usual 12-hour repeat while it stays silent and a resolved email once it delivers. The current 3-hour cross-broker rule is removed.

### Problem Frame

Today BrokerSilent fires when a broker has had no successful ingest for 3 h while some other broker took in at least 100 new alerts in the current hour and in the hour 2 h earlier (`apps/monitoring/templates/prometheusrule-pipeline.yaml` in the gitops repo, thresholds `brokerSilentWindow`, `brokerFlowingMinNewPerHour` and `brokerSilentReferenceOffset` in `apps/monitoring/values.yaml`). The cross-broker comparison is what lets it catch a silence within hours, and it is also what makes it wrong.

Brokers do not run in step. ANTARES delivers COSMOS deep-field objects 2 to 8 h after first detection (median 4.6 h), so during the Chilean day it keeps trickling in about 100 to 130 new objects per hour while Lasair and Fink are correctly quiet. On DEV on 2026-12-16 that trickle cleared the 100-per-hour gate at both ends of the window, and BrokerSilent fired for Fink and Lasair from 19:49Z to 21:40Z although neither had a fault. Each such false alarm teaches the maintainer to ignore the alert.

The failure the alert exists for is different and slower. When Lasair's 180-day filter renewal renamed its topic, the consumer polled an empty topic and PROD received nothing from Lasair from 2026-12-09 until the fix on 2026-12-15. A fault like that on our side costs observed nights of one broker's deliveries. Losing one night is acceptable; losing a second unnoticed is not.

### Key Decisions

- **One check each morning, no intraday alert.** A daily verdict after the night ends meets the one-night goal without comparing brokers' live flow. Governs R1, R6, R9. (session-settled: user-directed — chosen over a rolling ~20 h silence window and over keeping a stricter fast alert alongside the morning check: the rolling window can fire partway into the second night, and any live cross-broker comparison is what produces the trickle false alarms.)
- **"Rubin observed" is judged from observation times, not broker volume.** Alerts that belong to last night's Observing night prove Rubin observed; a late trickle carries the previous night's date and does not count. Governs R2. (session-settled: user-directed — chosen over requiring two or more brokers with real overnight volume and over a fixed overnight volume threshold: the first fails when only two brokers remain, the second needs retuning as broker volumes change.)
- **Babamul is covered like every other broker.** Governs R7, R8. (session-settled: user-directed — chosen over keeping Babamul excluded as today: a broken Babamul consumer should be caught within a night like the others.)
- **The decision lives in the database query and an alert rule, not in the app.** A postgres-exporter query plus a morning-only Prometheus rule reuses the existing exporter, email route and CI rule tests, with no app release. Governs R10, R11. (session-settled: user-directed — chosen over a daily Celery beat task that sets a per-broker gauge: that needs an app release and its own staleness alarm, and its extra precision is not needed.)
- **A Delivery of any Alert counts, whatever night the Alert belongs to.** Fink mostly delivers objects first detected on earlier nights, so requiring each broker's own deliveries to be dated last night would flag Fink every morning. Governs R3.
- **Silence, not shortfall.** A broker that delivers a little is not alerted on. Governs R5.
- **A stop partway through the night counts as silence.** Any one Delivery would otherwise mask a consumer that stopped mid-night, and the alert would come only after a second full night was lost. Governs R4. (session-settled: user-approved — chosen over accepting two-night latency for a mid-night stop: the Lasair topic rename had that shape, its old topic's last write was at 08:03Z on 2026-12-09.)

### Requirements

**What the check decides**

- R1. The check reaches its verdict once per day about last night, the Observing night (dayObs) that has just ended, at a fixed UTC time after that night's 12:00 UTC rollover and after the slowest broker normally delivers its first object from that night.
- R2. Last night counts as observed when at least a minimum number of Alerts, delivered by any broker, belong to that Observing night by their stored observation time.
- R3. A broker counts as having delivered when it made at least one Delivery, of an Alert from any night, between the start of observing for last night and the check time. The start of observing is a fixed UTC hour near 23:00 UTC, with seasonal slack, not the 12:00 UTC dayObs rollover.
- R4. A broker that delivered under R3 is still treated as silent when its latest Delivery came more than a set number of hours before the latest observation time among last night's Alerts, so a consumer that stops partway through the night is reported the next morning.
- R5. On an observed night, each covered broker that is silent under R3 or R4 produces a BrokerSilent alert naming that broker; any other broker produces none.
- R6. On a night that is not observed under R2, BrokerSilent alerts on no broker. A broker still silent on a later observed night is alerted on again each morning until it delivers.

**Which brokers it covers**

- R7. Every broker whose consumer is deployed (replicas above zero) is covered, including Babamul. A consumer scaled to zero is never checked.
- R8. AllBrokersSilent keeps its 48 h behavior and starts covering Babamul as well.

**What is removed**

- R9. The current 3-hour BrokerSilent rule, its intraday cross-broker volume test and its now-unused thresholds are removed.

**How it is built and kept honest**

- R10. The verdict's inputs come from the database through the existing postgres-exporter, and the alert is a Prometheus rule in the gitops monitoring chart, using the existing email route.
- R11. CI alert-rule tests pin the firing case and each quiet case in the Acceptance Examples below.
- R12. If the check's database inputs are missing or failing at check time, an alert says so, so the check cannot stop silently.
- R13. The check time is a fixed UTC hour, chosen from PROD delivery history with at least one hour of slack for Chile's seasonal shift in when the night ends.
- R14. The alert email names the broker and the night, and points to the first things to check: the consumer's logs and the broker's topic or subscription.

### Acceptance Examples

- AE1. **Covers R5.** **Given** a normal observed night on which ANTARES, Lasair, Fink and Babamul all delivered, **when** the morning check runs, **then** no alert fires.
- AE2. **Covers R2, R4, R5, R14.** **Given** the Lasair consumer delivered normally until 02:00Z and then stopped, while the other brokers kept delivering last night's objects until dawn, **when** the next morning check runs, **then** one BrokerSilent email names Lasair and that night, before the next night begins.
- AE3. **Covers R2, R6.** **Given** Rubin did not observe last night and ANTARES delivered only late COSMOS objects detected the night before, **when** the morning check runs, **then** no alert fires for Lasair, Fink or Babamul.
- AE4. **Covers R3.** **Given** Fink's only Deliveries between the start of observing and the check time were Alerts first detected on earlier nights, **when** the morning check runs, **then** Fink is not alerted on.
- AE5. **Covers R1, R3.** **Given** ANTARES delivered nothing during the night itself but delivered its first object from that night some hours after the night ended and before the check time, **when** the morning check runs, **then** ANTARES is not alerted on.
- AE6. **Covers R6.** **Given** Rubin was closed for three nights and the Lasair consumer broke during the closure, **when** the morning check runs after the first observed night that follows, **then** Lasair is alerted on that morning and not on the closed nights.
- AE7. **Covers R6.** **Given** Lasair stays broken for three observed nights, **when** each of the three morning checks runs, **then** each produces a BrokerSilent alert for Lasair.
- AE8. **Covers R7.** **Given** the Pitt-Google consumer is scaled to zero, **when** the morning check runs on an observed night, **then** Pitt-Google is not alerted on.
- AE9. **Covers R7.** **Given** Babamul delivered nothing on an observed night while the other brokers delivered, **when** the morning check runs, **then** Babamul is alerted on.
- AE10. **Covers R12.** **Given** the exporter's query for the check fails or returns nothing at check time, **when** the check would run, **then** an alert reports that the check could not run.
- AE11. **Covers R9.** **Given** Lasair and Fink are quiet during the Chilean day while ANTARES trickles in 100 to 130 new objects per hour, as on DEV on 2026-12-16, **then** no BrokerSilent alert fires at any time of day.
- AE12. **Covers R3.** **Given** ANTARES delivered late objects from the previous night until 18:00Z and its consumer broke at 19:00Z, **when** the next morning check runs after an observed night, **then** ANTARES is alerted on.
- AE13. **Covers R4.** **Given** Lasair delivered normally through the night and made its last Delivery at 07:47Z as observing ended, **when** the morning check runs, **then** Lasair is not alerted on.

### Success Criteria

- Replayed against PROD database history, the check alerts for Lasair on the mornings after the nights ending 2026-12-14 and 2026-12-15 (with the check time before that day's 14:29Z backfill). It alerts on 2026-12-10 through 2026-12-13, when Rubin was mostly dark, only if R2 counts those nights as observed. It raises no other BrokerSilent alert in the history checked.
- Its first week live on DEV and PROD brings no BrokerSilent false alarm, including days with ANTARES's daytime trickle.

### Scope Boundaries

- A consumer-health heartbeat (is each consumer connected and polling) is deferred. It would catch a hung consumer within minutes, even on closed nights, but not an empty or renamed topic.
- Detecting a broker that delivers far less than usual, rather than nothing, is out of scope.
- The night is the Observing night (dayObs) and the check time a fixed UTC hour, not computed from astronomical twilight at Rubin.
- Alertmanager routing, grouping and repeat settings stay as they are, beyond what R6 needs.
- A failure on our side that stops every broker at once (database, network) makes the night look unobserved, so BrokerSilent stays quiet. That case is left to AllBrokersSilent (48 h) and the existing pod and database symptom alerts; the service has no record of whether Rubin observed that is independent of the brokers. This is an accepted limit, user-approved after review; shortening AllBrokersSilent to about 24 h was rejected because it would false-alarm after every cloudy night.
- No app release. App repo changes are docs and two stale code comments (U6). A daily app task was considered and rejected (see Key Decisions).
- Considered and not built: an index on Delivery ingest time (an app migration). The per-broker query measured 160-215 ms over 1.7M rows on PROD and runs at most every 5 minutes (KTD4). Revisit if U5 or later monitoring shows it above 2 s.
- Considered and not built: a `statement_timeout` on the exporter role. It would also cap the existing queries, and the measured cost leaves wide margin. Revisit with the index.
- Considered and not built: judging a consumer scaled to zero partway through a night. A scale-down is a deliberate operator act, and the check only covers consumers deployed at check time (R7).

### Dependencies / Assumptions

- Each Delivery is recorded per broker with its ingest time (`AlertDelivery` in `crossmatch/core/models.py`), so R3 can be answered from the database. A Delivery is a broker's first delivery of an Alert; its repeats add none, so a working broker shows Deliveries only for Alerts new to it, which every observed night supplies.
- Each Alert records an observation time and its observation-time basis (`Alert.event_time` and `event_time_basis` in `crossmatch/core/models.py`). Broker receive and ingest time are fallbacks that are not detection times.
- The postgres-exporter on both clusters already serves custom queries (`apps/monitoring/templates/exporter-postgres-queries.yaml` in the gitops repo), including one with a missing-signal rule that R12 can follow.
- The exporter's `monitoring` role today reads only two columns of `core_alert` and the `catalog_url_health` table (`apps/monitoring/templates/exporter-postgres.yaml`, the pg-exporter-role Job). U1 extends its grants; the grants apply on a monitoring sync.

### Sources / Research

- Current rules, thresholds and rule tests in the gitops repo: `apps/monitoring/templates/prometheusrule-pipeline.yaml` (BrokerSilent, AllBrokersSilent), `apps/monitoring/values.yaml` (`alerts.pipeline`), `ci/alert-rule-tests/pipeline.test.yaml` (quiet-case tests for dusk, dawn, daytime trickle and restarts).
- Exporter custom queries: `apps/monitoring/templates/exporter-postgres-queries.yaml` in the gitops repo.
- The decision to keep BrokerSilent for Fink pending this redesign: `docs/runbooks/fink-rollout.md` Step 9.
- PROD and DEV delivery history behind KTD5 was read on 2026-12-17 from `alert_deliveries` and `core_alert` (read-only).

---

## Planning Contract

**Target repos:** the gitops repo `crossmatch-service-k8s-gitops` (sibling checkout `../crossmatch-service-k8s-gitops/`) for U1-U5; this repo for U6. File paths in each unit are relative to that unit's repo.

**Product Contract preservation:** clarified, no scope change. Requirements R1-R14 and AE1-AE13 are unchanged. The Outstanding Questions section was resolved into KTD1-KTD7 and removed. Dependencies gained the exporter-grant item. Scope Boundaries now says app repo edits are docs and comments, and lists three items considered and not built.

### Key Technical Decisions

- KTD1. **The SQL defines which night is being judged, so the verdict holds for a full day without a time-of-day gate.** The night judged is the dayObs of `now() - (24 + checkHourUtc) hours`, computed in UTC. From 13:00Z on day D to 12:59Z on D+1 every scrape reports the verdict for dayObs D-1, and the rule needs no `hour()` gate. An hour gate was rejected because its closing hour sends a "resolved" email the same morning. Governs R1, R6.
- KTD2. **The per-broker query returns one row for every known broker, including brokers with no Deliveries.** It joins a configured broker list to `alert_deliveries`, so silence is a zero value, not a missing series. A failed query then shows as `absent()`, which the check-missing rule (R12) catches. Without this, a failed or unauthorized query would look like every broker going silent at once. Governs R3, R4, R12.
- KTD3. **A broker is covered only if its consumer StatefulSet has replicas above zero and was created before the delivery window opened.** This keeps a newly enabled consumer, such as Fink on PROD at 15:20Z on 2026-12-17, from being judged on a night it did not run through. Governs R7.
- KTD4. **Both queries use the exporter's `cache_seconds: 300`, with no new index.** postgres-exporter v0.20.0 supports per-query caching, and this is the first query to use it. The per-broker query is a sequential scan of `alert_deliveries`, measured at 160-215 ms on PROD and DEV. A failed query empties the cache, so `absent()` still sees it within 5 minutes. Governs R10, R12.
- KTD5. **Thresholds come from PROD history and live in base values.** The values are `checkHourUtc: 13`, `observingStartHourUtc: 22`, `observedNightMinAlerts: 500` and `midNightStopGapSeconds: 7200`. The table below gives the evidence. Base values, not per-env overlays, are used because the promtool tests run against the DEV render only. Governs R1, R2, R3, R4, R13.
- KTD6. **The alert carries the night (`dayobs`) as a label, fires after `for: 30m`, and has `keep_firing_for: 1h`.** The label gives each morning's verdict its own alert, which satisfies R6 (alerted again each morning) and lets the annotation name the night (R14). With `keep_firing_for`, an exporter roll, a kube-state-metrics restart or one failed scrape does not send a resolved-then-refire pair of emails. The cluster's Prometheus (v3.13.0) and the PrometheusRule CRD both support it. Governs R5, R6, R14.
- KTD7. **Alerts whose observation-time basis is broker receive or ingest time are excluded from the observed-night count.** PROD had none in the last 21 days, so this costs nothing and stops a fallback timestamp from making a closed night look observed. Governs R2.

**KTD5 evidence (PROD, dayObs = observation date minus 12 h):**

| dayObs | Alerts | Last observation | Brokers that delivered nothing | Verdict at 500 / 2 h |
|---|---|---|---|---|
| 2026-12-05 | 3,675 | 07:52Z | none (Lasair in one batch 09:18-09:41Z) | quiet |
| 2026-12-06 | 102 | 07:53Z | Babamul, Lasair, Pitt-Google | not observed, quiet |
| 2026-12-07 | 11,341 | 08:13Z | none | quiet |
| 2026-12-08 | 1,577 | 07:56Z | none (Lasair last 08:03:57Z, the old topic's last write) | quiet |
| 2026-12-09 to 12-12 | 0 | - | all (Rubin closed) | not observed, quiet |
| 2026-12-13 | 701 | 07:57Z | Lasair | Lasair alerted |
| 2026-12-14 | 8,461 | 07:35Z | Lasair (Babamul last 07:15Z, 20 min before) | Lasair alerted |
| 2026-12-15 | 2,090 | 07:53Z | none (Lasair backfill from 14:29Z on 12-15) | quiet |
| 2026-12-16 | 6,219 | 07:27Z | none | quiet |

ANTARES delivers previous-night objects until as late as about 19:00Z (dayObs 12-09: until 18:51Z), so the window opens at 22:00Z. December observing starts about 00:50Z; Chile's winter nights start about 23:00Z. On DEV, Fink's last Delivery came at 07:38-08:01Z. Lasair's latest late batch ended at 09:41Z in December, and winter nights end about 2.5 h later than December nights, so a 13:00Z check leaves about an hour.

### High-Level Technical Design

Data flow, from the database to the email:

```mermaid
flowchart TB
  DB[(Postgres: core_alert, alert_deliveries)] -->|SELECT as monitoring role, U1| QA[Query A: night summary, one row]
  DB --> QB[Query B: one row per known broker]
  QA -->|cached 300 s, U2| P[Prometheus scrape every 30 s]
  QB --> P
  KSM[kube-state-metrics: consumer StatefulSets] --> P
  P --> R1{BrokerSilent rule, U3}
  P --> R2{BrokerSilentCheckMissing rule, U3}
  R1 -->|notify: email| AM[Alertmanager email route]
  R2 --> AM
```

Query A reports, for the night being judged: `dayobs` (label), the observed-Alert count, the latest observation time, and the delivery window's start time. Query B reports, per known broker: `broker` and `dayobs` (labels), the Delivery count in the window, and the latest Delivery time (0 if none).

The rule, as directional logic rather than the final PromQL:

```text
covered(broker)  = consumer StatefulSet replicas > 0
                   AND StatefulSet created before Query A's window start          (KTD3)
observed         = Query A observed_alerts >= observedNightMinAlerts               (R2)
late_enough(b)   = Query B last_delivery(b) >= Query A last_observation - gap      (R3, R4)
BrokerSilent(b)  = observed AND covered(b) AND NOT late_enough(b)
                   labels: broker, dayobs, severity=warning, notify=email          (KTD6)
                   for 30m, keep_firing_for 1h
CheckMissing     = absent(Query A metric) OR absent(Query B metric), for 30m      (R12)
```

How one day plays out (check hour 13):

| Time (UTC) | What the queries report | What the maintainer sees |
|---|---|---|
| 22:00 day D-1 | Delivery window for night D-1 opens | - |
| ~00:50-08:15 day D | Night D-1 observes; Deliveries accumulate | - |
| 12:59 day D | Still judging night D-2 | - |
| 13:00 day D | Switch to judging night D-1 | - |
| ~13:35 day D | Condition true for 30 min (plus up to 5 min of cache) | BrokerSilent email naming the broker and night D-1 |
| any time after | The broker delivers (backfill or the next night) | Resolved email, up to 1 h later (`keep_firing_for`) |
| ~01:35 day D+1 | Still firing | Alertmanager's 12 h repeat |
| 13:00 day D+1 | Switch to night D; a still-silent broker gets a new alert for D | Resolved for D-1, new firing for D |

### Assumptions

- Lasair's late batch in winter ends before 12:00Z. December evidence is 09:41Z, with winter nights ending about 2.5 h later. If a winter check alerts on a Lasair that delivers afterwards, move `checkHourUtc` to 14.
- Rubin alert volume on an observed night stays above 500 Alerts often enough that the check is not idle for long stretches. Nights below 500 are not judged at all.

---

## Implementation Units

### PR1: gitops MR - morning-after BrokerSilent

Waits on: nothing.

### U1. Give the exporter role read access to the check's inputs

**Goal:** the `monitoring` role can read what both queries need.

**Requirements:** R10, R12.

**Dependencies:** none.

**Files:**
- `apps/monitoring/templates/exporter-postgres.yaml` (the pg-exporter-role Job)
- `apps/monitoring/values.yaml` (the comment on the exporter role)

**Approach:**
1. Add `event_time` and `event_time_basis` to the existing column grant on `core_alert`.
2. Add a column grant on `alert_deliveries (broker, ingest_time)` in the same `to_regclass`-guarded form the Job already uses.
3. Update the Job's header comment, which today says the role reads exactly two columns of `core_alert`, and the matching values comment.

**Patterns to follow:** the guarded `GRANT SELECT (...)` blocks already in the Job.

**Test scenarios:** Test expectation: none -- grant DDL with no CI database; U5 and the DEV rollout prove it, because the queries return rows as `monitoring`.

**Verification:** after a DEV monitoring sync, both new queries return data as the `monitoring` role, and the existing exporter metrics are unchanged.

### U2. Add the two night-check queries and their settings

**Goal:** the exporter publishes the night summary and the per-broker Delivery summary that the rule judges.

**Requirements:** R1, R2, R3, R4, R10, R13; KTD1, KTD2, KTD4, KTD5, KTD7.

**Dependencies:** U1.

**Files:**
- `apps/monitoring/templates/exporter-postgres-queries.yaml`
- `apps/monitoring/values.yaml` (new `alerts.pipeline` keys for the check: check hour, observing-start hour, observed-night minimum, mid-night gap, cache seconds, known broker list)

**Approach:**
1. Query A, which always returns one row: the night judged per KTD1, the observed-Alert count over that dayObs's 12:00Z-to-12:00Z observation window excluding the KTD7 bases, the latest observation time (0 if none), and the delivery window's start (22:00Z on the dayObs date). `dayobs` is a LABEL column rendered as text.
2. Query B: the configured broker list left-joined to `alert_deliveries` rows with `ingest_time` from the window start up to now. It reports the count and the latest `ingest_time` per broker, 0 when there are none, with `broker` and `dayobs` as LABEL columns.
3. Do all date arithmetic in UTC explicitly, never relying on the session time zone.
4. Give both queries `cache_seconds` from values, and template the hours and the broker list from values.
5. Write a comment block above each query naming its metrics and the rules that read them, as the file's existing queries do.

**Patterns to follow:** `crossmatch_pending_alerts` and the always-one-row `catalog_url_health` count query in the same file; `COALESCE(EXTRACT(EPOCH FROM ...), 0)` for "0 means never".

**Test scenarios:**
- The rendered ConfigMap contains both queries, with the hours and broker list substituted from values (render check in CI).
- The SQL behavior is proven in U5 against real data, because CI has no Postgres. This seam catches template and render errors and misses SQL logic errors.

**Verification:** `helm template` renders for dev and prod; on DEV, `crossmatch_broker_night_*` series appear with one series per known broker.

### U3. Replace BrokerSilent, add the check-missing alert, cover Babamul in AllBrokersSilent

**Goal:** the alert rules implement R1-R9, R12 and R14 on top of U2's metrics.

**Requirements:** R1-R9, R12, R14; KTD1, KTD3, KTD6. Covers the product Key Decisions that govern R1, R6, R9 (morning check only), R2 (observed night), R7 and R8 (Babamul), R4 (mid-night stop).

**Dependencies:** U2.

**Files:**
- `apps/monitoring/templates/prometheusrule-pipeline.yaml`
- `apps/monitoring/values.yaml` (remove `brokerSilentWindow`, `brokerSilentWindowSeconds`, `brokerSilentReferenceOffset`, `brokerFlowingMinNewPerHour` and their calibration comment)
- The email route allow-list in `apps/monitoring/values.yaml`, if new alert names must be listed there (CI's `alert_render.py` checks that the list names real rules)

**Approach:**
1. Replace the BrokerSilent expression with the logic in the High-Level Technical Design. Carry `dayobs` from Query A onto the alert with a group_left join rather than `and`, which would drop the label.
2. Add `BrokerSilentCheckMissing`, firing on either query's metric being absent, with `for: 30m`. Its description names the grant and says to re-sync the monitoring Application, as the existing missing-signal rules do.
3. In AllBrokersSilent, drop the three Babamul exclusions (two StatefulSet selectors and one `broker` filter), and update its comments, which say "compared broker".
4. Rewrite the file's header comment about how "silent" is measured. Template the annotation's broker and night with escaped `$labels`, the first use in this chart.

**Patterns to follow:** the existing `label_replace` join from StatefulSet to broker; `CrossmatchCatalogUrlHealthQueryMissing` for the missing-signal rule.

**Test scenarios:** in U4.

**Verification:** `promtool check rules` passes for both renders, and the U4 tests pass.

### U4. Pin the behavior in promtool tests

**Goal:** CI fails if the rule stops matching the acceptance examples it can express.

**Requirements:** R11; AE1, AE2, AE6, AE7, AE8, AE9, AE10, AE11, AE13.

**Dependencies:** U3.

**Files:** `ci/alert-rule-tests/pipeline.test.yaml` (replace the old BrokerSilent tests in its broker-silent section and update its header comment).

**Approach:** feed Query A and Query B series directly, with timestamps as epoch seconds consistent with each test's `eval_time`. Keep one test per scenario, named for the example it covers.

**Test scenarios:**
- Covers AE1. Observed night (observed count 5,000), four deployed brokers each with a last Delivery after the last observation: no BrokerSilent at any eval time.
- Covers AE2. Lasair's last Delivery 5.5 h before the last observation, others normal: BrokerSilent fires for Lasair with the night's `dayobs` label after 30 min, not before.
- Covers AE13. Babamul's last Delivery 20 min before the last observation: no alert.
- Covers AE9. Babamul with zero Deliveries on an observed night: fires for Babamul.
- Covers AE8. No `pittgoogle-consumer` StatefulSet series and a zero row for Pitt-Google in Query B: no alert for Pitt-Google.
- Newly created consumer: Fink's StatefulSet created after the window start, zero Deliveries: no alert (KTD3).
- Covers AE6 and AE3 at the rule level. Observed count 102 (below 500) with Lasair at zero: no alert.
- Covers AE7. Three consecutive verdict days with Lasair at zero, each with a new `dayobs` value: one firing alert per `dayobs`.
- Covers AE10. Query B series absent while Query A is present: `BrokerSilentCheckMissing` fires after 30 min and BrokerSilent does not fire for any broker.
- Covers AE10. Query A absent: `BrokerSilentCheckMissing` fires.
- A 10-min gap in all series while Lasair's alert is firing: the alert is still firing during and after the gap (KTD6).
- Covers AE11. The 2026-12-16 DEV shape (Lasair and Fink quiet by day, ANTARES trickling), with the verdict for a night on which all delivered: no alert.
- AllBrokersSilent: Babamul silent 48 h with the others silent too is counted (no longer excluded), and the existing AllBrokersSilent tests still pass.

**Verification:** `bash ci/test_alert_rules.sh` passes locally and in the MR's `alert-rules` job.

### U5. Replay the queries against real history before the MR is ready

**Goal:** prove the SQL date logic and the KTD5 thresholds on real data, since CI cannot.

**Requirements:** R1-R4, R13; AE3, AE4, AE5, AE12; Success Criteria.

**Dependencies:** U2, U3.

**Files:** none committed. Results go in the MR description.

**Approach:**
1. Run U2's two SQL statements read-only on PROD, with `now()` replaced by 13:00Z and 13:35Z on each morning from 2026-12-06 to the latest available, and apply U3's logic to the rows by hand or with a short script kept outside the repo.
2. Run the same on DEV for the nights since Fink started (dayObs 12-15 onward).
3. Record `EXPLAIN ANALYZE` timings for both queries on PROD.

**Execution note:** stop under the Goal Capsule's stop conditions if the results disagree with the KTD5 table.

**Test scenarios:**
- Covers AE3. Morning 2026-12-10 (dayObs 12-09, Rubin closed; ANTARES trickled previous-night objects until 18:51Z): observed count 0, no broker flagged.
- Covers AE12 and AE4. Confirm that no ANTARES Delivery before 22:00Z counts toward its window on any replayed night, and that Fink's DEV Deliveries of older objects count toward its window.
- Covers AE5. Morning 2026-12-06 (dayObs 12-05): Lasair's 09:18-09:41Z batch counts, and Lasair is not flagged.
- Success criterion: Lasair is flagged on the mornings of 2026-12-14 and 2026-12-15 at 13:35Z, and nothing else is flagged on any replayed morning.

**Verification:** the MR description carries the per-morning verdict table, the two timings, and a statement that the result matches KTD5.

### PR2: app docs PR - runbooks, learnings and this plan

Waits on: PR1, merge order only. It describes the shipped behavior and must not land first. It is a separate PR because it is a different repository.

### U6. Update the app repo's references to the old rule

**Goal:** no app repo doc or comment describes the 3-hour rule or the Babamul exclusion as current.

**Requirements:** R9, R14.

**Dependencies:** U3 (wording follows the shipped rule).

**Files:**
- `docs/runbooks/fink-rollout.md` (Step 9 and its record near the end)
- `docs/runbooks/pittgoogle-switch-off.md` (the BrokerSilent mention)
- `docs/solutions/integration-issues/lasair-filter-renewal-renames-kafka-topic.md` (symptom text)
- `docs/solutions/runtime-errors/prometheus-multiprocess-first-event-after-restart-lost.md` (the BrokerSilent mention)
- `crossmatch/core/metrics.py` and `crossmatch/tests/test_metrics.py` (comments saying BrokerSilent reads the last-success gauge's absence)

**Approach:** describe the morning-after check in each place, citing the gitops rule rather than restating thresholds. Keep historical records, such as the Step 9 decision record and older plans, as history, with a one-line note where a reader would otherwise act on stale guidance. The comment edits change no behavior.

**Test scenarios:** Test expectation: none -- docs and comments only; the existing suite must still pass.

**Verification:** `grep -rn BrokerSilent docs crossmatch` shows only current descriptions or clearly historical records, and the test suite passes.

---

## Verification Contract

| Gate | Command or check | Applies to |
|---|---|---|
| Rule tests and lint | `bash ci/test_alert_rules.sh` in the gitops repo (renders dev and prod, runs `promtool check rules` on both and `promtool test rules` on dev; uses Docker if promtool is not installed) | U2-U4 |
| Chart render | `helm template` for dev and prod values renders without error (part of the script above) | U1-U3 |
| MR CI | the `alert-rules` and env-contract jobs on the gitops MR are green; "no pipeline" counts as red | PR1 |
| History replay | U5's verdict table matches KTD5, and each query takes under 2 s on PROD | U5 |
| App suite | `docker compose --env-file docker/.env -f docker/docker-compose.yaml run --rm --no-deps -e BABAMUL_ENABLED=false celery-worker sh -c 'pip install -q -r requirements.dev.txt && python -m pytest'` passes | U6 |
| Live DEV morning | after DEV syncs, the next 13:00-13:40Z shows the night-check series, no BrokerSilent or check-missing alert unless a broker really missed, and the exporter's scrape time well under 10 s | Rollout, before PROD |

---

## Definition of Done

- U1-U5 are in one ready MR on ncsa-caps-rse/crossmatch-service-k8s-gitops from the `bot` fork, with green CI and the U5 replay table in the description.
- U6, this plan and the `CONCEPTS.md` observed-night edit are in one ready docs PR on scimma/crossmatch-service from the `bot` fork, opened after the MR.
- The old BrokerSilent expression, its four values keys and its tests are gone. No reference to them remains in either repo outside historical records.
- No exploratory scripts, replay helpers or abandoned query variants are left in either diff.
- Rollout after merge (maintainer): DEV syncs from main, then one live DEV morning passes the Live DEV morning gate, then PROD is promoted per the gitops `docs/prod-promotion-runbook.md`. Merging alone does not deploy PROD. No `argocd-apps/` change is involved, so no manual `kubectl apply` is needed.
