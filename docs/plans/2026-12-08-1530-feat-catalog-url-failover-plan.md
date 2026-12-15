---
title: Catalog URL Failover - Plan
type: feat
date: 2026-12-08
topic: catalog-url-failover
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Catalog URL Failover - Plan

## Goal Capsule

- **Objective:** A crossmatch catalog that has more than one copy keeps producing matches when one copy's host goes down. Operators are told when the service switches copies and when a host stays unreachable for a long time. This is GitHub issue scimma/crossmatch-service#149.
- **Product authority:** This plan covers multi-URL failover only. Switching Gaia from DR3 to DR4 is the motivating next step and is not in scope here (see How This Work Fits Together).
- **Means:** a Postgres-backed URL health record per catalog copy, consulted by an in-batch failover loop and refreshed by a periodic probe, with alerts exported from that record (KTD1, KTD3, KTD6).
- **Open blockers:** None.
- **Stop conditions:** stop and ask if implementation shows a settled Key Decision cannot work, or if meeting a requirement would need a new dependency (which would require re-pinning against the Dask cluster).
- **Execution profile:** one app PR on scimma/crossmatch-service (U1-U6), then one gitops MR on ncsa-caps-rse/crossmatch-service-k8s-gitops (U7) that merges only after the app release carrying the new table is deployed to the cluster it targets.
- **Who finishes:** Claude implements, pushes the feature branch to the `bot` remote and opens the upstream PR and the GitLab MR. The maintainer merges, tags the release and promotes to PROD.

---

## Product Contract

### Summary

Any catalog can be configured with an ordered list of URLs, which are treated as identical copies.
The service stays on whichever URL is working and moves to the next usable one, in the same batch, when the current one fails.
Every switch is logged and alerts operators.
A URL that has been unreachable longer than a configurable threshold raises its own alert, stops being tried by batches, and comes back automatically when a slow probe finds it answering again.

### Problem Frame

Each crossmatch catalog has exactly one URL today (`crossmatch/project/settings.py`, one env var per catalog). A transient read error is retried a few times against that same URL. When the retries run out, the catalog is skipped for that batch, and the next batch tries the same URL again. Nothing remembers that a host has been down. The only way back is for someone to edit the URL in gitops and redeploy, which is how the SkyMapper dead-URL incident was fixed.

That was tolerable because Gaia DR3, DES Y6 Gold and DELVE DR3 Gold are read from STScI's AWS S3 copies, which have been stable. The flaky host has been data.lsdb.io at the University of Washington, which serves SkyMapper DR4.

The planned move to Gaia DR4 changes this. Gaia DR4 has no AWS S3 copy. It is served only over HTTP, from UW (the same host that keeps dropping SkyMapper reads) and from SLAC. With a single URL, Gaia matches would be as fragile as SkyMapper's: a UW outage would remove Gaia from every published crossmatch until an operator stepped in. data.lsdb.io lists several catalogs as multiple copies at different hosts, and the LINCC team's guidance is that copies at different servers are kept in sync.

### How This Work Fits Together

<!-- ce-section: work-relationships -->

This plan covers multi-URL failover for any configured catalog. The list below is the current understanding of the surrounding work, not a committed roadmap.

- Gaia DR3 to DR4 switch (new columns, release label, footprint, payload keys, and the downstream consumer schema change)
  - Depends on this plan, because DR4's only copies are UW and SLAC over HTTP.
  - Is the first real user of this plan, with SLAC and UW configured as its two URLs.
- Adding the existing US-West HTTP copies as second URLs for Gaia DR3, DES Y6 Gold and DELVE DR3 Gold
  - Depends on this plan. After that it is a gitops config change only.
  - Still to decide whether it is worth doing, since the S3 copies have been stable.
- A second copy of SkyMapper DR4
  - Still to decide. data.lsdb.io lists none today, so this plan cannot help SkyMapper until one exists.

### Key Decisions

- **Stay on the URL that works; no automatic fail-back.** List order sets the starting choice and the order in which fallbacks are tried after a failure. The service does not return to an earlier URL when it recovers, so there are fewer switches between hosts. Governs R6. (session-settled: user-directed — chosen over returning to the first-listed URL once it recovers: fewer host switches matter more than operator control of which host normally carries load)
- **A URL unreachable past the threshold alerts and keeps being slow-probed.** It returns to service automatically and needs no operator reset. Governs R10, R11, R14. (session-settled: user-directed — chosen over stop-and-manual-reset and over alert-only: recovery should not wait on an operator, but the outage must be visible)
- **Batches do not try long-failed URLs, even as a last resort.** This bounds batch time while a host is dead. The existing catalog-skip alert covers the case where nothing usable is left. Governs R5, R10. (session-settled: user-approved — chosen over trying every configured URL before skipping: avoids adding retry and timeout latency to every batch for the length of a host outage)
- **Copies are trusted to be identical, and which URL served a batch is not stored.** Logs and the switch alert are the record. Governs R1, R15. (session-settled: user-directed — chosen over storing the serving URL per batch and over verifying copy equivalence at load: the LINCC team indicates copies across servers stay in sync)
- **"Failed" means the existing retries ran out, or the batch time limit cut a read off.** There is no second, longer test for a persistent failure. A host that hangs instead of erroring must count too, or failover never fires for it. Governs R4, R8.
- **Defaults favor quiet alerts over fast recovery detection.** The long-outage threshold sits well beyond a night of flakiness, and the probe is slow, so a recovered host comes back within the probe interval rather than instantly. Governs R10, R11.

