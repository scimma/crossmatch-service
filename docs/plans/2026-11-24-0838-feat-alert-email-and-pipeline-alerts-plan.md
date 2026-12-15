---
title: Alert Email Delivery and Pipeline-Health Alerts - Plan
type: feat
date: 2026-11-24
topic: alert-email-and-pipeline-alerts
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Alert Email Delivery and Pipeline-Health Alerts - Plan

## Goal Capsule

- **Objective:** When the crossmatch service on DEV or PROD stops ingesting from a broker, crossmatching, or publishing, or a cluster runs out of disk, an ops mailing list hears about it by email, and a healthy night sends no email. A batch stall, publish failures, and disk failures arrive within about an hour. Repeated batch failures and repeated catalog skips arrive within two to three hours (R15, R16), a single silent broker within the R11 window, and a total ingest stop across every broker after about 48 hours (R12).
- **Means:** One shared Alertmanager email route in the gitops monitoring chart, built on backup MR !36's SMTP wiring, plus a new pipeline-health rule file tested with `promtool` (KTD1, KTD2, KTD4).
- **Target repo:** `crossmatch-service-k8s-gitops` (sibling checkout `../crossmatch-service-k8s-gitops`). All file paths in the Planning Contract and Implementation Units are relative to it. The app repo is unchanged.
- **Product authority:** This Product Contract wins on behavior; the Planning Contract's KTDs win on mechanism; a unit overrides neither. It covers two areas from the 2026-11-24 monitoring review: live email delivery (area A) and pipeline-health alert rules (area B). External probes, a dead-man's switch, and central logs are not active scope (see How This Work Fits Together).
- **Execution profile:** Two merge requests on the canonical GitLab project via the `bot` remote (see Implementation Units), followed by the standard PROD promotion. Two steps sit outside git: sealing the SES credential (Claude, with `kubeseal`) and opening TCP 9100 in the PROD OpenStack security group (maintainer).
- **Stop conditions:** Stop and report if !36 changes the SMTP wiring or secret name in review; if `promtool` tests cannot express a rule's intended behavior; if SES rejects the From address or the cluster cannot reach `email-smtp.us-west-2.amazonaws.com:587`; or if the DEV proving nights produce email that is not a real problem.
- **Who finishes:** Claude builds, tests, pushes branches to `bot`, opens the MRs, seals secrets, and sends the test alerts. The maintainer merges, cuts the PROD tag, runs every `kubectl apply` under `argocd-apps/`, and makes the OpenStack change.
- **Open blockers:** None for planning. The ops list address and the From domain are needed before the DEV rollout (see Outstanding Questions).

---

## Product Contract

### Summary

Alertmanager on each cluster sends email through the AWS SES us-west-2 SMTP relay to one ops mailing list, tagged `[DEV]` or `[PROD]`. It emails warning and critical alerts from the project's own rules plus a short, named allow-list of kube-prometheus-stack defaults. New pipeline-health rules over the existing app metrics catch a broker going silent, all brokers going silent, stalled or failing batches, catalog skips, and publish or record failures. The two alerts broken today are fixed first, and the rollout proves the email setup on DEV before PROD.

### Problem Frame

The monitoring spine (2026-07) gave both clusters metrics, dashboards, and about fifteen symptom rules, but Alertmanager sends every alert to a `null` receiver. Nothing leaves the cluster, so a failure surfaces only when someone opens Grafana or a partner writes in.

The incidents since then were all visible in metrics and none alerted anyone. In October, PROD's Lasair and Pitt-Google consumers were running but delivering nothing while ANTARES flowed. In July, crossmatch batches stalled on DEV. In November, the SkyMapper catalog URL died and its matches were skipped. None of the existing rules look at the app's pipeline metrics, and those are the metrics that show this kind of failure.

Two rules already misbehave, so turning on email as-is would start with noise. `DaskWorkersUnavailable` has fired on both clusters since 2026-11-18 because it compares per-state worker series (`paused`, `retiring`, `saturated` are 0) instead of the total. On PROD, Prometheus cannot scrape node-exporter on any of the four nodes (`up == 0`), so the disk-space rules written for the original DiskPressure incident can never fire there.

The maintainer now has an SES SMTP credential for us-west-2. The account is out of the SES sandbox and has a verified sending domain.

### Key Decisions

- **Email covers the alert-delivery problem; pipeline rules come with it.** Email alone would never report a silent ingest or publish stall, the likeliest real failure. Governs R1-R20. (session-settled: user-directed -- chosen over email only, over adding external probes now, and over a broad survey first: email without pipeline rules leaves the most common failures silent.)
- **Recipients are one small ops mailing list, not a person and not the public contact list.** People can be added or removed without a config change. Governs R2. (session-settled: user-directed -- chosen over maintainer-only and over maintainer plus a list for PROD critical.)
- **Email our own rules plus a curated allow-list of chart defaults.** Every email should mean something, and a few defaults (volumes filling up, scrape targets down, failed Jobs) cover gaps our rules leave. Governs R4, R5. (session-settled: user-directed -- chosen over our rules only and over every critical alert from any source.)
- **DEV keeps emailing the same list after proving, tagged `[DEV]`.** DEV is where releases are tested first, so its breakages are worth knowing. Governs R3, R19, R20. (session-settled: user-directed -- chosen over DEV critical only and over DEV off after proving.)
- **Broker staleness is judged by comparing brokers, plus a long all-silent backstop.** It needs no knowledge of Rubin's observing schedule and directly catches the October failure. Governs R11, R12, R13. (session-settled: user-directed -- chosen over a Rubin night-window rule and over comparison only with no backstop.)
- **One shared email route serves every alert source, including backups.** Backup MR !36's separate backup-email receiver and SMTP secret fold into it rather than running alongside it. Governs R6.
- **Broken rules are fixed before email is turned on.** Governs R8, R9, R10.

