---
title: Template instrument in the published match payload - Plan
type: feat
date: 2026-12-18
topic: template-instrument-in-payload
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Template instrument in the published match payload - Plan

## Goal Capsule

- **Objective:** A subscriber to the published crossmatch stream can tell, for each match, which instrument provided the difference-imaging template behind the object's alert, whenever a broker reported it, so they can judge or filter DECam-template matches themselves.
- **Product authority:** the maintainer, in the brainstorm of 2026-12-18 for scimma/crossmatch-service#142.
- **Means:** capture the pair on the Alert row at ingest and pass it, per object, into the shared published-payload builder (KTD1, KTD3).
- **Open blockers:** none.
- **Execution profile:** one PR on scimma/crossmatch-service from the `bot` fork, carrying U1-U5 plus this plan and `docs/grounding/template-instrument-142.md` as a `docs:` commit. Release and the gitops image bump are separate maintainer steps after merge.
- **Stop conditions:** stop and report if adding the two columns needs anything other than a plain nullable column add (a table rewrite, a default backfill, or an index), or if threading the pair into the crossmatch would put it in the alerts frame that LSDB crossmatches.
- **Who finishes:** the implementer opens a ready PR from the `bot` fork; the maintainer merges, tags a release and bumps DEV, then PROD, through gitops.

---

## Product Contract

### Summary

Every published match payload gains two values for its object: the template instrument and whether the template mixed instruments, taken from Rubin's v11.2 DiaSource fields. They are captured when a broker delivers the object, from the first delivery that carries them. The service only reports them and changes no behavior because of them.

### Problem Frame

Rubin Alert Production now builds some difference images against templates coadded from DECam images (DES and DELVE), alongside LSSTCam templates, to produce alerts early in the survey. Rubin expects DECam-template alerts to come at a higher rate and with more instrumental mismatches, and it applies a stricter real/bogus threshold to them (0.8 against 0.5). The first 500 square degrees went live around RA 320, Dec +15, and Rubin aims for wide extragalactic coverage by January 2027.

Rubin's v11.2 alert schema added DiaSource fields that say which instrument provided the template (`templateInstrument`, `mixedInstruments`, plus `templateVersion` and `templateMjdMin/Mean/Max`). The service reads none of them today. A subscriber receiving our matches over Hopskotch sees only the object, the catalog source and the separation. They cannot tell a match on a DECam-template alert from one on an LSSTCam-template alert, so they cannot weigh it differently.

### Key Decisions

- **Report only; no behavior change.** The service exposes the values and does not apply Rubin's 0.8 cut or any other rule based on them. Governs R8. (session-settled: user-directed - chosen over also acting on the fields, such as a per-template reliability cut: the maintainer wants them exposed, not used)
- **Template instrument plus the mixed-instruments flag.** Together they fully answer "which instrument", including a template built from both cameras. Governs R1. (session-settled: user-approved - chosen over `templateInstrument` alone, which misleads on a mixed template, and over all six fields: the version and MJD span were not needed)
- **Lasair supplies nothing.** Lasair's schema exposes no template or instrument field in any table and has no diaSources table, and our filter returns only object-level columns. Lasair-delivered objects therefore show null until another broker fills them. Governs R6. (session-settled: user-approved - chosen over extending Lasair filter 384's SELECT, after checking https://lasair.lsst.ac.uk/schema/ confirmed the fields are not offered)
- **First complete pair wins; a later delivery fills an empty pair but never overwrites.** The two values always come together from one detection. Under strict first-seen, which `reliability` follows, every object Lasair delivers first would publish null even when another broker delivers it minutes later with the values. Governs R5. (session-settled: user-approved - chosen over strict first-seen: Lasair-first objects would always be null)
- **The keys are always present, null when unknown.** A subscriber can test one key instead of telling "absent" apart from "unknown". Governs R2.

Product Contract preservation: requirements, decisions and examples unchanged; Dependencies / Assumptions updated with the planning measurements, and the four planning questions are answered by KTD2, KTD4, KTD5 and KTD6.

### Requirements

**Published payload**

- R1. Every published match payload carries two values for its object: the template instrument and whether the template mixed instruments.
- R2. Both keys appear in every payload and are null when the service has no value for the object.
- R3. Values are passed through as Rubin reports them, with no renaming or mapping of instrument names.
- R4. Existing payload keys and their meaning are unchanged, so the addition is backward compatible for current subscribers.

**Capture**

