---
title: Euclid DR1 MER Deep Mode and Wide Mode crossmatch - Plan
type: feat
date: 2026-12-16
topic: euclid-mer-modes-crossmatch
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Euclid DR1 MER Deep Mode and Wide Mode crossmatch - Plan

## Goal Capsule

- **Objective:** Rubin alerts in the COSMOS field and the other Euclid DR1 Deep Mode and Wide Mode fields get Euclid source matches, as alerts in the Euclid Deep Fields and Wide Survey area do today.
- **Means:** two more crossmatch catalogs, read from IRSA's public HATS copies of the Euclid DR1 MER Deep Mode and Wide Mode object catalogues.
- **Product authority:** the maintainer, in the brainstorm of 2026-12-16.
- **Open blockers:** none.
- **Execution profile:** one app PR on scimma/crossmatch-service (U1-U3), then, after the maintainer tags a release, one gitops MR that switches both catalogs on in DEV (U4). PROD switch-on is a later maintainer step under R12 and R13, outside this plan's units.
- **Stop conditions:** stop and report if IRSA's Deep Mode or Wide Mode collection is unreadable, lacks a payload column, or lacks its margin cache; or if satisfying a requirement would change how the existing Euclid DR1 MER Deep or Wide catalogs match.
- **Who finishes:** the implementer ships U1-U3 as a ready-for-review PR and U4 as a ready MR; the maintainer merges, tags the release, and later decides PROD.

---

## Product Contract

### Summary

Add Euclid DR1 MER Deep Mode and Euclid DR1 MER Wide Mode as two new crossmatch catalogs. They behave exactly like the existing Euclid DR1 MER Deep and Wide catalogs. They run on DEV first and reach PROD after a clean DEV night that includes COSMOS alerts.

### Problem Frame

The service matches Rubin alerts against two Euclid DR1 MER object catalogues: Deep Survey (the Euclid Deep Fields, about 114 deg2) and Wide Survey. IRSA also publishes three more MER object catalogues as HATS: Deep Mode, Wide Mode and Deep Visits. data.lsdb.io v0.1.35 (2026-12-14) listed them, and they have been on IRSA's S3 since 2026-11-16 to 11-20.

Measured from each catalog's HATS skymap at HEALPix order 6:

| Catalog | Area | Rows | Area outside Deep Survey and Wide Survey | PROD alerts in that new area |
|---|---|---|---|---|
| Deep Mode | ~15 deg2 | 4.7 M | ~12 deg2, 85% of its rows | 32,092 |
| Wide Mode | ~143 deg2 | 58.5 M | ~134 deg2, 68% of its rows | 0 |
| Deep Visits | ~118 deg2 | 253 M | ~1 deg2, 0% of its rows | - |

The alert counts are against all 1,111,574 PROD alerts as of 2026-12-16. For comparison, 33,541 PROD alerts fall in the existing Deep Survey and Wide Survey footprints.

Deep Mode's new sky is mostly COSMOS (RA ~150, Dec ~+2), a Rubin deep-drilling field. Its remaining new sky is a field near RA ~215, Dec ~+52 that Rubin barely reaches. So users get no Euclid sources for about as many alerts as Euclid covers today. Wide Mode's new sky (about 134 deg2, of which about 88 deg2 lies south of Dec +30, around RA 0-10 and Dec -30 to 0) has had no Rubin alerts yet. Deep Visits repeats the existing Deep Fields once per visit and adds no sky.

Neither IRSA nor data.lsdb.io says what "Deep Mode" and "Wide Mode" mean. The footprints above are the evidence this plan relies on.

### Key Decisions