### Requirements

**Configuration**

- R1. Any catalog may be configured with an ordered list of one or more URLs. All URLs of one catalog are treated as identical copies of the same HATS build.
- R2. A catalog configured with a single URL, in today's configuration form, keeps working with no config change.
- R3. No catalog's default URL list changes in this work.

**Failover during a batch**

- R4. A URL counts as failed for a batch when its reads use up the existing transient-read retries, or when the batch time limit cuts off a read from it.
- R5. When the current URL fails, the same batch tries the catalog's other URLs that are not long-failed, in list order, before skipping the catalog.
- R6. A catalog's current URL is whichever URL last served it successfully. Before any successful read, the first-listed URL is current. The service does not move back to an earlier-listed URL when that URL recovers.
- R7. When no usable URL serves the read, the catalog is skipped for the batch exactly as today, with the skipped-read-failure outcome, the skip metric and the existing `CrossmatchCatalogSkipped` alert.
- R8. Failover does not change how a batch's existing time limits are enforced: a batch that runs out of time still reverts as today. Because the URL whose read was cut off counts as failed (R4), the retried batch starts on the next usable URL.
- R16. A deterministic error from a catalog's current URL, such as a missing or colliding column or version skew, still fails the batch loud as today and does not trigger failover.
- R17. A deterministic error from a fallback URL during failover is treated as a copy mismatch: it is logged and alerted, and that catalog is skipped for the batch instead of failing the whole batch.

**URL health across batches**

- R9. Every crossmatch worker sees the same current URL and the same failure-start time for each URL, and both survive worker restarts. An outage's length is measured in wall-clock time across the whole service.
- R10. A URL that has been failing continuously for longer than a configurable threshold (default about 24 hours) is marked long-failed, and batches stop trying it.
- R11. A periodic probe with a configurable cadence (default about 1 hour) checks every URL that is in a failure period, whether long-failed or not. A URL that answers ends its failure period and clears any long-failed mark. It becomes a usable fallback again, and it becomes current only when the catalog has no working current URL.
- R12. A successful read or a successful probe of a URL ends that URL's failure period.
- R13. R10 and R11 apply to single-URL catalogs too. A single-URL catalog whose only URL is long-failed is skipped by batches without a read attempt until the probe clears it.

**Operator visibility**

- R14. Each switch of a catalog's current URL is logged with the catalog, the old URL, the new URL and the reason, and raises an operator alert delivered like the existing pipeline email alerts. A copy mismatch (R17) raises an alert in the same way. A URL being marked long-failed raises an alert that resolves when the probe clears it, and both transitions are logged.
- R15. The URL serving each catalog read is logged. Nothing about which URL served a batch is stored in the database.

### URL lifecycle

```mermaid
flowchart TB
  C[Current: serving reads] -->|retries exhausted or read cut off by time limit| F[Failing: outage clock running]
  F -->|another usable URL serves| S[Switch logged and alerted, other URL becomes current]
  F -->|read or probe succeeds| U[Usable fallback]
  F -->|failing longer than threshold| L[Long-failed: alert fires, batches skip it]
  L -->|probe succeeds| U
  U -->|current URL fails; first usable in list order| C
  U -->|retries exhausted in a batch| F
```

A URL is current, a usable fallback, failing, or long-failed. The Requirements are authoritative; the diagram only illustrates them.

### Acceptance Examples

- AE1. **Covers R5, R6, R14.** **Given** Gaia is configured with [SLAC, UW] and SLAC is current, **when** SLAC's reads run out of retries in a batch, **then** the same batch reads Gaia from UW, Gaia matches are published for that batch, and one switch is logged and alerted. **When** SLAC recovers later, **then** batches keep using UW.
- AE2. **Covers R5, R7, R10.** **Given** both Gaia URLs fail in a batch and neither is long-failed, **then** Gaia is skipped for that batch as today, and the next batch tries both URLs again. This repeats until one recovers or both pass the threshold.
- AE3. **Covers R10, R11, R13, R14.** **Given** SkyMapper's only URL has been failing for 25 hours, **then** it is marked long-failed, the long-outage alert fires, and later batches skip SkyMapper without trying it. **When** the next probe gets an answer, **then** the mark clears, the alert resolves, and the next batch reads SkyMapper.
- AE4. **Covers R9.** **Given** UW has been failing for 20 hours, **when** every worker pod restarts, **then** UW is marked long-failed about 4 hours later, not 24 hours after the restart.
- AE5. **Covers R16, R17.** **Given** the current Gaia URL is down and the fallback copy lacks a configured column, **then** the copy mismatch is logged and alerted, Gaia is skipped for that batch, and the other catalogs publish normally. **Given** the same column error comes from the current URL, **then** the batch fails loud as today.
- AE6. **Covers R2, R3.** **Given** an existing deployment with unchanged config, **then** every catalog behaves as today until one of its URLs fails for longer than the threshold.
- AE7. **Covers R4, R8.** **Given** SLAC is current and stops responding without returning errors, **when** the batch time limit cuts off the Gaia read, **then** the batch reverts as today, SLAC's outage clock starts, and the retried batch reads Gaia from UW.

