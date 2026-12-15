---
title: Cluster Backup and Restore - Plan
type: feat
date: 2026-11-18
topic: cluster-backup-restore
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Cluster Backup and Restore - Plan

## Goal Capsule

- **Objective:** The crossmatch service (PROD or DEV) can be rebuilt on a different Kubernetes cluster with its alert, match, delivery and publish history intact: no data lost in a planned move, and at most one day lost after an unplanned loss of the cluster.
- **Means:** an encrypted nightly logical dump of each cluster's Postgres database, kept in an S3-compatible bucket outside Jetstream2, plus a tested restore runbook.
- **Product authority:** the maintainer. The Product Contract governs behavior; the Planning Contract's KTDs govern mechanism within it.
- **Target repo:** `crossmatch-service-k8s-gitops` for every file change (paths in Implementation Units are relative to it). No change to the application repo.
- **Execution profile:** one gitops merge request carries U1-U5 (the agent pushes to the `bot` fork and opens it; the maintainer merges). U6-U8 are maintainer-run operations after the merge; the executor supplies exact copy-paste commands for each step and never changes cluster state itself.
- **Stop conditions:** stop and ask before any change under `argocd-apps/`, before any `kubectl` write on DEV or PROD, and if a restore or the rehearsal shows fewer rows than the dump's manifest.
- **Open blockers:** none for planning. U6 needs the outside bucket, its credentials and the SMTP relay credentials; U7 needs the new k3s cluster with ArgoCD installed.

---

## Product Contract

### Summary

Each cluster dumps its database every night, encrypts the dump, and ships it to a bucket outside Jetstream2 that keeps 7 daily and 4 weekly copies. A weekly job proves the latest dump restores, and the maintainer is notified about missing, stale or unrestorable backups. A runbook rebuilds a cluster from gitops, resealed secrets and a dump, with a freeze-then-final-dump step for planned moves.

### Problem Frame

The PROD database is the service's public record: every Rubin alert ingested, its catalog matches, the broker deliveries and the Hopskotch publish state. On 2026-11-18 it was 14 GB (DEV 9 GB), on a single Cinder volume (`django-db-data`, 200Gi). Nothing backs it up. The only backup step documented anywhere is a by-hand export of the sealed-secrets controller key, and the promotion runbook's advice to "have a DB-restore path ready" has no path behind it.

The history cannot be recovered from upstream. Broker streams expire, so alerts that are gone from the database are gone. Retention only nulls payload columns and never deletes rows, so the database is the only place the full record lives.

Two situations need a restore. The Jetstream2 allocation, project or volume could be lost without warning. Or the maintainer may choose to move the service to another cluster or cloud. The second is no longer hypothetical: the current Jetstream2 allocation is ending, and the service has to move to a new k3s cluster under a different allocation within weeks. Today either one means starting over with an empty database, and rebuilding a cluster also involves hand steps (ArgoCD Applications, the CoreDNS rewrite, floating IP and DNS, per-cluster sealed secrets) that are documented only for first-time bootstrap.

### Key Decisions

- **Cover both unplanned loss and planned moves with one mechanism.** The same backups and runbook serve both; a planned move adds a freeze and a final dump. Governs R1, R6, R10. (session-settled: user-directed — chosen over planned-move-only and unplanned-loss-only: one tested path is cheaper to keep working than two.)
- **Accept up to one day of loss after an unplanned loss.** Governs R1. (session-settled: user-directed — chosen over hourly backups, continuous WAL archiving, and configuration-only: one Rubin night is an acceptable worst case and nightly dumps are the simplest to run.)
- **Nightly logical dump, not physical or cluster-level backup.** A self-contained dump restores onto a newer Postgres major version and needs no extra in-cluster machinery. Governs R1, R2. (session-settled: user-directed — chosen over continuous WAL archiving with base backups and over whole-cluster volume snapshots: WAL is far beyond the one-day loss target and ties restores to one Postgres major version; snapshots duplicate gitops, save SealedSecrets that are useless without the old key, and copy a live Postgres volume inconsistently.)
- **Backups live outside Jetstream2.** Governs R3. (session-settled: user-directed — chosen over the Jetstream2 object store, both locations, and pulling to a host: a backup must survive loss of the whole allocation.)
- **Back up PROD and DEV.** Governs R1, R3, R4. (session-settled: user-directed — chosen over PROD only: one mechanism for both clusters, at modest storage cost.)
- **Database only; Prometheus history is not backed up.** Dashboards start empty on a new cluster. (session-settled: user-directed — chosen over including metrics: a second mechanism for history that refills on its own is not worth it.)
- **Secrets are resealed from the plaintext originals, not restored from a backed-up controller key.** Nothing secret goes into the backup bucket. Governs R5, R11. (session-settled: user-directed — chosen over backing up the controller key and over both: keeps all secret material out of the backups.)
- **Restores are proven by a scheduled test, not just by the backup being written.** Governs R7, R8. (session-settled: user-directed — chosen over a freshness alert only and over manual drills only.)
- **Keep 7 daily and 4 weekly copies per cluster.** Governs R4. (session-settled: user-directed — chosen over 7 daily only and over adding 12 monthly copies.)
- **Planned moves freeze the old cluster, take a final dump, then restore.** Governs R10. (session-settled: user-directed — chosen over restoring the latest nightly dump: zero loss for the cost of a short daytime ingest pause.)
- **The weekly restore test runs on the cluster that made the backup, in a throwaway database.** It proves a dump loads; the full cluster rebuild is proven by the runbook drill (R12). Governs R7.
- **The end-to-end drill is a rehearsal on the destination cluster in the new allocation, followed by the real move.** The new PROD cluster is built anyway; a rehearsal restore there with writers held proves the runbook on the cluster that matters, and the same runbook then carries the cutover. Governs R10, R12. (session-settled: user-directed — chosen over a throwaway scratch cluster, a scratch namespace on DEV, and deferring the drill: the allocation is ending and the move is needed now.)
- **Backup alerts reach the maintainer by email through an SMTP relay.** Governs R8. (session-settled: user-directed — chosen over a Slack webhook and deciding at execution.)
- **Rebuilding DEV in the new allocation is follow-up work.** DEV gets nightly backups on its current cluster; its move reuses the same runbook later.
- **Duplicate publishes after an unplanned restore are accepted.** Notifications still pending in the dump publish again, and some may already have gone out before the loss.