### Requirements

**Email delivery**

- R1. Alertmanager on each cluster sends email through the SES us-west-2 SMTP relay. The SMTP credential is stored as a per-cluster SealedSecret and never appears in git in plain text.
- R2. Alert email goes to one ops mailing list, from an address under the SES-verified domain.
- R3. Every alert email's subject names its environment (`[DEV]` or `[PROD]`) so readers can filter by cluster.
- R4. Warning and critical alerts from the project's own rules send email. These are the symptom rules, the backup rules from !36, and the pipeline rules in R11-R17.
- R5. A short, named allow-list of kube-prometheus-stack default alerts also sends email. Every other default stays visible in the Alertmanager UI and sends nothing.
- R6. Backup alerts use the same email route, receiver, and SMTP secret as every other alert. No second receiver exists for them.
- R7. A resolved notice is sent when an emailed alert clears. An alert that keeps firing re-sends every 4 hours if critical and every 12 hours if warning.

**Fixes before email is enabled**

- R8. `DaskWorkersUnavailable` fires only when the scheduler's total registered worker count is below one, not when any single worker-state series is zero.
- R9. PROD node-exporter targets are scraped on every node, so the node disk-space and DiskPressure rules can fire on PROD.
- R10. Chart-default alerts that fire constantly on a healthy cluster (today `CPUThrottlingHigh` on exporters and `KubeCPUOvercommit` on DEV) are either left off the R5 allow-list or quieted at their source, so no emailed alert fires on a healthy cluster.

**Pipeline-health alerts**

- R11. A broker-silent alert fires when one compared broker has had no successful ingest for a set number of hours while at least one other compared broker has ingested during that time.
- R12. An all-brokers-silent backstop fires at warning severity when no compared broker has ingested for about 48 hours. During a real Rubin shutdown this alert is expected and is silenced by hand.
- R13. The brokers compared in R11 and R12 are the ones whose consumers are deployed on that cluster, excluding Babamul. A compared broker with no recorded ingest counts as silent, including after a consumer restart and when it has never ingested at all, because the app only records a broker's ingest metrics after its first successful ingest in each process.
- R14. A batch-stalled alert fires when new alerts have been ingested but no crossmatch batch has completed for about an hour. A missing or unscraped completed-batch record counts as zero completions, so a Celery worker that is down or has just restarted still trips it.
- R15. A failed-batch alert fires when crossmatch batches fail repeatedly, or when a batch has failed and none has completed since. A single failure that the next batch recovers from does not email.
- R16. A catalog-skip alert fires when the same catalog is skipped after read failure in more than one batch within a few hours, and names the catalog. A single skip that the next batch does not repeat does not email.
- R17. An alert fires when notification publishing fails, or when per-object crossmatch record writes fail, at a sustained rate.
- R18. Thresholds for R11-R17 are set from the metric history in Prometheus on both clusters before PROD email is enabled, so the rules would not have fired on a known-healthy recent night.

**Rollout**

- R19. Email is enabled on DEV first and proven with a deliberately triggered test alert reaching the ops list, then left running for several nights before PROD is enabled.
- R20. PROD is enabled the same way, including its own test alert.

Product Contract preservation: changed R15, R16 -- fire on repeated failures or skips rather than any single one, because both paths recover on their own and single flakes would break the first-week success criterion (approved by the maintainer at plan scoping, 2026-11-24). All other R/AE IDs unchanged.

### Acceptance Examples

- AE1. **Covers R11, R13.** **Given** ANTARES ingested within the last few hours on PROD, **when** Lasair has had no successful ingest for longer than the broker-silent threshold, **then** a broker-silent alert naming Lasair reaches the ops list tagged `[PROD]`.
- AE2. **Covers R11, R12.** **Given** it is mid-afternoon in Chile and no broker has ingested for 10 hours, **when** the rules evaluate, **then** no email is sent, because no broker is ingesting while another is silent and 48 hours have not passed.
- AE3. **Covers R12.** **Given** Rubin is in a multi-day shutdown, **when** all brokers have been silent for 48 hours, **then** the backstop alert emails and repeats every 12 hours per R7 until the maintainer silences it for the shutdown.
- AE4. **Covers R13.** **Given** Babamul has had no message pass its cut for six hours on DEV while ANTARES flows, **when** the rules evaluate, **then** no broker-silent alert fires for Babamul.
- AE5. **Covers R8.** **Given** PROD has 4 idle Dask workers, **when** the rules evaluate, **then** `DaskWorkersUnavailable` is not firing.
- AE6. **Covers R14.** **Given** alerts are still being ingested on DEV, **when** the Celery worker is down and no batch completes for over an hour, **then** a batch-stalled alert reaches the ops list tagged `[DEV]`.
- AE7. **Covers R5, R10.** **Given** a healthy cluster where `CPUThrottlingHigh` is firing on node-exporter, **when** Alertmanager routes it, **then** it shows in the Alertmanager UI and no email is sent.
- AE8. **Covers R6.** **Given** !36 is merged with backup alerts enabled, **when** a nightly dump fails, **then** the backup alert arrives on the same ops list through the same route as every other alert.
- AE9. **Covers R11, R13.** **Given** the Pitt-Google consumer is running on PROD but has not ingested anything since its last restart, or ever, **when** ANTARES has ingested within the broker-silent window, **then** a broker-silent alert naming Pitt-Google fires.