### Scope Boundaries

- The Gaia DR3 to DR4 switch is out of scope; see How This Work Fits Together.
- Automatic fail-back to the first-listed URL is out of scope.
- Storing which URL served each batch, and checking that copies are equivalent, are out of scope.
- Showing URL health in the public API, the web UI or the chat connector is out of scope.
- Choosing URLs by speed or region, or spreading load across copies, is out of scope.
- Retrying a batch's skipped catalog later, once a URL recovers, is out of scope. A skip stays as permanent as it is today.

### Dependencies / Assumptions

- Assumption: copies of a catalog listed at different hosts are kept in sync, per the LINCC team. Nothing in this work verifies it.
- Dependency: the alerts in R14 are Prometheus rules in the gitops repository (`../crossmatch-service-k8s-gitops/apps/monitoring/`), next to the existing `CrossmatchCatalogSkipped` rule. Configuring URL lists on DEV and PROD is also a gitops change.
- DEV and PROD both run two Celery worker pods (the chart default), so the per-process state used today cannot satisfy R9.

### Sources / Research

- GitHub issue scimma/crossmatch-service#149.
- data.lsdb.io catalog index (from its site bundle, 2026-12-08). Gaia DR3 has US-East S3, US-West HTTP and Europe HTTP (CDS) copies. DES Y6 Gold and DELVE DR3 Gold have US-East S3 and US-West HTTP. SkyMapper DR4 and Euclid DR1 MER have one copy each. The site lists SLAC as an alternate location of a catalog entry.
- https://docs.lsdb.io/en/latest/data-access/datalsdb.html describes the hosting regions, and notes that copies can come from different HATS builder versions.
- Current read, retry and skip path: `crossmatch/matching/catalog.py` (`_read_with_retry`, `_TRANSIENT_READ_SIGNATURES`, `_catalog_cache`, `_get_catalog`) and `crossmatch/tasks/crossmatch.py` (the catalog loop and `CATALOG_SKIPPED`).
- Read-retry settings `CROSSMATCH_READ_RETRIES` and `CROSSMATCH_READ_RETRY_BACKOFF_SECONDS` in `crossmatch/project/settings.py`.
- Existing skip alert: `../crossmatch-service-k8s-gitops/apps/monitoring/templates/prometheusrule-pipeline.yaml` (`CrossmatchCatalogSkipped`, with `catalogSkipRepeatWindow: 3h` in `values.yaml`).
- `docs/solutions/integration-issues/dask-erred-futures-replay-failed-catalog-read.md` explains how a failed read can be replayed from Dask erred futures. Failover retries must not replay a stored failure from the old URL.
- Grounding dossier: `docs/grounding/catalog-url-failover.md`.

---

## Planning Contract

**Product Contract preservation:** changed: R6 — added "Before any successful read, the first-listed URL is current", which Key Decisions already stated. The planning questions the brainstorm deferred are answered by KTD1-KTD10 and removed from the Product Contract. Mermaid labels lost two semicolons (a rendering fix, `docs/solutions/developer-experience/mermaid-semicolon-statement-separator-gotcha.md`). No other scope change.

### Key Technical Decisions

