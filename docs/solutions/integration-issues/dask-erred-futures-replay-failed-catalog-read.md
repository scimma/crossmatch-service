---
title: "A failed catalog read wedges a batch: the Dask scheduler hands every retry the stored error"
date: 2026-12-07
category: docs/solutions/integration-issues/
module: crossmatch/matching
problem_type: integration_issue
component: background_job
symptoms:
  - "CrossmatchBatchesFailing, CrossmatchBatchStalled and CrossmatchPublishStalled fire together and stay firing for a day or more"
  - "The same batch (same batch_size) fails over and over: `Crossmatch failed for catalog catalog=skymapper_dr4`, then `Crossmatch batch failed, reverting to INGESTED`"
  - "`TypeError: 'ClientResponseError' object is not subscriptable` from fsspec/caching.py during matches.compute()"
  - "Each failure lands within milliseconds of `Computing Catalog: 0%`, with no network read in between"
  - "The Dask workers log only a handful of `Compute Failed` lines while the Celery workers log hundreds of failures"
root_cause: missing_workflow_step
resolution_type: code_fix
severity: high
related_components: [tooling]
tags: [dask, distributed, futures, erred, retry, lsdb, fsspec, clientresponseerror, crossmatch, stuck-batch]
---

# A failed catalog read wedges a batch: the Dask scheduler hands every retry the stored error

## Problem

One failed SkyMapper read on DEV (2026-12-06 05:39Z) stopped all crossmatching there for about 35 hours. The batch reverted and was dispatched again roughly every 1.5 minutes, and every attempt failed. None of them re-read anything: the Dask scheduler returned the error it had stored from the first failure.

## Symptoms

- All three pipeline alerts fire and stay firing. PublishStalled fires because Gaia, DES and DELVE come before SkyMapper and commit their matches as each catalog finishes, but nothing is published.
- One batch with an unchanged `batch_size` fails repeatedly. On DEV, 4678 alerts were all QUEUED, the oldest from 05:23Z.
- The traceback ends in the installed fsspec package's `caching.py` with `TypeError: 'ClientResponseError' object is not subscriptable`.
- **The tell:** the gap between `Computing Catalog: 0%` and the failure. On DEV, 511 failures came back in a median of 1 ms and at most 26 ms, which is far too fast to read any parquet.
- The scheduler holds many tasks in the erred state, and the Celery worker clients still want them. On DEV that was 1230 erred tasks, 792 and 426 of them wanted by the two Celery clients. A read-only check against the scheduler shows this:

```python
c.run_on_scheduler(lambda dask_scheduler: {
    k: sum(ts.state == 'erred' for ts in (cs.wants_what or ()))
    for k, cs in dask_scheduler.clients.items()})
```

## What Didn't Work

- **Assuming data.lsdb.io was blocking or rate-limiting DEV.** From DEV's own Dask worker, all 556 data and margin files the batch needed returned 206 to range requests, at concurrency 4 and at 32. PROD read the same catalog fine the whole time.
- **Assuming a stale file cache.** Long-lived worker processes could, in principle, cache old file sizes. But every needed file's `Last-Modified` was in October, so nothing had changed upstream.
- **Assuming it was the data or the cluster shape.** The same 4678 positions crossmatched fine locally, both single-process and on a distributed `LocalCluster` shaped like DEV's (2 workers × 2 threads), on DEV's lsdb 0.11.0 stack.
- **`gc.collect()` in the client process.** The client kept wanting the erred keys afterwards. This is not a reference cycle waiting for garbage collection.
- **Releasing with `Client.cancel` and retrying immediately.** In distributed 2026.1.2, `Client._cancel` only queues a `cancel-keys` message. A retry that resubmits the same keys before the scheduler processes that message gets its new futures cancelled too (`FutureCancelledError`). In this session, a unit test with the backoff sleep mocked out hit this in about 1 run in 3.

## Solution

Two changes in `crossmatch/matching/catalog.py`, landed in scimma/crossmatch-service#146 and released in v0.20.0.

1. **Release this process's failed futures after every failed read.** `_release_erred_futures()` finds the default client's futures whose status is `'error'` and cancels them. It then polls `run_on_scheduler` for up to 5 s until the scheduler confirms the client no longer wants those keys. The scheduler-side check is a closure defined inside the function, so cloudpickle ships it by value; the scheduler process cannot import this Django module. `_read_with_retry` calls the release on every caught exception, before deciding to retry, skip or fail loud. It wraps the call best-effort, so a failure while releasing can never replace the read error. `SoftTimeLimitExceeded` still propagates.

