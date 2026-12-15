---
title: Alertmanager and Prometheus Web Access Behind CILogon - Plan
type: feat
date: 2026-12-04
topic: alertmanager-prometheus-web-access
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Alertmanager and Prometheus Web Access Behind CILogon - Plan

## Goal Capsule

- **Objective:** Someone on the CILogon roster who gets an alert email from DEV or PROD can click its "View In Alertmanager" button or an alert's "Source" link, sign in with CILogon, and land on that alert or the Prometheus graph behind it. They can then create or expire a silence in the browser, with no `kubectl` port-forward or `amtool`.
- **Means:** Alertmanager and Prometheus each get their own host on both clusters, behind the existing CILogon gate that protects Grafana, and each is told its public address (KTD1-KTD4).
- **Target repo:** `crossmatch-service-k8s-gitops` (sibling checkout `../crossmatch-service-k8s-gitops`). All file paths in the Planning Contract and Implementation Units are relative to it. The app repo is unchanged. DNS lives in the scimma.org Terraform, outside both.
- **Product authority:** This Product Contract wins on behavior; the Planning Contract's KTDs win on mechanism; a unit overrides neither.
- **Execution profile:** One merge request on `ncsa-caps-rse/crossmatch-service-k8s-gitops` from a `bot` branch, per the project's machine-account workflow. Nothing under `argocd-apps/` changes. After merge, DEV syncs from `main`; PROD follows the standard `prod-*` tag promotion.
- **Stop conditions:** Stop and report if rendering shows a change to any Grafana object beyond comments, if Alertmanager's chart key for storage is not `alertmanagerSpec.storage` in 87.5.1, or if any unit would need an `argocd-apps/` or oauth2-proxy change.
- **Who finishes:** Claude builds, tests, pushes the branch to `bot` and opens the MR. The maintainer adds the four DNS records in Terraform, approves the per-cluster CoreDNS rewrites (Operational Notes), merges, and runs the PROD promotion.
- **Open blockers:** None for implementation. Merging waits on the DNS records and CoreDNS rewrites (Open Questions).

---

## Product Contract

### Summary

Alertmanager and Prometheus each get a public host on DEV and PROD: `alertmanager.` and `prometheus.` under `crossmatch-dev.scimma.org` and `crossmatch.scimma.org`. Both sit behind the same CILogon gate and roster as Grafana, and the links in alert emails point at them. Anyone the gate admits can view alerts, follow "Source" links into Prometheus graphs, and create and expire silences, which now survive an Alertmanager restart.

### Problem Frame

Alert email went live on DEV and PROD on 2026-12-04. Each email's "View In Alertmanager" button and per-alert "Source" links point at in-cluster service addresses (for example `http://monitoring-kube-prometheus-alertmanager.monitoring:9093/...`). The chart fills those in because no external URL is set, so the links open nothing from outside the cluster.

That leaves the reader of an alert with a terminal: a `kubectl port-forward` to see the alert or its graph, or `amtool` inside the Alertmanager pod to silence it. The first real alerts showed the cost. `TargetDown` needed Prometheus target data to diagnose, and `AllBrokersSilent` is the kind of alert the gitops README says to silence for a Rubin shutdown, which today means a pod `exec`.