- R5. The two values are taken together from the triggering detection of one delivery: the first delivery of the object that carries both. A delivery carrying only one of them supplies neither. A later delivery fills them only while the object still has neither, and never overwrites a value already held.
- R6. A Lasair delivery never supplies the values. ANTARES, Babamul and Fink supply them when their alert carries the v11.2 fields, as does Pitt-Google if it is switched on again.
- R7. An alert in a schema older than v11.2, or from a broker that drops the fields, leaves the values null without error.

**No other change**

- R8. Nothing in the service acts on the values. Admission, reliability cuts, provenance, summaries, the MCP tools and the web pages behave exactly as before.
- R9. The REST API's `full` detail level shows the same two keys, because it shares the published payload's construction. The lighter detail levels are unchanged.

### Acceptance Examples

- AE1. **Covers R5, R6.** **Given** Lasair delivers an object first and ANTARES delivers the same object ten minutes later with `templateInstrument` DECam and `mixedInstruments` false, **when** the object's batch runs after both deliveries, **then** every published match for it carries DECam and false.
- AE2. **Covers R5.** **Given** ANTARES delivers an object with LSSTCam and Fink later delivers it with DECam, **when** the batch runs, **then** the payload carries LSSTCam.
- AE3. **Covers R2, R6.** **Given** only Lasair ever delivers an object, **when** it is published, **then** both keys are present and null.
- AE4. **Covers R2, R7.** **Given** a broker delivers an alert in a pre-v11.2 schema, **when** the object is published, **then** both keys are present and null and ingest logs no error for the missing fields.
- AE5. **Covers R5, R9.** **Given** an object's matches were already published with null values and a later delivery carries the fields, **when** a user then fetches the object at the API's `full` detail level, **then** the API shows the filled values, while the message already published keeps null and is not re-sent.

### Success Criteria

- After the first Rubin night with the change live on DEV, published payloads carry non-null template values for every object that had a delivery carrying both v11.2 fields before its batch ran. Inside the DECam template footprint some carry DECam. Objects whose only pre-batch deliveries came from Lasair carry null. The check records which of ANTARES, Babamul and Fink do not forward the fields.

### Scope Boundaries

- `templateVersion` and `templateMjdMin/Mean/Max` are not exposed.
- No reliability cut, filter or admission rule based on the template instrument, including Rubin's 0.8 DECam threshold.
- No change to the Lasair filter.
- No new display in the MCP tools, the web pages, the summary endpoint or the API's lighter detail levels.
- No backfill of objects ingested before the change.
- No re-publish when a late delivery fills values after the object's matches went out.
- No tracking of how an object's template changes across its later detections, for example when Rubin replaces a DECam template with an LSSTCam one.

### Dependencies / Assumptions

- ANTARES, Babamul and Fink forward both v11.2 fields today, verified on DEV on 2026-12-18: every one of the newest 4,000 DEV alerts from those brokers carries them (ANTARES as flattened `lsst_diaSource_templateInstrument`/`lsst_diaSource_mixedInstruments`, Babamul under `candidate`, Fink under `diaSource`). All read LSSTCam and false; no DECam template had reached DEV yet.
- A later delivery can fill null values only before the object's batch runs: up to about 15 minutes at low volume (`CROSSMATCH_BATCH_MAX_WAIT_SECONDS`, default 900). Measured on DEV over 14 days to 2026-12-18, Lasair delivered 9,942 objects first; another broker later delivered 7,678 of them, but only 1,825 of the 9,942 Lasair-first objects (18%) received it before the batch ran. So about four in five Lasair-first objects still publish null, while the API's `full` detail later shows the values (AE5).

### Sources / Research

- Issue: scimma/crossmatch-service#142, which quotes Rubin's community-forum announcement of DECam templates.
- Rubin schema: https://sdm-schemas.lsst.io/apdb.html#DiaSource (the v11.2 template fields); DMTN-362, https://dmtn-362.lsst.io/ (DECam template processing and performance).
- Lasair schema, checked 2026-12-18: https://lasair.lsst.ac.uk/schema/ has tables `objects`, `crossmatch_tns`, `sherlock_classifications`, `watchlist_hits` and `objects_ext`, none with a template or instrument column.
- Grounding dossier: `docs/grounding/template-instrument-142.md`, which traces how `reliability` flows from each broker's normalizer to the Alert row and out to the API, MCP and web pages, and which shows what each broker's stored payload keeps.
- Code anchors, verified 2026-12-18:
  - The published payload is built by `build_published_payload` in `crossmatch/matching/payload.py`, called from `crossmatch/tasks/crossmatch.py` and, for `detail == 'full'`, from `crossmatch/api/service.py`.
  - First-seen read-model columns are written in the `get_or_create` defaults in `crossmatch/brokers/__init__.py`. Today repeat deliveries do not update the Alert row and never re-queue a published object. R5 requires changing the repeat-delivery path so it fills the template values while they are still empty; it still must not re-queue.
  - The broker normalizers are in `crossmatch/brokers/normalize.py`.
  - `CONTRACT_VERSION` is in `crossmatch/core/provenance.py`.