### Requirements

**Taking backups**

- R1. Each cluster (PROD and DEV) produces a complete, consistent dump of its service database at least once every 24 hours, without stopping ingest, crossmatching or publishing.
- R2. Every dump is encrypted before it leaves the cluster.
- R3. Dumps are stored in an S3-compatible bucket outside the Jetstream2 project, with PROD's and DEV's dumps kept apart so neither cluster can overwrite the other's.
- R4. Each cluster keeps its 7 most recent daily dumps and 4 weekly dumps; older dumps are removed automatically.
- R5. The key that decrypts the dumps and a credential that reads the bucket are kept outside the clusters, alongside the plaintext secret originals, so a restore needs nothing from the lost cluster; each cluster may also hold its own sealed copy so the weekly restore test (R7) can decrypt in-cluster.
- R6. A maintainer can trigger a dump on demand at any time, and it is stored and retained like a scheduled one.

**Proving backups work**

- R7. Once a week, each cluster's latest dump is restored into a throwaway database kept apart from the live one, and checked for completeness, without degrading the live service.
- R8. The maintainer is notified through a live alert receiver (for example email or Slack) when a cluster's newest dump started more than about 26 hours ago, when a dump job fails, or when the weekly restore test fails or has not run.

**Restoring and moving**

- R9. A runbook rebuilds a cluster's service on a new Kubernetes cluster from gitops, resealed secrets and a chosen dump, covering every hand step a rebuild needs, and starts the ingest consumers and publisher only after the database is restored.
- R10. A planned-move procedure stops every process on the old cluster that writes to the database (ingest consumers, crossmatch workers, scheduler and publisher) and keeps them stopped against automatic resync, then takes a final on-demand dump (R6), restores it on the new cluster per R9, and keeps the old cluster from consuming or publishing again.
- R11. An inventory lists every SealedSecret the service and its supporting apps use on each cluster, and confirms a plaintext original for each is held outside the cluster.
- R12. The runbook is exercised end to end at least once, restoring a real PROD dump, before this work is considered done.

### Acceptance Examples

- AE1. **Covers R1, R4, R9.** **Given** PROD is lost without warning at 03:00 UTC during a Rubin night and the last dump started at 18:00 UTC the previous day, **when** the maintainer follows the runbook on a new cluster with that dump, **then** the service comes up with everything committed before 18:00 UTC and resumes ingesting from the brokers; alerts that arrived between 18:00 and 03:00 are lost.
- AE2. **Covers R6, R10.** **Given** a planned move during the day, **when** the maintainer freezes the old cluster, takes a final dump and restores it on the new cluster, **then** the new cluster has every alert, match and publish record the old one had, and no alert is consumed or published by both clusters.
- AE3. **Covers R8.** **Given** the nightly dump job failed two nights in a row, **when** the newest dump passes about 26 hours old, **then** the maintainer is notified before the second night's loss window closes.
- AE4. **Covers R7, R8.** **Given** a dump that uploads but is truncated or cannot be decrypted, **when** the weekly restore test runs, **then** the test fails and the maintainer is notified.
- AE5. **Covers R9.** **Given** a new cluster runs a newer Postgres major version than 18.3, **when** a dump is restored there, **then** the restore succeeds.

### Success Criteria

- The end-to-end drill (R12) completes from the runbook alone, without steps improvised outside it, and its duration is recorded in the runbook as the expected time to restore.

### Scope Boundaries

- Prometheus metrics history, Grafana state and Alertmanager silences are not backed up.
- Point-in-time recovery and backups more frequent than daily are deferred; continuous WAL archiving is the upgrade path if one day of loss becomes too much.
- The sealed-secrets controller key is not backed up (see Key Decisions); the existing by-hand key export in the bootstrap docs is left as is.
- No automatic failover or standby cluster; a restore is a deliberate maintainer action.
- No re-fetching of alerts lost between the last dump and an unplanned loss.
- No changes to how the service publishes, so duplicate publishes after an unplanned restore are not suppressed.

