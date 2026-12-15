---
title: Fink Broker - Plan
type: feat
date: 2026-12-15
topic: fink-broker
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Fink Broker - Plan

## Goal Capsule

- **Objective:** Rubin objects keep being crossmatched and published when one of the service's brokers goes quiet, because a fourth, free broker delivers an overlapping set of objects. The maintainer can see, from measured overlap after the first live nights, how much backup that broker actually gives.
- **Means:** a Fink livestream consumer on Fink's `remove_unlikely_transients` topic, with the service applying its own reliability cut, rolled out DEV first and then PROD.
- **Product authority:** the maintainer, through the dialogue of 2026-12-15. AMPEL and ALeRCE are not active scope.
- **Open blockers:** none for building. Fink livestream credentials for DEV and PROD do not exist yet; the maintainer obtains them through Fink's registration form before DEV rollout (see Dependencies / Assumptions).
- **Authority order:** Product Contract, then Planning Contract KTDs, then unit Approach text.
- **Execution profile:** one PR in this repo (crossmatch-service) for U1-U8. The gitops chart, overlays, sealed secrets, env-contract checker, image bump and PROD promotion are maintainer follow-ups that U8's runbook spells out (KTD9); they are not executed here.
- **Who finishes:** the agent implements, reviews and opens the PR on `scimma/crossmatch-service` from the `bot` remote; the maintainer merges, tags, registers with Fink, and carries out the runbook.
- **Stop conditions:** stop and report if Fink's message format proves not to carry `diaSource.diaObjectId`, `diaSource.ra`/`dec` and `diaSource.reliability` as seldon-service documents, or if a settled Key Decision proves unworkable.
---

## Product Contract

Product Contract preservation: unchanged, except that Outstanding Questions now records how planning resolved the deferred questions.

### Summary

The service adds Fink as a fourth Rubin broker, reading Fink's broadest Rubin livestream topic and applying the service's own reliability cut, as it does for Babamul. Fink alerts flow through the same ingest, crossmatch, and publish path as the other brokers, and Fink is named wherever users see the list of brokers. A per-cluster switch, off by default, gates it, and PROD follows only after DEV shows the Fink link can carry the topic's volume.

### Problem Frame

The service reads Rubin alerts from ANTARES, Lasair, and Babamul. Pitt-Google was switched off on 2026-12-15 because its Google Cloud Pub/Sub subscription is billed to SCiMMA's project. Any object that only one broker delivers is crossmatched only while that broker is healthy. Lasair's 180-day filter renewal renamed its topic and left the service without Lasair deliveries until the topic setting was changed, which showed that a single broker can go quiet without warning.

Of the seven Rubin full-stream brokers, Fink, ALeRCE, and AMPEL are the ones the service has never used. Only Fink offers a broad, real-time stream to third parties at no charge. AMPEL publishes a small curated extragalactic subset with no reliability score, and ALeRCE offers a stream only on request.

### Key Decisions

- **Fink is the broker added now; AMPEL is a separate later piece of work.** Fink is the only remaining broker with a broad real-time stream, which redundancy needs. Governs R1. (session-settled: user-directed, chosen over AMPEL alone or ALeRCE: AMPEL is a small curated subset without reliability and ALeRCE has no stream without a negotiated arrangement)
- **Read only `remove_unlikely_transients`, and do not wait on or request a custom Fink topic.** It is Fink's broadest Rubin topic; the gap it leaves for first-detection objects is accepted. Governs R2, R3. (session-settled: user-directed, chosen over asking Fink to host a reliability-only filter, waiting for one, or a union of science topics: shipping on what exists now is preferred and the partial coverage is acceptable)
- **Success is measured overlap with no pass bar.** The maintainer decides whether to keep Fink after reading the numbers. Governs R12. (session-settled: user-directed, chosen over a fixed overlap threshold or tracking delivery only: there is no basis yet for choosing a threshold)
- **Fink supplies positions and identifiers only.** Fink's classifications and its own crossmatch block are not stored or published. Governs R4. (session-settled: user-approved, proposed in the scoping synthesis and confirmed)
- **A DEV volume and bandwidth measurement gates PROD.** Fink messages carry image cutouts, and the link from Jetstream2 to Fink has not been measured. Governs R10. (session-settled: user-approved, proposed in the scoping synthesis and confirmed)
- **Build the whole integration now; the DEV measurement gates only PROD.** Any wasted work if the link cannot carry the topic is accepted. Governs R10. (session-settled: user-directed, chosen over a throwaway one-night probe before the build: building now is preferred over waiting a night for numbers)
- **Follow the Babamul pattern for the switch, rollout, and broker naming.** It is the most recent broker addition and the Pitt-Google switch already extended it to keep history visible. Governs R6, R7, R8, R9.