- KTD1. **URL health lives in a new Postgres table, one row per (catalog, URL).** Each row holds whether it is current, when its failure period began, the last failure reason, whether it is long-failed, when it became current, and when a copy mismatch was last seen. Valkey keeps no data on disk on DEV or PROD (gitops `apps/crossmatch-service/values.yaml`, valkey has no `storage`), so it cannot meet R9 or AE4. Rows are seeded lazily from configuration on first use, the first-listed URL becomes current when none is (R6), and rows for URLs no longer configured are deleted when the catalog's rows are reconciled. Migration `0014` is a plain `CreateModel` with a unique constraint on (catalog, url). Avoid `CREATE INDEX CONCURRENTLY`, per `docs/solutions/integration-issues/create-index-concurrently-deadlocks-under-locked-init.md`.
- KTD2. **State changes are short compare-and-set transactions.** Each one takes `select_for_update()` on the catalog's rows, re-reads the current URL and then writes, never holding a lock across a Dask read. When two workers fail over the same catalog at once, the second sees the first one's switch and adopts it instead of switching again. This is the in-repo row-locking idiom (`crossmatch/tasks/schedule.py` dispatch claims).
- KTD3. **The attempt order for a batch:** the current URL first if it is not in a failure period, then the catalog's other URLs that are not long-failed in list order (R5), and last a current URL that is in a failure period. Long-failed URLs are never tried (R10, R13). In this plan "usable" (R7, R11) means not long-failed. This gives AE2 (both failing URLs are retried) and AE7 (a cut-off current URL goes behind the other copies).
- KTD4. **Failover wraps the existing per-URL read rather than replacing it.** A new failover function in `crossmatch/matching/` runs the attempt order. It calls the existing single-URL read (`crossmatch_alerts` under `_read_with_retry`) with a per-URL copy of the catalog config, and returns the result together with the config that served it. The task uses the serving config for `catalog_moc`, so the footprint map comes from the copy that answered. The in-process caches (`_catalog_cache`, `_skymap_moc_cache`) are keyed by (name, url).
- KTD5. **Outcomes reach the state store through an injected recorder.** Production passes a database recorder. Replay passes a read-only recorder that reads the current URL and fails over in memory but writes nothing and emits nothing, because replay shares `compute_crossmatch` (`crossmatch/replay/snapshot.py`). This mirrors how metrics already live in the production `on_catalog` callback.
- KTD6. **The three alerts read the table through the existing postgres-exporter custom-query pattern.** The pattern is gitops `apps/monitoring/templates/exporter-postgres-queries.yaml`, the same route as `crossmatch_pending_alerts`. Worker metrics are per process and are wiped at worker start (`crossmatch/project/celery.py`), so a counter or gauge there would miss the first event after a restart and could not resolve reliably. The exporter publishes per-URL gauges for long-failed, last-mismatch time and became-current time, each labelled by catalog and URL, so each switch to a different URL is its own alert instance. A flap back to a URL whose switch alert is still firing within the window gives one email, and every switch stays in the logs (R14). The rules are: long-failed while the gauge is 1; switch while the current URL became current within a window; copy mismatch while one was seen within a window; and an `absent()` guard if the query stops returning. A became-current time of null (initial seeding) never alerts.
- KTD7. **Configuration reuses the existing `*_HATS_URL` env vars, parsed as comma-separated lists.** This follows the precedent of `BABAMUL_TOPICS` in `crossmatch/project/settings.py`. Each catalog entry gains `hats_urls`, and `hats_url` stays as the first URL, so existing code, fixtures and replay context keep their shape. A single URL is a one-element list, so R2 needs no deploy-contract or gitops template change. A new `_validate_hats_urls` refuses an empty list, blank entries and duplicates. The new knobs are `CROSSMATCH_CATALOG_PROBE_INTERVAL_SECONDS` (default 3600) and `CROSSMATCH_CATALOG_LONG_FAILED_SECONDS` (default 86400). The two are not cross-validated: a misordered pair only delays recovery and is fixed in gitops.
- KTD8. **The soft time limit is recorded without catching it as a read error.** The URL failure is recorded inside the existing type-first `except SoftTimeLimitExceeded` handler in the failover loop. That recording is wrapped so that any error it raises is logged and dropped, and the original `SoftTimeLimitExceeded` is always re-raised, per `docs/solutions/integration-issues/soft-time-limit-swallowed-by-exception-classifier.md`. The log line includes how long that URL's read had run, so a cutoff caused by earlier catalogs using up the budget is visible. A stalled HTTP read can also surface earlier, as fsspec's `FSTimeoutError` from aiohttp's 300 s request timeout, or as a `ClientConnectorError`. `_TRANSIENT_READ_SIGNATURES` matches neither today, so `TimeoutError` (which covers `FSTimeoutError`, `ServerTimeoutError` and `ConnectionTimeoutError` by class name) and `ClientConnectorError` are added to it. Otherwise R16 would re-raise a hang on the current URL and failover would never fire (R4).
- KTD9. **No overlap is a served read, and a copy mismatch is a dedicated exception from the failover loop.** lsdb's `RuntimeError` "Catalogs do not overlap" from any URL means the host answered. The loop records it as a success for that URL (switching if that URL is a fallback, R6, R12) and re-raises it unchanged, so the task loop still maps it to `CATALOG_NO_OVERLAP`. The copy-mismatch exception is raised for any other deterministic error, such as the `ValueError` from `_get_catalog`'s schema check, on a URL other than the current one. The task loop maps it to `CATALOG_SKIPPED` (R17), following the `CatalogCoverageUnavailable` precedent. A mismatch does not start the URL's failure period, because the host is reachable.
- KTD10. **The probe is a Celery beat task that fans out one probe task per failing URL.** It is registered like `RefreshTnsSnapshot` in `crossmatch/tasks/schedule.py`. The beat task reconciles rows against configuration, then dispatches one task per URL in a failure period. Each per-URL task has its own explicit soft time limit, so one hanging host cannot starve the others. A cutoff records a failure for that URL through the same guarded call as KTD8.
  - **What a probe reads:** it opens the HATS catalog without the point map, the same way `_open_catalog` does for SkyMapper, and reads one data partition. That partition compute goes through the worker's default Dask client (`crossmatch/core/dask.py`), so it runs on the remote cluster. It therefore runs under `_read_with_retry`, which releases erred futures after a failure, or the next hourly probe of the same partition would replay the stored error (`docs/solutions/integration-issues/dask-erred-futures-replay-failed-catalog-read.md`).
  - **Probe success differs from read success:** a probe success ends the URL's failure period and clears any long-failed mark (R12). It makes the URL current only when the current URL is itself in a failure period or long-failed (R11). It never takes over from a working current URL, which would be a fail-back. A probe failure keeps the period running and marks the URL long-failed once it is past the threshold.