### Dependencies / Assumptions

- The maintainer arranges an S3-compatible bucket outside Jetstream2 (for example at NCSA, OSN or a commercial cloud) and credentials for it. The provider is the maintainer's choice.
- The maintainer holds, or can obtain, the plaintext of every SealedSecret; R11 verifies this rather than assuming it.
- A new cluster reuses the same broker consumer group and Pub/Sub subscription names, so each broker resumes at its last committed position and nothing is replayed; after an unplanned loss this skips the alerts consumed between the last dump and the loss, which is the accepted loss in AE1. This rests on standard Kafka and Pub/Sub behaviour and is not yet confirmed against the consumers' offset-reset settings.
- The maintainer supplies SMTP relay credentials and a recipient address; today every monitoring alert goes to a receiver that sends nothing outside the Alertmanager UI.
- The chosen bucket provider supports per-prefix access policies, object versioning, and lifecycle expiration of current and noncurrent versions per prefix, which KTD4 relies on.
- The maintainer builds the new k3s cluster with ArgoCD installed in the new allocation before U7; provisioning VMs and installing k3s is outside this plan, as in the existing bootstrap docs.
- Database size stays in the tens of GB for the foreseeable future, so a full nightly dump remains practical.

### Outstanding Questions

**Deferred to Implementation**

- Whether notifications left in the failed state after a restore need a requeue step; the runbook records what the rehearsal finds.
- Whether the ANTARES and Lasair consumers' offset-reset settings support the resume-at-last-commit assumption, and how long a rebuild can take before committed offsets or the Pitt-Google subscription expire; U5 checks and records the bound in the runbook.
- Exact PromQL for the dump-age rule (KTD5), settled against the kube-state-metrics series actually exported.

### Sources / Research

