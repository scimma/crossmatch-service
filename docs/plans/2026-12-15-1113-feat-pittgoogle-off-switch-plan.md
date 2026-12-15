---
title: Pitt-Google Off Switch - Plan
type: feat
date: 2026-12-15
topic: pittgoogle-off-switch
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Pitt-Google Off Switch - Plan

## Goal Capsule

- **Objective:** SCiMMA stops paying Google for the Pitt-Google Pub/Sub feed on DEV and PROD. Pitt-Google remains a broker that a configuration change can turn back on, and the alerts it already delivered stay visible to users.
- **Means:** a single `PITTGOOGLE_ENABLED` switch modeled on `BABAMUL_ENABLED`, set off on both clusters, followed by deleting both GCP subscriptions.
- **Product authority:** the maintainer, through the dialogue of 2026-12-15. Authority order: Product Contract, then Planning Contract KTDs, then unit Approach text.
- **Open blockers:** none.
- **Execution profile:** one PR in this repo (crossmatch-service) for U1-U5. The gitops chart, overlays and env-contract checker changes, the image bump and the GCP subscription deletions are maintainer follow-ups that U5's runbook spells out (KTD6); they are not executed here.
- **Who finishes:** the agent implements, reviews and opens the PR on `scimma/crossmatch-service` from the `bot` remote; the maintainer merges, tags, and carries out the runbook.
- **Stop conditions:** stop and report if keeping history visible (R4, R5) would need a schema change or a data migration, or if a settled Key Decision proves unworkable.

---

## Product Contract

Product Contract preservation: unchanged, except that Outstanding Questions now records the two planning-deferred questions as resolved.

### Summary

A single switch turns Pitt-Google on or off for a cluster. When it is off, the consumer is not deployed and the service stops presenting Pitt-Google as a current broker. Deliveries already made by a disabled broker, whether Pitt-Google or Babamul, stay visible in summaries and lookups. Both clusters are switched off, and then both Pub/Sub subscriptions in our GCP project are deleted.

### Problem Frame

Rubin's alert rate keeps rising, and the Pitt-Google broker delivers alerts through Google Cloud Pub/Sub subscriptions that live in SCiMMA's own GCP project. Their cost has become prohibitive. The chart can already leave out the Pitt-Google consumer, but doing so has two gaps. The service would still list Pitt-Google as a current broker on the web page, in reliability-cut provenance, in `/api/summary`, and in the chat connector. The subscriptions would also stay in place, so dropping the pod alone may not stop the charges. Babamul has a whole-service switch, but it hides the broker's history too, and the maintainer does not want that for either broker.

### Key Decisions

- **One switch per broker, following the Babamul pattern, rather than only a gitops consumer toggle.** Public pages and the API should not present a broker the service no longer reads as a current broker. Governs R1, R2, R3. (session-settled: user-directed, chosen over consumer-only: the service would keep advertising a broker it does not read)
- **The switch controls whether a broker is current. It never hides that broker's history, and this applies to Babamul as well.** Months of PROD Pitt-Google deliveries must not drop out of summary counts. Governs R4, R5, R6. (session-settled: user-directed, chosen over strict Babamul-style hiding: past arrivals would silently disappear from counts)
- **Turning the broker off includes deleting both GCP subscriptions, not just removing the pod.** Nothing left in our project can accrue Pub/Sub charges, and the consumer recreates its subscription when it next starts. Governs R9, R10. (session-settled: user-approved, chosen over keeping the subscriptions and checking the cost first: deletion is cheap to reverse)
- **`PITTGOOGLE_ENABLED` defaults to off, as `BABAMUL_ENABLED` does.** A deployment that never sets the switch cannot start paying by accident. Governs R1. (session-settled: user-approved, chosen over default on: confirmed with the synthesis)
- **The web broker list shows only enabled brokers.** It describes current configuration, so there is no "formerly used" row. Governs R2. (session-settled: user-approved, confirmed with the synthesis)

### Requirements

**The switch**