- Related learning: `docs/solutions/conventions/catalog-specific-payload-columns.md` (payload key conventions).

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Store the pair as two nullable columns on the Alert row, written at ingest.** The stored broker payload cannot serve: Babamul and Fink keep only a subset, the retention sweep nulls it after the grace period, and a later delivery never replaces it. The batch and the API read them like `reliability` or any other alert column, but they are written by the fill-if-empty rule (KTD3), not by strict first-seen. Governs R5.
- KTD2. **Each normalizer extracts and validates the pair; a delivery that lacks either valid value supplies neither.** An instrument must be a non-empty string and the flag a real boolean (not an integer or a string). Anything else counts as missing, so a malformed broker value never reaches subscribers. Lasair supplies nothing. Pitt-Google extracts the pair too, at no cost, though it is switched off. Governs R3, R5, R6, R7.
- KTD3. **A repeat delivery fills an empty pair with one conditional update.** The update writes both columns only where both are still null, so concurrent deliveries cannot overwrite a held pair and no read-then-write race exists. It runs for any repeat delivery that carries a valid pair, from the same broker or another, and touches neither the alert's status nor its queue time. Governs R5.
- KTD4. **The payload keys are `templateInstrument` and `mixedInstruments`, top level, always emitted.** They keep Rubin's own field names, as the payload already does for `diaObjectId`; service-owned keys stay snake_case. The builder takes the pair as two new arguments defaulting to null, so every caller emits both keys. Governs R1, R2, R4.
- KTD5. **The batch reads the pair from the database at batch time and passes it to the crossmatch beside the alert rows, never inside them.** The alerts frame that LSDB crossmatches keeps its four columns, so the crossmatch's overlapping-column suffixing cannot touch it, and the replay tool's sample format is unchanged. `compute_crossmatch` takes the per-object pair as an optional mapping, the way it already threads TNS enrichment, and replay passes none (its payloads carry null). Governs R1, R5.
- KTD6. **The declared API contract version goes from `1.1.0` to `1.2.0`, and the OpenAPI `PublishedMatch` schema lists both keys as required.** The last additive API change (758203f, matching mode and nearest-first ordering) took the same minor bump. Published messages still carry no version field; the design doc's consumer evolution policy already tells subscribers that top-level keys grow additively. Governs R4, R9.

### High-Level Technical Design

The pair takes one path from broker to subscriber. It is captured once per object, stored on the Alert row, and read in two places that share one payload builder.

```mermaid
flowchart TB
  B[ANTARES / Babamul / Fink / Pitt-Google alert] --> N[Normalizer validates the pair, KTD2]
  L[Lasair alert] --> N2[Normalizer: no pair]
  N --> I[ingest_alert]
  N2 --> I
  I -->|first delivery: create defaults| A[(Alert row: template pair)]
  I -->|repeat delivery: fill only if empty, KTD3| A
  A -->|read at batch time, KTD5| X[crossmatch batch]
  X --> P[build_published_payload, KTD4]
  A -->|read per page| F[API full detail]
  F --> P
  P --> H[Hopskotch match message]
  P --> R[API full response]
```

### Assumptions

- Rubin's schema types the instrument as a string and the flag as a boolean; the DEV payloads match (`"LSSTCam"`, `false`). Rubin's exact DECam instrument string is not yet observed on DEV and is passed through unchanged whatever it is (R3).

### Risks

- **Cross-version replay shows the new keys as differences.** A replay comparing a pre-change image with a post-change one sees two added keys in every published payload. Comparisons between two post-change images are unaffected, since both carry null. Whoever runs the next cross-version replay gate should expect and discount these two keys.

---

## Implementation Units

### U1. Store the template pair on the alert and fill it at ingest