- Grounding dossier: `docs/grounding/backup-restore.md`.
- Database volume and image: `crossmatch-service-k8s-gitops/apps/crossmatch-service/templates/database.yaml`, `crossmatch-service-k8s-gitops/apps/crossmatch-service/values.yaml` (`database:` block, `imageTag: "18.3"`, `size: "200Gi"`).
- Retention keeps rows: `crossmatch/tasks/retention.py`, `docs/runbooks/payload-retention-ops.md`.
- Sealed secrets and plaintext sources: `crossmatch-service-k8s-gitops/docs/kubeseal-workflow.md`, `crossmatch-service-k8s-gitops/apps/*/templates/sealedsecret-{dev,prod}.yaml`.
- Rebuild hand steps: `crossmatch-service-k8s-gitops/docs/prod-bootstrap-steps.md`, `crossmatch-service-k8s-gitops/docs/dev-bootstrap-steps.md`, `crossmatch-service-k8s-gitops/argocd-apps/`.
- Publish state: `crossmatch/core/models.py` (`Notification` states, `Alert.notified_at`), `crossmatch/tasks/schedule.py` (`dispatch_notifications`).
- Consumer groups and subscription names: `crossmatch-service-k8s-gitops/apps/crossmatch-service/values.yaml`, `values-prod.yaml`, `values-dev.yaml`.
- Existing restore mention: `crossmatch-service-k8s-gitops/docs/prod-promotion-runbook.md` ("have a compensating migration or a DB-restore path ready").
- Product Contract preservation: R/AE IDs and meaning unchanged; Problem Frame adds the allocation-ending context; Key Decisions add the drill-as-rehearsal, email channel and DEV-move-deferred entries; Outstanding Questions resolved in place (drill location, completeness check, DEV resources and encryption tool now answered by KTD12, KTD6, KTD7 and KTD2).

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Stock images only: `postgres:18.3` runs `pg_dump`/`pg_restore`, and an init container copies the `rclone` binary from a pinned `rclone/rclone` image into a shared volume.** No custom backup image to build, publish or keep in step with Postgres; the dump tool always matches the server image the chart already pins.
- KTD2. **Encryption is rclone's `crypt` backend over the S3 remote, with filename and directory-name encryption off.** One tool streams, encrypts and uploads; prefixes stay readable so bucket lifecycle rules (KTD4) can target them. The crypt passphrase and salt are sealed into each cluster as part of a `backup` Secret, and the maintainer keeps the plaintext with the other secret originals. Governs R2, R5.
- KTD3. **`pg_dump` in custom format streams straight into `rclone rcat`; nothing touches local disk.** Custom format is compressed, restores with `pg_restore` onto newer major versions (AE5), and the single-transaction snapshot makes it consistent (R1). The job runs with `pipefail` so any stage failing fails the Job.
- KTD4. **Layout `<env>/daily/<UTC timestamp>.dump` plus a copy under `<env>/weekly/` for the Sunday dump; retention is bucket lifecycle (daily expire after 7 days, weekly after 28).** Each cluster gets its own bucket credential, limited by bucket policy to read and write under its own `<env>/` prefix with no delete, and its own crypt passphrase and salt; that per-prefix credential, not the prefix name, is what satisfies R3. Bucket versioning is on, with lifecycle rules that also expire noncurrent versions on the same 7/28-day windows, so an overwrite by a compromised cluster or a buggy step leaves the earlier version recoverable. Age-based expiry keeps deleting once dumps stop, so every restore starts by copying the chosen dump and manifest, with the maintainer's own credential, to a non-expiring `<env>/retained/` prefix (U5). Governs R3, R4.
- KTD5. **Dump age comes from kube-state-metrics: the start time of the newest successful dump Job.** No Pushgateway or custom exporter; a Job succeeds only when the upload completed (KTD3). Job history limits keep enough finished Jobs for the series to exist, and an `absent()` guard catches a deleted CronJob. Governs R8.
- KTD6. **Completeness check: the dump Job records row counts of `core_alert`, `catalog_matches` and `alert_deliveries` immediately before `pg_dump` starts and uploads them as a manifest beside the dump.** Those tables never lose rows (retention only nulls payloads), so a restore is complete when each restored count is at least the manifest count. Governs R7, AE4.
- KTD7. **The weekly restore test starts its own throwaway Postgres inside the test pod, on a generic ephemeral volume from the `csi-cinder-sc-delete` class, and the volume is deleted with the pod.** No shared PVC, nothing touches the live database, and node boot disks (which have caused DiskPressure before) are not used. The pod carries CPU and memory limits and runs Sunday daytime UTC when Rubin is not observing. Governs R7.
- KTD8. **A single chart value, `holdWriters`, sets every database writer to zero replicas: the ingest consumers, Celery workers, Celery beat, web and flower.** ArgoCD then enforces the hold, so self-heal maintains a freeze instead of undoing it. The hold also suspends both backup CronJobs, so a held cluster never writes dumps of a frozen or rehearsal database into its prefix; an on-demand dump still works from a suspended CronJob (`kubectl create job --from=cronjob/<name>`). The database and Valkey keep running. Governs R9, R10. (session-settled: user-approved — chosen over scaling workloads by hand with auto-sync disabled: ArgoCD self-heal would revert a hand scale-down.)
- KTD9. **Restoring into a cluster's live database is a chart-rendered one-shot Job, enabled only when `restore.dumpPath` is set, that refuses to run if the target database already has tables.** It is an ArgoCD Sync hook with `hook-delete-policy: BeforeHookCreation` (as `apps/monitoring/templates/exporter-postgres.yaml` does), so it re-runs on every sync while `restore.dumpPath` is set; the runbook sets `dumpPath` only in the apply that starts a restore and clears it in the apply that releases the hold. Restores use `pg_restore --no-owner --no-privileges`, because the live database carries a grant to the monitoring chart's `pg_exporter` role that a fresh or throwaway server lacks, and the monitoring sync re-creates it. The rebuild and the move use the same tested code path as the weekly test, and an accidental restore over live data is impossible. Governs R9, R10.
- KTD10. **Alertmanager gets an SMTP receiver, and only alerts labelled `component: backup` route to it; every other alert stays on the existing null receiver.** The SMTP password is mounted from a sealed Secret in the monitoring namespace. Governs R8.
- KTD11. **Schedules: dump daily at 17:00 UTC, restore test Sundays at 19:00 UTC.** Both fall in Chilean daytime, after the night's batches and before the next night, so the dump sees little write load and the test competes with nothing. The 26-hour staleness threshold (R8) gives a 17:00 dump two hours of slack, so one missed run trips the alert the same evening.
- KTD12. **The planned move uses the hold for both clusters.** The new cluster's Applications are applied with `holdWriters=true` until its restore is verified. At cutover the old cluster's Application is re-applied with `holdWriters=true` before the final on-demand dump. `holdWriters` and `restore.dumpPath` are Helm parameters on each cluster's hand-applied Application, never values-file settings, so a hold never syncs to a cluster it was not meant for; each such edit is a change under `argocd-apps/`-style manifests and is asked about first. The new cluster's PROD ciphertext for every app's `sealedsecret-prod.yaml` lands on a branch tagged for the new cluster, whose Applications pin that tag; the old PROD stays on its U6 tag with no further promotion, and its hold apply uses that tag's Application manifest. A re-apply of an unparameterised Application releases a hold, so the runbook forbids re-applying committed Applications to the old cluster before it is decommissioned. Governs R10, R12.

### High-Level Technical Design

Nightly backup and weekly proof, per cluster:

```mermaid
flowchart TB
  CJ[Dump CronJob 17:00 UTC] --> M[Row-count manifest]
  CJ --> PD[pg_dump custom format]
  PD -->|stream| RC[rclone crypt]
  M --> RC
  RC --> D[(bucket: env/daily/)]
  RC -->|Sunday| W[(bucket: env/weekly/)]
  D -->|lifecycle 7d| X[expired]
  W -->|lifecycle 28d| X
  RT[Restore-test CronJob Sun 19:00 UTC] -->|newest daily| D
  RT --> TP[throwaway Postgres on ephemeral Cinder volume]
  TP --> CK{restored counts >= manifest?}
  CK -->|no| AL[backup alert]
  KSM[kube-state-metrics Job series] --> PR[PrometheusRules]
  PR --> AL
  AL --> SMTP[SMTP receiver -> maintainer]
```