### Success Criteria

- A deliberately triggered test alert from DEV, and later from PROD, arrives on the ops list with the right environment tag, and so does its resolved notice.
- During the first week after PROD is enabled, every email the list receives reflects a real problem or a planned test.
- Replayed against per-broker ingest history in the PROD database for July to November 2026, using the chosen R11 window, the broker-silent rule would have fired for the Lasair and Pitt-Google outage. Prometheus no longer holds that period.

### Scope Boundaries

- No dead-man's switch. If Prometheus, Alertmanager, or the whole cluster dies, no email is sent and silence looks like health. This is area C, and it matters more around the PROD cluster move.
- No external checks of the public site, API, MCP endpoint, or TLS certificate expiry (area C).
- No central logs or Loki (area D).
- No SLOs or burn-rate alerting.
- No other channels: Slack, PagerDuty, or SMS.
- No new app metrics. Every pipeline rule uses metrics `crossmatch/core/metrics.py` already exports. ANTARES consumer skips, for example, are not counted today and stay out of scope.
- No new dashboards and no change to how alerts are shown. Existing alerts stay visible in the Alertmanager UI whether or not they are emailed; the new and fixed rules in R8-R17 show up there like any other rule.

<!-- ce-section: work-relationships -->
### How This Work Fits Together

This plan covers areas A (email delivery) and B (pipeline-health alerts) from the 2026-11-24 monitoring review. The breakdown below is the current understanding, not a committed roadmap.

- Backup MR !36 (`feat/backup-restore` in the gitops repo, merge pending). This work stacks on it and generalizes its SMTP wiring into the shared route (KTD1), so it merges after !36.
- Area C, external probes and a dead-man's switch. It depends on this work's email route, and could also send its own email from outside the cluster. Still to decide: what runs outside the cluster to watch it.
- Area D, central logs (Loki). It can proceed independently of this work and is still limited by cluster disk.
- The PROD move to a new k3s cluster. It shares R1 and R9: the SMTP SealedSecret must be re-sealed and the node-exporter port opened on the new cluster.

### Dependencies / Assumptions

- The SES account is out of the sandbox and has a verified sending domain (maintainer-confirmed 2026-11-24).
- Outbound SMTP submission (port 587 with STARTTLS) from both Jetstream2 clusters to `email-smtp.us-west-2.amazonaws.com` is not blocked. This is unverified.
- The PROD node-exporter scrape failure has the same cause as the earlier DEV one: TCP 9100 is not open between nodes in the cluster's OpenStack security group. This is unverified. Opening it is a manual OpenStack change outside gitops, owned by the maintainer as a prerequisite step before PROD email is enabled, run from copy-paste `openstack` commands that planning supplies. The rule admits TCP 9100 only from the cluster's own security group, never from 0.0.0.0/0, and the same step repeats on the new PROD cluster.
- All work lands in the gitops repo: `apps/monitoring`, plus `ci/`, `.gitlab-ci.yml`, `README.md`, and `docs/`. The app repo is unchanged.

### Outstanding Questions

**Gates on the DEV rollout (U5)**

- The ops list address and the From address under the SES-verified domain. The maintainer supplies both.
- The SES SMTP username and password, placed by the maintainer in a local file outside any repository for sealing (KTD6).

**Deferred to Implementation**

- The exact R11 broker-silent window and the R15-R17 repeat and rate thresholds. They are set from Prometheus history in U2 per R18, starting from the defaults in KTD4.

Resolved in planning: the R5 allow-list (KTD3), how R10's noisy defaults are handled (KTD3), how the test alert is sent (KTD7), and sequencing with !36 (KTD1).

### Sources / Research