- R1. A `PITTGOOGLE_ENABLED` setting, off by default, is the one control for Pitt-Google on a cluster. As with Babamul, the chart's Pitt-Google consumer `enabled` value is the single source: it renders the consumer and sets `PITTGOOGLE_ENABLED` for every workload, so the two cannot disagree and all pods agree.
- R2. When Pitt-Google is disabled, it is absent wherever the service names its current brokers: the web broker list, the reliability cuts in service provenance, the chat connector's text about which brokers serve light curves, and any reference text derived from these.
- R3. When Pitt-Google is disabled, its consumer StatefulSet is not rendered at all. Scaling it to zero replicas is not enough, because `BrokerConsumerDown` fires on a consumer StatefulSet that exists with no ready pods.

**History stays visible (Pitt-Google and Babamul)**

- R4. `/api/summary` and the chat summary tool report per-broker object counts for every enabled broker, plus every disabled broker that delivered in the requested window.
- R5. A `broker=` filter is accepted for any broker the service supports, enabled or not, and returns that broker's past deliveries.
- R6. Per-object lookups (API and chat) keep reporting every broker that delivered the object, including disabled brokers. This is today's behavior and must not regress.
- R7. Babamul follows R4 and R5 in the same way. Its current behavior, where disabling Babamul hides its history, goes away.

**Deployment and the off state**

- R8. The gitops overlays for DEV and PROD both set Pitt-Google off. Re-enabling it on a cluster takes only a configuration change, with no new code and no secret work, because the `gcp-pittgoogle` sealed secret stays in place.
- R9. After the consumer has been removed from a cluster, that cluster's subscription is deleted from our GCP project: `scimma-crossmatch-dev-lsst-alerts-json` for DEV and `scimma-crossmatch-lsst-alerts-json` for PROD. The deletion comes after the removal because a consumer that is still running recreates its subscription.
- R10. The rollout leaves an operator record (runbook or release notes) covering the delete-after-remove ordering, how to re-enable, and the gap re-enabling leaves, where alerts published while the broker was off are not recovered.
- R11. Gitops CI, including the `env-contract` check that compares `deploy-contract.yaml` with the rendered DEV values, passes once the DEV consumer is no longer rendered. Today the checker reports every required variable of an un-rendered component as missing (Babamul never hit this because DEV runs it), so the checker must skip contract components absent from the render. That gitops change lands in or before the DEV switch-off MR.
- R12. In the local docker-compose stack, the Pitt-Google consumer starts only under an opt-in `pittgoogle` profile, as `babamul-consumer` already does, so a plain `docker compose up` neither runs it nor recreates a deleted subscription.

```mermaid
flowchart LR
  S[PITTGOOGLE_ENABLED] --> C[consumer StatefulSet rendered]
  S --> W[web broker list]
  S --> P[provenance reliability cuts]
  S --> T[chat 'brokers serve light curves' text]
  D[(stored deliveries)] --> SU[summary counts and broker= filter]
  D --> L[per-object lookups]
```

The switch controls the surfaces that describe current configuration. Stored deliveries control the surfaces that describe history (R2 versus R4 to R6).

### Acceptance Examples

- AE1. **Covers R4.** Pitt-Google is disabled on PROD. A summary of a night from before the switch-off, when Pitt-Google delivered, includes a `pittgoogle` count. A summary of a night after the switch-off, with no Pitt-Google deliveries, does not list `pittgoogle` at all, not even as a zero.
- AE2. **Covers R5.** Pitt-Google is disabled. `broker=pittgoogle` over a window from before the switch-off returns its past deliveries. Over a window with none, it returns an empty result rather than an invalid-parameter error.
- AE3. **Covers R2, R7.** Babamul is disabled on a cluster where it once delivered. The web broker list and the provenance reliability cuts leave Babamul out, but a summary over a window in which Babamul delivered counts it.
- AE4. **Covers R3.** With Pitt-Google disabled, no `pittgoogle-consumer` StatefulSet exists, and `BrokerConsumerDown`, `BrokerSilent` and `AllBrokersSilent` do not fire because of it.
- AE5. **Covers R9.** The DEV subscription is deleted while the DEV consumer is still running. The consumer recreates the subscription on its next start or retry, and the charges continue. R9's ordering exists to prevent this.

### Success Criteria

- Within one billing cycle of both subscriptions being deleted, Pub/Sub charges on SCiMMA's GCP billing report drop to near zero.
- A week after the switch-off, PROD's `/api/summary` for a night before the switch-off reports the same Pitt-Google count it did before.

### Scope Boundaries