### Considered and Not Built

- **Startup check that the probe interval is shorter than the long-failed threshold.** A misordered pair only delays recovery, and it is fixed with a gitops edit. Revisit if a bad pairing is ever deployed.

### High-Level Technical Design

The read path and its interaction with the shared state, as a sequence. This is directional guidance.

```mermaid
sequenceDiagram
  participant T as crossmatch_batch loop
  participant F as failover loop
  participant S as URL state (Postgres)
  participant R as single-URL read (retry)
  T->>F: read catalog
  F->>S: seed or reconcile, get attempt order
  loop each URL in attempt order
    F->>R: read with per-URL config
    alt read succeeds
      F->>S: record success (switch if not current)
      F-->>T: result and serving config
    else retries exhausted
      F->>S: record failure, start outage clock
    else deterministic error on a fallback
      F->>S: record copy mismatch
      F-->>T: copy-mismatch error, catalog skipped
    else soft time limit
      F->>S: record failure (guarded)
      F-->>T: re-raise time limit, batch reverts
    end
  end
  F-->>T: all usable URLs failed, catalog skipped
```

A deterministic error on the current URL is re-raised unchanged (R16) and is not drawn. The URL lifecycle diagram in the Product Contract shows the per-URL states.

### Assumptions

- A host whose failures appear only under heavy concurrent batch reads (the data.lsdb.io pattern in `docs/solutions/integration-issues/hats-catalog-read-transient-disconnect-fsspec-typeerror.md`) may pass the single-partition probe. The accepted consequence is that its long-failed alert clears and fires again only after a further threshold.
- A read killed by the batch hard time limit runs no Python and records nothing. The existing stuck-batch timer recovers the batch.

### Risks & Dependencies

| Risk | Mitigation |
|---|---|
| A failed URL's error is replayed from Dask erred futures on retry | A different URL builds a different task graph, so its keys differ. The existing per-attempt `_release_erred_futures` stays in place for same-URL retries. U3 adds a real local Dask test. |
| A soft time limit blames a healthy URL because earlier catalogs used up the budget | Accepted under R4. KTD8 logs the read's elapsed time, and the switch alert makes it visible. |
| The exporter query runs before the table exists | U7 merges only after the app release is deployed. The GRANT is guarded by `to_regclass`, as the existing grant is, and an `absent()` rule catches a broken query. |
| A failover loop that tries several URLs pushes the batch past its soft limit | It is bounded by KTD3, since long-failed URLs are never tried. A cutoff is then handled by R8. |

### System-Wide Impact

- **Replay (DEV):** follows the current URL read-only (KTD5). Its recorded context keeps `hats_url` as the first-listed URL.
- **Provenance, API and chat connector:** must not expose URLs. The existing allowlist test in `crossmatch/tests/test_provenance_builder.py` keeps covering it.
- **Operators:** three new email alerts. A configured URL list is a gitops edit to the existing `*_hats_url` values.

### Sources & Research

- `docs/solutions/integration-issues/dask-erred-futures-replay-failed-catalog-read.md`, `soft-time-limit-swallowed-by-exception-classifier.md`, `hats-catalog-read-transient-disconnect-fsspec-typeerror.md`, `create-index-concurrently-deadlocks-under-locked-init.md`; `docs/solutions/conventions/argocd-apps-applied-manually.md`.
- Alert rule test precedent for counters hidden by a worker restart: gitops `ci/alert-rule-tests/pipeline.test.yaml`. It is the reason for KTD6.

---

## Implementation Units

### PR1: Catalog URL failover (app repo, scimma/crossmatch-service)

Waits on: nothing.

### U1. Parse catalog URL lists from configuration

**Goal:** Every catalog entry carries an ordered, validated URL list from its existing env var.

**Requirements:** R1, R2, R3, R10, R11 (knobs).

**Dependencies:** none.

**Files:**
- `crossmatch/project/settings.py`
- `scripts/dump_catalog_columns.py`
- `crossmatch/tests/test_catalog_config.py`

**Approach:**
1. Parse each `*_HATS_URL` as a comma list per KTD7, keeping today's defaults unchanged (R3).
2. Add `hats_urls` to every `CROSSMATCH_CATALOGS` entry (including the Euclid loop) and keep `hats_url` as the first URL.
3. Add `_validate_hats_urls` and the probe interval and threshold settings (KTD7).
4. Make `scripts/dump_catalog_columns.py` split the env var and use the first URL.