- `docs/brainstorms/2026-06-30-monitoring-spine-requirements.md` -- the original spine; it named a live alert channel as the next increment.
- `../crossmatch-service-k8s-gitops/apps/monitoring/values.yaml` -- the Alertmanager `null` route and current thresholds.
- `../crossmatch-service-k8s-gitops/apps/monitoring/templates/prometheusrule-symptom.yaml` -- the current rules, including `DaskWorkersUnavailable` (`dask_scheduler_workers < 1`).
- Gitops branch `feat/backup-restore` (!36) -- `apps/monitoring/templates/alertmanagerconfig-backup.yaml` and the `alertmanager-smtp` SealedSecret.
- `crossmatch/core/metrics.py` -- the app metrics the pipeline rules use: `crossmatch_alert_last_success_timestamp_seconds{broker}`, `crossmatch_alerts_ingested_total{broker,result}`, `crossmatch_batches_total{result}`, `crossmatch_catalog_skips_total{catalog}`, `crossmatch_record_failures_total{reason}`, `crossmatch_notifications_published_total{result}`.
- Live check on 2026-11-24. Alertmanager on both clusters showed `DaskWorkersUnavailable` firing since 2026-11-18, with DEV reporting 2 idle workers and PROD 4. PROD Prometheus showed `up == 0` for node-exporter on all 4 nodes, plus `TargetDown`. DEV additionally showed `CPUThrottlingHigh` and `KubeCPUOvercommit`.
- `docs/plans/2026-11-18-0505-feat-cluster-backup-restore-plan.md` -- backup alerting by email (its R8).

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Stack on backup MR !36 and generalize its SMTP wiring.** The branch starts from `feat/backup-restore`. !36's email settings move out of `backupAlerts.email` into a top-level `alertEmail` block (`enabled`, `to`, `from`, `smarthost`, `authUsername`, `requireTLS`). The `alertmanager-smtp` SealedSecret then renders when `alertEmail.enabled` is set, not when `backupAlerts.enabled` is set. !36's `backup-email` AlertmanagerConfig is replaced by the single shared route in KTD2. !36's `alertmanagerConfigMatcherStrategy: None` is kept as is. Stacking avoids two receivers and two secrets (R6), and it means this MR waits for !36 to merge. Governs R1, R6.
- KTD2. **One AlertmanagerConfig, opted into by a `notify: email` label, with a no-op fallback receiver.**
  - Every project rule carries the label `notify: email`. That covers the symptom rules, the backup rules (which keep `component: backup`), and the new pipeline rules.
  - Chart defaults are matched by an `alertname=~` allow-list (KTD3), because the chart cannot label individual default rules.
  - The operator requires the AlertmanagerConfig's top-level route to name a receiver from its own list, and it forces `continue: true` there. So the object defines two receivers: an empty no-op receiver, and `ops-email` (`sendResolved: true`).
  - The top-level route has no matchers and uses the no-op receiver. Under it, two intermediate routes (`notify=email`, and the allow-list regex) also use the no-op receiver. Each holds two leaf routes, `severity=critical` (repeat 4h) and `severity=warning` (repeat 12h), and only those leaves name `ops-email`.
  - Anything unmatched, including `info`, `none`, Watchdog and noisy defaults, resolves to the no-op receiver, so it is never emailed (R7, R10).
  - The subject header is built from `.Values.environment`, so `[DEV]` and `[PROD]` need no Prometheus external labels (R3). Alertmanager template text in that header is escaped from Helm.
  - Why the CRD and not the root config in values: the password can be referenced by secret key, values stay per environment, and it matches !36.
  - Governs R3, R4, R5, R7, R10.
- KTD3. **The chart-default allow-list is `KubePersistentVolumeFillingUp`, `KubePersistentVolumeErrors`, `KubeNodeNotReady`, `KubeNodeUnreachable`, `TargetDown`, and `PrometheusRuleFailures`.** These cover volumes, nodes, scrape coverage, and rules that stop evaluating. `KubeJobFailed` stays off the list: it keeps firing until someone deletes the failed Job, and !36's CronJobs keep failed Jobs, so one recovered backup failure would re-send every 12h. !36's time-limited `DatabaseBackupFailed` and `DatabaseRestoreTestFailed` rules already cover backup Job failures. Noisy defaults such as `CPUThrottlingHigh` and `KubeCPUOvercommit` stay off the list and keep showing in the UI. They are not disabled or retuned. `TargetDown` fires on PROD until U6 is done, so PROD email waits on U6. Governs R5, R9, R10.
- KTD4. **Pipeline rule semantics.** These are directional PromQL shapes; exact thresholds come from R18.
  - **Compared brokers.** The set comes from kube-state-metrics: deployed `<broker>-consumer` StatefulSets with more than zero replicas, minus `babamul-consumer`. `label_replace` maps each one to the app's `broker` label. StatefulSet names match the app's `BROKER_NAME` values (`antares`, `lasair`, `pittgoogle`).
  - **Fresh within W.** A broker is fresh within W when the maximum of its last-success gauge over W, taken across its pods, is newer than `time() - W`. A broker with no series in the window is simply not fresh. That gives R13's restart and never-ingested behavior with no new app metrics.
  - **Event timestamps.** Several rules need "when did X last happen". They derive it with a subquery over the counter: the latest evaluation time at which the counter increased, looked back over about 3h. A missing series yields "never" (`or vector(0)`).
  - **Broker silent (R11).** A compared broker is not fresh within W, while another compared broker has kept flowing for the whole of W. "Kept flowing" means it had ingest in the hour that ended W-1h ago, and it is still fresh now. This keeps the rule quiet at dusk, when brokers start minutes to hours apart after a daytime gap. Default W is 6h. Severity warning.
  - **All brokers silent (R12).** Compared brokers exist, every compared consumer StatefulSet is at least 48h old (`kube_statefulset_created`), and no compared broker is fresh within 48h. The age gate keeps a new cluster or redeploy from emailing at once. Severity warning.
  - **Batch stalled (R14).** The latest `result="new"` ingest at least X old is newer than the last completed batch. A missing completion series counts as no completion. X defaults to 45 minutes and is raised in U3 above the measured lag between the last batch-creating ingest and any broker's later delivery of already-seen objects. Unlike a fixed window, a completion before the pending ingest cannot hide a stall that follows it. Severity critical.
    - A `new` delivery does not always create batch work. The app counts every first delivery of an object by a given broker as `new`, even when another broker already delivered it, and only the first delivery overall queues the alert for a batch. So X is a calibrated proxy.
  - **Failed batches (R15).** Two or more failures in 2h. Or the last failure is at least 30 minutes old and no batch has completed since it. The 30-minute wait lets the next batch (15-minute cadence) recover first. Severity warning.
  - **Catalog skips (R16).** Two or more skips of the same catalog in 3h. Each batch skips a catalog at most once, so this means two batches. Severity warning.
  - **Publish and record-write failures (R17).** An increase above zero in every 30-minute window for 30 minutes. Publish failures are critical, record failures warning.
  - **Publish stalled.** Matches written (`crossmatch_matches_total`) increased in the last hour, while successful publishes did not increase in the same hour. This covers the Objective's "stops publishing" when dispatch stops or hangs without recording failures. Severity critical.
  - Governs R11-R17.