- **Add both Deep Mode and Wide Mode in one change.** Deep Mode carries the value today. Wide Mode is a bet on Rubin's survey reaching its fields, and should cost little until alerts fall there. (session-settled: user-directed -- chosen over Deep Mode only and over no change: both cover sky the service has no Euclid data for.) Governs R1.
- **Two new named catalogs, not folded into the existing Deep and Wide.** Each Euclid table's measurements stand on their own, as with Deep and Wide today. (session-settled: user-directed -- chosen over presenting Deep Mode matches as "Euclid DR1 MER Deep" and Wide Mode as "Wide": folding needs a rule for objects found in both and hides which table a source came from.) Governs R1, R7.
- **Ship on the footprint evidence, with neutral descriptions.** (session-settled: user-directed -- chosen over confirming the catalogs' meaning with ESA or the LSDB/IRSA people before PROD, or before building: the footprints are enough to justify the crossmatch.) Governs R9.
- **Same behavior as the existing Euclid catalogs.** Same multi-match mode and cap, radius, payload columns and credit, so subscribers see one consistent Euclid shape. Governs R3-R6.
- **Off in the app by default; on in DEV first; PROD on the maintainer's call after a clean DEV night.** This follows the Gaia DR4 and Roman RAPID rollouts, so an app release cannot switch them on in PROD before gitops opts in. Governs R11, R12, R13.

### Requirements

**Catalogs**

- R1. Two new crossmatch catalogs, Euclid DR1 MER Deep Mode and Euclid DR1 MER Wide Mode, each with its own catalog name and release label, alongside the existing Euclid DR1 MER Deep and Wide.
- R2. Both are read anonymously from IRSA's public HATS collections `mer_catalogue_deep_mode` and `mer_catalogue_wide_mode` in the `nasa-irsa-euclid-dr1` bucket, including their 10 arcsec margin caches.
- R3. Both keep every source within the shared crossmatch radius, up to the same per-alert cap as the existing Euclid catalogs, with each kept source a separate match.
- R4. Both publish the same payload columns as the existing Euclid catalogs, and stored coordinates are each source's measured position.
- R5. Both carry the same Euclid and IRSA credit as the existing Euclid catalogs, and cite their own dataset DOIs (Wide Mode 10.26131/IRSA674, Deep Mode 10.26131/IRSA676).
- R6. Each catalog's matching mode is part of the recorded provenance, as for the existing Euclid catalogs.

**Overlap between Euclid catalogs**

- R7. Where more than one Euclid catalog matches the same object, every match is published as-is, each with its own object ID and measurements.
- R8. Every text that today says a galaxy can appear in both Euclid catalogs says instead that it can appear in more than one, and names the Euclid catalogs in service on that cluster.

**Discovery and documentation**

- R9. Every place that lists the service's catalogs names the two new ones and what their source IDs mean, in neutral wording drawn from the footprints. That includes the chat tool text, the MCP server instructions, the API discovery output, the web catalogs page, `CONCEPTS.md`, the design document and the per-catalog column references.
- R10. The release notes say which sky the two catalogs add (COSMOS for Deep Mode) and that Wide Mode's fields have had no Rubin alerts yet.

**Switches and rollout**

- R11. Each new catalog has its own per-cluster switch, off by default in the app and settable from gitops without a new image.
- R12. Both are switched on in DEV with the release. PROD switches them on in its own gitops change, only after a DEV Rubin night that included COSMOS alerts with Deep Mode matches, no Euclid read errors, no `crossmatch_batch` exceeding its soft or hard time limit, and peak Dask worker memory within its limit.
- R13. The `crossmatch_batch` runtime and Dask worker memory check is repeated the first time a PROD batch holds an alert inside any Wide Mode partition (including the one near RA 0, Dec -35), because the DEV night in R12 may read no Wide Mode partition at all. If that check fails, Wide Mode is switched off on PROD (R11) while the cause is investigated.

### Acceptance Examples

- AE1. **Covers R1, R3, R7.** **Given** a Rubin alert in COSMOS with two Deep Mode sources inside the radius, **then** two Deep Mode matches are published, ordered by separation, and no Deep or Wide match exists, because neither covers COSMOS.
- AE2. **Covers R7.** **Given** an alert in the part of Deep Mode that overlaps Deep Survey, where one galaxy is in both, **then** one Euclid DR1 MER Deep match and one Deep Mode match are published, each with its own object ID.
- AE3. **Covers R11, R12.** **Given** the release is deployed to PROD without the gitops switch, **then** neither new catalog is searched or listed on PROD.

### Success Criteria

- On DEV, the first Rubin night with both catalogs on meets R12.

### Scope Boundaries

- Out of scope: Euclid DR1 MER Deep Visits (per-visit detections of the existing Deep Fields; no new sky).
- Out of scope: the MER cutout, morphology and photometry tables, and the PHZ and SPE tables, in every mode.
- Out of scope: any change to how the existing Euclid DR1 MER Deep and Wide catalogs behave, apart from the overlap wording in R8.
- Out of scope: changing the crossmatch radius or `CROSSMATCH_BATCH_MAX_SIZE`.

### Dependencies / Assumptions

- Assumption: Deep Mode and Wide Mode share the existing catalogs' 483-column MER schema (IRSA's READMEs give 483 columns for both), so the existing payload column list applies unchanged.
- Assumption: a batch whose alerts miss a catalog's partitions reads nothing from it, so Wide Mode costs little until alerts fall in its fields. Its partitions are coarser than its sources, though: across all PROD history, 288 alerts fall inside the one Wide Mode partition that overlaps Rubin's sky (an order-4 pixel near RA 0, Dec -35), so a batch holding one of them reads that partition even with no source nearby.
- Dependency: IRSA's `nasa-irsa-euclid-dr1` bucket stays reachable from the DEV and PROD clusters, as it already is for the existing Euclid catalogs.