**Patterns to follow:** `BABAMUL_TOPICS` parsing, the `_validate_*` functions and the batch time-bounds check in `crossmatch/project/settings.py`.

**Test scenarios** (subprocess settings load, as `test_catalog_config.py` does today):
- Covers AE6. An unset env var gives each catalog a one-element `hats_urls` equal to today's default, and `hats_url` is unchanged.
- `GAIA_HATS_URL="a, b"` gives `hats_urls == ["a", "b"]` and `hats_url == "a"`.
- A trailing comma or blank entry is dropped. An all-blank value is refused with `ImproperlyConfigured`.
- A duplicate URL is refused.

**Verification:** settings load with defaults and with lists. A bad list fails at import and names the catalog.

### U2. URL health table and state store

**Goal:** A durable, shared record of each catalog URL's health with the transitions R6 and R9-R13 need.

**Requirements:** R6, R9, R10, R12, R13; KTD1, KTD2, KTD3.

**Dependencies:** U1.

**Files:**
- `crossmatch/core/models.py`
- `crossmatch/core/migrations/0014_catalog_url_health.py`
- `crossmatch/matching/url_state.py` (new)
- `crossmatch/tests/test_url_state.py` (new)

**Approach:**
1. Add the model per KTD1, with an explicit `db_table` and a unique constraint on (catalog, url).
2. In `url_state.py`, provide these operations:
   - reconcile with config: create missing rows so that a concurrent insert of the same (catalog, url) is harmless, then take the row lock and re-read before deleting unconfigured rows and making the first-listed URL current when none is;
   - compute the attempt order per KTD3;
   - record read success: end the failure period and, if the URL is not current, switch the current URL to it, logging the old URL, new URL and reason (R14);
   - record probe success: end the failure period and clear any long-failed mark, and switch the current URL to it only when the current URL is in a failure period or long-failed (KTD10);
   - record failure: start the outage clock if it is not running, and set long-failed once past the threshold;
   - record copy mismatch;
   - a read-only variant for replay (KTD5).
3. Each write is a short `select_for_update` transaction per KTD2.

**Patterns to follow:** `TnsSnapshotMeta` and `ObjectCrossmatchRecord` in `crossmatch/core/models.py`, and the `select_for_update` usage in `crossmatch/tasks/schedule.py`.

**Test scenarios** (pytest `django_db`; the seam catches state logic and locking, not Dask behavior):
- First use seeds every configured URL and makes the first-listed URL current with a null became-current time.
- The attempt order is: the current URL if healthy, then the other non-long-failed URLs in list order, then a current URL that is in a failure period. Long-failed URLs are left out (KTD3).
- A success on a non-current URL switches the current URL, stamps the became-current time and logs the switch with the reason taken from the old URL's last failure.
- A success on the current URL changes nothing except clearing its failure period.
- A probe success on a fallback while the current URL is healthy clears the fallback's failure period and does not switch.
- A probe success on a fallback while the current URL is in a failure period switches to it and logs the switch.
- Covers AE4. A failure on a URL whose clock started 20 hours ago keeps the original start. Simulated restart: a fresh read of the rows, then a failure at hour 24, marks it long-failed.
- A second failure does not move the clock forward.
- A URL removed from config loses its row. If it was current, the first-listed configured URL becomes current.
- Two first uses of the same catalog in separate, simultaneous database transactions both succeed, and the result is one row per configured URL with exactly one current.
- Two concurrent successes on different URLs leave exactly one current URL. This can be tested with two transactions in sequence, the second of which sees the first's switch.
- The read-only recorder performs no writes.

**Verification:** the migration applies cleanly and `makemigrations --check` reports no changes.

### U3. Failover read loop

**Goal:** One catalog read tries URLs in attempt order and reports which copy served it.

**Requirements:** R4, R5, R7, R15, R16, R17; KTD4, KTD8, KTD9.

**Dependencies:** U2.

**Files:**
- `crossmatch/matching/catalog.py`
- `crossmatch/matching/failover.py` (new)
- `crossmatch/tests/test_catalog_failover.py` (new)
- `crossmatch/tests/test_catalog_read_retry.py`

**Approach:**
1. Key `_catalog_cache` and `_skymap_moc_cache` by (name, url), and add `TimeoutError` and `ClientConnectorError` to `_TRANSIENT_READ_SIGNATURES` (KTD8).
2. The failover function takes the catalog config and a recorder, asks the recorder for the attempt order, and runs the existing single-URL read per URL with a per-URL config copy.
3. Branch on the outcome of each attempt:
   - On success, record read success and return the result and serving config.
   - On lsdb's "Catalogs do not overlap" `RuntimeError`, record read success for that URL and re-raise it unchanged (KTD9).
   - On a transient failure, record failure and try the next URL.
   - On a deterministic error, re-raise if the URL is current (R16). Otherwise record a copy mismatch and raise the dedicated mismatch exception (R17).
   - On `SoftTimeLimitExceeded`, record failure in a guarded call and re-raise (KTD8).