- KTD5. **Rule behavior is proven with `promtool test rules`, not by watching live traffic.** A script renders the monitoring chart with `helm template`, extracts the PrometheusRule groups into a rules file, and runs `promtool check rules` and `promtool test rules`. It runs in the `prom/prometheus` image pinned to the Prometheus version deployed on the clusters. A new GitLab CI job runs the same script. Bot-fork pipelines do not run until the machine account is verified, so the local container run is the gate for the MR. Governs R8, R11-R17.
- KTD6. **The SES credential reaches the clusters only as SealedSecrets, and Claude never sees the password.**
  - The maintainer gives the SMTP username, which is the IAM access key ID and not usable on its own, as a plain value. It goes in values because the AlertmanagerConfig CRD only takes the username as a string.
  - The maintainer writes only the password into a mode-600 file outside any repository.
  - Claude pipes that file straight into sealing, once per cluster, and never prints, cats or greps it: a client-side dry-run `kubectl create secret generic alertmanager-smtp -n monitoring --from-file=password=<file>` piped to `kubeseal` 0.27.1 (`--controller-name sealed-secrets --controller-namespace kube-system --scope namespace-wide`). This follows `docs/kubeseal-workflow.md`.
  - Only the ciphertext lands in `sealedsecret-dev.yaml` and `sealedsecret-prod.yaml`.
  - The maintainer deletes the file after both clusters are sealed and their test alerts have been delivered.
  - Governs R1.
- KTD7. **The test alert is a synthetic alert posted with `amtool` inside the Alertmanager pod.** It carries `alertname=EmailDeliveryTest`, `severity=warning`, `notify=email`, and an end time about 10 minutes out, so it also produces a resolved notice. This touches only Alertmanager's in-memory alert state, not any Kubernetes object. Claude runs it after the maintainer agrees. Governs R19, R20.
- KTD8. **Delivery follows the repo's existing deploy paths.** DEV's monitoring Application tracks `HEAD`, so merging MR1 enables DEV email. PROD is enabled in MR2 and then reaches the cluster through `docs/prod-promotion-runbook.md`: a new `prod-YYYY-MM-DD` tag, then the four `*-prod.yaml` Application bumps, each applied by the maintainer with `kubectl apply`. Governs R19, R20.

### High-Level Technical Design

How an alert reaches the ops list:

```mermaid
flowchart TB
  A[Project rules: symptom, backup, pipeline<br/>label notify=email] --> P[Prometheus]
  B[Chart default rules] --> P
  P --> AM[Alertmanager]
  AM --> Q{notify=email, or alertname<br/>in the KTD3 allow-list?}
  Q -->|no| N[no-op receiver in the AlertmanagerConfig, UI only]
  Q -->|yes| S{severity}
  S -->|critical| C[repeat 4h]
  S -->|warning| W[repeat 12h]
  S -->|info or none| N
  C --> E[ops-email receiver<br/>subject tagged with the environment]
  W --> E
  E --> SES[SES us-west-2 SMTP, port 587 STARTTLS] --> L[ops mailing list]
```

Timing of the batch-stalled rule (KTD4). This sketch shows direction only and is not the final PromQL:

```text
last_completion = latest time completed-batch counter increased (lookback ~3h; missing -> never)
pending_ingest  = latest time a `new` ingest happened that is at least X old
fire when pending_ingest > last_completion
```

### Assumptions

- The Prometheus and Alertmanager versions deployed by kube-prometheus-stack 87.5.1 support AlertmanagerConfig `emailConfigs.headers`. The research agent confirmed this field in the bundled CRD.
- `amtool` ships in the Alertmanager image the chart deploys.
- PROD's node-exporter scrape failure is the TCP 9100 security-group gap seen earlier on DEV. U6 confirms this before changing anything.

### Risks

| Risk | Mitigation |
|---|---|
| !36 changes its SMTP keys or secret name during review | Stop condition in the Goal Capsule. Rebase U4 onto the new shape. |
| `increase()` misses a counter's first sample after a worker restart, so the first catalog skip or failure after a restart is not counted | Accepted. The rules need repeats (R15, R16), so a real recurring failure still fires one batch later. U3 has a test that pins this. |
| The first completed batch after a worker restart is invisible to `increase()`, so batch-stalled could fire on a tail-of-night window that holds only that one batch | U3 has a restart-then-single-completion test. If it fires, derive the completion time from the series' first appearance as well. |
| Brokers keep delivering already-seen objects long after the last batch, so batch-stalled fires on harmless traffic | X is set above the measured lag (KTD4). U3 has a trickle test. |
| Rubin is offline during R18 calibration or the DEV proving nights | Calibrate on the most recent nights with traffic in retention. Extend proving until at least two nights with real traffic have passed. |
| Jetstream2 blocks outbound port 587 | The test alert in U5 surfaces it immediately. Stop condition. |
| The bot MR pipeline does not run (unverified account) | Run the local container test (KTD5). The MR description says CI did not run. |

### Sequencing