### Product Contract preservation

Changed: R8 -- "names all four" became "names the Euclid catalogs in service on that cluster", because the new catalogs are off on PROD and every other catalog surface follows the per-cluster switches (`crossmatch/project/settings.py:92-95`); the intent, naming every Euclid catalog a user can actually get matches from, is unchanged. Changed: R13 -- its PROD re-check now triggers on the first batch with an alert in any Wide Mode partition rather than only in Wide Mode's new sky, because partition reads start there (accepted in the 2026-12-16 plan review). The Wide Mode cost assumption was corrected from planning research. The two planning-deferred questions were resolved into KTD3 and KTD6.

### Sources / Research

- Grounding dossier: `docs/grounding/euclid-dr1-mer-modes.md` (how the existing Euclid catalogs are wired and rolled out).
- Prior plan for the existing Euclid catalogs: `docs/plans/2026-11-12-1429-feat-euclid-dr1-crossmatch-plan.md`.
- Rollout precedents: `docs/plans/2026-12-10-1509-feat-gaia-dr4-crossmatch-plan.md` and `docs/plans/2026-12-13-1454-feat-roman-rapid-crossmatch-plan.md`.
- data.lsdb.io v0.1.35 release notes and astronomy-commons/data.lsdb.io#159.
- IRSA READMEs for `mer_catalogue_deep_mode` and `mer_catalogue_wide_mode` (row counts, 483 columns, 10 arcsec margin caches), and IRSA's Euclid DR1 overview for the DOIs.
- Planning research (2026-12-16): IRSA `hats.properties` for both new collections give `hats_order=8` and `hats_skymap_order=8` (the existing two are 6), and neither has `point_map.fits`. PROD alert counts against each collection's `partition_info.csv` and `skymap.fits`.
- Learnings: `docs/solutions/conventions/catalog-specific-payload-columns.md`, `docs/solutions/runtime-errors/` entries on catalog read resilience and failover.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **Two more tuples in the existing Euclid settings loop, placed after Wide and before Roman.** Names `euclid_dr1_mer_deep_mode` and `euclid_dr1_mer_wide_mode`, env prefixes `EUCLID_DR1_MER_DEEP_MODE_*` and `EUCLID_DR1_MER_WIDE_MODE_*`, and the existing `_EUCLID_MER_PAYLOAD_COLUMNS`, `match_mode: 'all'`, `max_matches: 10` and key columns (`crossmatch/project/settings.py:419-447`). Keeping Roman last keeps its "last in service" tests true on DEV. Governs R1-R4, R6.
- KTD2. **Switches default off where they are read.** `_env_enabled('EUCLID_DR1_MER_DEEP_MODE_ENABLED', default=False)` and the Wide Mode twin, as `GAIA_DR4_ENABLED` does (`settings.py:98-103`). The loop gains a per-entry credit URL (KTD4) and otherwise keeps its body. Local compose defaults them to `false` too, as for Gaia DR4 and Roman. Governs R11 (session-settled product decision: see the rollout Key Decision).
- KTD3. **Reported coverage-map order 8 for both new catalogs.** IRSA built them at order 8, and the footprint test already builds the coverage map from the skymap at the skymap's own order (`crossmatch/matching/catalog.py:325-376`); `/api/describe` must report the same order. Governs R9.
- KTD4. **Per-entry credit with the dataset DOI as the link.** The new entries' credit keeps `_EUCLID_CREDIT`'s text and replaces its URL with `https://doi.org/10.26131/IRSA676` (Deep Mode) or `https://doi.org/10.26131/IRSA674` (Wide Mode). The web catalogs page already renders one credit link per catalog (`crossmatch/web/templates/web/catalogs.html:63-68`), so no template change. Governs R5.
- KTD5. **The several-Euclid-catalogs note is built from the catalogs in service.** The chat note (`crossmatch/chat_mcp/tools.py:104-109`) fires when two or more Euclid entries are in service and names their releases. `/api/describe`'s source-ID meanings (`crossmatch/api/discovery.py:115-126`, assembled in `source_id_meanings()` at `:328-347`) get entries for the two new names, and their cross-reference sentence names the other Euclid catalogs in service instead of a fixed partner. A Euclid entry is recognized by a shared marker, such as a name prefix `euclid_dr1_mer_` or a flag on the entry; the implementer picks one and uses it in both places. Governs R8, R9.
- KTD6. **No API contract version bump.** The only bump (1.0.0 to 1.1.0) was for a schema change; Gaia DR4 and Roman added catalogs without one, and these change no field or meaning (`nearest_source_per_catalog` is already false). Governs R9.
- KTD7. **Column references generated, not hand-written.** `scripts/dump_catalog_columns.py` learns the two new names and env URLs and writes `docs/references/euclid_dr1_mer_deep_mode-columns.md` and `docs/references/euclid_dr1_mer_wide_mode-columns.md`; `_get_catalog`'s error message points at that exact path pattern (`crossmatch/matching/catalog.py:271-274`). Governs R9.