Planned move from the old allocation to the new cluster (U7 then U8):

```mermaid
sequenceDiagram
  participant Old as Old PROD cluster
  participant B as Backup bucket
  participant New as New PROD cluster
  Note over New: U7 rehearsal
  New->>New: ArgoCD apps applied with holdWriters=true
  B->>New: restore Job loads newest nightly dump
  New->>New: verify counts, record duration
  Note over Old,New: U8 cutover (daytime)
  Old->>Old: re-apply app with holdWriters=true
  Old->>B: on-demand final dump
  New->>New: drop rehearsal data, restore final dump
  B->>New: final dump
  New->>New: re-apply app without hold, DNS to new floating IP
  Old->>Old: stays held, then decommissioned
```

### Assumptions

- The Postgres role and database the chart creates on a fresh cluster (via `initdb` and the `database` Secret) are the restore target; `pg_restore --no-owner` into it is sufficient because the service uses one owner role.
- A dump taken at app version N is restored onto a cluster running the same version N; the consumers' startup migrations then apply only migrations newer than the dump, as they do today.

### Sequencing

U1 before U2-U4 (they reuse its scripts, values and Secret). U5 documents what U1-U4 build. After the merge: U6 (DEV first, then a PROD promotion), then U7, then U8.

---

## Implementation Units

### U1. Nightly encrypted dump CronJob

- **Goal:** each cluster writes an encrypted, consistent dump and its row-count manifest to the outside bucket every day, and a maintainer can trigger the same Job on demand.
- **Requirements:** R1, R2, R3, R5, R6; KTD1-KTD4, KTD6, KTD11.
- **Dependencies:** none.
- **Files:**
  - `apps/crossmatch-service/templates/backup-scripts-configmap.yaml` (new): the dump, restore and restore-test shell scripts, shared by U1-U3.
  - `apps/crossmatch-service/templates/cronjob-backup.yaml` (new).
  - `apps/crossmatch-service/values.yaml`: a `backup:` block (enabled, schedule, environment prefix, rclone image pin, bucket endpoint, resources, job history limits).
  - `apps/crossmatch-service/values-dev.yaml`, `apps/crossmatch-service/values-prod.yaml`: environment prefix (`dev` or `prod`).
  - `apps/crossmatch-service/templates/sealedsecret-dev.yaml`, `apps/crossmatch-service/templates/sealedsecret-prod.yaml`: a `backup` SealedSecret with placeholder ciphertext (keys for the S3 access key, secret key, crypt passphrase and crypt salt), following the existing `PLACEHOLDER-reseal` convention.
  - `ci/test_backup_scripts.sh` (new): local integration test, see Test scenarios.
- **Approach:**
  1. The pod's init container copies `rclone` from the pinned image into an `emptyDir`; the main container is `postgres:{{ database.imageTag }}`.
  2. The script builds the rclone remote from environment variables (S3 remote wrapped by crypt), records the KTD6 counts with `psql`, then streams `pg_dump -Fc` into `rclone rcat` as `<UTC timestamp>.dump`, then, only after the whole pipeline succeeds, uploads `<UTC timestamp>.manifest.json` beside it. The manifest is the completion marker: a dump without one is incomplete and is never selected. The remote sets `no_check_bucket`, since the restricted credential cannot create buckets. On Sundays it also writes both objects under `weekly/` (a server-side copy if the provider supports it, otherwise a second upload).
  3. Connection uses the `django-db` Service and the existing `database` Secret.
  4. `concurrencyPolicy: Forbid`, `successfulJobsHistoryLimit` and `failedJobsHistoryLimit` at least 3 (KTD5 needs them), `backoffLimit` 1, `activeDeadlineSeconds` sized well above the expected dump time.
  5. The on-demand dump is `kubectl create job --from=cronjob/<name>`; the script writes to the same daily path, so R6 retention follows automatically.
- **Patterns to follow:** container, env and Secret wiring in `apps/crossmatch-service/templates/database.yaml` and `statefulset.yaml`; SealedSecret placeholders in `templates/sealedsecret-prod.yaml`; the `$`-escaping lesson in `docs/solutions/runtime-errors/k8s-command-dollar-escaping-mangles-psql-dollar-quote.md` (scripts live in a ConfigMap file, not inline `command:` strings).
- **Execution note:** prove the scripts locally against a real Postgres and a local S3 server before wiring the chart.
- **Test scenarios:** in `ci/test_backup_scripts.sh`, which runs `postgres:18.3`, a MinIO container and the pinned rclone image with Docker on the developer's machine. It catches script, encryption and layout errors end to end; it does not exercise Kubernetes scheduling or Secrets.
  - Seed a database with known rows in the three manifest tables, run the dump script, and expect one object under `dev/daily/` plus a manifest whose counts match the seed.
  - Read the raw object without the crypt layer and expect it not to start with the `PGDMP` custom-format magic (it is encrypted).
  - With the day forced to Sunday, expect the dump and manifest under both `daily/` and `weekly/`.
  - With the S3 endpoint unreachable, expect a non-zero exit and no manifest written.
  - With `pg_dump` failing (wrong password), expect a non-zero exit and no manifest, even though `rclone` stored a partial object.
  - Run with a MinIO user limited to put, get and list on its own prefix, and expect the dump to succeed and a write under the other environment's prefix to be refused.
  - Render the chart with `helm template` for DEV and PROD values and expect one CronJob with the schedule, prefix and history limits from values; with `backup.enabled=false`, expect none.