Two merge requests on `ncsa-caps-rse/crossmatch-service-k8s-gitops`, opened from the `bot` remote per the repo's `CLAUDE.local.md`. MR1 merges after !36. MR2 merges after MR1 has run on DEV for several nights and U6 is done. The PROD promotion follows the runbook.

---

## Implementation Units

### MR1: Shared alert email route, pipeline-health alerts, DEV enablement

Waits on: !36 (merge order only; the branch is built on `feat/backup-restore` and can be developed before !36 merges).

### U1. Rule test harness

**Goal:** Make rule behavior testable locally and in CI before any rule changes.

**Requirements:** R8, R11-R17 (enables their tests). KTD5.

**Dependencies:** None.

**Files:**
- `ci/test_alert_rules.sh` (new)
- `ci/alert-rule-tests/` (new directory for promtool test files)
- `.gitlab-ci.yml` (new `alert-rules` job in the `validate` stage)

**Approach:**
1. Render `apps/monitoring` with `values.yaml` plus `values-dev.yaml`, and again with `values-prod.yaml`, using `helm template`. Collect every `PrometheusRule` document's `spec.groups` into one plain rules file per environment.
2. Run `promtool check rules` and then `promtool test rules` against the files in `ci/alert-rule-tests/`, inside `prom/prometheus` pinned to the clusters' running Prometheus version.
3. The CI job reuses the existing job's helm install pattern and runs the same script.

**Patterns to follow:** `ci/check_env_contract.py` and the `env-contract` job in `.gitlab-ci.yml`. !36's `ci/test_backup_scripts.sh` shows how shell tests are laid out.

**Test scenarios:**
- Test expectation: none -- this is harness scaffolding. It is proven by the tests U2 and U3 add, and by a deliberately broken rule expression making the script exit non-zero.

**Verification:** The script exits zero on the current rules and non-zero on a rule with a syntax error, for both environment renders.

### U2. Fix DaskWorkersUnavailable and opt the symptom rules into email

**Goal:** Stop the false positive and label the existing project rules for email.

**Requirements:** R4, R8. KTD2.

**Dependencies:** U1.

**Files:**
- `apps/monitoring/templates/prometheusrule-symptom.yaml`
- `apps/monitoring/templates/prometheusrule-backup.yaml` (from !36; add `notify: email`)
- `ci/alert-rule-tests/symptom.test.yaml` (new)

**Approach:**
1. Change the `DaskWorkersUnavailable` expression to compare the sum of `dask_scheduler_workers` across states with one.
2. Add `notify: email` to the labels of every symptom and backup rule.

**Patterns to follow:** Existing rule layout and static annotations in `prometheusrule-symptom.yaml`.

**Test scenarios:**
- Covers AE5. With `idle=4` and `paused`, `retiring`, `saturated` all 0 for 15 minutes, `DaskWorkersUnavailable` is not firing.
- With every state at 0 for 15 minutes, `DaskWorkersUnavailable` fires with `severity=warning` and `notify=email`.
- `NodeRootFilesystemLow` fires with `notify=email` when root filesystem free space is 10% for 15 minutes.

**Verification:** The tests pass, and the rendered rules show `notify: email` on every project rule.

### U3. Pipeline-health rules

**Goal:** Add the R11-R17 alerts with the semantics in KTD4 and thresholds from history.

**Requirements:** R11-R18, AE1, AE2, AE3, AE4, AE6, AE9. KTD4.

**Dependencies:** U1.

**Files:**
- `apps/monitoring/templates/prometheusrule-pipeline.yaml` (new)
- `apps/monitoring/values.yaml` (new `alerts.pipeline` thresholds)
- `ci/alert-rule-tests/pipeline.test.yaml` (new)

**Approach:**
1. Write the rules as KTD4 describes, all labeled `notify: email`. Read every threshold from `alerts.pipeline`.
2. Calibrate (R18): run read-only range queries on both clusters' Prometheus over recent nights with traffic. Get the largest per-broker gap during a night when the other brokers flowed, how far apart the brokers' first ingests fall at dusk and their last ingests at dawn, and the observed batch-failure, catalog-skip, publish-failure and record-failure counts. From the PROD database's delivery rows, measure the largest lag between an object's first delivery and a later broker's delivery of it, to set X in KTD4. Set defaults so none of the rules would have fired on those nights. Record the numbers in the values comments.
3. Run the success-criterion replay: compute per-broker ingest gaps from the PROD database's alert rows (July to November 2026) with the chosen W, and confirm Lasair and Pitt-Google would have tripped the broker-silent rule.

**Execution note:** Write the promtool tests first for the restart, never-ingested and dawn cases. Those are where a plausible-looking expression silently returns nothing.

**Patterns to follow:** `prometheusrule-symptom.yaml` structure. Template thresholds through `.Values.alerts`.