2. **Treat `ClientResponseError` as transient.** It joins `_TRANSIENT_READ_SIGNATURES`. An HTTP error response mid range read is wrapped by fsspec exactly like a disconnect, and the status code is lost in the wrapping, so it gets the same treatment as `FileNotFoundError`: retried, then the catalog is skipped for the batch with a `partial` payload, instead of failing the batch loudly. Since catalog URL failover (v0.21.0), retries run out per copy, the next copy in the catalog's `hats_urls` is tried (`read_with_failover` in `matching/failover.py`), and the catalog is skipped (`CatalogUrlsUnavailable` -> `CATALOG_SKIPPED`) only when no copy serves the read.

To unstick a cluster that is already wedged, restart the Celery workers:

```bash
kubectl -n crossmatch-service rollout restart statefulset/celery-worker
```

New clients want nothing, the scheduler forgets the erred keys, and the batch re-reads.

## Why This Works

The chain from trigger to symptom:

1. lsdb's `HealpixDataset.compute()` submits the graph through the distributed client and collects futures with `as_completed`. One failed `read_pixel` task raises out of it.
2. **The client keeps the futures of the failed compute.** Reproduced locally on lsdb 0.11.0: after one failed compute, the client still wants all 12 keys, 12 of them erred. The scheduler keeps a task's error for as long as any client wants it.
3. **lsdb task keys come from the graph's content**, for example `('read_pixel-f57e1bc5…', 9349)`. Rebuilding the same read produces the same keys. A retry inside `_read_with_retry`, and the reverted batch dispatched again by `dispatch_crossmatch_batch`, both resubmit them.
4. The scheduler answers a resubmitted erred key with the stored exception right away, so the "retry" never re-reads. Locally, an identical recompute failed in 0.02 s even after the fault had cleared.

Cancelling the erred futures drops the client's wants, so the scheduler forgets those tasks, and the next submission of the same keys really computes. Locally that gave all 500 rows in 0.2 s.

**A consequence for the older learnings:** before this fix, when the read ran through a distributed Dask client (as it does in every Celery worker), `_read_with_retry` never actually re-read after a failure during the compute. Its second and third attempts got the stored error back. Disconnects that were "retried" were in effect skipped, or failed loud if they were not transient. The retry only helped failures raised outside the compute, such as during the catalog open.

## Prevention

- **Regression tests** are in `crossmatch/tests/test_catalog_read_retry.py`:
  - `test_retry_recomputes_after_a_failed_dask_compute` runs a real in-process `LocalCluster` and lsdb compute with a fault that fires once. It fails without the release, because the stored error comes back.
  - `test_http_error_response_from_catalog_host_is_transient` covers the classification.
  - `test_failed_futures_release_error_does_not_replace_the_read_error` covers the best-effort guard.
- **Failover does not remove the need for the release.** A fallback copy builds a different graph (different keys), so failing over never replays the failed copy's error (`crossmatch/tests/test_catalog_failover.py::test_a_fallback_read_on_dask_does_not_replay_the_failed_copys_error`). Retries within one copy, and catalogs with a single URL such as SkyMapper DR4, still rebuild the same keys and depend on `_release_erred_futures`.
- **Testing gotcha:** lsdb ships the partition function to the worker by value, even on an in-process cluster, so in-memory test state is copied and never shared between attempts. Keep fault state on disk, as the test does with a flag file in `tmp_path`.
- **Mocked tests can't catch this.** Any retry around a Dask compute needs a test on a real (in-process) distributed cluster. A test that replaces the compute with a plain function never sees the scheduler's stored result.
- **Proposed signal, not built:** log the elapsed time of a failed catalog compute in the `Crossmatch failed for catalog` line. A failure in milliseconds immediately means a reused stored error, not a network problem.

## Related

- [Transient data.lsdb.io read failures surface as a cryptic fsspec TypeError, or as FileNotFoundError](hats-catalog-read-transient-disconnect-fsspec-typeerror.md): introduced `_read_with_retry` and the signature list.
  The same doc covers the `FileNotFoundError` signature this change mirrors for `ClientResponseError`.
- [Celery soft time limit silently swallowed by the transient-read exception classifier](soft-time-limit-swallowed-by-exception-classifier.md): why the release guard re-raises `SoftTimeLimitExceeded`.