### Assumptions

- The local lsdb 0.12.0 still raises "Catalogs do not overlap" while building the graph, before any partition read, when a batch misses every partition (seen in lsdb 0.9.0 source; `crossmatch/tasks/crossmatch.py:671-677` treats it as success). The DEV night in R12 confirms it in practice.

---

## Implementation Units

### App PR (scimma/crossmatch-service)

### U1. Configure the two catalogs, off by default

**Goal:** Deep Mode and Wide Mode exist as catalogs that any cluster can switch on, and are absent everywhere by default.

**Requirements:** R1-R6, R11; AE3; KTD1-KTD4.

**Dependencies:** none.

**Files:**
- `crossmatch/project/settings.py`
- `docker/.env.example`, `docker/docker-compose.yaml` (both `celery-worker` and `web`)
- `kubernetes/charts/crossmatch-service/values.yaml`, `kubernetes/charts/crossmatch-service/templates/_helpers.yaml`, `kubernetes/dev-overrides.yaml.example`
- `deploy-contract.yaml`
- `crossmatch/tests/switched_catalogs.py`, new `crossmatch/tests/euclid_mer_modes.py` helper
- Tests: `crossmatch/tests/test_catalog_config.py`, `crossmatch/tests/test_provenance_builder.py`, `crossmatch/tests/test_api_describe.py`, `crossmatch/tests/test_web_pages.py`, `crossmatch/tests/test_crossmatch_provenance.py`

**Approach:**
1. In `settings.py`, add the two `_HATS_URL` settings next to `:44-51`, the two `_RELEASE` labels ("Euclid DR1 MER Deep Mode", "Euclid DR1 MER Wide Mode") next to `:60-61`, the two `_ENABLED` switches per KTD2, the two `_FOOTPRINT_MOC_ORDER` settings at 8 per KTD3, and the two loop tuples per KTD1 with per-entry credit per KTD4.
2. Mirror the Gaia DR4 / Roman pattern at every env site: `.env.example` comment, URL and `=false`; compose `:-false` in both services; chart values with "Off unless a cluster turns it on" and `_helpers.yaml` env entries in `crossmatch.env`; `dev-overrides.yaml.example` set to `true`.
3. In `deploy-contract.yaml`, mark both URLs and both switches `optional: true`, as for Gaia DR4 (`:254-269`).
4. Extend `switched_catalogs.py` so one call can switch on several env prefixes; the new helper returns the catalog list with both Mode catalogs on, and one with all four Euclid catalogs on.