**Test scenarios:**
- Covers AE1. ANTARES has fresh last-success values, Lasair's last success is 7h old, and both consumer StatefulSets exist. Broker-silent fires for `broker=lasair` only.
- Covers AE9. The `pittgoogle-consumer` StatefulSet exists with one replica and there is no Pitt-Google last-success series at all, while ANTARES is fresh. Broker-silent fires for `broker=pittgoogle`.
- The Lasair series disappears for an hour, as on a consumer restart, then returns stale while ANTARES is fresh. Broker-silent fires.
- Covers AE2. Every compared broker's last success is 10h old. Neither broker-silent nor the backstop fires.
- Dusk case: after a 14h daytime gap, ANTARES starts at T and Lasair at T+90m. Broker-silent does not fire at any evaluation from T to T+3h.
- Covers AE4. Babamul is silent for 6h while ANTARES flows, and `babamul-consumer` exists. No alert names Babamul.
- Covers AE3. Every broker is silent for 49h. The backstop fires at `severity=warning`.
- A newly created consumer set (StatefulSets 2h old, no ingest series). The backstop does not fire.
- A broker whose StatefulSet has zero replicas, or does not exist, never fires broker-silent.
- Covers AE6. New ingest happens 45-75 minutes ago and there is no completed-batch series at all, as when the worker is down. Batch-stalled fires.
- Dawn case: ingest stops at time T and a batch completes at T+20m. Batch-stalled does not fire at any evaluation from T to T+3h.
- Burst-then-stall: a batch completes at C, one burst of `new` ingest follows at C+1m, and no batch completes after that. Batch-stalled fires once the burst is X old.
- Trickle: one broker keeps sending `new` deliveries of already-seen objects for 40 minutes after the last batch completes, which is within the calibrated X. Batch-stalled does not fire.
- Restart then a single completion: the completed-batch series first appears with value 1 after a worker restart, and that is the night's last batch. Pin whether batch-stalled fires, and adjust the derivation if it does (Risks).
- Ingest continues and completions arrive every 15 minutes. Batch-stalled does not fire.
- One failed batch followed by a completed batch 15 minutes later. The failed-batch alert does not fire at any evaluation.
- One failed batch with no completion for 40 minutes. The failed-batch alert fires after the 30-minute wait.
- Two failed batches in 2h. The failed-batch alert fires.
- SkyMapper skipped once. No alert. Skipped in two batches within 3h: the catalog-skip alert fires with `catalog=skymapper_dr4`.
- The skip counter restarts with a worker, so its first post-restart skip is not counted by `increase()`. Skips in two later batches still fire the alert (Risks).
- Publish failures increase in every 30-minute window for 30 minutes. The publish-failure alert fires as critical. A single isolated failure does not fire it.
- Matches increase for an hour with no successful publishes and no recorded publish failures. Publish-stalled fires as critical. Matches and successful publishes both increasing does not fire it.

**Verification:** Every scenario passes in `promtool`. The calibration numbers and the replay result are recorded in the MR description.

### U4. Shared email route

**Goal:** Replace !36's backup-only route with the one shared email route.

**Requirements:** R1-R7. KTD1, KTD2, KTD3.

**Dependencies:** U2 (labels exist).

**Files:**
- `apps/monitoring/templates/alertmanagerconfig-email.yaml` (new; replaces `alertmanagerconfig-backup.yaml`, which is deleted)
- `apps/monitoring/templates/sealedsecret-dev.yaml`, `apps/monitoring/templates/sealedsecret-prod.yaml` (gate the `alertmanager-smtp` block on `alertEmail.enabled`)
- `apps/monitoring/values.yaml` (top-level `alertEmail` block with the allow-list; remove `backupAlerts.email`)
- `ci/alert-rule-tests/` or a render check in `ci/test_alert_rules.sh` (see the scenarios below)

**Approach:**
1. Render the route only when `alertEmail.enabled`. Use `required` for `to`, `from` and `smarthost`, as !36 does.
2. Child routes: `notify=email`, and `alertname=~` the KTD3 list. Each splits by severity into the 4h and 12h repeat intervals.
3. Set the subject header from `.Values.environment`, upper-cased, followed by the alert name and firing count.

**Patterns to follow:** !36's `alertmanagerconfig-backup.yaml` and its `required` guards.

**Test scenarios:**
- Rendering with `alertEmail.enabled=false` produces no AlertmanagerConfig and no `alertmanager-smtp` SealedSecret.
- Rendering with `alertEmail.enabled=true` and an empty `to` fails with the `required` message.
- With the DEV values enabled, the rendered route carries the subject prefix `[DEV]`, the matchers `notify=email` and the allow-list regex, and repeat intervals of 4h for critical and 12h for warning.
- The rendered route's top-level receiver and both intermediate routes use the no-op receiver, and `ops-email` appears only on the severity leaf routes (KTD2).
- The rendered allow-list regex contains exactly the KTD3 alert names, and not `KubeJobFailed`.

**Verification:** Both environment renders succeed, and the render assertions hold in `ci/test_alert_rules.sh`.

### U5. Enable and prove email on DEV

**Goal:** Turn email on for DEV and prove delivery end to end.

**Requirements:** R1, R2, R3, R19. KTD6, KTD7.

**Dependencies:** U4. Gated on the maintainer supplying the list address, the From address and the credential file (Outstanding Questions).

**Files:**
- `apps/monitoring/values-dev.yaml` (`alertEmail.enabled: true`, `to`, `from`, `smarthost: email-smtp.us-west-2.amazonaws.com:587`, `authUsername`)
- `apps/monitoring/templates/sealedsecret-dev.yaml` (sealed `alertmanager-smtp` password)

**Approach:**
1. Seal the password for DEV per KTD6, without displaying it. Commit only the ciphertext.
2. After MR1 merges and ArgoCD syncs, run read-only checks:
   - the AlertmanagerConfig is reconciled;
   - `amtool config routes test` against the live config: `CPUThrottlingHigh` and `Watchdog` route to the no-op receiver (covers AE7). `KubePersistentVolumeFillingUp` with `severity=warning` and a backup alert labeled `notify=email` and `component=backup` both route to `ops-email` (covers AE8);
   - Alertmanager logs show no SMTP errors.