4. With nothing left to try, raise a transient-classified error so the task skips the catalog (R7). This includes the case where every URL is long-failed, and then no read is attempted (R13).
5. Log the serving URL for every read (R15).

**Execution note:** start with a failing test for the soft-time-limit path. It is the one most likely to regress silently.

**Patterns to follow:** fakes and `override_settings` in `crossmatch/tests/test_catalog_read_retry.py`; the `CatalogCoverageUnavailable` exception style.

**Test scenarios:**
- Covers AE1. The first URL raises a transient error through every retry, the second serves, and the result comes back with the second URL's config. The recorder saw a failure for the first URL and a success for the second.
- Covers AE2. Both URLs fail transiently: a transient-classified error is raised, and both failures are recorded.
- All URLs long-failed: no read is attempted and a transient-classified error is raised.
- Covers AE5. A `ValueError` from the schema check on a fallback raises the mismatch exception and records a mismatch, with no failure period started. The same error on the current URL re-raises as `ValueError`.
- Covers AE7. A `SoftTimeLimitExceeded`, including one chained from a transient error, is re-raised as itself after a failure is recorded. When the recorder itself raises, the original `SoftTimeLimitExceeded` still propagates.
- A real local Dask `LocalCluster` with an on-disk flag file fails the first URL's read. The fallback URL's read returns data and does not replay the first URL's stored error.
- Cached catalogs for two URLs of one catalog are distinct objects.
- The current URL fails transiently and the fallback raises "Catalogs do not overlap": read success is recorded for the fallback (it becomes current), no mismatch is recorded, and the no-overlap error propagates.
- A current URL in a failure period that raises "Catalogs do not overlap" ends its failure period.
- An `FSTimeoutError`, and a `ClientConnectorError` raised after the catalog opened, on the current URL are retried as transient, record a URL failure and fail over to the next URL. They are not re-raised under R16.

**Verification:** the existing retry tests still pass unchanged apart from the cache key.

### U4. Wire failover into the batch and replay

**Goal:** `compute_crossmatch` reads every catalog through the failover loop, maps outcomes to catalog outcomes, and keeps replay side-effect free.

**Requirements:** R7, R8, R16, R17, R13; KTD4, KTD5, KTD9.

**Dependencies:** U3.

**Files:**
- `crossmatch/tasks/crossmatch.py`
- `crossmatch/replay/snapshot.py`
- `crossmatch/tests/test_crossmatch_catalog_skip.py`
- `crossmatch/tests/test_crossmatch_time_limit.py`
- `crossmatch/tests/test_crossmatch_failover_task.py` (new)
- `crossmatch/tests/test_replay_*.py` (as affected)

**Approach:**
1. Change the per-catalog loop to call the failover function with a recorder: the database recorder from `crossmatch_batch`, the read-only recorder from replay.
2. Map the mismatch exception to `CATALOG_SKIPPED` with a warning log.
3. Pass the serving config to `_classify_catalog` so `catalog_moc` uses the copy that answered.
4. Keep the type-first `except SoftTimeLimitExceeded: raise` ahead of every classifier.
5. Move the existing tests' monkeypatch seam from `crossmatch_alerts` to the failover function where needed, without changing what they assert.

**Patterns to follow:** the `on_catalog` callback in `crossmatch_batch`, and the seams in `crossmatch/tests/test_crossmatch_catalog_skip.py`.

**Test scenarios:**
- Covers AE5. Failover raising the mismatch exception for one catalog marks it skipped with the skipped-read-failure outcome, and the other catalogs publish.
- Covers AE1. Failover returning a fallback's serving config makes `catalog_moc` receive that config.
- Covers AE7. `SoftTimeLimitExceeded` from failover reverts the batch exactly as the existing time-limit test asserts.
- Replay runs `compute_crossmatch` with the read-only recorder, and the URL health rows are unchanged afterwards.
- Every existing catalog-skip and time-limit assertion still holds.

**Verification:** the full suite passes. A batch on the dev stack with an unreachable first URL publishes from the second.

### U5. Periodic URL probe

**Goal:** Failing URLs are rechecked hourly. They recover automatically or become long-failed.

**Requirements:** R10, R11, R12, R13; KTD10.

**Dependencies:** U2, U3.

**Files:**
- `crossmatch/tasks/schedule.py`
- `crossmatch/matching/url_probe.py` (new)
- `crossmatch/tests/test_url_probe.py` (new)

**Approach:**
1. Add a `ProbeCatalogUrls` descriptor and a `probe_catalog_urls` beat task (lazy imports, fail-soft). It reconciles each catalog's rows and dispatches one `probe_catalog_url` task per URL in a failure period (KTD10).
2. The per-URL task has its own explicit soft time limit. It opens the catalog with no point map and reads one partition under `_read_with_retry`, so erred futures are released after a failure.
3. Record probe success or failure through the state store. A failure, including a soft-limit cutoff recorded through the guarded call, re-evaluates the threshold, so a fallback nobody reads still becomes long-failed on time.