- **Goal:** the Alert row holds the object's template instrument and mixed-instruments flag, set by the first delivery that carries both and filled by a later one only while empty.
- **Requirements:** R5, R7; KTD1, KTD3. Covers AE1, AE2, AE4.
- **Dependencies:** none.
- **Files:** `crossmatch/core/models.py`, `crossmatch/core/migrations/0017_alert_template_instrument.py` (new), `crossmatch/brokers/__init__.py`, `crossmatch/tests/test_ingest.py`.
- **Approach:**
  1. Add two nullable columns to `Alert` next to `reliability` (a text instrument and a boolean flag), with the same comment style as the neighbouring fields. No index and no default.
  2. Generate migration 0017 after `0016_catalogurlhealth_last_failure_at`. It is a plain nullable add, applied automatically by `locked_init` on rollout.
  3. In `ingest_alert`, add both values to the first-seen `get_or_create` defaults from the canonical dict.
  4. Whenever this call did not create the row (the fast-path read found it, or `get_or_create` lost the create race and returned the existing row), and the canonical dict carries a pair, run the KTD3 conditional update before the delivery bookkeeping, so it runs for same-broker repeats and new-broker deliveries alike.
  5. Update the `ingest_alert` docstring: the template pair is the one read-model value a later delivery may fill.
- **Patterns to follow:** the `detection_count` conditional `UPDATE` in `ingest_alert`; the `reliability` column and comment in `core/models.py`.
- **Test scenarios:**
  - A first delivery carrying LSSTCam and false stores both values on the new row.
  - A first delivery with no pair stores two nulls without error. Covers AE4.
  - Lasair delivers first (no pair), then ANTARES delivers with DECam and false: the row holds DECam and false. Covers AE1.
  - ANTARES delivers LSSTCam, then Fink delivers DECam: the row keeps LSSTCam. Covers AE2.
  - A same-broker repeat delivery carrying a pair fills an empty row.
  - A delivery with a pair that loses the create race to a pairless delivery still fills the row.
  - A repeat delivery that fills the pair leaves the alert's status and queue time unchanged and records no new delivery for a same-broker repeat.
  - The migration graph has a single leaf after 0017.
- **Verification:** the ingest tests pass, and `makemigrations --check` reports no pending changes.

### U2. Extract and validate the pair in each broker's normalizer

- **Goal:** every normalizer that sees a triggering diaSource puts a validated pair, or nothing, into the canonical dict.
- **Requirements:** R3, R6, R7; KTD2. Covers AE3, AE4.
- **Dependencies:** none (U1 consumes the keys; the two can land in either order inside the PR).
- **Files:** `crossmatch/brokers/normalize.py`, `crossmatch/tests/test_broker_decoding.py`, `crossmatch/tests/fixtures/brokers/antares_alerts.json`, `crossmatch/tests/fixtures/brokers/babamul_alert.json`, `crossmatch/tests/fixtures/brokers/fink_alert.json`, `crossmatch/tests/fixtures/brokers/pittgoogle_alert.json`.
- **Approach:**
  1. Add one small helper that takes an instrument and a flag and returns the validated pair or `(None, None)`, per KTD2.
  2. Call it in `normalize_antares` (flattened `lsst_diaSource_templateInstrument` and `lsst_diaSource_mixedInstruments`), `normalize_pittgoogle` (`diaSource`), `normalize_babamul` (`candidate`) and `normalize_fink` (`diaSource`), and add the two canonical keys.
  3. Leave `normalize_lasair` unchanged; the ingest side reads absent keys as null.
  4. Add the two fields to the ANTARES, Babamul, Fink and Pitt-Google fixtures, mirroring the DEV payloads, and update the canonical-keys list in the `ingest_alert` docstring.
- **Patterns to follow:** `_finite` and the `reliability` extraction in each normalizer.
- **Test scenarios:**
  - Each of the four normalizers returns LSSTCam and false from its fixture.
  - A Lasair alert yields no pair. Covers AE3.
  - An alert without the fields (pre-v11.2) yields `(None, None)`. Covers AE4.
  - A pair with only the instrument, or only the flag, yields `(None, None)`.
  - A flag given as an integer 0 or the string "false", or an empty or non-string instrument, yields `(None, None)`.
  - A DECam pair with the flag true passes through unchanged.
- **Verification:** the decoding tests pass for all five brokers.

### U3. Carry the pair into every published match

- **Goal:** every match the batch publishes carries `templateInstrument` and `mixedInstruments` for its object.
- **Requirements:** R1, R2, R4; KTD4, KTD5. Covers AE1, AE3.
- **Dependencies:** U1.
- **Files:** `crossmatch/matching/payload.py`, `crossmatch/tasks/crossmatch.py`, `crossmatch/tests/test_payload.py`, `crossmatch/tests/test_crossmatch_compute.py`.
- **Approach:**
  1. Give `build_published_payload` two optional arguments for the pair, defaulting to null, and always emit both keys; extend its docstring's stable-keys list.
  2. In `crossmatch_batch`, after loading the alert rows, read the pair for the batch's alerts into a mapping keyed by diaObjectId.
  3. Pass the mapping to `compute_crossmatch` as a new optional argument, which hands it to `_catalog_records`, which looks up each row's object; a missing entry means null.
  4. Leave `replay/snapshot.py` calling without the mapping.
