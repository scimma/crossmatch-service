---
title: "A worker's first counted event after a restart is invisible to Prometheus: lazy label series, then a deleted multiprocess file"
date: 2026-12-17
category: docs/solutions/runtime-errors/
module: crossmatch/core/metrics
problem_type: runtime_error
component: observability
symptoms:
  - "CrossmatchPublishStalled fired on DEV (2026-12-17 01:25-01:32Z) although the worker logged `Hopskotch batch published sent=500 failed=0` right after its restart"
  - "A counter series first appears in Prometheus already holding its post-event value (911), so `increase()` over the window reads 0"
  - "After the first fix shipped (0.26.1), a Celery worker exported no crossmatch series at all and its PROMETHEUS_MULTIPROC_DIR was empty"
  - "`/proc/<worker parent pid>/maps` lists `/tmp/prometheus_multiproc/counter_<pid>.db (deleted)`"
root_cause: logic_error
resolution_type: code_fix
severity: medium
related_components: [background_job]
tags: [prometheus, prometheus-client, multiprocess, prometheus-multiproc-dir, mmap, increase, counter, celery, worker-init, prefork, alerting, false-alert]
---

# A worker's first counted event after a restart is invisible to Prometheus: lazy label series, then a deleted multiprocess file

## Problem

After a pod restart, the first event a Celery worker or broker consumer counted
(a publish, a batch, a catalog skip, an ingest) never registered as an
increase in Prometheus. Alerts built on `increase()` misread it: on
2026-12-17 a DEV worker's first publish since its restart (911 notifications)
read as no publish and fired a false `CrossmatchPublishStalled`. The same gap
hides the first publish failure, batch failure or catalog skip after a
restart from `CrossmatchPublishFailing`, `CrossmatchBatchesFailing` and
`CrossmatchCatalogSkipped`. There were two causes, found one after the other.

## Symptoms

- The alert fired while the worker's log showed a successful publish, and it
  cleared only when the *other* worker, whose series already existed, published.
- In Prometheus the worker's `crossmatch_notifications_published_total{result="success"}`
  series first appeared at 911, with no earlier 0 sample.
- After the first fix (0.26.1) was deployed, `celery-worker-0` served no
  `crossmatch_*` series at all and `ls $PROMETHEUS_MULTIPROC_DIR` was empty.
  `celery-worker-1` did show zeros, but only from a child's file
  (`counter_46.db`), never from the parent's.
- Both worker parents' `/proc/21/maps` showed
  `/tmp/prometheus_multiproc/counter_21.db (deleted)`.

## What Didn't Work

