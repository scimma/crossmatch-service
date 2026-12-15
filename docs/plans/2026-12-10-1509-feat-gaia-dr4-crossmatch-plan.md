---
title: Gaia DR4 Crossmatch - Plan
type: feat
date: 2026-12-10
topic: gaia-dr4-crossmatch
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Gaia DR4 Crossmatch - Plan

## Goal Capsule

- **Objective:** Consumers of the crossmatch service receive Gaia DR4 matches for Rubin transients, including DR4's variability and reliability information, without losing the Gaia DR3 matches they rely on today, and without Gaia DR4 matches depending on a single host. This is GitHub issue scimma/crossmatch-service#141.
- **Means:** a new `gaia_dr4` catalog entry read from two copies through the v0.21.0 catalog URL failover (scimma/crossmatch-service#150), behind a per-catalog on/off switch that defaults to off (KTD1, KTD2).
- **Product authority:** This plan adds Gaia DR4 next to Gaia DR3. Retiring Gaia DR3 is a separate, later change and is not active scope (see How This Work Fits Together).
- **Open blockers:** None for planning or for turning DR4 on in DEV. Turning it on in PROD waits on R12.
- **Stop conditions:** stop and ask if either copy turns out to be unreachable from the DEV or PROD clusters, if the published DR4 schema drops a column R4 names, or if meeting a requirement would need a new dependency (which would require re-pinning against the Dask cluster).
- **Execution profile:** two deliveries. The app PR on scimma/crossmatch-service (U1-U4). Then one gitops MR on ncsa-caps-rse/crossmatch-service-k8s-gitops (U5) that wires DR4 into the chart, turns it on for DEV and keeps it off for PROD; it waits on the app PR's merge because its CI pins the app contract to a merged commit. The DEV image bump to the release carrying U1-U4, and the later PROD switch-on under R12, follow the usual release flow and are not units here.
- **Who finishes:** Claude implements, pushes the feature branch to the `bot` remote and opens the upstream PR and the GitLab MRs. The maintainer merges, tags the release and promotes to PROD.

---

## Product Contract

### Summary

Gaia DR4 becomes a seventh crossmatch catalog, `gaia_dr4`, published alongside `gaia_dr3`.
It is read from the SLAC copy first and the UW copy (data.lsdb.io) second, using the existing failover.
Its payload carries the DR3 payload columns that DR4 still has, plus DR4's variability and reliability columns.
It is switched on in DEV at once and in PROD once the LSDB team declares DR4 published.

### Problem Frame

Gaia DR4 was released on 2 December 2026, and the service still matches Rubin transients only against Gaia DR3. DR4 has a longer baseline, an epoch of J2017.5 instead of J2016.0, and new per-source variability classes. Those classes are directly useful for telling a new Rubin transient from a known variable star.

Unlike Gaia DR3, which the service reads from STScI's AWS S3 copy, DR4 has no S3 copy. As of 2026-12-10 data.lsdb.io lists exactly two copies, both HTTP. One is at the University of Washington, on the same host (`lsdb.astro.washington.edu`) that has repeatedly failed to serve SkyMapper DR4. The other is at SLAC (`sdfdtn005.slac.stanford.edu`). With only the UW URL, Gaia DR4 matches would be as fragile as SkyMapper's.

The LSDB team also still calls the DR4 import provisional ("first version, minimal checks, changes are possible"). Its publication ticket, astronomy-commons/data.lsdb.io#106, is open. A rebuild could change values, `source_id`s or columns while the service is publishing them.

<!-- ce-section: work-relationships -->
### How This Work Fits Together

This plan covers adding Gaia DR4 next to Gaia DR3. The list below is the current understanding of the surrounding work, not a committed roadmap.

- Catalog URL failover (scimma/crossmatch-service#149, shipped in v0.21.0)
  - Enables this plan: DR4's two copies are configured as one ordered failover list.
- Retiring Gaia DR3 from the crossmatch
  - Depends on this plan, and on DR4 having run in PROD long enough for consumers to move.
  - Still to decide: the trigger, any consumer notice, and whether historical DR3 matches stay queryable.
- Linking DR3 and DR4 source identifiers for consumers (DR4's `dr3_neighbourhood` table)
  - Can proceed independently of this plan. Still to decide whether it is worth doing.
- Second URLs for Gaia DR3 (data.lsdb.io lists US-West HTTP and Europe HTTP copies besides S3)
  - Can proceed independently of this plan. Already listed as a follow-up of #149.

### Key Decisions

- **Add DR4 alongside DR3; retire DR3 later in its own change.** Consumers see no breaking payload or API change on the day DR4 ships. The cost is one extra Gaia read per batch while both run. Governs R1, R2. (session-settled: user-directed — chosen over replacing DR3 outright and over keeping both indefinitely: no breaking schema change on day one, without committing to carry DR3 forever)
- **SLAC copy first, UW copy second.** The UW host is the one that has failed to serve SkyMapper, so it is the fallback, not the normal path. Governs R6. (session-settled: user-directed — chosen over listing data.lsdb.io first: the UW servers are the same ones that have had trouble delivering SkyMapper)
- **On/off switch: on in DEV now, on in PROD after LSDB publishes DR4.** DEV gets live Rubin nights on DR4 at once, and PROD consumers are not exposed to a provisional catalog that may be rebuilt. Governs R9, R10, R11, R12. (session-settled: user-directed — chosen over enabling DEV and PROD together and over waiting to build until data.lsdb.io#106 closes: early live testing without exposing PROD to a provisional build)
- **DR3 payload columns plus DR4 variability and reliability columns.** The variability columns are the main new value DR4 offers for transient vetting. Governs R4, R5. (session-settled: user-directed — chosen over copying the DR3 column set exactly and over deferring new columns to science-team input: the variability columns are the point of DR4 for this service)
- **The two copies guard against a host outage, not a bad build.** Both copies come from the same UW build (`creator_did=ivo://data.lsdb/uw/gaia_dr4`), so a rebuild or schema change reaches both. The PROD gate in R12 covers the build risk.

### Requirements

**Catalog**

- R1. Gaia DR4 is crossmatched as its own catalog, `gaia_dr4`, labelled "Gaia DR4". Gaia DR3 keeps publishing unchanged under `gaia_dr3`.
- R2. Every consumer-facing surface that lists or describes catalogs covers `gaia_dr4` as a separate catalog, with DR4-specific text where DR3's text is release-specific. This includes the published payload, the API's catalog filters and description, the chat connector and the web pages. DR4 positions are at epoch J2017.5, not J2016.0.
- R3. `gaia_dr4` has the same all-sky coverage and footprint handling as `gaia_dr3`.

**Payload**

- R4. The `gaia_dr4` payload carries the Gaia DR3 payload columns that exist in DR4, which is all of them except `astrometric_excess_noise_sig`. It also carries `phot_variable_flag`, `phot_variable_best_class`, `phot_variable_score`, `unreliable_astrometry` and `unreliable_g_photometry`.
- R5. `gaia_dr4` offers the same filterable columns and chat-connector key values as `gaia_dr3`, plus `phot_variable_score` as a filter. `parallax_over_error` is DR4's own stored column, not a value derived from `parallax` and `parallax_error`.

**Copies**

- R6. `gaia_dr4` is configured with two copies in this order: `http://slac.data.lsdb.io:10942/lsdb/gaia_dr4` (SLAC), then `https://data.lsdb.io/hats/gaia_dr4` (UW). Both use the v0.21.0 failover behavior unchanged.
- R7. Both copies are confirmed reachable from the DEV and PROD clusters before DR4 is switched on in each. SLAC is plain HTTP on port 10942, so cluster egress to that port must be checked explicitly.
- R8. Both URLs are overridable per cluster through the same configuration route as the other catalogs' URLs, so a copy can be added, removed or reordered without an app release.

**Rollout**

- R9. `gaia_dr4` has an on/off switch per cluster, like the Euclid catalogs. When it is off, the service behaves exactly as it does today.
- R10. When `gaia_dr4` is off, no consumer-facing surface lists or describes it.
- R11. DR4 is switched on in DEV as soon as the release carrying it is deployed there.
- R12. DR4 is switched on in PROD only after astronomy-commons/data.lsdb.io#106 is closed, or the LSDB team otherwise declares Gaia DR4 published, and DR4 has run cleanly on DEV through at least one Rubin night.
- R13. The CHANGELOG entry for the release states that `gaia_dr4` is new, that `gaia_dr3` is unchanged, and that `gaia_dr4` stays off in PROD until DR4 is published.

### Acceptance Examples

- AE1. **Covers R1, R4, R6, R11.** **Given** DR4 is on in DEV and both copies are healthy, **when** a batch runs, **then** each Rubin alert with a Gaia source within the radius gets both a `gaia_dr3` match and a `gaia_dr4` match, and the DR4 match carries the variability and reliability columns.
- AE2. **Covers R6.** **Given** DR4 is on and the SLAC copy fails its retries in a batch, **then** the same batch reads Gaia DR4 from UW, DR4 matches are published, and the switch is logged and alerted as for any failover.
- AE3. **Covers R9, R10.** **Given** DR4 is off in PROD, **then** PROD reads, publishes, filters and describes exactly the six catalogs it does today.
- AE4. **Covers R12.** **Given** DR4 has run cleanly on DEV but data.lsdb.io#106 is still open, **then** PROD stays off.
- AE5. **Covers R4.** **Given** LSDB rebuilds DR4 and a column named in R4 disappears, **then** the DR4 read fails loudly through the existing up-front column check, `gaia_dr3` and the other catalogs keep publishing, and the plan's stop condition applies before PROD is switched on.

### Scope Boundaries

- Removing or deprecating `gaia_dr3` is out of scope (see How This Work Fits Together).
- Re-crossmatching alerts processed before deploy against DR4 is out of scope. DR4 matches start with the first batch after DR4 is switched on.
- A DR3-to-DR4 `source_id` link in the payload is out of scope.
- Other DR4 tables (all-source, epoch photometry, spectra, non-single stars, variability tables) are out of scope. Only the `gaia_source` primary catalog is crossmatched.
- Second URLs for Gaia DR3, DES, DELVE or SkyMapper are out of scope.
- Any change to the failover behavior shipped in v0.21.0 is out of scope.

### Dependencies / Assumptions

- The v0.21.0 failover is live on DEV and PROD. A full-volume PROD night on v0.21.0 had not yet run as of 2026-12-10.
- The SLAC and UW copies stay identical, per the LINCC team's guidance. On 2026-12-10 both served the same `collection.properties` and `gaia/hats.properties` (built 2026-12-02 with hats-import 0.12.1.dev1).
- No other Gaia DR4 HATS copy exists. STScI's `stpubdata` bucket has only `gaia/gaia_dr3/`, and no IRSA or CDS copy was found. A later S3 copy could be added as a third URL via R8.
- One more Gaia read per batch is acceptable. Batch runtime is catalog-read-bound (measured 3.0-4.3 min for a 100k batch), and batch size is not to be changed to compensate.

### Sources / Research

- GitHub issue scimma/crossmatch-service#141 (LSDB Slack announcement of `https://data.lsdb.io/hats/gaia_dr4`).
- data.lsdb.io catalog metadata, `https://data.lsdb.io/data/Gaia/Gaia_DR4/Sources/catalog.json` (2026-12-10): `collection` = UW URL, `slac_catalog` = SLAC URL. DNS: `data.lsdb.io` -> `lsdb.astro.washington.edu`; `slac.data.lsdb.io` -> `sdfdtn005.slac.stanford.edu`.
- DR4 `gaia_source` schema read from `https://data.lsdb.io/hats/gaia_dr4/gaia/dataset/_common_metadata` (124 columns): has 23 of the 24 Gaia DR3 payload columns; lacks `astrometric_excess_noise_sig`; adds `phot_variable_*`, `unreliable_*` and a native `parallax_over_error`. `hats_coordinate_epoch=J2017.5`.
- astronomy-commons/data.lsdb.io#106 (publish Gaia DR4; open, waiting on astronomy-commons/registry.lsdb.io#40), #100 (DR4 page and product list), #102 (gaia_source import).
- Prior plan: `docs/plans/2026-12-08-1530-feat-catalog-url-failover-plan.md` (failover behavior R1-R17) and `docs/developer.md` section "Serving a catalog from several copies".
- Current Gaia DR3 entry and catalog switch pattern: `crossmatch/project/settings.py` (`CROSSMATCH_CATALOGS`, Euclid `*_ENABLED` switches); per-catalog descriptive text in `crossmatch/api/discovery.py`; chart values in `kubernetes/charts/crossmatch-service/values.yaml` and the gitops overlays.
- Column reference to add alongside the existing ones: `docs/references/gaia_dr3-columns.md` is the model for a `gaia_dr4` counterpart.

---

## Planning Contract

Product Contract preservation: Product Contract unchanged, except that its three "Deferred to Planning" questions are resolved in place by KTD4, KTD5 and Risks below and the Outstanding Questions section was removed.

### Key Technical Decisions

- KTD1. **A `gaia_dr4` entry in `CROSSMATCH_CATALOGS`, configured by new `GAIA_DR4_*` environment variables.** The variables are `GAIA_DR4_HATS_URL`, `GAIA_DR4_RELEASE` (default `Gaia DR4`), `GAIA_DR4_FOOTPRINT_MOC_ORDER` and `GAIA_DR4_ENABLED`. The DR3 variables keep their unversioned `GAIA_*` names so no deployment has to rename anything. The `GAIA_DR4_HATS_URL` default is the comma-separated SLAC-then-UW list, so the v0.21.0 normalization turns it into an ordered failover list. When enabled, the entry is placed right after `gaia_dr3`, so lists, filters and chat text show the two Gaia releases together. Governs R1, R6, R8.
- KTD2. **`GAIA_DR4_ENABLED` defaults to off in the app; local docker-compose defaults it to on.** An app release can then never turn DR4 on in PROD before gitops opts in, which makes the R12 gate depend on one explicit value rather than on a deploy order. The Euclid switch helper defaults to on, so it gains a default argument rather than a second helper. Local compose mirrors DEV, where DR4 runs. Governs R9, R11, R12.
- KTD3. **DR4 payload, key and filter lists are written out in full, not derived from DR3's.** R4 lists the columns. The payload columns stay in DR3's grouping order, and the five new columns go in brightness/variability and quality groups. `parallax_over_error` becomes a payload column and an ordinary `filter_columns` entry with unit `dimensionless`, with no `derived_filter_columns`. `phot_variable_score` is a filter with unit `probability`. Key columns match DR3's. Copying lists by hand follows `docs/solutions/conventions/catalog-specific-payload-columns.md` (rule 2: no code-driven derivation). Governs R4, R5.
- KTD4. **String and boolean DR4 columns need no new coercion or filter code.** `phot_variable_flag` and `phot_variable_best_class` are parquet strings, and `unreliable_astrometry` and `unreliable_g_photometry` are booleans. `matching/payload.py` already passes strings through, maps `np.bool_` to `bool`, and maps pandas-3 missing strings to `null` (covered in `crossmatch/tests/test_payload.py`). None of these columns is a filter, so the API's number-only cast is never applied to them. Resolves the first deferred question.
- KTD5. **`GAIA_DR4_FOOTPRINT_MOC_ORDER` defaults to 8, and DR4 is opened with its point map like DR3.** DR4's `gaia/point_map.fits` is 6.3 MB at order 8 on both copies, unlike SkyMapper's 1.6 GB map, so `skip_point_map` is not needed. Covers R3. Resolves the third deferred question.
- KTD6. **DR4 gets its own describe text in `crossmatch/api/discovery.py`.** It adds `_SOURCE_ID_MEANINGS['gaia_dr4']`, which says many DR4 `source_id`s match DR3's but not all, so an equal id is not guaranteed to be the same source (a 10 arcsec cone shared 19 of 23 DR3 ids), and `_POSITION_NOTES['gaia_dr4']`, which gives epoch J2017.5. Everything else that names catalogs (chat connector text, `/llms.txt`, provenance, web catalog page, filter registry) reads `CROSSMATCH_CATALOGS` live, as the Euclid commits made it do. Covers R2, R10.
- KTD7. **The app repo's own deploy files get DR4 wiring, all optional in the contract.** `deploy-contract.yaml` lists the four `GAIA_DR4_*` variables with `optional: true`, because every one has a settings default, so the gitops env-contract check does not fail before the gitops MR lands. The in-repo chart, docker-compose, `.env.example` and `kubernetes/dev-overrides.yaml.example` mirror the Euclid wiring. Governs R8, R9.
- KTD8. **The gitops chart wires `GAIA_DR4_*` through its `provenance.env` block.** Every pod (web, workers, beat, flower) then sees the same switch and URLs, so the web tier and the workers never disagree on whether DR4 is in service. The base `values.yaml` keeps DR4 off. `values-dev.yaml` turns it on. `values-prod.yaml` sets it off explicitly, so the R12 switch-on is a visible one-line change. Governs R9, R10, R11, R12.

### Risks

| Risk | Mitigation |
|---|---|
| SLAC's port 10942 is blocked from the Jetstream2 clusters, so every DR4 read fails over to UW | R7 check before DEV switch-on (Documentation / Operational Notes); failover alerts already fire on every switch |
| A second Gaia read pushes busy-night batches toward the time limit (resolves the second deferred question) | Measure on DEV under R12's "clean night" gate; the batch-time limit is adjusted only if a DEV night shows it is needed, never by shrinking the batch |
| LSDB rebuilds DR4 while it is on in DEV and a column disappears | Up-front column validation fails DR4 loudly (AE5); PROD stays off under R12 |

### Documentation / Operational Notes

- **R7 reachability check (run by the maintainer before the gitops MR merges).** From a DEV Dask worker pod and a celery-worker pod, fetch `collection.properties` from both copies and expect HTTP 200 and the `obs_collection=gaia_dr4` line. The gitops MR description carries the exact commands. Repeat on PROD before the R12 switch-on.
- **Release.** `CHANGELOG.md` `[Unreleased]` gets the R13 entry. The release, DEV image bump and PROD promotion follow `docs/prod-promotion-runbook.md` in the gitops repo.

---

## Implementation Units

### App PR (scimma/crossmatch-service)

### U1. Gaia DR4 catalog entry and switch

**Goal:** `gaia_dr4` exists in `CROSSMATCH_CATALOGS` when switched on, with the R4/R5 columns and the two copies in order, and is absent when off.

**Requirements:** R1, R3, R4, R5, R6, R8, R9; KTD1, KTD2, KTD3, KTD4, KTD5.

**Dependencies:** none.

**Files:**
- `crossmatch/project/settings.py`
- `crossmatch/tests/test_catalog_config.py`
- `crossmatch/tests/test_payload.py` (only if a DR4-shaped bool/string row is not already covered)

**Approach:**
1. Add the `GAIA_DR4_*` settings beside the DR3 ones (KTD1, KTD5). Give `_env_enabled` a default argument and read `GAIA_DR4_ENABLED` with default off (KTD2).
2. When enabled, insert the `gaia_dr4` entry immediately after `gaia_dr3`, with `source_id_column` `source_id`, `ra`/`dec`, nearest match mode and the KTD3 lists.
3. Leave the existing validators to check the new entry. They cover the release label, URL list, footprint order, filter columns and key columns.

**Patterns to follow:** the Gaia DR3 entry and the Euclid switch loop in `crossmatch/project/settings.py`; the subprocess settings tests in `crossmatch/tests/test_catalog_config.py` (`_settings_in_subprocess`).

**Test scenarios:**
- Covers AE3. With `GAIA_DR4_ENABLED` unset, `CROSSMATCH_CATALOGS` names the same catalogs as before and contains no `gaia_dr4`.
- Covers AE1. With `GAIA_DR4_ENABLED=true`, `gaia_dr4` appears directly after `gaia_dr3`, labelled `Gaia DR4`, footprint order 8.
- With DR4 on and `GAIA_DR4_HATS_URL` unset, `hats_urls` is the SLAC URL then the UW URL, and `hats_url` is SLAC.
- `GAIA_DR4_HATS_URL` set to a single URL gives a one-element list.
- `gaia_dr4` payload columns contain every R4 column, do not contain `astrometric_excess_noise_sig`, and contain `parallax_over_error`.
- `gaia_dr4` filter columns include `phot_variable_score` (probability) and `parallax_over_error` (dimensionless), and it has no derived filter columns.
- `GAIA_DR4_ENABLED=maybe` is refused at settings import, naming the variable.
- The Euclid switches still default to on (the helper's new default argument changed nothing for them).
- A payload row with a string `phot_variable_best_class`, a missing `phot_variable_flag` and `np.bool_` reliability flags publishes as a JSON string, `null` and JSON booleans.

**Verification:** settings import with DR4 on and off; the config tests pass.

### U2. Describe text for DR4

**Goal:** `/api/describe` and everything built from `api/discovery.py` describe DR4's `source_id` and epoch correctly when DR4 is on.

**Requirements:** R2, R10; KTD6.

**Dependencies:** U1.

**Files:**
- `crossmatch/api/discovery.py`
- `crossmatch/tests/test_api_describe.py`

**Approach:** add `gaia_dr4` entries to `_SOURCE_ID_MEANINGS` and `_POSITION_NOTES`. Say that many DR4 `source_id`s match DR3's but an equal id is not guaranteed to be the same source, and that positions are at the `ref_epoch` payload value (J2017.5 for Gaia DR4).

**Patterns to follow:** the existing `gaia_dr3` and Euclid entries in the same dicts; the describe tests that build a catalog list with `override_settings`.

**Test scenarios:**
- Covers AE1. With a catalog list containing `gaia_dr3` and `gaia_dr4`, describe lists both, and `gaia_dr4`'s source-id description says it is the Gaia DR4 `source_id` and that an equal DR3 id is not guaranteed to name the same source.
- `gaia_dr4`'s position note names J2017.5, and `gaia_dr3`'s still names J2016.0.
- `gaia_dr4`'s footprint resolution is reported from order 8.
- Covers AE3. With DR4 off (default settings), describe output for `gaia_dr3` and the other catalogs is unchanged and nothing names `gaia_dr4`.

**Verification:** describe tests pass with and without DR4 in the list.

### U3. DR4 on every consumer-facing surface

**Goal:** the API filters, chat connector, web catalog page and provenance carry `gaia_dr4` when it is on, with no code change beyond what U1 and U2 add.

**Requirements:** R2, R5, R10; KTD6.

**Dependencies:** U1, U2.

**Files:**
- `crossmatch/tests/test_api_filters.py`
- `crossmatch/tests/test_chat_mcp_tools.py`
- `crossmatch/tests/test_web_pages.py`
- `crossmatch/tests/test_crossmatch_provenance.py`

**Approach:** tests only, with a catalog list that includes a `gaia_dr4` entry built from the U1 settings shape. If a test shows a surface that does not pick DR4 up from settings, fix that surface in this unit and add its file here.

**Patterns to follow:** the Euclid additions to these test files in commits a8a792f and afb9449.

**Test scenarios:**
- Covers AE1. Filter parameters include `gaia_dr4.phot_variable_score_min/_max` and `gaia_dr4.parallax_over_error_min/_max`, and `gaia_dr3.parallax_over_error_*` stays derived.
- A `gaia_dr4.parallax_over_error_min` filter qualifies an object whose stored DR4 match has `parallax_over_error` at or above the bound, and rejects one below it.
- A filter naming both `gaia_dr3` and `gaia_dr4` columns is rejected with `filters_span_catalogs`.
- The chat connector's catalog text names both Gaia DR3 and Gaia DR4, and the summary tool maps `Gaia DR4 is gaia_dr4`.
- The web catalogs page shows a Gaia DR4 section with its published columns.
- Provenance recorded for a batch includes the `gaia_dr4` release when it is configured.
- Covers AE3. With DR4 off, none of these surfaces names `gaia_dr4`.

**Verification:** the four test files pass, and the full suite passes with default settings.

### U4. Deploy wiring, column reference and docs

**Goal:** a cluster or local stack can configure DR4 without code changes, and the DR4 columns and the change are documented.

**Requirements:** R8, R9, R13; KTD7.

**Dependencies:** U1.

**Files:**
- `deploy-contract.yaml`
- `docker/docker-compose.yaml`
- `docker/.env.example`
- `kubernetes/charts/crossmatch-service/values.yaml`
- `kubernetes/charts/crossmatch-service/templates/_helpers.yaml`
- `kubernetes/dev-overrides.yaml.example`
- `scripts/dump_catalog_columns.py`
- `docs/references/gaia_dr4-columns.md` (new, generated by the dump script)
- `CHANGELOG.md`
- `CONCEPTS.md`
- `scimma_crossmatch_service_design.md`
- `docs/solutions/conventions/catalog-specific-payload-columns.md`

**Approach:**
1. Mirror each Euclid wiring site for the four `GAIA_DR4_*` variables (KTD7), with compose defaulting `GAIA_DR4_ENABLED` to true.
2. Add `gaia_dr4` to the dump script and generate the column reference from the UW copy (the script reads the first URL, so pass the UW URL when SLAC is not reachable from the build host).
3. Add the R13 entry under `[Unreleased]`.
4. Add Gaia DR4 (switchable, off by default) to the catalog roster lines in `CONCEPTS.md`, the design document's §7.3, and the conventions doc's reference list.

**Test expectation:** none -- config and documentation; U1 covers the settings behavior.

**Verification:** `docker compose config` renders the new variables; `helm template` on the in-repo chart renders them; the reference file lists 124 columns including every R4 column.

### Gitops MR (ncsa-caps-rse/crossmatch-service-k8s-gitops)

**Waits on:** the app PR. It must merge first, because this group's `CONTRACT_REF` bump has to name the merged app commit. This is needed before the group can be finished, not before it starts. A gitops change belongs to another repository and merges only after the app contract it pins exists.

### U5. Gitops DR4 wiring, DEV on, PROD off

**Goal:** DEV runs Gaia DR4 once it is on an image that has it, and PROD keeps it off until R12 holds.

**Requirements:** R6, R7, R8, R9, R11, R12; KTD8.

**Dependencies:** U1-U4 merged.

**Files (gitops repo):**
- `apps/crossmatch-service/templates/_helpers.yaml`
- `apps/crossmatch-service/values.yaml`
- `apps/crossmatch-service/values-dev.yaml`
- `apps/crossmatch-service/values-prod.yaml`
- `.gitlab-ci.yml` (`CONTRACT_REF`)

**Approach:**
1. Add the four `GAIA_DR4_*` variables to `provenance.env` (KTD8).
2. Base values: the two URLs in order, `gaia_dr4_release: "Gaia DR4"`, footprint order 8, and enabled false.
3. Turn DR4 on in `values-dev.yaml` and set it explicitly off in `values-prod.yaml`.
4. Bump `CONTRACT_REF` to the app merge commit.
5. Put the R7 reachability commands in the MR description, for the maintainer to run before merging.

**Patterns to follow:** the Euclid lines in the same files.

**Test expectation:** none -- chart values; the repo's `env-contract` CI job is the check.

**Verification:** the `env-contract` pipeline is green; `helm template` with the DEV values renders `GAIA_DR4_ENABLED=true` on web and worker pods, and with the PROD values renders `false`.

---

## Verification Contract

- App tests run in a container against the compose Postgres, as `CLAUDE.md` describes: `docker compose --env-file docker/.env -f docker/docker-compose.yaml run --rm --no-deps celery-worker sh -c 'pip install -q -r requirements.dev.txt && python -m pytest'`. Run with `BABAMUL_ENABLED=false`, because six summary/`llms_txt` tests fail locally when the dev `.env` turns Babamul on.
- No dependency changes, so `crossmatch/requirements.lock` stays as it is.
- Run `black` only on the Python lines changed in this work, not on whole files (`CLAUDE.md`: no drive-by reformatting).
- Before PROD: DR4 has run on DEV through a Rubin night with DR4 matches recorded, no `CATALOG_SKIPPED` for `gaia_dr4` beyond transient ones, and failover behaving as in v0.21.0 (R12).

## Definition of Done

- U1-U4 are merged in one app PR on scimma/crossmatch-service with CI green, and the full test suite passes locally.
- U5 is open as a gitops MR with a green pipeline, and its merge is the maintainer's after the app PR merges and the R7 check passes.
- With default settings, the service behaves as before: six catalogs, no `gaia_dr4` anywhere (AE3).
- Every R4 column is in the DR4 payload, and `docs/references/gaia_dr4-columns.md` exists.
- `CHANGELOG.md` `[Unreleased]` carries the R13 entry.
- No dead-end or experimental code from abandoned attempts remains in the diff.