- **Verification:** the local test passes, and both renders show the CronJob wired to the `database` and `backup` Secrets.

### U2. Weekly restore-test CronJob

- **Goal:** once a week each cluster proves its newest dump decrypts, restores and is complete, without touching the live database.
- **Requirements:** R7, AE4; KTD6, KTD7, KTD11.
- **Dependencies:** U1.
- **Files:**
  - `apps/crossmatch-service/templates/cronjob-backup-restore-test.yaml` (new).
  - `apps/crossmatch-service/templates/backup-scripts-configmap.yaml` (restore-test script).
  - `apps/crossmatch-service/values.yaml`, `values-dev.yaml`, `values-prod.yaml`: schedule, ephemeral volume size (PROD about 60Gi, DEV about 40Gi), CPU and memory limits (DEV kept low).
  - `ci/test_backup_scripts.sh`.
- **Approach:**
  1. The pod mounts a generic ephemeral volume (`csi-cinder-sc-delete`), runs `initdb` and starts a local Postgres inside the container on it.
  2. It finds the newest `*.dump` under `<env>/daily/` that has a paired manifest, streams it through the crypt remote into `pg_restore --no-owner --no-privileges` (KTD9) against the local server, then compares the restored counts with that manifest.
  3. Any failure exits non-zero; success logs the counts and the dump's timestamp.
- **Patterns to follow:** U1's container layout and remote construction.
- **Test scenarios:**
  - Covers AE4. A dump truncated by deleting the last bytes of the object fails the restore and exits non-zero.
  - Covers AE4. A dump encrypted with a different crypt passphrase fails decryption and exits non-zero.
  - A manifest with counts higher than the restored rows fails the completeness check.
  - A complete dump restores and passes with counts equal to the manifest.
  - With an empty `daily/` prefix, the test fails rather than passing vacuously.
  - A newer dump without a manifest (an incomplete upload) is skipped, and the older complete dump is tested.
  - A seed database that grants `USAGE` on schema `public` to a `pg_exporter` role restores cleanly into a server without that role.
- **Verification:** the local test covers the scenarios above; the DEV and PROD renders show the ephemeral volume, limits and Sunday schedule.

### U3. Writer hold switch and live restore Job

- **Goal:** a rebuild or move can keep every database writer stopped under ArgoCD's control, and can load a chosen dump into an empty live database.
- **Requirements:** R9, R10, AE2; KTD8, KTD9, KTD12.
- **Dependencies:** U1.
- **Files:**
  - `apps/crossmatch-service/templates/statefulset.yaml`: each consumer, worker and beat StatefulSet uses replicas 0 when `holdWriters` is true.
  - `apps/crossmatch-service/templates/deployment-web.yaml`, `deployment-flower.yaml`: the same.
  - `apps/crossmatch-service/templates/job-restore.yaml` (new), rendered only when `restore.dumpPath` is set.
  - `apps/crossmatch-service/templates/backup-scripts-configmap.yaml` (restore script).
  - `apps/crossmatch-service/values.yaml`: `holdWriters: false`, `restore.dumpPath: ""`.
  - `ci/test_backup_scripts.sh`.
- **Approach:**
  1. `holdWriters` overrides the replica count rather than the `enabled` flags, so nothing is deleted and pruning never removes PVCs or Services.
  2. The restore script checks the target database has no user tables, then streams the named dump into `pg_restore --no-owner --no-privileges` against `django-db`, then prints restored counts beside the manifest.
  3. The Job is rendered as an ArgoCD Sync hook per KTD9.
  4. `holdWriters` also sets `suspend: true` on the dump and restore-test CronJobs (KTD8).
- **Patterns to follow:** existing replica templating in `statefulset.yaml`.
- **Test scenarios:**
  - `helm template` with `holdWriters=true` renders every consumer, worker, beat, web and flower workload at 0 replicas and both backup CronJobs suspended, and leaves the database Deployment and Valkey unchanged.
  - With `holdWriters=false`, replicas match today's values (no diff against the current render apart from new backup objects).
  - With `restore.dumpPath` empty, no restore Job renders; with it set, one Job renders that names that path.
  - Locally, the restore script loads a dump into an empty database and reports counts equal to the manifest.
  - Locally, the restore script refuses a database that already has tables, exits non-zero and changes nothing.
- **Verification:** the renders and the local test pass, and the env-contract CI check (`ci/check_env_contract.py`) stays green.

### U4. Backup alerts delivered by email