**Patterns to follow:** `RefreshTnsSnapshot` and `crossmatch/tests/test_refresh_tns_snapshot.py`.

**Test scenarios:**
- Covers AE3. A long-failed URL whose probe succeeds has its mark cleared and its failure period ended.
- A failing URL past the threshold whose probe fails becomes long-failed, with a log line for the transition.
- A healthy URL is not probed.
- One catalog's probe raising does not stop the others, and the beat task never raises into Beat.
- A per-URL probe that hits its soft time limit records a failure for its URL, and another URL's probe task still records success.
- On a real in-process `LocalCluster` with an on-disk flag file, a first probe of a URL fails and a second probe of the same URL in the same process re-reads and succeeds, without replaying the stored error.
- A probe success on a fallback while the current URL is healthy does not switch the current URL.
- The probe opens a `skip_point_map` catalog without reading the point map.
- `initialize_periodic_tasks` registers the task at the configured interval.

**Verification:** on the dev stack the task appears in django-celery-beat and runs on schedule.

### U6. Documentation and changelog

**Goal:** Operators and developers know how to configure URL lists and what the new alerts mean.

**Requirements:** R1, R14 (operator-facing).

**Dependencies:** U1-U5.

**Files:**
- `CHANGELOG.md`
- `docs/developer.md`
- `deploy-contract.yaml` (descriptions only)
- `CONCEPTS.md`
- `docker/.env.example`

**Approach:** Add a `### Added` entry under `[Unreleased]`, with a deploy note that the gitops alert MR must merge after this release is deployed. Document the comma-list form and the two new knobs. Drop "planned" from the `Catalog copy` entry in `CONCEPTS.md`.

**Test expectation:** none -- documentation only.

**Verification:** the docs name the env var form, both knobs and the three alerts.

### PR2: Failover alerts (gitops repo, ncsa-caps-rse/crossmatch-service-k8s-gitops)

Waits on: PR1 merged, tagged and deployed to the target cluster before this MR merges, because the exporter query reads the table PR1 creates. A different repository is the reason this is a separate change.

### U7. Export URL health and add alert rules

**Goal:** Operators get email alerts for a switch, a long-failed URL and a copy mismatch, and those alerts survive pod restarts.

**Requirements:** R14; KTD6.

**Dependencies:** U2 (table shape).

**Target repo:** `../crossmatch-service-k8s-gitops`.

**Files:**
- `apps/monitoring/templates/exporter-postgres-queries.yaml`
- `apps/monitoring/templates/exporter-postgres.yaml` (GRANT on the new table, guarded by `to_regclass`)
- `apps/monitoring/templates/prometheusrule-pipeline.yaml`
- `apps/monitoring/values.yaml` (switch and mismatch alert windows)
- `ci/alert-rule-tests/pipeline.test.yaml`

**Approach:** Add one custom query that returns the gauges in KTD6, and the four rules: switch, long-failed, copy mismatch and query-missing. Every rule carries `severity: warning` and `notify: email`, with annotations that tell the operator which catalog and URL to check.

**Test scenarios** (promtool, through `ci/test_alert_rules.sh`):
- Covers AE1. A became-current time 10 minutes old fires the switch alert for that catalog and URL. One older than the window is quiet.
- A switch to a second URL while the first URL's switch alert is still firing fires a separate alert instance.
- A null or absent became-current time (initial seeding) is quiet.
- Covers AE3. A long-failed gauge of 1 fires and a gauge of 0 resolves.
- Covers AE5. A recent mismatch time fires the copy-mismatch alert.
- A missing query result fires the query-missing alert.

**Verification:** the alert-rule tests and the env-contract check pass in the MR pipeline. After deploy, the exporter returns rows for every configured URL.

---

## Verification Contract

| Gate | Command or check | Applies to |
|---|---|---|
| App tests | `docker compose --env-file docker/.env -f docker/docker-compose.yaml run --rm --no-deps celery-worker sh -c 'pip install -q -r requirements.dev.txt && python -m pytest'` | U1-U5 |
| Migration graph | `python manage.py makemigrations --check --dry-run` in the same container | U2 |
| Lock drift | no change to `crossmatch/requirements.base.txt`, so `requirements.lock` stays as is | all |
| Formatting | `black` on new Python files only. Edits to existing files follow the surrounding style, per the project's no-churn rule. | U1-U5 |
| Alert rules | `ci/test_alert_rules.sh` and the env-contract check in the gitops MR pipeline | U7 |
| Upstream CI | the upstream PR shows green checks. No checks reported counts as red. | PR1 |

## Definition of Done

- Every R in the Product Contract is met, and each AE has a test that names it.
- U1-U6 ship in one upstream PR from the `bot` remote. U7 ships in one GitLab MR from the `bot` fork. Both merges are left to the maintainer, and the MR merges only after PR1's release is deployed to its target cluster.
- `CHANGELOG.md` `[Unreleased]` describes the feature and the deploy order.
- No new dependency is added.
- No abandoned-attempt code, debug logging or unused helpers remain in the diff.
