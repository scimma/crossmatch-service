---
title: "Catalog failover: an older successful read switched back to a copy that just failed"
date: 2026-12-17
category: docs/solutions/runtime-errors/
module: crossmatch/matching
problem_type: logic_error
component: background_job
symptoms:
  - "Two overlapping reads of one catalog: B finds copy X failing and switches to Y, then A's older read of X succeeds and switches the catalog back to X"
  - "X's outage clock is cleared although X failed after A's read began, so later batches start on X and fail over again"
  - "The 'Catalog switched to another URL' warning (and its alerts) fires twice for one outage"
root_cause: concurrency
resolution_type: code_fix
severity: medium
related_components: [database]
tags: [failover, catalog-url-health, race-condition, celery, timestamps, select-for-update]
---

# Catalog failover: an older successful read switched back to a copy that just failed

## Problem

Catalog URL health (`crossmatch/matching/url_state.py`, table `catalog_url_health`) is shared by every Celery worker pod. A read or probe reports its outcome when it *finishes*, and reads take seconds to minutes. So the store can receive a success from a read that began before another worker recorded a failure of the same copy, or before another worker switched the catalog's current copy. `record_read_success` used to treat every success as current: it cleared the copy's failure and switched to it. Issue scimma/crossmatch-service#159; the fix is on branch `fix/stale-read-success-159` (merge pending at the time of writing).

## Root cause

An outcome report carried no notion of *when the observation began*, so the store could not order it against events recorded by other workers while the read ran.

## Solution

Order every success against the events it might be stale relative to:

1. **Take the start time before the work, from the store's clock.** `read_with_failover` (`crossmatch/matching/failover.py`) and `probe_and_record` (`crossmatch/matching/url_probe.py`) call `url_state.now()` immediately before each read/probe and pass it as `started_at` to `record_read_success` / `record_probe_success`.
2. **Record when each copy last failed.** `failing_since` cannot show a newer failure: it is the start of the outage and must stay at the first failure (the long-failed clock depends on it), so a repeat failure during an already-failing period does not move it. A separate nullable column, `CatalogUrlHealth.last_failure_at` (migration `core/0016`), is stamped by every `record_failure`.
3. **Ignore a success that a newer failure superseded** (`_superseded`): if the copy's `last_failure_at` is after `started_at`, the success neither clears the failure nor switches.
4. **Do not undo a newer switch:** a read success that recovers a copy skips the switch when any row's `became_current_at` is after `started_at`.
5. **Keep the failure stamp monotonic.** `record_failure` takes its time *before* acquiring the `select_for_update` row lock, so a report that waited on the lock can be older than one already stored. Overwriting would move `last_failure_at` backwards and let a read that started between the two failures clear the newer one. Only a later stamp replaces the stored one. This was missed in the first version of the fix and caught by code review.

Comparisons are strict (`>`), so equal timestamps do not count as superseding.

## Prevention

Regression tests replay each interleaving with the injectable `Clock` in `crossmatch/tests/test_url_state.py` (the `test_an_older_*` tests and `test_a_failure_report_that_reaches_the_lock_late_keeps_the_newer_stamp`); `crossmatch/tests/test_url_probe.py` and `crossmatch/tests/test_catalog_failover.py` check that callers take the start time *before* the probe/read by recording a failure from inside it. When adding any other outcome that shared failover state records, give it a start time and a "newer event" guard, and keep any timestamp taken outside the lock monotonic under the lock.

Known residuals: timestamps come from each pod's clock, so cross-pod skew larger than the gap between a failure and a read start can still misorder events (stamping with the database's `Now()` would remove this); and an older *failure* can still mark a copy failing after a newer success, which self-heals on the next success or probe.