- **Goal:** the maintainer gets an email when a dump is stale, a dump fails, or the restore test fails or has not run.
- **Requirements:** R8, AE3, AE4; KTD5, KTD10.
- **Dependencies:** U1, U2 (rule expressions name their CronJobs).
- **Files:**
  - `apps/monitoring/templates/prometheusrule-backup.yaml` (new).
  - `apps/monitoring/values.yaml`: alert thresholds, the SMTP receiver and a route matching `component: backup`, and the Secret mount for the SMTP password.
  - `apps/monitoring/values-dev.yaml`, `apps/monitoring/values-prod.yaml`: recipient and sender, if they differ per environment.
  - `apps/monitoring/templates/sealedsecret-dev.yaml`, `apps/monitoring/templates/sealedsecret-prod.yaml`: an `alertmanager-smtp` SealedSecret with placeholder ciphertext.
- **Approach:**
  1. Rules: newest successful dump Job started more than 26 hours ago; the newest dump Job failed; the newest restore-test Job failed; no successful restore test in 8 days; the backup CronJobs absent. All are labelled `component: backup`.
  2. Alertmanager uses the password-file form of SMTP auth, so the password stays in the mounted Secret.
- **Patterns to follow:** `apps/monitoring/templates/prometheusrule-symptom.yaml` (thresholds from `.Values.alerts`, static annotations to avoid Helm/Prometheus template collisions).
- **Test scenarios:**
  - `helm template` of the monitoring chart for DEV and PROD renders the new PrometheusRule and an Alertmanager config whose `component: backup` route goes to the SMTP receiver while the default route stays `null`.
  - Each rule expression passes `promtool check rules` on the rendered rule file.
  - Covers AE3. On DEV after rollout (U6), suspending the dump CronJob long enough to cross the threshold, or temporarily lowering the threshold, delivers an email to the maintainer; the threshold is then restored.
- **Verification:** the renders and `promtool` check pass; the live delivery check is part of U6.

### U5. Disaster-recovery runbook and secret inventory

- **Goal:** a maintainer can rebuild the service on a new cluster, or move it, from the runbook alone.
- **Requirements:** R4, R5, R9, R10, R11; Success Criteria.
- **Dependencies:** U1-U4.
- **Files:**
  - `docs/disaster-recovery-runbook.md` (new). It covers four procedures:
    - bucket and lifecycle setup, credential scope, and key custody;
    - an on-demand dump;
    - an unplanned rebuild;
    - a planned move.
  - `docs/secret-inventory.md` (new): every SealedSecret by namespace, key names and plaintext location. It never holds values.
  - `docs/prod-bootstrap-steps.md`, `docs/dev-bootstrap-steps.md`: one cross-reference each to the runbook.
  - `README.md`: a pointer to the runbook, if the README lists runbooks.
- **Approach:** the runbook links the existing bootstrap steps instead of restating them, and adds only what a restore needs:
  - copying the chosen dump and manifest to `<env>/retained/` before anything else (KTD4);
  - applying the Applications with the `holdWriters` and `restore.dumpPath` parameters (KTD12), and clearing `dumpPath` in the apply that releases the hold (KTD9);
  - replacing a database that already holds data by `DROP DATABASE ... WITH (FORCE)` and `CREATE DATABASE ... OWNER <service role>` from the `postgres` database, then a monitoring-app sync to restore the exporter's grant;
  - the new floating IP and the CoreDNS rewrite;
  - for a planned move, confirming no writer pod is still running before the final dump;
  - the reseal, then the restore Job, then verification, then releasing the hold;
  - DNS cutover;
  - holding and decommissioning the old cluster.

  Before writing the resume section, it checks the consumers' offset-reset settings and the Pitt-Google subscription expiry, and records the longest safe rebuild time. Every maintainer step is an exact command with the expected output.
- **Test expectation:** none, because this unit is documentation. The rehearsal in U7 is its test.
- **Verification:** every SealedSecret in `apps/*/templates/sealedsecret-*.yaml` appears in the inventory, and the runbook's commands reference objects the chart actually renders.

### U6. Enable backups on DEV, then PROD

- **Goal:** both current clusters take nightly backups, pass a restore test, and deliver a test alert.
- **Requirements:** R1-R8 in production use; AE3.
- **Dependencies:** the U1-U5 merge request merged; the bucket, credentials and SMTP relay exist.
- **Files:** `apps/crossmatch-service/templates/sealedsecret-{dev,prod}.yaml` and `apps/monitoring/templates/sealedsecret-{dev,prod}.yaml` (resealed ciphertext replaces the placeholders), committed on a follow-up branch.
- **Approach:** these steps are maintainer-run, and the executor gives exact commands for each.
  1. Create the bucket with versioning on, its `prod/` and `dev/` lifecycle rules (current and noncurrent versions), and one no-delete credential per cluster limited to its own prefix (KTD4).
  2. Generate a crypt passphrase and salt per cluster, and store each with the secret originals under its environment's name.
  3. Reseal `backup` and `alertmanager-smtp` for DEV and PROD.
  4. Merge, and let DEV sync.
  5. Trigger an on-demand dump and an on-demand restore test on DEV.
  6. Confirm a test email arrives.
  7. Promote to PROD with the usual `prod-<date>` tag and the four Application applies.
  8. Repeat the on-demand dump and restore test on PROD.
- **Test expectation:** none, because this unit is operational. Its checks are the verification below.
- **Verification:** on each cluster, one dump object and its manifest exist in the bucket, the on-demand restore test succeeds, and the maintainer received the alert email.