### Requirements

**Ingest**

- R1. The service ingests Rubin alerts from Fink's livestream and sends them through the same ingest, crossmatch, and publish path as alerts from the other brokers.
- R2. The Fink consumer subscribes to the `remove_unlikely_transients` Rubin topic only.
- R3. The service applies its configured minimum reliability (`MIN_DIASOURCE_RELIABILITY`) to Fink alerts itself, and provenance records Fink's cut as service-enforced.
- R4. From each Fink alert the service uses the Rubin identifiers and the position, the same fields it takes from the other brokers, and nothing from Fink's own classifications or crossmatch.
- R5. An alert that Fink and another broker both deliver for the same Rubin object is handled under the service's existing one-Alert-per-object rule, with no extra crossmatch or publication.

**Switch and rollout**

- R6. A per-cluster switch turns Fink on or off and defaults to off, so a cluster that never sets it never reads Fink.
- R7. Switching Fink off stops it being presented as a current broker but never hides the alerts it already delivered, as with Pitt-Google and Babamul.
- R8. DEV and PROD use separate Fink credentials and separate consumer groups, so their read positions never collide.

**Visibility**

- R9. Fink appears wherever users see the list of brokers: the web frontend, provenance, `/api/summary` per-broker counts, the API description, and the chat connector, including a link to the object's Fink page.
- R10. Before Fink is enabled on PROD, the Fink consumer on DEV runs over at least one full Rubin night, recording the topic's alerts per hour and bytes per second, and keeps up over the Jetstream2-to-Fink link.
- R11. The existing silent-broker alerting covers Fink, unless planning finds that the reason Babamul is excluded from it applies to Fink as well.
- R12. The post-night check after Fink's first live PROD nights reports, counting only objects with at least two detections: what share of the objects delivered by at least one of ANTARES, Lasair, and Babamul Fink also delivered; for each of those three brokers, what share of the objects only that broker delivered Fink also delivered; and how many objects only Fink delivered.

### Acceptance Examples

- AE1. **Covers R3.** **Given** a Fink alert whose latest diaSource reliability is below `MIN_DIASOURCE_RELIABILITY`, **when** the consumer reads it, **then** it is not ingested.
- AE2. **Covers R5.** **Given** a Rubin object already ingested from Lasair, **when** Fink delivers the same object, **then** the object stays one Alert, Fink's delivery is counted for Fink, and no second match is published.
- AE3. **Covers R6, R7.** **Given** a cluster with the Fink switch off after Fink has delivered alerts, **when** a user reads per-broker counts for a window that includes those deliveries, **then** Fink's deliveries are counted, and Fink is not listed as a current broker.
- AE4. **Covers R10.** **Given** the DEV measurement night shows the Fink consumer falling steadily behind the topic, **when** the PROD rollout is considered, **then** PROD stays off and the finding goes to the maintainer.

### Success Criteria

- Fink alerts are ingested, crossmatched, and published on PROD with no growing consumer lag over a full Rubin night.
- The R12 overlap report exists for the first live PROD nights and is enough for the maintainer to decide whether to keep Fink.

### Scope Boundaries

**Deferred for later**

- AMPEL as a further broker, likely through its public Hopskotch topics. It is a separate piece of work.
- Asking Fink to host a reliability-only topic that also passes first-detection objects.
- Storing or publishing Fink's classifications or its crossmatch block.

**Not part of this work**

- Changing the existing brokers' selections, reliability cuts, or switches.
- Changing Lasair's current silent-broker alert, which has been firing since about 17:40Z on 2026-12-15.

### Dependencies / Assumptions