**Patterns to follow:** Gaia DR4 and Roman switches (`settings.py:98-103`, `tests/gaia_dr4.py`, `tests/roman_rapid_rally.py`); the existing Euclid loop.

**Test scenarios:**
- Covers AE3. With default settings, neither `euclid_dr1_mer_deep_mode` nor `euclid_dr1_mer_wide_mode` is in `CROSSMATCH_CATALOGS`, `/api/describe`, provenance releases or the web catalogs page.
- With both switches on, the two entries sit after `euclid_dr1_mer_wide` and before Roman, read the IRSA `mer_catalogue_deep_mode` / `mer_catalogue_wide_mode` URLs, and carry `match_mode` `all`, `max_matches` 10, the Euclid payload columns and key columns.
- With both switches on, `/api/describe` reports each with its release label and `coverage_map.footprint_moc_order` 8.
- With both switches on, provenance records both releases, after Wide and before Roman when Roman is also on.
- With both switches on, the web catalogs page shows each catalog with the Euclid/IRSA credit text and a link to its own DOI URL; Deep and Wide still link to the ESA overview.
- Switching on only Deep Mode leaves Wide Mode out, and the reverse.
- An unparseable switch value (for example `maybe`) is refused at import, as for Gaia DR4.
- The existing Euclid switches still default to on and are unaffected by the new env vars.
- A skymap-only coverage map built from an order-8 skymap reports order 8 (variant of `test_catalog_moc_falls_back_to_the_skymap_when_there_is_no_coverage_map`).
- Assertions match whole names or name lists: "Euclid DR1 MER Deep" is a substring of "Euclid DR1 MER Deep Mode".

**Verification:** the default catalog list is unchanged; with the switches on, every catalog surface lists the new catalogs with the right URL, order, release and credit.

### U2. Name every Euclid catalog in service in the overlap texts

**Goal:** chat text, MCP instructions and `/api/describe` say a galaxy can appear in more than one Euclid catalog and name the ones this cluster serves.

**Requirements:** R7, R8, R9; AE1, AE2; KTD5.

**Dependencies:** U1.

**Files:**
- `crossmatch/chat_mcp/tools.py`
- `crossmatch/api/discovery.py`
- Tests: `crossmatch/tests/test_chat_mcp_tools.py`, `crossmatch/tests/test_api_describe.py`

**Approach:**
1. In `tools.py`, replace the fixed `{'euclid_dr1_mer_deep', 'euclid_dr1_mer_wide'} <= names` check with a count of Euclid entries in service; at two or more, the note says the same galaxy can appear in more than one Euclid catalog under different `object_id`s and names their releases. Update the docstring at `:80-87`. The MCP instructions and tool descriptions pick this up through `catalog_names_text()` (`crossmatch/chat_mcp/views.py:43-57`).
2. In `discovery.py`, add source-ID meanings for the two new names, in neutral wording (KD "Ship on the footprint evidence"), and build every Euclid entry's cross-reference sentence from the other Euclid catalogs in service.

**Test scenarios:**
- With the default Euclid pair in service, the chat note names Euclid DR1 MER Deep and Wide and says "more than one"; the old "both Euclid" wording is gone.
- With all four Euclid catalogs in service, the note names all four releases.
- With only one Euclid catalog in service, the several-sources note remains and the more-than-one note is absent (update `test_one_euclid_catalog_still_gets_the_several_sources_note`).
- With Deep Mode and Deep in service but Wide off, the note names exactly those two.
- `/api/describe` with all four in service: each Euclid source-ID meaning names the other three and none names a catalog not in service; with the defaults, Deep's names only Wide.
- With both Mode catalogs on, `/api/describe` gives them their own source-ID meanings, not the generic fallback (`discovery.py:343-346`).

**Verification:** no surface names a Euclid catalog the cluster does not serve, and every surface names all that it does.

### U3. Column references, glossary, design doc and release notes

**Goal:** the documentation lists the two new catalogs and what they add.

**Requirements:** R9, R10; KTD7.

**Dependencies:** U1.