Both UIs were kept port-forward only by an earlier decision (monitoring-spine R15, the gitops README's Health section), made before there was a per-user CILogon gate. That gate now protects Grafana and Flower with a roster of CILogon identities.

### Key Decisions

- **Separate hosts for each UI, behind the Grafana gate.** It repeats an existing, proven pattern, keeps both UIs at their stock root paths, and needs no new CILogon callback URI. Governs R1, R2, R4, R5. (session-settled: user-directed — chosen over path prefixes on the Grafana host and over Grafana as the front end: prefixes add configuration that breaks quietly, and Grafana's Viewer role cannot silence.)
- **The Grafana roster decides access; no separate list.** Governs R2, R3. (session-settled: user-directed — chosen over maintainer-only and over everyone on the ops list: one roster, nothing new to maintain.)
- **Anyone admitted may create and expire silences.** Viewing and silencing share one gate. Governs R7. (session-settled: user-directed — chosen over a narrower gate on silencing: simplest, and each silence records a comment and timestamps.)
- **Silences persist across Alertmanager restarts.** A silence lost to a pod restart would resume emails to the whole list. Governs R8. (session-settled: user-directed — chosen over keeping the emptyDir and re-creating silences by hand.)
- **Both clusters.** DEV and PROD both email the list, so both links must work. Governs R1. (session-settled: user-approved — proposed in the scoping synthesis and confirmed.)
- **A silence's author is the name typed into the form, not the CILogon identity.** Accepted as enough of a record for a short roster. (session-settled: user-approved — raised in the scoping synthesis and confirmed.)
- **Admitted users may run any Prometheus query.** Accepted for a short roster. (session-settled: user-approved — raised in the scoping synthesis and confirmed.)

### Requirements

**Access**

- R1. Alertmanager and Prometheus are each reachable over HTTPS at their own host on both clusters: `alertmanager.crossmatch-dev.scimma.org`, `prometheus.crossmatch-dev.scimma.org`, `alertmanager.crossmatch.scimma.org` and `prometheus.crossmatch.scimma.org`.
- R2. Every request to those hosts passes the same CILogon gate and roster that protect Grafana, and a signed-in session on one gated host carries to the others.
- R3. A visitor who is not on the roster, or not signed in and declining to sign in, never reaches either UI.

**Links in alert email**

- R4. The "View In Alertmanager" button in alert emails opens that cluster's public Alertmanager host, on the alert list for the email's receiver.
- R5. Each alert's "Source" link in alert emails opens that cluster's public Prometheus host on the graph of the expression that fired.
- R6. Links inside the Alertmanager UI that lead to Prometheus open the public Prometheus host.

**Silences**

- R7. An admitted user can create, extend and expire silences from the Alertmanager UI.
- R8. Silences and Alertmanager's notification state survive an Alertmanager pod restart or reschedule on both clusters.

**Operations**

- R9. Grafana, Flower and the existing alert email keep working unchanged, apart from the links R4-R6 fix.
- R10. The gitops README's Health section and both cluster bootstrap guides describe the two new hosts: where they are, that they are CILogon-gated, and the per-host DNS and CoreDNS steps a rebuild needs. The port-forward and `amtool`-in-the-pod instructions become fallbacks, not the primary path.

### Acceptance Examples

- AE1. **Covers R2, R4.** **Given** a roster member with no CILogon session, **when** they click "View In Alertmanager" in a `[PROD]` email, **then** they sign in with CILogon and land on PROD's Alertmanager alert list filtered to the email receiver.
- AE2. **Covers R5.** **Given** a signed-in roster member reading a `[DEV] TargetDown` email, **when** they click the alert's "Source" link, **then** DEV's Prometheus shows the graph of the `TargetDown` expression.
- AE3. **Covers R3.** **Given** someone who signs in with CILogon but is not on the roster, **when** they open either host, **then** they are denied and see neither UI.
- AE4. **Covers R7, R8.** **Given** a silence created in the browser on PROD for `AllBrokersSilent`, **when** the Alertmanager pod is deleted and comes back, **then** the silence is still active and the alert does not email the list.

### Scope Boundaries

- Emails already sent keep their old internal links; only emails sent after the change carry working ones.
- Not in this work: a "silence this alert" link in the email body, runbook or Grafana links on individual alerts, a custom email template, and a dead-man's switch for Prometheus, Alertmanager or SES.
- No change to who is on the roster, no per-surface roles, and no identity-bound silence authorship (see Key Decisions).
- Grafana's own exposure, data sources and dashboards are unchanged.

### Dependencies / Assumptions

- The maintainer adds the four DNS names in the scimma.org Terraform, pointing at each cluster's ingress (PROD 149.165.147.60, DEV 149.165.169.255), the same way as the existing `grafana.` and `auth.` names.
- Each new host needs a manual CoreDNS split-horizon rewrite on its cluster before cert-manager can issue its certificate; that step stays outside gitops, as it is for the existing hosts.
- oauth2-proxy's cookie and allowed-redirect domains already cover every subdomain of `crossmatch-dev.scimma.org` and `crossmatch.scimma.org`, so the CILogon client needs no new callback URI.
- The monitoring chart's ingress and gate middlewares are written for Grafana alone today, so the work changes templates as well as values.
- PROD changes reach the cluster only through the standard promotion (new `prod-*` tag, the four `argocd-apps/*-prod.yaml` bumps, `kubectl apply`).

### Sources / Research

- Brainstorm grounding dossier: `docs/grounding/alertmanager-ui.md` — quotes for the Grafana gate, oauth2-proxy domains and roster, chart defaults, README text and DNS/CoreDNS steps.
- Gitops: `apps/monitoring/templates/ingress.yaml` and `middleware-oauth.yaml` (the Grafana gate to copy); `apps/oauth2-proxy/values-{dev,prod}.yaml` (cookie and whitelist domains, single callback); `apps/monitoring/templates/alertmanagerconfig-email.yaml` (only the Subject header is overridden, so the default body's links follow the external URLs); `README.md` Health section; `docs/prod-bootstrap-steps.md` and `docs/dev-bootstrap-steps.md` (DNS and CoreDNS per host).
- Vendored kube-prometheus-stack 87.5.1: with no external URL set, the chart fills in the in-cluster service address for both Alertmanager and Prometheus, which is what the email links show today.
- Earlier decision being reversed: `docs/brainstorms/2026-06-30-monitoring-spine-requirements.md` R15 (UIs port-forward only).
- Related plan: `docs/plans/2026-11-24-0838-feat-alert-email-and-pipeline-alerts-plan.md` (alert email, completed 2026-12-04).
- Planning research (machine-local, best effort): `/tmp/compound-engineering-1000/ce-plan-research/fa080fd2/repo-research.md` (service names, chart externalUrl logic, CI hooks, doc line numbers) and `learnings.md` (CoreDNS and ArgoCD learnings).

**Product Contract preservation:** restructured, no scope change: the Outstanding Questions deferred to planning are resolved in place by KTD2 (middlewares), KTD5 (volume size), Planning Contract Assumptions (R6 link) and Operational Notes (rollout order), and the section is removed.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **One Ingress per new host, added to the monitoring chart's ingress template.** Each has its own TLS secret and cert-manager annotation, and backends go straight to the chart's `monitoring-kube-prometheus-alertmanager` (port 9093) and `monitoring-kube-prometheus-prometheus` (port 9090) Services, never their reloader ports. It implements the separate-hosts Key Decision. This follows the one-Ingress-per-surface shape in `apps/crossmatch-service/templates/ingress.yaml`; the vendored chart's own `alertmanager.ingress` and `prometheus.ingress` stay disabled, as Grafana's does. Governs R1.
- KTD2. **New `alertmanager-oauth` and `prometheus-oauth` chains reuse the existing `grafana-oauth-errors` and `grafana-forwardauth` middlewares.** The live Grafana objects are untouched. Precedent: `crossmatch-api-oauth` in `apps/crossmatch-service/templates/middleware-oauth.yaml` reuses Flower's sub-middlewares. Renaming the sub-middlewares to neutral names was rejected because it churns the live Grafana path for a naming gain. Governs R2, R3.
- KTD3. **Hosts are new sibling values keys, `ingress.alertmanagerHost` and `ingress.prometheusHost`, set per environment; each Ingress renders only when its host is set.** Renaming `ingress.host` into a map was rejected: it touches Grafana in both overlays for no behavior gain.
- KTD4. **External URLs are set explicitly in each overlay as `https://<host>` through `kube-prometheus-stack.alertmanager.alertmanagerSpec.externalUrl` and `kube-prometheus-stack.prometheus.prometheusSpec.externalUrl`; `routePrefix` stays `/`.** The subchart cannot read the parent's `ingress` values, so each host appears twice per overlay, and a CI check (KTD6) fails on any mismatch. With `routePrefix` unchanged, Grafana's data sources and Prometheus's alerting endpoint keep their in-cluster URLs. The email template needs no edit: its links follow these URLs. Governs R4, R5, R6.
- KTD5. **Alertmanager storage uses `alertmanagerSpec.storage` with a 1Gi `cinder` volume claim in base `values.yaml`.** It copies the pinned-`cinder` pattern of Prometheus's `storageSpec` (the clusters have two default storage classes). The first sync recreates the Alertmanager StatefulSet once, a brief restart that drops silences held in the current emptyDir; at write time there are none. Implements the persistence Key Decision; Governs R8.
- KTD6. **Render assertions live in a new `ui-access` subcommand of `ci/alert_render.py`, called from `ci/test_alert_rules.sh` on the per-environment render it already makes.** It checks hosts, backends, gate annotation, TLS, externalUrl/host agreement and Alertmanager storage, so the existing `alert-rules` CI job covers it with no new job or dependency.
- KTD7. **Silencing needs no extra configuration.** Alertmanager's UI and API accept silences from anyone who reaches it, and the gate is the only access control. The session cookie is `SameSite=Lax`, so cross-site POSTs to the silences API carry no session. Implements the silencing Key Decision; Governs R7.

### Assumptions

- Prometheus's `--web.external-url` drives each alert's `GeneratorURL`, so the "Source" link follows KTD4 without further configuration (R5). Verified on DEV after merge (U5).
- Alertmanager's UI builds its Prometheus links from the alert's `GeneratorURL`, so R6 needs nothing beyond KTD4. U5 checks this; a link that still shows the in-cluster address means R6 is unmet.
- A browser session that expires while the Alertmanager UI is open gets failed background requests rather than a login redirect; reloading the page signs in again. Accepted: the roster is small and the fix lives in oauth2-proxy, not here.

### Open Questions

**Gates on merging (maintainer)**

- The four DNS records exist in the scimma.org Terraform, and each cluster's `coredns-custom` ConfigMap carries the two new rewrites: two lines added to DEV's existing key, and `alertmanager.override` and `prometheus.override` keys added on PROD (Operational Notes). Merging first is not harmful, but certificate issuance then stalls for about an hour before retrying.

---

## Implementation Units

### U1. Gated Ingresses for Alertmanager and Prometheus

- **Goal:** Each cluster serves Alertmanager and Prometheus at their own HTTPS hosts behind the CILogon gate.
- **Requirements:** R1, R2, R3, R9 (KTD1, KTD2, KTD3).
- **Dependencies:** none.
- **Files:**
  - `apps/monitoring/templates/ingress.yaml`
  - `apps/monitoring/templates/middleware-oauth.yaml`
  - `apps/monitoring/values.yaml`, `apps/monitoring/values-dev.yaml`, `apps/monitoring/values-prod.yaml`
  - `ci/alert_render.py`, `ci/test_alert_rules.sh` (test seam: catches wrong hosts, backends, missing gate or TLS in the rendered chart; misses live DNS, certificates and the oauth2-proxy round trip, which U5 checks)
- **Approach:**
  1. Add the two Ingress documents after Grafana's, each guarded by `ingress.enabled`, its host key and `oauth2.enabled`, with the cert-manager annotation, the `<namespace>-<ui>-oauth@kubernetescrd` middleware annotation and its own TLS secret. Turning the gate off removes these hosts rather than exposing write-capable UIs (R3).
  2. Add the two chains to `middleware-oauth.yaml`, each listing `grafana-oauth-errors` then `grafana-forwardauth`.
  3. Add `alertmanagerHost` and `prometheusHost` (unset) to base `ingress` values with a comment, and set them in each overlay: `alertmanager.crossmatch-dev.scimma.org` / `prometheus.crossmatch-dev.scimma.org` on DEV, `alertmanager.crossmatch.scimma.org` / `prometheus.crossmatch.scimma.org` on PROD.
  4. Add the `ui-access` subcommand (KTD6) with the checks below and call it per environment in `test_alert_rules.sh`.
- **Patterns to follow:** `apps/crossmatch-service/templates/ingress.yaml` (several Ingresses in one template) and `apps/crossmatch-service/templates/middleware-oauth.yaml` (`crossmatch-api-oauth` chain reuse); `email-route` subcommand style in `ci/alert_render.py`.
- **Test scenarios:**
  - DEV and PROD renders each contain Ingresses for Grafana, Alertmanager and Prometheus with the expected host for that environment.
  - The Alertmanager Ingress backend is `monitoring-kube-prometheus-alertmanager` port 9093 and the Prometheus one is `monitoring-kube-prometheus-prometheus` port 9090.
  - Both new Ingresses carry the cert-manager issuer annotation and the router middleware annotation naming their own chain, and each chain lists the errors middleware before the forward-auth middleware.
  - Each new Ingress has a TLS entry whose host matches its rule host and whose secret is not `grafana-tls`.
  - Covers AE3. Rendering with `oauth2.enabled=false` drops Grafana's middleware annotation and renders no Alertmanager or Prometheus Ingress.
  - The Grafana Ingress and its three middlewares render byte-identical to `main`.
- **Verification:** `ci/test_alert_rules.sh` passes for DEV and PROD, and a render diff against `main` shows only the new Ingresses, the two new chains and comment changes.

### U2. Public external URLs

- **Goal:** Alertmanager and Prometheus advertise their public hosts, so links in alert emails and between the UIs open the public pages.
- **Requirements:** R4, R5, R6 (KTD4); AE1, AE2.
- **Dependencies:** U1 (host values and the `ui-access` check).
- **Files:**
  - `apps/monitoring/values-dev.yaml`, `apps/monitoring/values-prod.yaml`
  - `ci/alert_render.py`
- **Approach:**
  1. Set `alertmanagerSpec.externalUrl` and `prometheusSpec.externalUrl` under `kube-prometheus-stack` in each overlay to `https://` plus the matching host, with a comment pointing at the ingress host key it must equal.
  2. Extend `ui-access` to compare the rendered Alertmanager and Prometheus custom resources' `externalUrl` with the matching Ingress host.
- **Patterns to follow:** existing `kube-prometheus-stack.prometheus.prometheusSpec` overrides in the overlays.
- **Test scenarios:**
  - Covers AE1. The rendered Alertmanager resource's `externalUrl` is `https://alertmanager.<domain>` for each environment.
  - Covers AE2. The rendered Prometheus resource's `externalUrl` is `https://prometheus.<domain>` for each environment.
  - A render with one overlay's externalUrl host changed so it no longer matches its Ingress host fails `ui-access` (negative case, run once by `--set`, as the script already does for other guards).
  - `routePrefix` is `/` for both, and the rendered Grafana data sources still point at the in-cluster Services.
- **Verification:** `ui-access` passes for both environments and the negative case fails as expected.

### U3. Persistent Alertmanager storage

- **Goal:** Silences and notification state survive Alertmanager restarts on both clusters.
- **Requirements:** R7, R8 (KTD5, KTD7); AE4.
- **Dependencies:** U1 (the `ui-access` subcommand this unit extends).
- **Files:**
  - `apps/monitoring/values.yaml`
  - `ci/alert_render.py`
- **Approach:**
  1. Add `storage.volumeClaimTemplate` (storage class `cinder`, `ReadWriteOnce`, 1Gi) under `kube-prometheus-stack.alertmanager.alertmanagerSpec`.
  2. Rewrite the stale "No PVC: silences need not survive a restart" comment to say why the volume exists (R8).
  3. Extend `ui-access` to check the rendered Alertmanager resource carries the claim with storage class `cinder`.
- **Patterns to follow:** `prometheusSpec.storageSpec` in `apps/monitoring/values.yaml` (pinned `cinder` comment).
- **Test scenarios:**
  - DEV and PROD renders each give the Alertmanager resource a volume claim template of 1Gi on `cinder`.
  - Covers AE4. Deferred to U5: a silence survives deletion of the Alertmanager pod on DEV.
- **Verification:** `ui-access` passes; the rendered Alertmanager resource differs from `main` only by `storage` and `externalUrl`.

### U4. Operator documentation

- **Goal:** The gitops docs describe the new hosts as the primary way to view alerts, graphs and silences, and list every per-host step a cluster rebuild needs.
- **Requirements:** R10.
- **Dependencies:** U1, U2, U3.
- **Files:**
  - `README.md`
  - `docs/dev-bootstrap-steps.md`, `docs/prod-bootstrap-steps.md`
  - `apps/monitoring/values.yaml` (stale ingress comments)
- **Approach:**
  1. README: add the hosts to the Environments table and Exposed surfaces list; rewrite the Health section's "no Ingress" paragraph, the `AllBrokersSilent` silence instruction (UI first, `amtool` as fallback, silences now persist), and the port-forward block (fallback only); generalize the Access row and the roster remark in "Ending a temporary handoff" (anyone admitted can silence; the author field is free text); rewrite the "Keeping this file true" trigger this change fires.
  2. Bootstrap docs: add the two hosts to the DNS lists and to the CoreDNS rewrite step (DEV's single key gains two lines; PROD gains `alertmanager.override` and `prometheus.override`), and extend PROD's verification loop.
  3. Fix the stale comments in `apps/monitoring/values.yaml` about the retired IPAllowList and the two-phase allowlist cutover.
- **Test expectation:** none -- documentation and comments only.
- **Verification:** No doc still says Prometheus or Alertmanager is port-forward only, and each bootstrap doc lists five hosts in its DNS and CoreDNS steps.

### U5. Post-merge verification on DEV, then PROD

- **Goal:** Prove the acceptance examples on the live clusters after merge and promotion.
- **Requirements:** AE1-AE4; R1-R9.
- **Dependencies:** U1-U4 merged; DNS and CoreDNS gates met; for PROD, the promotion applied.
- **Files:** none.
- **Approach:**
  1. Read-only: certificates for the new hosts are `Ready`, the `monitoring` Application's `operationState.phase` is `Succeeded`, the Alertmanager PVC is `Bound`, and an unauthenticated request to each host redirects to `auth.<domain>`.
  2. With the maintainer's OK for the cluster write: send a synthetic `EmailDeliveryTest`. From a browser with no CILogon session, click "View In Alertmanager", sign in, and record where it lands (AE1; see Deferred / Open Questions on the receiver filter). Then click the alert's "Source" link and confirm Prometheus opens with no second sign-in (AE2, R2).
  3. From the Alertmanager UI, open a link that leads to Prometheus and confirm it uses the public Prometheus host (R6).
  4. Sign in with a CILogon identity that is not on the roster and confirm both hosts deny it (AE3). If no such identity is available, say so in the report instead of listing AE3 as observed.
  5. With the maintainer's OK: create a silence in the browser matching a synthetic test alert, delete the Alertmanager pod, confirm the silence is still listed after it restarts, then send the matching synthetic alert and confirm Alertmanager's email notification count does not increase (AE4).
- **Test expectation:** none in-repo -- this unit is the live acceptance check the render tests cannot make.
- **Verification:** AE1-AE4 observed on DEV, then on PROD after promotion.

---

## Verification Contract

- `bash ci/test_alert_rules.sh` passes locally (it renders DEV and PROD, runs `promtool` via the binary or its container fallback, and now `ui-access`).
- The MR's fork pipeline passes both jobs, `env-contract` and `alert-rules`; per the project rules, a pipeline that did not run counts as red.
- A `helm template` diff of `apps/monitoring` for each environment against `main` shows only: two Ingresses, two Middleware chains, `externalUrl` and `storage` on the Alertmanager and Prometheus resources, and comment changes.
- After merge: U5's checks on DEV, then on PROD after promotion.

---

## Definition of Done

- U1-U4 are merged in one MR with CI green, and the render diff matches the Verification Contract.
- No Grafana, oauth2-proxy or `argocd-apps/` object changes.
- No abandoned-attempt code or commented-out experiments remain in the diff.
- The MR description lists the maintainer's DNS records and CoreDNS keys (Operational Notes) and the PROD promotion as pending steps.
- U5 is reported as done or still pending after merge; the merge itself is the maintainer's.

---

## Operational Notes

- **DNS (maintainer, Terraform):** `alertmanager.crossmatch.scimma.org` and `prometheus.crossmatch.scimma.org` as CNAMEs to `crossmatch.scimma.org` (A 149.165.147.60), matching `grafana.`; `alertmanager.crossmatch-dev.scimma.org` and `prometheus.crossmatch-dev.scimma.org` pointing at 149.165.169.255, matching DEV's existing names.
- **CoreDNS (cluster write, maintainer's OK each time):** add the two rewrite lines to each cluster's existing `coredns-custom` ConfigMap by adding keys or lines alongside the current ones, never by recreating the ConfigMap from only the new hosts, which would break the existing hosts' certificate renewals. Then restart CoreDNS. Exact commands go in the MR description.
- **ArgoCD:** check `operationState.phase` of the `monitoring` Application, not only Synced/Healthy; an Ingress stuck `Progressing` blocks later syncs of that app.
- **PROD:** reaches the cluster only through a new `prod-*` tag and the four `argocd-apps/*-prod.yaml` bumps, after DEV is verified.


---

## Deferred / Open Questions

These entries are review items left for the author. They do not block implementation.

### From 2026-12-04 review

- **A signed-out click on "View In Alertmanager" probably loses the receiver filter** — Product Contract, Acceptance Examples, AE1 (P2, feasibility, confidence 75)

  A roster member who is not yet signed in will likely land on Alertmanager's full alert list instead of the list filtered to the email's receiver, so AE1 as written would fail its live check. The filter rides in the part of the link after `#`, which browsers never send to the server, so the sign-in redirect cannot carry it back through CILogon's interactive login pages. A user already signed in keeps it. The Prometheus "Source" link is unaffected because its query sits in the normal part of the URL. Deciding means either rewording AE1 (signed-out clicks land on the alert list after sign-in; signed-in clicks land on the filtered list) or asking for a mechanism that preserves the filter, which would be new scope.