- **Fink credentials.** The maintainer registers with Fink (https://forms.gle/2td4jysT4e9pkf889) once per cluster and receives a bootstrap server, username, and group ID. seldon-service records that the livestream uses no password and that the group ID is the identity.
- **No charge.** Fink's documentation states no charge for the livestream; it is plain Kafka with no cloud billing on our side.
- **Retention.** Fink keeps alerts for several days (sources variously say 4, 7, or about 10), so a short consumer outage can be recovered without loss.
- **Message size.** Each Fink message carries the full Rubin alert plus three image cutouts, about 187 KB on average (seldon-service measurement).
- **Link capacity.** The only measured link to Fink, from seldon-service's host rather than Jetstream2, carried about 0.143 MB/s, or about 2,750 alerts an hour, on `fink_most_likely_sn_lsst` (about 3,400 alerts a night). The volume of `remove_unlikely_transients` is unknown and likely much larger.

### Outstanding Questions

**Resolved during planning**

- Fink object page URL: a `FINK_OBJECT_URL_TEMPLATE` setting carries it, verified by content during implementation (KTD7).
- Babamul's exclusion from `BrokerSilent`: no written reason exists; the pipeline-alerts plan's AE4 suggests it avoids false alarms from Babamul's class-split topics. Fink's consumer is covered by the rule automatically; whether to exclude it is decided from the DEV night's data (KTD9).
- Fetch size: a configurable per-partition fetch limit well under the roughly 2 MB failure point (KTD4).
- Measuring "keeps up": the Fink consumer exports its own lag and throughput (KTD5).
- R12's detection count: recorded per delivery at ingest (KTD6).

**Deferred to implementation**

- The exact Kafka topic name for `remove_unlikely_transients`; the default follows seldon-service's `fink_<filter>_lsst` pattern and is confirmed with Fink's topic listing during DEV rollout.
- Whether Fink alerts carry `diaObject.nDiaSources`; the count falls back to the length of `prvDiaSources` plus one.

### Sources / Research

- Grounding dossier: `docs/grounding/new-rubin-broker.md` (existing broker structure, switches, provenance, user-facing broker lists).
- Prior broker plans: `docs/plans/2026-11-11-1007-feat-babamul-broker-plan.md`, `docs/plans/2026-12-15-1113-feat-pittgoogle-off-switch-plan.md`.
- Sibling project seldon-service (`../../SELDON/seldon-service`) reads Fink's Rubin livestream in production: `docs/solutions/broker-intake/lsst-broker-alert-fields.md` (fields, latency, bandwidth, fetch-size limit), `docs/reports/2026-11-15-intake-cost-breakdown.md` (link throughput), `app/seldon/infrastructure/brokers/parsers/fink.py` (schema carried in the message key), `app/seldon/config/brokers.py` (credentials).
- Fink services and livestream: https://doc.lsst.fink-broker.org/services/summary/, https://doc.lsst.fink-broker.org/services/livestream/; topic filters in `fink_filters/rubin/livestream/` on GitHub.
- Rubin broker list: https://rubinobservatory.org/for-scientists/data-products/alerts-and-brokers.
- AMPEL LSST streams: https://ampelastro.github.io/LSST.html.
- ALeRCE LSST access: https://conference.ipac.caltech.edu/rapid-hotwiring2026/talks/GCabrera-Vives_talk_rapid2026.pdf.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Copy the Babamul consumer's structure, not seldon-service's.** `crossmatch/brokers/babamul/consumer.py` already gives at-least-once offset storage, DB-outage pause and keep-alive, fatal-error exits and backoff rebuilds, and its tests already script a fake Kafka consumer. Seldon's consumer is a reference only for Fink decoding and consumer settings. Governs R1, R6.
- KTD2. **Decode with `fastavro` from the message key; add no dependency.** Each Fink message is one schemaless Avro record whose writer schema is JSON in the Kafka key (seldon `app/seldon/infrastructure/brokers/parsers/fink.py:29-48`). Parse each distinct key once and cache the parsed schema. `confluent-kafka` 2.13.0 and `fastavro` 1.12.2 are already locked, so `fink-client` is not needed and no pin site changes. Governs R1.
- KTD3. **Normalize from the LSST alert layout, modeled on `normalize_pittgoogle`.** Fink carries the same `diaSource` / `prvDiaSources` layout. The stored payload keeps `diaSource` plus the detection count only; cutouts, previous detections and Fink's `clf`, `pred` and `xm` blocks are never stored. Governs R4.
- KTD4. **Fetch-size limit is a setting, default 1 MiB.** seldon-service saw fetches above about 2 MB exceed librdkafka's 60 s timeout on a slow link, and chose 128 KiB on that link. 1 MiB stays well under the failure point while letting a faster Jetstream2 link carry more per fetch; the DEV night can tune it without a release. Governs R10.
- KTD5. **The Fink consumer exports its own lag and throughput.** The service has no consumer-lag metric. The consumer adds a per-outcome message counter (as Babamul's), a bytes-received counter, and a per-partition lag gauge (high watermark minus consumed position, refreshed about once a minute). "Keeps up" in R10 means the summed lag does not grow across a Rubin night and returns near zero by morning. Governs R10.
- KTD6. **Record a detection count on each broker delivery, raised on re-delivery.** Add a nullable `detection_count` to `AlertDelivery` (migration 0015). Each broker's normalizer supplies it where its alert has one: ANTARES `lsst_diaObject_nDiaSources`, Pitt-Google `diaObject.nDiaSources`, Babamul previous detections plus one; Fink `diaObject.nDiaSources` when present, otherwise previous detections plus one; Lasair has none and stays null. Because `(alert, broker)` is unique, a repeat delivery with a higher count updates the stored value instead of being dropped. For the R12 shares, an object's count is the largest across its ANTARES, Lasair and Babamul deliveries only; Fink's own count never decides whether an object is eligible, because Fink's topic only passes objects already detected twice and would otherwise pull the objects it caught into the denominator. This is stored data, so it ships now rather than after the first PROD nights. Governs R12.
- KTD7. **Fink's object link comes from a `FINK_OBJECT_URL_TEMPLATE` setting, checked by content.** Before the link ships, the implementer fetches the candidate page for a real diaObjectId from a Fink delivery and for a nonexistent one, and confirms the pages differ. If no template can be verified before merge, the setting defaults to empty and the link is omitted; the U8 runbook then verifies and sets the template from a live DEV delivery before Fink is enabled for users, so R9 holds at rollout. Governs R9.
- KTD8. **The overlap report is a read-only management command.** No overlap tooling exists. A `fink_overlap_report` command extends the per-broker SQL already in `/api/summary` (`crossmatch/api/summary.py:742-771`) for a given window. Objects are selected by `Alert.event_time` in the window, as `/api/summary` does, and every delivery of those objects counts whenever it arrived, because Fink usually delivers later than the first-detection brokers. Objects with no known non-Fink count are reported as their own bucket rather than guessed, with the fraction of that bucket Fink also delivered shown without the two-detection rule. Governs R12.
- KTD9. **Gitops work is a maintainer follow-up, described in a runbook, as for Pitt-Google.** The chart that ArgoCD deploys, sealed secrets, the env-contract checker, and the PROD promotion live in `../crossmatch-service-k8s-gitops`. Fink's group id is its login, so it goes into the sealed secret, not into values. `BrokerSilent` matches any `*-consumer` StatefulSet, so a `fink-consumer` is covered with no rule change; the runbook adds an exclusion step only if the DEV night shows long legitimate quiet stretches. Governs R8, R10, R11.

### High-Level Technical Design

```mermaid
flowchart TB
  K[Fink Kafka livestream<br/>remove_unlikely_transients] --> C[fink consumer<br/>decode: schema from key]
  C --> N[normalize_fink<br/>ids, position, reliability, detection count]
  N --> G{reliability >= MIN_DIASOURCE_RELIABILITY}
  G -- no --> X[counted below_cut, offset stored]
  G -- yes --> I[ingest_alert broker=fink]
  I --> A[(Alert, one per object)]
  I --> D[(AlertDelivery per broker<br/>detection_count, raised on re-delivery)]
  A --> B[existing batch crossmatch and publish]
  C --> M[metrics: messages by outcome,<br/>bytes received, per-partition lag]
  D --> R[fink_overlap_report command]
```

### Assumptions

- The Kafka topic name is `fink_remove_unlikely_transients_lsst` until Fink's topic listing says otherwise (setting `FINK_TOPIC`).
- Detection counts start at the deploy of migration 0015; deliveries before it carry no count, so the overlap report is meaningful only for windows after that deploy.
- Lasair-only objects have no detection count. The report shows them as an unknown-count bucket rather than editing the Lasair filter, which risks renaming its topic (`docs/solutions/integration-issues/lasair-filter-renewal-renames-kafka-topic.md`).

### Sequencing

U1 and U2 first (switch and settings, then decoding and normalizing). U3 (detection count) before U4 (consumer), because the consumer passes the count to ingest. U5 depends on U1, U6 on U3, and U7 on U1 and U4. U8 last.

---

## Implementation Units

### U1. Fink switch, settings and provenance

**Goal:** Fink exists as a service-enforced broker that a per-cluster switch turns on, defaulting off.

**Requirements:** R3, R6, R7, R8.

**Dependencies:** none.

**Files:**
- `crossmatch/project/settings.py`
- `crossmatch/core/provenance.py`
- `crossmatch/core/models.py` (broker comment only)
- `crossmatch/tests/test_provenance_builder.py`
- `crossmatch/tests/test_crossmatch_provenance.py`

**Approach:**
1. Add `FINK_ENABLED` (default false), `FINK_KAFKA_SERVER`, `FINK_GROUP_ID`, `FINK_USERNAME` (recorded, not sent to Kafka), `FINK_TOPIC`, `FINK_MAX_PARTITION_FETCH_BYTES` (KTD4) and `FINK_OBJECT_URL_TEMPLATE` (KTD7), next to the Babamul block (`settings.py:1010-1037`, `:1098-1103`). Update the `MIN_DIASOURCE_RELIABILITY` comment's broker list.
2. Add `'fink'` to `_SERVICE_ENFORCED` and a `fink_enabled()` reader to the switch map (`provenance.py:42-61`).

**Patterns to follow:** commits 9b64303 and 3f7ae68 (Babamul settings, Pitt-Google switch).

**Test scenarios:**
- With `FINK_ENABLED` unset, `enabled_broker_names()` omits `fink` and `supported_broker_names()` includes it.
- With `FINK_ENABLED=true`, `enabled_broker_names()` includes `fink` and reliability-cut provenance lists Fink as service-enforced at `MIN_DIASOURCE_RELIABILITY`.
- With Fink disabled, `reliability_cuts` omits Fink, as it does for a disabled Babamul.

**Verification:** provenance tests pass with Fink both on and off.

### U2. Fink decoding and normalizing

**Goal:** A raw Fink Kafka message becomes the service's canonical alert dict, or a counted reason it cannot.

**Requirements:** R1, R3, R4.

**Dependencies:** U1.

**Files:**
- `crossmatch/brokers/fink/__init__.py`
- `crossmatch/brokers/fink/decode.py`
- `crossmatch/brokers/normalize.py`
- `crossmatch/tests/fink_avro.py` (encoder helper, like `tests/babamul_avro.py`)
- `crossmatch/tests/fixtures/brokers/fink_alert.json`
- `crossmatch/tests/test_broker_decoding.py`

**Approach:**
1. Decoder reads the writer schema from `message.key()`, caches parsed schemas by key bytes, and reads `message.value()` with `schemaless_reader` (KTD2).
2. `normalize_fink(record)` maps `diaSource.diaObjectId` (int, per CLAUDE.md), `diaSource.ra`/`dec`, `diaSource.diaSourceId`, `diaSource.reliability` and the event time the way `normalize_pittgoogle` does, and sets `detection_count` (KTD6). The payload keeps only `diaSource` and the count (KTD3). Returns None when there is no object id.
3. Build the fixture from seldon-service's recorded Fink alert shape, with cutouts replaced by short byte strings.

**Patterns to follow:** `normalize_pittgoogle` (`crossmatch/brokers/normalize.py:195-247`), `_finite` and `_json_safe` (`:272-280`), `tests/babamul_avro.py`.

**Test scenarios:**
- A fixture alert decodes from key plus value and normalizes to the expected diaObjectId (as int), ra, dec, reliability and detection count.
- A diaObjectId above 2^53 survives exactly as an int.
- Cutout byte fields and `clf`/`pred`/`xm` blocks are absent from the stored payload (covers R4).
- An alert with three previous detections gets `detection_count` 4; one carrying `diaObject.nDiaSources` uses that value.
- A missing or non-finite reliability normalizes to None, so the shared cut rejects it.
- A message whose key is not valid JSON, or whose value does not match the key's schema, raises the decode error the consumer counts as `undecodable`.

**Verification:** decoding tests pass on the fixture and on the error cases.

### U3. Detection count on broker deliveries

**Goal:** Every delivery records the alert's detection count where the broker provides one, so the overlap report can apply its two-detection rule.

**Requirements:** R12.

**Dependencies:** none (U2 and U4 use it).

**Files:**
- `crossmatch/core/models.py`
- `crossmatch/core/migrations/0015_alertdelivery_detection_count.py`
- `crossmatch/brokers/__init__.py`
- `crossmatch/brokers/normalize.py`
- `crossmatch/tests/test_ingest.py`
- `crossmatch/tests/test_read_model_ingest.py`

**Approach:**
1. Add nullable integer `detection_count` to `AlertDelivery`; plain `AddField`, no index (see `docs/solutions/integration-issues/create-index-concurrently-deadlocks-under-locked-init.md`).
2. `ingest_alert` stores the canonical dict's `detection_count` on a new delivery and raises it on an existing `(alert, broker)` row when the new value is larger (KTD6). The duplicate outcome and metrics stay as they are.
3. Set `detection_count` in `normalize_antares`, `normalize_pittgoogle` and `normalize_babamul` from the fields KTD6 names; Lasair sets none.

**Patterns to follow:** existing `get_or_create` in `crossmatch/brokers/__init__.py:68-79`; migration style of `0014_catalog_url_health.py`.

**Test scenarios:**
- A first delivery with count 1 stores 1; a re-delivery from the same broker with count 3 raises it to 3 and still reports `duplicate`.
- A re-delivery with a lower or missing count leaves the stored value unchanged.
- A Lasair delivery stores null.
- ANTARES, Pitt-Google and Babamul fixtures normalize to the expected counts.
- The migration applies cleanly on top of 0014 (`makemigrations --check` reports no changes).

**Verification:** ingest tests pass, and the migration graph has a single leaf.

### U4. Fink consumer, command and metrics

**Goal:** A long-running Fink consumer ingests the topic with at-least-once delivery and reports its throughput and lag.

**Requirements:** R1, R2, R3, R5, R8, R10.

**Dependencies:** U1, U2, U3.

**Files:**
- `crossmatch/brokers/fink/consumer.py`
- `crossmatch/project/management/commands/run_fink_ingest.py`
- `crossmatch/entrypoints/run_fink_ingest.sh`
- `crossmatch/core/metrics.py`
- `crossmatch/tests/test_fink_consumer.py`

**Approach:**
1. Mirror `babamul/consumer.py` (KTD1): consumer config with plain bootstrap servers and group id (no SASL), `auto.offset.reset=latest`, manual offset store after each final outcome, `max.partition.fetch.bytes` from settings, and a single subscription to `FINK_TOPIC` (R2).
2. Per message: decode (U2), normalize, apply `passes_reliability_cut`, call `ingest_alert(canonical, broker='fink')`; count outcomes `ingested`, `duplicate`, `below_cut`, `no_object`, `undecodable`, `error`.
3. Add metrics per KTD5: `crossmatch_fink_messages_total{outcome}`, `crossmatch_fink_bytes_total`, `crossmatch_fink_consumer_lag_messages{partition}`, the lag refreshed from watermark offsets about once a minute.
4. Exit at startup when `FINK_KAFKA_SERVER`, `FINK_GROUP_ID` or `FINK_TOPIC` is missing.

**Patterns to follow:** `crossmatch/brokers/babamul/consumer.py`, `run_babamul_ingest.py`, `entrypoints/run_babamul_ingest.sh`, `tests/test_babamul_consumer.py` (add `key()` to its fake message).

**Test scenarios:**
- Covers AE1. A Fink alert below `MIN_DIASOURCE_RELIABILITY` is counted `below_cut`, not ingested, and its offset is stored.
- An alert above the cut is ingested as broker `fink` and its offset is stored after ingest.
- Covers AE2. A Fink alert for an object Lasair already delivered keeps one Alert, records a `fink` delivery, and queues no second crossmatch.
- An undecodable message is counted and its offset stored, and the loop continues.
- A database outage pauses the assignment and keeps polling, then resumes and ingests the held message.
- An authorization error exits the process; a transport error rebuilds the consumer with backoff.
- Missing `FINK_GROUP_ID` exits at startup.
- The lag gauge reports high watermark minus position for each assigned partition.
- The bytes counter grows by the size of each message value.

**Verification:** consumer tests pass; the command starts against a non-reachable server and logs the transport error without crashing.

### U5. Fink in user-facing broker lists

**Goal:** Users see Fink wherever brokers are listed while it is enabled, and its history afterward.

**Requirements:** R7, R9.

**Dependencies:** U1.

**Files:**
- `crossmatch/web/config.py`
- `crossmatch/chat_mcp/tools.py`
- `crossmatch/chat_mcp/projection.py`
- `crossmatch/api/summary.py` (docstring)
- `crossmatch/tests/test_web_config.py`
- `crossmatch/tests/test_web_pages.py`
- `crossmatch/tests/test_chat_mcp_projection.py`
- `crossmatch/tests/test_chat_mcp_tools.py`
- `crossmatch/tests/test_summary_service.py`
- `crossmatch/tests/test_openapi_completeness.py`
- `crossmatch/tests/test_llms_txt.py`

**Approach:**
1. `web/config.py` `brokers()` adds a Fink row (topic and service-enforced cut) when enabled.
2. `chat_mcp/tools.py` adds a `fink` label; `projection.py` adds Fink to the link names, the "does not answer" list, and `_links()` when enabled and `FINK_OBJECT_URL_TEMPLATE` is set (KTD7).
3. OpenAPI and `/api/summary` derive from provenance, so they need tests, not code, beyond the docstring.

**Patterns to follow:** commits 287fbad and a998282; the parametrized switch matrix in `tests/test_web_config.py:70-77`.

**Test scenarios:**
- Fink on: the brokers page and chat server instructions list Fink, and a lookup result carries a Fink link built from the template.
- Fink on with an empty template: no Fink link, no error.
- Fink off: Fink is absent from the brokers page, chat link names and OpenAPI required broker keys.
- Covers AE3. Fink off after Fink deliveries exist: `/api/summary` per-broker counts for that window still include `fink`, and `broker=fink` still selects them.
- OpenAPI broker enum includes `fink` (supported) in both states.

**Verification:** web, chat, summary and OpenAPI tests pass with Fink on and off.

### U6. Overlap report command

**Goal:** After a night, the maintainer can run one read-only command that shows how much backup Fink gave.

**Requirements:** R12.

**Dependencies:** U3.

**Files:**
- `crossmatch/project/management/commands/fink_overlap_report.py`
- `crossmatch/core/overlap.py`
- `crossmatch/tests/test_fink_overlap_report.py`

**Approach:**
1. Query logic lives in `core/overlap.py`, so tests call it directly; the command parses `--since`/`--until` (default: the 24 hours ending one day before the run, so Fink's later deliveries have landed) and prints a plain-text table.
2. Scope and eligibility follow KTD6 and KTD8: objects by `Alert.event_time`, all their deliveries counted, eligibility from non-Fink counts only. "Only that broker" in R12 means delivered by that broker and by neither of the other two of ANTARES, Lasair and Babamul; Fink is ignored for that test. Report per R12, plus the unknown-count bucket.

**Patterns to follow:** `_brokers` per-broker SQL in `crossmatch/api/summary.py:742-771`.

**Test scenarios:**
- An object delivered by ANTARES (count 2) and Fink counts toward the pooled share and toward ANTARES's only-this-broker share as caught by Fink.
- An object delivered by ANTARES (count 2) only counts toward ANTARES's only-this-broker share as missed by Fink.
- An object delivered by ANTARES and Babamul (count 2) counts in the pooled share but in neither broker's only-this-broker share.
- An object delivered only by Lasair with unknown count lands in the unknown-count bucket, not in the shares.
- An object delivered by Lasair (null count) and by Fink (count 3) stays in the unknown-count bucket and is counted in that bucket's Fink-delivered fraction, not in the Lasair share.
- An object with count 1 everywhere is excluded from the shares.
- An object delivered only by Fink counts as Fink-only.
- An empty window prints zeros, not an error.
- An in-window object's Fink delivery recorded after the window still counts as overlap.
- An object whose `event_time` is outside the window is excluded even if a delivery arrived inside it.

**Verification:** report tests pass; the command runs against the dev database and prints a table.

### U7. Deploy configuration in this repo

**Goal:** Fink can run locally and the app-repo chart and env contract know about it.

**Requirements:** R6, R8.

**Dependencies:** U1, U4.

**Files:**
- `docker/docker-compose.yaml`
- `docker/.env.example`
- `kubernetes/charts/crossmatch-service/values.yaml`
- `kubernetes/charts/crossmatch-service/templates/_helpers.yaml`
- `kubernetes/charts/crossmatch-service/templates/statefulset.yaml`
- `kubernetes/dev-overrides.yaml.example`
- `deploy-contract.yaml`

**Approach:**
1. Compose: a `fink-consumer` service under a `fink` profile, and `FINK_ENABLED` passed to web, celery, beat and flower, as for Babamul.
2. Chart: a `fink_consumer` block gated on `enabled`, a StatefulSet named `fink-consumer` with the monitored label, env from a `fink` secret (server, group id, username), and `FINK_ENABLED` in the shared provenance env.
3. Contract: `FINK_*` entries with the Fink consumer component, marked absent-when-off like Babamul.

**Execution note:** this is configuration; prove it with render checks rather than unit tests.

**Patterns to follow:** commit 8be5563 (Babamul compose, chart, contract).

**Test expectation:** none -- configuration; verified by `helm template` with Fink on and off and by `docker compose config` with the `fink` profile.

**Verification:** both renders succeed; with Fink off, no Fink StatefulSet renders.

### U8. Runbook, changelog, glossary and docs

**Goal:** The maintainer can register, deploy, measure and promote Fink from written steps.

**Requirements:** R8, R10, R11, R12.

**Dependencies:** U1-U7.

**Files:**
- `docs/runbooks/fink-rollout.md`
- `CHANGELOG.md`
- `CONCEPTS.md`
- `docs/developer.md`
- `scimma_crossmatch_service_design.md`

**Approach:**
1. Runbook, in order:
   - register with Fink once per cluster and confirm the topic name with Fink's topic listing;
   - seal the `fink` secret for DEV and PROD with separate group ids (R8);
   - gitops changes: chart block and values, env-contract checker components and pinned contract ref, image bump;
   - the DEV measurement night: what to read from the KTD5 metrics, the keeps-up rule, tuning the fetch limit;
   - the `BrokerSilent` decision from that night's data;
   - PROD promotion only after a DEV night that keeps up (R10, AE4);
   - verifying `FINK_OBJECT_URL_TEMPLATE` against a live DEV delivery and setting it before Fink is enabled for users (KTD7);
   - running `fink_overlap_report` after the first PROD nights, with the window starting after Fink was enabled (R12).
2. CHANGELOG `[Unreleased]`: Fink broker, switch default off, detection counts on deliveries.
3. CONCEPTS.md: add Fink to the Broker and Reliability entries as a switched, service-enforced broker.
4. developer.md and the design doc: Fink consumer, profile and settings.

**Patterns to follow:** `docs/runbooks/pittgoogle-switch-off.md`.

**Test expectation:** none -- documentation.

**Verification:** every command and setting named in the runbook exists in the code.

---

## Scope Boundaries (planning additions)

### Deferred to Follow-Up Work

- Gitops MR: chart values, sealed `fink` secrets for DEV and PROD, env-contract checker update, image tag bump, and PROD promotion tag (U8 runbook; maintainer, after Fink credentials exist).
- Excluding `fink-consumer` from `BrokerSilent`, only if the DEV night shows long legitimate quiet stretches.

### Considered and not built

- Editing the Lasair filter to return `nDiaSources`: it may rename Lasair's topic again; the report shows Lasair-only objects as unknown-count instead. Revisit if that bucket proves large.
- Backfilling detection counts for past deliveries: stored payloads are first-broker only and cleared by retention, so a backfill would be partial; the report covers windows after the deploy.
- A Fink-specific alert rule on consumer lag: the DEV night is read by a person from the metrics; add a rule if lag proves a recurring PROD problem.

---

## Verification Contract

- Full test suite, in-container, per CLAUDE.md: `docker compose --env-file docker/.env -f docker/docker-compose.yaml run --rm --no-deps -e BABAMUL_ENABLED=false celery-worker sh -c 'pip install -q -r requirements.dev.txt && python -m pytest'`. It must pass with `FINK_ENABLED` unset; tests that need Fink override it themselves.
- Migration graph: `python manage.py makemigrations --check --dry-run` reports no changes, run in the same container.
- `black` on changed Python files only.
- U7 render checks: `helm template` of `kubernetes/charts/crossmatch-service` with Fink on and off, and `docker compose -f docker/docker-compose.yaml --profile fink config`.
- No requirement pin changes, so the lock-drift check is unaffected.

## Definition of Done

- U1-U8 are implemented, and every listed test scenario exists and passes in the full suite.
- AE1, AE2 and AE3 are covered by tests. AE4 and R10 are covered by the runbook's DEV-night and promotion steps, which the maintainer runs.
- The Fink object link is either verified by content (KTD7) or left off with the reason recorded in the PR, and the runbook carries the pre-rollout verification step.
- The migration applies on top of 0014 with a single leaf.
- CHANGELOG `[Unreleased]`, CONCEPTS.md and the runbook are updated.
- No abandoned-attempt code or debugging leftovers remain in the diff.

## Deferred / Open Questions

### From 2026-12-15 review

- **PROD lag check after promotion (proposed fix, U8 runbook).** The success criterion of no growing consumer lag on PROD over a full Rubin night has no step that checks it. Proposed: add a post-promotion PROD night to the runbook that reads the KTD5 lag metrics against the keeps-up rule and records the result next to the overlap report.