- Removing the Pitt-Google consumer code, its dependencies, or its settings. It stays a configuration choice.
- Removing the `gcp-pittgoogle` sealed secret or the GCP service account.
- On/off switches for ANTARES or Lasair.
- Recovering alerts Pitt-Google published while the broker was off.
- Any marker on past objects saying their broker is now disabled.
- Changes to how lookups present brokers (R6 keeps today's behavior).

### Dependencies / Assumptions

- Assumption, not verified: some Pub/Sub cost continues as long as the subscriptions exist, even with no consumer connected (filtered-out messages, SMT processing, retained messages). R9 removes the subscriptions regardless, so the outcome does not depend on this being true.
- The maintainer or someone holding the GCP project's credentials performs the subscription deletions. The agent has no GCP access on record.
- Shipping requires an app release, then gitops bumps for DEV and then PROD, following the normal release and promotion flow.

### Outstanding Questions

None remain. Planning resolved the two that were deferred: how the summary finds brokers that delivered in a window (KTD2), and where the R9/R10 operator record lives (KTD6, U5).

### Sources / Research

- `kubernetes/charts/crossmatch-service/values.yaml` (`pittgoogle_consumer.enabled`) and the gitops chart `apps/crossmatch-service/templates/statefulset.yaml`: the existing consumer toggle, default true, not overridden in `values-dev.yaml` or `values-prod.yaml`.
- `crossmatch/project/settings.py` (`BABAMUL_ENABLED`): the single-switch precedent.
- `crossmatch/core/provenance.py` (`_SERVICE_ENFORCED`, `reliability_cuts()`), `crossmatch/web/config.py` (`brokers()`), `crossmatch/chat_mcp/projection.py` (link names, `_does_not_answer`, per-object links): the current Babamul gate sites and the places that name Pitt-Google unconditionally.
- `crossmatch/api/summary.py` (`broker_names()`, `_parse_broker`, `_brokers`): the summary broker list comes from `reliability_cuts()`, so a disabled broker drops out of counts and is rejected as a filter. This is the behavior R4, R5 and R7 change. `api/openapi.py`, `chat_mcp/tools.py` and `/llms.txt` inherit that list.
- `crossmatch/api/lookup.py`: lookups build the broker list from stored deliveries without checking any switch (R6).
- `crossmatch/brokers/pittgoogle/consumer.py`: `subscription.touch()` creates the subscription if missing on every startup and retry (R9 ordering, re-enable path).
- Gitops `apps/monitoring/templates/prometheusrule-symptom.yaml` (`BrokerConsumerDown`) and `prometheusrule-pipeline.yaml` (`BrokerSilent`, `AllBrokersSilent`): which alerts fire for an absent consumer and which for a scaled-down one (R3).
- `deploy-contract.yaml`, the gitops `.gitlab-ci.yml` `env-contract` job (pinned to an app commit through `CONTRACT_REF`), and gitops `ci/check_env_contract.py`, which reads each contract component's env from the render with no notion of an absent component (R11).
- `docker/docker-compose.yaml`: `babamul-consumer` sits behind the `babamul` profile, while `pittgoogle-consumer` has no profile (R12).
- Prior plans: `docs/plans/2026-11-11-1007-feat-babamul-broker-plan.md`, `docs/plans/2026-04-27-001-feat-pittgoogle-reliability-smt-udf-plan.md`.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Two broker lists in `core/provenance.py`: "supported" and "enabled".** Supported is every broker the service has an ingest path for (`antares`, `lasair`, `pittgoogle`, `babamul`, in reporting order). Enabled is supported minus any switchable broker whose switch is off. `reliability_cuts()` and every "current broker" surface use enabled; history surfaces use supported. This is the how-level instantiation of the Key Decisions on one switch and on history (Governs R1, R2, R4, R5, R7).
- KTD2. **The summary's per-broker counts list every enabled broker, plus any supported broker found in the window's stored deliveries.** The existing delivery aggregation already returns the broker set per object. Seed the counts with the enabled brokers at zero, then add any supported broker the aggregation returns. A disabled broker therefore appears only when it delivered in the window (AE1). `broker=` validation and the OpenAPI and chat-tool `broker` enums use the supported list (R4, R5, R7).
- KTD3. **`PITTGOOGLE_ENABLED` copies `BABAMUL_ENABLED` exactly.** It is a settings boolean, default `false`, parsed the same way. In the app chart it is set from `pittgoogle_consumer.enabled` wherever `BABAMUL_ENABLED` is set from `babamul_consumer.enabled`. In `deploy-contract.yaml` it gets the same component list. The chart value `pittgoogle_consumer.enabled` flips to `false` by default (R1, R3, Key Decision 4).
- KTD4. **The consumer does not read the switch.** Babamul's consumer does not either. Whether the consumer runs is decided by the chart rendering it (R3) and by the compose profile (R12). Making the consumer exit when the switch is off would add a second control that can disagree with the first, and would stop deliveries on any cluster that runs the new image before its gitops chart sets the variable.
- KTD5. **Lookups and the best-guess provenance stay as they are.** Per-object brokers already come from stored deliveries (R6). For objects crossmatched before v0.15.0, the best-guess provenance is built from current settings and already says so, so after the switch-off it will not show a Pitt-Google cut. That is accepted and noted in Scope Boundaries rather than fixed (see the non-goals below).
- KTD7. **`CONTRACT_VERSION` stays at 1.1.0.** The changes are additive: a broker key may appear when it delivered, and `broker=` accepts more values. Which brokers appear already depended on configuration once the Babamul switch landed (commit `9b64303`), and that change did not bump the version either.
- KTD6. **The R9/R10 operator record is a runbook in this repo, `docs/runbooks/pittgoogle-switch-off.md`.** It sits next to the existing runbooks and carries the maintainer's gitops and GCP steps (U5). (session-settled: user-approved -- chosen over executing gitops changes in this run: the maintainer pushes and merges gitops changes and holds the GCP credentials)

### High-Level Technical Design

The switch fans out to configuration surfaces, and stored deliveries feed history surfaces. KTD1 makes that split explicit in code:

```mermaid
flowchart TB
  CV[chart value pittgoogle_consumer.enabled] --> R[consumer StatefulSet rendered or not]
  CV --> ENV[PITTGOOGLE_ENABLED env on every workload]
  ENV --> EN[enabled brokers]
  SUP[supported brokers: antares, lasair, pittgoogle, babamul] --> EN
  EN --> RC[reliability_cuts / service provenance]
  EN --> WB[web broker list]
  EN --> CT[chat 'brokers serve light curves' text]
  EN --> SC[summary count seeds]
  DLV[(stored deliveries in window)] --> SC
  SUP --> BF[broker= validation, OpenAPI and chat enums]
  DLV --> LK[per-object lookups, unchanged]
```

### Assumptions

- The local `docker/.env` sets `BABAMUL_ENABLED=true`, and local test runs already pass `-e BABAMUL_ENABLED=false`. Existing tests that assume Pitt-Google is always reported need an explicit `PITTGOOGLE_ENABLED=True` override once the default is off. The implementer adjusts those tests rather than changing the default. Known to reference `pittgoogle`: `test_llms_txt.py`, `test_openapi_completeness.py`, `test_summary_view.py`, `test_summary_window.py`, `test_object_lookup_service.py` and `test_crossmatch_provenance.py`, besides the files the units list.
- Toggling Pitt-Google changes the hash of the service-provenance content, so the first batch after a switch-off records a new provenance set. This is correct and matches what toggling Babamul already does.

### Sequencing

U1 first, because it creates the two broker lists. U2 and U3 both use them and are independent of each other. U4 (deploy configuration) is independent of the code units. U5 (docs, runbook, changelog) goes last so it describes what shipped.

---

## Implementation Units

### U1. Switch setting and the two broker lists

**Goal:** Add `PITTGOOGLE_ENABLED` and split "supported" from "enabled" brokers so provenance reports only current brokers.

**Requirements:** R1, R2 (provenance part), R7; KTD1, KTD3.

**Dependencies:** none.

**Files:**
- `crossmatch/project/settings.py`
- `crossmatch/core/provenance.py`
- `crossmatch/tests/test_provenance_builder.py`

**Approach:**
1. In settings, next to the Pitt-Google consumer block, add `PITTGOOGLE_ENABLED`, parsed like `BABAMUL_ENABLED` with default off. Give it a comment in the style of the Babamul one, saying it gates the consumer's deployment and every place the service names Pitt-Google as current.
2. In provenance, add `pittgoogle_enabled()` beside `babamul_enabled()`. Add a supported-brokers accessor (fixed reporting order) and an enabled-brokers accessor.
3. Have `reliability_cuts()` skip any service-enforced broker that is not enabled, generalizing today's Babamul-only skip.

**Patterns to follow:** `babamul_enabled()` and the Babamul skip in `reliability_cuts()`; the `BABAMUL_ENABLED` settings block.

**Test scenarios:**
- With both switches off, the reliability cuts list exactly `antares, lasair`.
- With Pitt-Google on and Babamul off, the cuts list `antares, lasair, pittgoogle`, and the Pitt-Google entry is service-enforced at `MIN_DIASOURCE_RELIABILITY`.
- With both on, the order is `antares, lasair, pittgoogle, babamul`.
- The supported list is all four brokers whatever the switches say.
- The provenance content hash differs between Pitt-Google on and off, mirroring the existing Babamul hash test.
- Edge case: `PITTGOOGLE_ENABLED` values `'true'`, `'1'`, `'yes'` parse as on, and unset parses as off (follow how Babamul's parsing is tested, if it is; otherwise one settings-level test).
- Existing tests that expect `pittgoogle` in the cuts gain an explicit `PITTGOOGLE_ENABLED=True` override.

**Verification:** Provenance reports Pitt-Google only when the switch is on, and every provenance test passes.

### U2. Summary keeps disabled brokers' history

**Goal:** `/api/summary` and the chat summary tool count disabled brokers that delivered in the window and accept them as `broker=`.

**Requirements:** R4, R5, R7; AE1, AE2, AE3; KTD2.

**Dependencies:** U1.

**Files:**
- `crossmatch/api/summary.py`
- `crossmatch/api/openapi.py`
- `crossmatch/chat_mcp/tools.py`
- `crossmatch/tests/test_summary_service.py`
- `crossmatch/tests/test_chat_mcp_tools.py`
- `crossmatch/tests/test_openapi_completeness.py`

**Approach:**
1. In the summary, validate `broker=` against the supported list.
2. Seed per-broker counts with the enabled list at zero, then add counts for any supported broker the delivery aggregation returns (KTD2). The multi-broker overlap count is unchanged.
3. In OpenAPI, the `broker` request parameter, its description and the filter-echo enum use the supported list. The summary response schema's `brokers.objects` takes `properties` from the supported list and `required` from the enabled list, so a response that omits a disabled broker still validates (AE1).
4. In the chat tools, the `broker` input enum and the "give broker as" identifiers use the supported list. The "alert brokers (…)" labels name the enabled brokers, since that sentence describes current configuration.

**Patterns to follow:** the existing `broker_names()` call sites. Keep one helper per list rather than inlining list logic at each call site.

**Test scenarios:**
- Covers AE1. Pitt-Google off, one object delivered only by `pittgoogle` on the queried night: the counts include `pittgoogle: 1`, and the totals include the object.
- Covers AE1. Pitt-Google off, a night with only Lasair deliveries: `pittgoogle` is absent from the counts, not present as zero.
- Covers AE2. Pitt-Google off, `broker=pittgoogle` over a night with its deliveries returns those objects. Over a night without any, it returns an empty result, not an invalid-query error.
- Covers AE3. Babamul off, one object delivered by `babamul`: counted. This replaces the existing test that expects a disabled Babamul to be hidden and rejected.
- Enabled brokers with no deliveries still appear at zero (today's behavior for ANTARES and Lasair).
- Edge case: `broker=Pitt-Google` (mixed case and punctuation) still normalizes to `pittgoogle` with the switch off.
- Error path: `broker=ztf` is still rejected, naming the supported brokers.
- The chat summary tool's `broker` enum equals the supported list, and its broker-labels sentence names only enabled brokers.
- The OpenAPI completeness test still finds every broker code documented.
- With Pitt-Google off, a summary response without a `pittgoogle` key validates against the documented schema, and so does one that has the key.

**Verification:** Summaries over past windows report the same per-broker counts whatever the switches say, and the summary, chat-tool and OpenAPI tests pass.

### U3. Current-broker surfaces drop disabled Pitt-Google

**Goal:** The web broker list and the chat connector's "the brokers serve light curves" text name Pitt-Google only when it is enabled.

**Requirements:** R2; Key Decision on the web broker list.

**Dependencies:** U1.

**Files:**
- `crossmatch/web/config.py`
- `crossmatch/chat_mcp/projection.py`
- `crossmatch/tests/test_web_config.py`
- `crossmatch/tests/test_web_pages.py`
- `crossmatch/tests/test_chat_mcp_projection.py`

**Approach:**
1. In `brokers()`, append the Pitt-Google row only when it is enabled, as is done for Babamul.
2. In the chat projection, build the `_does_not_answer` broker list from the enabled brokers, so Pitt-Google is named only when it is on.
3. Leave the per-object links alone (KTD5; Pitt-Google has no object-link template).

**Patterns to follow:** the Babamul branches in both files.

**Test scenarios:**
- Pitt-Google off: the web broker rows are ANTARES and Lasair, plus Babamul when it is enabled. The rendered config page does not contain "Pitt-Google".
- Pitt-Google on: the Pitt-Google row shows its topic. Update the existing page assertion that expects "Pitt-Google" to set the switch on.
- Chat: with Pitt-Google off, the "does not answer" caveat names Lasair and ANTARES (plus Babamul when on), and no Pitt-Google. With it on, Pitt-Google is named.
- Integration: a lookup of an object delivered by `pittgoogle` with the switch off still lists `pittgoogle` among its brokers (R6 regression guard; existing lookup fixtures can carry it).

**Verification:** No current-configuration surface names Pitt-Google while it is off, and lookups still report it from stored deliveries.

### U4. Deploy configuration: chart, contract, compose

**Goal:** One chart value controls the consumer and the switch, the deploy contract declares the switch, and the local stack starts the consumer only on request.

**Requirements:** R1, R3, R12; KTD3, KTD4.

**Dependencies:** none (U1 provides the setting it feeds).

**Files:**
- `kubernetes/charts/crossmatch-service/values.yaml`
- `kubernetes/charts/crossmatch-service/templates/_helpers.yaml`
- `deploy-contract.yaml`
- `docker/docker-compose.yaml`
- `docker/.env.example`

**Approach:**
1. Chart: set `pittgoogle_consumer.enabled` to `false`, and say in its comment that it also sets `PITTGOOGLE_ENABLED`, as the Babamul comment does. Emit `PITTGOOGLE_ENABLED` from that value in the same helper blocks that emit `BABAMUL_ENABLED` (the consumer's env block and the shared crossmatch env block).
2. Contract: add `PITTGOOGLE_ENABLED` (plain) with the same components as `BABAMUL_ENABLED`, plus `pittgoogle-consumer`. Add a comment that the gitops checker must tolerate an un-rendered consumer (R11, runbook).
3. Compose: put `pittgoogle-consumer` behind a `pittgoogle` profile with an opt-in comment like Babamul's. Pass `PITTGOOGLE_ENABLED: "${PITTGOOGLE_ENABLED:-false}"` to every service that gets `BABAMUL_ENABLED`.
4. `.env.example`: document `PITTGOOGLE_ENABLED=false` in the Pitt-Google block, noting that turning it on needs `--profile pittgoogle` and the GCP key.

**Patterns to follow:** commit `fd442f8` (Roman RAPID Rally wired through contract, compose and chart) and the existing Babamul wiring.

**Test expectation:** none, because this is configuration only. Verify by smoke checks instead:
- `helm template` of the app chart with defaults renders no `pittgoogle-consumer` StatefulSet and sets `PITTGOOGLE_ENABLED` to `"false"`. With `--set pittgoogle_consumer.enabled=true` it renders the consumer and sets `"true"`.
- `docker compose config` without profiles lists no `pittgoogle-consumer`; with `--profile pittgoogle` it does.
- `deploy-contract.yaml` still parses as YAML.

**Verification:** The rendered chart and the compose config match the expectations above.

### U5. Runbook, changelog, glossary, developer docs

**Goal:** The maintainer has exact steps for the gitops follow-ups, the GCP deletion and re-enabling, and the release notes and glossary describe the new behavior.

**Requirements:** R8, R9, R10, R11 (as maintainer follow-ups); KTD6.

**Dependencies:** U1-U4.

**Files:**
- `docs/runbooks/pittgoogle-switch-off.md` (new)
- `CHANGELOG.md`
- `CONCEPTS.md`
- `docs/developer.md`

**Approach:**
1. Runbook, in order:
   1. Gitops chart: add `PITTGOOGLE_ENABLED` to the provenance env block, set from `pittgoogle_consumer.enabled`, mirroring `BABAMUL_ENABLED`. This must merge and sync before any cluster runs the new image, and the overlay value stays `true` until step 3. Otherwise the new image (default off, KTD3) drops a still-ingesting Pitt-Google from provenance and records wrong provenance sets. Include a read-only check that the variable is present on the web, celery-worker and consumer pods.
   2. Gitops checker: `ci/check_env_contract.py` skips contract components absent from the render, then bump `CONTRACT_REF` to the merged app commit.
   3. Gitops overlays: set `pittgoogle_consumer.enabled: false` in `values-dev.yaml`, then in `values-prod.yaml` with the PROD promotion tag, together with the image bump.
   4. Confirm the consumer StatefulSet is gone (read-only `kubectl get`), and that `BrokerConsumerDown`, `BrokerSilent` and `AllBrokersSilent` are not firing because of it (AE4).
   5. List the subscriptions on the `lsst-alerts-json` topic in SCiMMA's GCP project, delete DEV's and PROD's, and report any others found (such as the local `...-reliability-0.6` one) for the maintainer to decide on. The runbook does not delete them (R9 names two).
   6. Check the billing report after a cycle.
   7. Re-enable steps, with the note that alerts published while off are not recovered.

   Give every step exact, copy-paste commands with expected output, per the maintainer's standing preference. Mark `gcloud` flags you are unsure of as such.
2. CHANGELOG `[Unreleased]`: under Added, the Pitt-Google switch and its default; under Changed, that a disabled broker's past deliveries stay in summaries and `broker=` (Babamul included), and that the compose Pitt-Google consumer is now opt-in.
3. CONCEPTS.md Broker entry: Pitt-Google and Babamul are present only on clusters where they are enabled, and a disabled broker's past Deliveries still count.
4. developer.md: mention the `pittgoogle` compose profile wherever the Babamul profile or the Pitt-Google consumer is described.

**Test expectation:** none, because this unit is docs only.

**Verification:** The runbook covers R8-R11 in order, with commands. The CHANGELOG `[Unreleased]` section describes the user-visible changes.

---

## Scope Boundaries (planning additions)

### Deferred to Follow-Up Work

- Gitops repo changes (chart env, checker, `CONTRACT_REF`, overlays) and the GCP deletions: the maintainer carries them out, following U5's runbook.

### Considered and not built

- Fixing best-guess provenance for pre-v0.15.0 objects so it includes a disabled broker's cut (KTD5). The best-guess text already says it reflects current settings, and the recorded per-object provenance for newer objects is correct. This would change if users report misreading old objects.
- Rewording the reliability-cut reference text to say "current brokers only". The list is already described as the service's current provenance. This would change if agent sessions show the misreading.
- A consumer-side guard that exits when the switch is off (KTD4).

---

## Verification Contract

- Full test suite, in-container, per CLAUDE.md: `docker compose --env-file docker/.env -f docker/docker-compose.yaml run --rm --no-deps -e BABAMUL_ENABLED=false celery-worker sh -c 'pip install -q -r requirements.dev.txt && python -m pytest'`. The local `.env` sets `BABAMUL_ENABLED=true`, which the suite does not expect. The suite must pass with `PITTGOOGLE_ENABLED` unset (default off), with tests that need Pitt-Google overriding it themselves. Pass `-e PITTGOOGLE_ENABLED=false` if the local `.env` ever sets it.
- Format changed Python files with `black`, scoped to those files only.
- U4's smoke checks (`helm template`, `docker compose config`).
- No requirement pin changes, so the lock-drift check is not affected.

## Definition of Done

- U1-U5 are implemented, and every listed test scenario exists and passes in the full suite.
- AE1, AE2 and AE3 are covered by tests. R3 for this repo's chart is covered by U4's smoke checks. AE4 and AE5 are covered by the runbook's post-rollout check and ordering (U5), which the maintainer runs.
- The chart, contract and compose changes render as U4 describes.
- CHANGELOG `[Unreleased]`, CONCEPTS.md and the runbook are updated.
- No abandoned-attempt code or debugging leftovers remain in the diff.