### U7. Rehearsal restore on the new cluster

- **Goal:** the runbook restores a real PROD dump onto the new k3s cluster in the new allocation, with all writers held, and records how long it takes.
- **Requirements:** R12, Success Criteria; KTD12.
- **Dependencies:** U6 on PROD; the new cluster with ArgoCD installed.
- **Files:** `docs/disaster-recovery-runbook.md` (corrections found during the rehearsal, and the measured duration); the new cluster's ciphertext in `apps/*/templates/sealedsecret-prod.yaml` on a branch tagged for the new cluster (KTD12).
- **Approach:** the maintainer follows the runbook's planned-move procedure up to the point before cutover, with the executor guiding each command:
  - register the repo;
  - apply the infrastructure and the Applications with `holdWriters=true` and the new cluster's own floating IP;
  - reseal secrets for the new controller;
  - restore the newest complete PROD nightly dump;
  - verify the counts;
  - rehearse the cutover's replace path: drop and recreate the database, then reload the same dump.

  No public DNS changes. Any change under `argocd-apps/` (for example a new floating IP value) is proposed to the maintainer before it is made.
- **Test expectation:** none, because this unit is operational. Its checks are the verification below.
- **Verification:**
  - restored counts are at least the dump's manifest;
  - the restore Job's log shows the restored counts beside the manifest, and the database pod is healthy;
  - every writer shows 0 replicas;
  - the runbook needed no improvised step, or was corrected where it did.

### U8. Cutover to the new cluster

- **Goal:** PROD runs on the new cluster with nothing lost, and the old cluster neither consumes nor publishes again.
- **Requirements:** R10, AE2; KTD8, KTD9, KTD12.
- **Dependencies:** U7.
- **Files:** `argocd-apps/traefik-prod.yaml` (the new floating IP) and any other `argocd-apps/` change the cutover needs. Each one is asked about first, and the maintainer applies it with `kubectl apply`.
- **Approach:** the maintainer follows the runbook's cutover during Chilean daytime:
  1. Hold the old cluster's writers (which also suspends its backup CronJobs).
  2. Confirm no consumer, worker, beat, web or flower pod is still running, then take the final on-demand dump from the suspended CronJob.
  3. Drop and recreate the new cluster's database, then restore the final dump.
  4. Verify the counts, then release the hold on the new cluster, clearing `restore.dumpPath` in the same apply; its backup CronJobs resume.
  5. Point DNS at the new floating IP and confirm certificates issue.
  6. Leave the old cluster held until decommissioning.
- **Test expectation:** none, because this unit is operational. Its checks are the verification below.
- **Verification:**
  - Covers AE2: the new cluster's counts are at least the final dump's manifest;
  - the next Rubin night's alerts arrive only on the new cluster (old cluster consumers stay at 0);
  - the next `prod/daily/` dump comes from the new cluster, and its first restore test succeeds;
  - public endpoints answer on the new IP.

---

## Verification Contract

| Check | Applies to | How |
|---|---|---|
| Script integration test | U1-U3 | `ci/test_backup_scripts.sh` on the developer's machine (Docker: `postgres:18.3`, MinIO, pinned `rclone`) |
| Chart renders | U1-U4 | `helm template` of `apps/crossmatch-service` and `apps/monitoring` with `values.yaml` plus `values-dev.yaml`, and plus `values-prod.yaml`; diff against the pre-change render shows only the new backup objects and value-gated changes |
| Env-contract CI | U1-U3 | the existing GitLab `env-contract` job (`ci/check_env_contract.py`) passes on the merge request pipeline |
| Rule syntax | U4 | `promtool check rules` on the rendered PrometheusRule |
| Live checks | U6-U8 | the Verification bullets of each unit, read-only (`kubectl get`, `kubectl logs`, bucket listing) except for the commands the maintainer runs |

---

## Definition of Done

- The U1-U5 merge request is merged with a green pipeline, and both clusters render the new objects.
- DEV and PROD each have at least one dump and one passed restore test in the bucket, and a backup alert email has reached the maintainer.
- The U7 rehearsal completed from the runbook, and the measured restore time is recorded there.
- PROD runs on the new cluster with counts at least the final dump's manifest, and the old cluster's writers are held at zero.
- No placeholder ciphertext remains for `backup` or `alertmanager-smtp` on any active cluster.
- No dead-end or experimental scripts, values or templates remain in the diff.

---

## Deferred / Open Questions

These entries are review items left for the author. They do not block implementation.

### From 2026-11-18 review

- **Backup alerts stop when the cluster that sends them is lost** — U4 alerts and R8 (stale-backup notice) (P1, adversarial and whole-doc cross-model reviewers, confidence 75)

  If a cluster disappears, its Prometheus and Alertmanager go with it, so no stale-backup email is sent. The dailies keep aging out under the 7-day lifecycle, and a loss nobody notices for more than a week leaves only the weekly copies. Closing this needs a freshness check running outside both clusters, for example a scheduled job that reads the bucket and emails on a stale newest dump. That is new scope beyond the agreed alerting, so it is your call.