- **Zeroing the series in `worker_init` alone (scimma/crossmatch-service#171, v0.26.1).**
  This fixed the consumers, which run single-process, but not the Celery
  worker. The zero series were created in the worker parent, but they went
  into a metrics file that the `worker_init` cleanup had already deleted (cause 2 below).
- **Its test.** The #171 test ran in-process with
  `PROMETHEUS_MULTIPROC_DIR` unset, and an ad hoc fork check in the container
  created no metric before the cleanup ran. Neither reproduced the real
  import order, so both passed. A test that monkeypatches
  `prometheus_client.values.ValueClass` inside pytest has the same blind spot:
  by then the module-level metrics already exist under whatever value class
  was chosen at import.
- **Querying Prometheus too soon after the rollout.** The first query, about a minute
  after startup, returned nothing even for the healthy worker, because no
  scrape had happened yet. Read the pod's own endpoint
  (`kubectl get --raw /api/v1/namespaces/crossmatch-service/pods/<pod>:9110/proxy/metrics`)
  and the multiprocess directory before concluding anything from Prometheus.

## Solution

**Cause 1: labeled series are created lazily.** A `Counter` with labels has
no series until the first `.labels(...)` call, which in this code happens at
the first `.inc()`. Prometheus `increase()` treats a new series' first sample
as its baseline, so that first event is dropped. The fix creates every
worker series and each consumer's ingest counter series at zero at startup, before any event happens
(#171): `zero_worker_series()` and `zero_ingest_series()` in
`crossmatch/core/metrics.py`, called from `_start_worker_metrics` (the
`worker_init` hook in `crossmatch/project/celery.py`) and from each
`run_*_ingest` management command. The last-success gauge is deliberately not
zeroed: `AllBrokersSilent` counts only a recent last-success value, so its
absence already means "never ingested" (`zero_ingest_series` docstring).

**Cause 2: the worker deleted its own open metrics file.** In multiprocess
mode every process writes its values to `<type>_<pid>.db` in
`PROMETHEUS_MULTIPROC_DIR`, and the server aggregates the files.
`crossmatch/core/metrics.py` creates an unlabeled counter at import
(`FINK_BYTES`), and creating it opens the parent's `counter_<pid>.db`
before `worker_init` runs. The old cleanup in `worker_init` then deleted every
`*.db` file, including that one. The process kept its open handle to the
deleted file (as `/proc/<pid>/maps` showed), so the zero series were written where no
one reads. They appeared only after a forked child recorded something: on
its first metric update (or read) a child rewrites every known series into
its own file, and in the same locked call it applies the new event, so no scrape
ever sees the zero alone. So the first
event could still be lost (#173, v0.26.2):

```python
# crossmatch/project/celery.py, _start_worker_metrics (after #173)
own_suffix = f'_{os.getpid()}.db'
for path in glob.glob(os.path.join(mp_dir, '*.db')):
    if path.endswith(own_suffix):
        continue          # opened at import; deleting it orphans this process's writes
    os.remove(path)       # (wrapped in try/except OSError in the real code)
zero_worker_series(c['name'] for c in settings.CROSSMATCH_CATALOGS)
```

```bash
# crossmatch/entrypoints/run_celery_worker.sh, before celery starts
if [[ -n "${PROMETHEUS_MULTIPROC_DIR:-}" ]]; then
    rm -f "${PROMETHEUS_MULTIPROC_DIR}"/*.db
fi
```

The shell cleanup is needed because the pod's metrics `emptyDir` survives a
container restart and the new parent usually gets the same PID (21 or 22 on
DEV and PROD). Python cannot tell that PID's old file from its own: by the
time `worker_init` runs, it has opened the old file and loaded its values.
The shell runs before any Python process starts.

Verified on DEV and PROD after 0.26.2:
- each parent holds a live `counter_22.db`;
- the publish, batch and per-catalog series are stored at 0 straight after start;
- on DEV, the first publish (worker-0) and the first batch (worker-1) after the
  restart each read as `increase(...) ~ 1`.

## Why This Works

`increase()` needs a sample before the event and one after it. Creating the series at
zero during startup supplies the "before" sample at the first scrape. For the
multiprocess worker, that sample is aggregated only if it sits in a file the
server reads, which means the parent's own file, still linked in the directory.
Keeping that file and cleaning up stale files where no process has them open yet (the
shell entrypoint) satisfies both conditions.

## Prevention

- **Any new labeled counter that an alert or runbook reads with `increase()` or `rate()`
  must have its label values created at zero at process start.** Add worker
  counters to `_WORKER_LABEL_VALUES` and per-broker ingest counters to
  `zero_ingest_series`. As of this writing `crossmatch_fink_messages_total`
  and `crossmatch_babamul_messages_total` are not zeroed, so the Fink runbook's
  first-hour `increase()` readings after a consumer restart undercount by one
  event per outcome. Recommended check (not written: it needs those two counters
  zeroed first): a test that walks the labeled `Counter`s in
  `core.metrics` and fails when any is neither zeroed at startup nor on an
  explicit exception list, naming the counter.
- **Never delete files in `PROMETHEUS_MULTIPROC_DIR` from inside a Python
  process that has already imported metric definitions.** Clean the directory
  before Python starts, or skip the current PID's files.
- **Test multiprocess behavior in a subprocess with real import order.**
  `test_worker_start_zero_series_reach_a_file_prometheus_reads` in
  `crossmatch/tests/test_metrics.py` sets `PROMETHEUS_MULTIPROC_DIR` before
  import, leaves a stale file from another PID, imports `core.metrics` (which opens the
  parent's file), runs the `worker_init` hook, and asserts the zero series
  are in the aggregated output and the stale file is gone. It fails on the
  pre-#173 code (checked by running it) with an empty directory, the DEV symptom.
- **Check a live worker in three places, not only Prometheus:** the pod
  endpoint on port 9110, `ls $PROMETHEUS_MULTIPROC_DIR`, and
  `grep prometheus /proc/<parent pid>/maps`. A `(deleted)` mapping is this bug.

## Related

- `docs/solutions/integration-issues/dask-erred-futures-replay-failed-catalog-read.md`:
  a *real* `CrossmatchPublishStalled` whose remedy is a worker restart, which
  is the event that triggered this false one.
- `docs/solutions/conventions/lockstep-dask-cluster-aligned-upgrade-rollout.md`:
  `worker_init` runs once in the Celery parent before any fork, the same
  process model this relies on.
- `docs/plans/2026-11-24-0838-feat-alert-email-and-pipeline-alerts-plan.md`:
  where the pipeline alert rules and their behavior across worker restarts are defined.