- **Patterns to follow:** how `tns_enrichment` is threaded from `compute_crossmatch` into `_catalog_records` and the payload build.
- **Test scenarios:**
  - The builder with no pair arguments emits both keys as null and keeps every existing key and value.
  - The builder with DECam and true emits exactly those values.
  - A batch over two alerts, one with a stored pair and one without, publishes matches carrying the pair for the first and nulls for the second. Covers AE1, AE3.
  - Every match of one object across several catalogs carries the same pair.
  - The alerts frame handed to the crossmatch still has only its four columns.
- **Verification:** the payload and compute tests pass, and the existing payload tests pass unchanged apart from the two new keys.

### U4. Show the pair at the API's full detail level and declare it in the contract

- **Goal:** the API's `full` detail level returns the same two keys as the stream, and the OpenAPI contract declares them.
- **Requirements:** R4, R8, R9; KTD4, KTD6. Covers AE5.
- **Dependencies:** U1, U3.
- **Files:** `crossmatch/api/service.py`, `crossmatch/api/openapi.py`, `crossmatch/core/provenance.py`, `crossmatch/tests/test_object_lookup_service.py`, `crossmatch/tests/test_recent_crossmatch_service.py`, `crossmatch/tests/test_openapi_completeness.py`.
- **Approach:**
  1. In the `full` branch of the match-building helper in `api/service.py`, load the pair for the page's object ids in one query, beside the TNS associations, and pass it to `build_published_payload`.
  2. Add both keys to the `PublishedMatch` schema: required, the instrument as string-or-null and the flag as boolean-or-null, each with a one-line description.
  3. Bump `CONTRACT_VERSION` to `1.2.0`.
  4. Leave the `matches` and `ids` detail levels, the summary, the MCP projection and the web pages untouched (R8).
- **Patterns to follow:** the TNS association lookup in the same `full` branch.
- **Test scenarios:**
  - A `full` object lookup returns both keys with the stored pair. Covers AE5.
  - A `full` lookup for an object with no pair returns both keys as null.
  - A `matches` lookup returns no template keys.
  - The OpenAPI completeness test passes with the two new required keys.
  - The API reports contract version 1.2.0.
- **Verification:** the API and OpenAPI tests pass.

### U5. Document the new keys

- **Goal:** subscribers and API users can read what the two keys mean, when they are null, and which brokers supply them.
- **Requirements:** R1, R2, R6.
- **Dependencies:** U3, U4.
- **Files:** `scimma_crossmatch_service_design.md`, `docs/api/recent-crossmatch-api.md`, `CHANGELOG.md`.
- **Approach:**
  1. In the design doc's published-payload section, add both keys to the example and a short paragraph: Rubin's names, taken from the first delivery that carries both, null when no broker supplied them (always for Lasair-only objects), never updated after publish, and not acted on by the service.
  2. Add the keys to the API doc's `full` example and note that the API may show a pair the published message lacked (AE5).
  3. Add an `[Unreleased]` CHANGELOG entry under Added naming #142.
- **Test expectation:** none -- documentation only.
- **Verification:** the docs describe the keys and match the builder's behavior.

---

## Verification Contract

| Check | Command or method | Proves |
|---|---|---|
| Test suite | `docker compose --env-file docker/.env -f docker/docker-compose.yaml run --rm --no-deps -e BABAMUL_ENABLED=false celery-worker sh -c 'pip install -q -r requirements.dev.txt && python -m pytest'` | U1-U4 behavior, no regressions |
| Migrations | `python manage.py makemigrations --check --dry-run` in the same container | 0017 is the only new migration and the graph has one leaf |
| Formatting | `black -S` on the changed hunks only, never whole existing files | Style without churn |
| Lock drift | none needed: no dependency changes | - |

---

## Definition of Done

- U1-U5 are complete and their test scenarios pass in the container suite.
- Migration 0017 is the single new leaf and `makemigrations --check` is clean.
- No changed behavior outside R1-R9: the summary, MCP, web pages and reliability cuts are untouched.
- The CHANGELOG `[Unreleased]` section names the change.
- No dead or experimental code from abandoned approaches remains in the diff.
- The PR is opened ready for review from the `bot` fork, with this plan and its grounding dossier in a separate `docs:` commit.