**Files:**
- `scripts/dump_catalog_columns.py`
- New `docs/references/euclid_dr1_mer_deep_mode-columns.md`, `docs/references/euclid_dr1_mer_wide_mode-columns.md`
- `CONCEPTS.md` (HATS catalog list `:96-102`, Match `:115-116`)
- `scimma_crossmatch_service_design.md` (intro, env list, margin table, `all`-mode and registry bullets, env lines)
- `docs/developer.md` (catalog rollout steps `:110-131`, only where Euclid is named as a set)
- `docs/solutions/conventions/catalog-specific-payload-columns.md` (reference file list)
- `CHANGELOG.md` (`[Unreleased]` gains `### Added`)

**Approach:**
1. Add the two names and env URLs to `dump_catalog_columns.py` (`:49-80`, including the Euclid `NOTES` tuple) and generate the two reference files from IRSA.
2. In `CONCEPTS.md`, add both to the "on clusters that switch it on" clause and make the Euclid multi-match parenthetical cover all four.
3. In the design document, replace every "both Euclid catalogs" and "both under different `object_id`s" phrasing with the more-than-one wording, and add rows and env lines for the new catalogs.
4. Write one `### Added` paragraph in the style of the Roman entry (`CHANGELOG.md:56`) carrying R10: the two catalogs, off unless a cluster sets the switches, the sky they add (COSMOS for Deep Mode), and that Wide Mode's fields have had no Rubin alerts yet.

**Test expectation:** none -- documentation and a column-dump script; the reference files are generated output.

**Verification:** a reader of `CONCEPTS.md`, the design doc and the CHANGELOG can name all four Euclid catalogs and what the new two add.

### Gitops MR (ncsa-caps-rse/crossmatch-service-k8s-gitops)

**Waits on:** the app PR, merged and released with an image built: needed before this group can start, because the MR pins the release image and the env-contract check reads `deploy-contract.yaml` at the merged commit. This is a separate MR because it lives in another repository.

### U4. Switch both catalogs on in DEV

**Goal:** DEV runs the release with Deep Mode and Wide Mode on, so the R12 night can be measured.

**Requirements:** R12.

**Dependencies:** U1-U3 merged and tagged.

**Files (gitops repo):**
- `apps/crossmatch-service/values.yaml` (base `_hats_url`, `_release`, `_enabled: false` for both, next to the existing Euclid keys at `:577-582`)
- `apps/crossmatch-service/templates/_helpers.yaml` (env entries next to the existing Euclid ones)
- `apps/crossmatch-service/values-dev.yaml` (both `_enabled: true` next to `:112-116`, with a comment naming R12's measurements; `common.image.tag` to the release)
- `apps/dask/values-dev.yaml` (image tag to the release)
- `.gitlab-ci.yml` (`CONTRACT_REF` to the merged app commit)

**Approach:** mirror the Roman DEV MR. Keep PROD values untouched; PROD stays off by the app default.

**Test expectation:** none -- configuration; the MR's env-contract and alert-rules pipeline jobs are the check.

**Verification:** after ArgoCD syncs, `printenv` on celery-worker shows both switches `true`, `/api/describe` on DEV lists both catalogs, and the first DEV batch with COSMOS alerts logs Deep Mode matches.

---

## Verification Contract

- Full suite, in-container: `docker compose --env-file docker/.env -f docker/docker-compose.yaml run --rm --no-deps -e BABAMUL_ENABLED=false celery-worker sh -c 'pip install -q -r requirements.dev.txt >/dev/null 2>&1; python -m pytest -q'`.
- Format only changed hunks with `black -S`; never run black over whole existing files.
- The upstream PR's CI (pytest and lock-drift) must be green; a PR with no checks reported is not green.
- After U4: the R12 DEV night is read by the maintainer (or the agent on request) with the existing post-night queries: batch runtime against the 480 s soft and 600 s hard limits (the earlier Euclid DEV peak was 375 s), Dask worker peak memory, Euclid read errors, and Deep Mode matches on COSMOS alerts.

## Definition of Done

- U1-U3 merged on scimma/crossmatch-service, with all scenarios above passing and the full suite green.
- With default settings, nothing a PROD user sees changes apart from the "more than one" wording.
- U4 opened as a ready MR after the release, with a passing pipeline; DEV runs both catalogs after the maintainer merges.
- No abandoned-attempt code, stray debug output or whole-file reformatting in the diff.