3. Send the test alert (KTD7). Confirm with the maintainer that the email and its resolved notice arrived with `[DEV]` in the subject.
4. Watch the list for several nights with Rubin traffic. Every email must be a real problem.

**Test scenarios:**
- Test expectation: none -- this is config and a live smoke check. Proof is the received test email and resolved notice, plus the quiet proving nights.

**Verification:** The test email and resolved notice were received, Alertmanager logged no notification errors, and the proving nights passed with no false emails.

### U8. Documentation

**Goal:** Keep the repo's docs true after email goes live.

**Requirements:** R6 (docs side).

**Dependencies:** U4.

**Files:**
- `README.md` (replace the "Nothing pages anyone" paragraph near line 147)
- `apps/monitoring/values-prod.yaml` (top comment that says the PROD overlay is not an alerting buildout)
- `docs/disaster-recovery-runbook.md`, `docs/secret-inventory.md`, `docs/dev-bootstrap-steps.md`, `docs/prod-bootstrap-steps.md` (from !36: point the `alertmanager-smtp` and `backupAlerts.email` references at `alertEmail`)

**Approach:** Describe the shared route, how a new rule opts in (`notify: email`), the allow-list, how to silence the backstop during a Rubin shutdown, and how to re-seal the credential for a new cluster.

**Test scenarios:**
- Test expectation: none -- documentation only.

**Verification:** A search for `backupAlerts.email` and for "Nothing pages anyone" finds no stale reference.

### MR2: PROD enablement

Waits on: MR1, which must be merged, deployed to DEV and run there for several nights (needed before this group merges, per R19); and U6, which must be done before merge.

This is a separate MR because PROD may only be enabled after the DEV change has run for a set time (R19).

### U6. Open node-exporter scrapes on PROD

**Goal:** Let Prometheus scrape node-exporter on every PROD node.

**Requirements:** R9.

**Dependencies:** None. It can be done at any time, and it is needed before U7 merges.

**Files:** None. This is a manual OpenStack change by the maintainer.

**Approach:**
1. Claude confirms the cause read-only: a request from the Prometheus pod to a node's `:9100` times out, and `up{job="node-exporter"}` is 0 on every node.
2. Claude supplies copy-paste `openstack` commands. They find the PROD nodes' security group and add an ingress rule for TCP 9100 whose remote is that same security group.
3. The maintainer runs them.

**Test scenarios:**
- Test expectation: none -- infrastructure change. Proof is the live check below.

**Verification:** `up{job="node-exporter"}` is 1 for all four PROD nodes, `TargetDown` has cleared, and node filesystem metrics exist for every PROD node.

### U7. Enable and prove email on PROD

**Goal:** Turn email on for PROD and prove delivery.

**Requirements:** R1, R2, R3, R20. KTD6, KTD7, KTD8.

**Dependencies:** U5, U6.

**Files:**
- `apps/monitoring/values-prod.yaml` (`alertEmail` block, as on DEV)
- `apps/monitoring/templates/sealedsecret-prod.yaml` (password sealed for the PROD controller)

**Approach:**
1. Seal the password for PROD per KTD6 and open MR2. After the PROD test alert is delivered, the maintainer deletes the password file.
2. After it merges, the maintainer runs the PROD promotion per `docs/prod-promotion-runbook.md`, including the `kubectl apply` of the four `*-prod.yaml` Applications.
3. Claude repeats U5's read-only checks and sends the test alert on PROD.

**Test scenarios:**
- Test expectation: none -- config and a live smoke check, the same as U5.

**Verification:** The test email and its resolved notice arrive tagged `[PROD]`. No emailed alert is firing on PROD except real ones. The first-week success criterion is then tracked.

---

## Verification Contract

| Check | Command or method | Applies to |
|---|---|---|
| Rule syntax and behavior | `bash ci/test_alert_rules.sh` in the gitops repo (runs `helm template` plus `promtool` in `prom/prometheus`) | U1-U4 |
| Chart renders for both environments | `helm template apps/monitoring -f apps/monitoring/values.yaml -f apps/monitoring/values-dev.yaml` and the same with `values-prod.yaml` | U4, U5, U7 |
| Existing env-contract guard still passes | The `env-contract` job in `.gitlab-ci.yml`, run locally per its script | MR1 |
| Live route and delivery | Read-only `kubectl` against the cluster's Alertmanager (`amtool config routes`, logs), then the KTD7 test alert | U5, U7 |
| PROD scrape coverage | Prometheus query `up{job="node-exporter"}` on PROD | U6 |

Bot MR pipelines currently do not run, so the MR descriptions must report the local results and say that CI did not run.

---

## Definition of Done

- Every U1-U4 test scenario passes in `promtool`, and both environment renders succeed.
- MR1 and MR2 were opened on `ncsa-caps-rse/crossmatch-service-k8s-gitops` and cited as `group/project!N`. Each description lists the steps under `argocd-apps/` that need `kubectl apply`. The maintainer merged both, and the PROD promotion was applied. Until then, report each as merge pending.
- On DEV, and later on PROD, the test alert and its resolved notice were received with the right environment tag.
- PROD node-exporter is up on every node.
- No plaintext credential appears in any commit, MR description, or chat message.
- No leftover experimental rules, files or values from abandoned attempts remain in the diff.
