---
title: Roman RAPID Transient Crossmatch - Plan
type: feat
date: 2026-12-13
topic: roman-rapid-crossmatch
artifact_contract: ce-unified-plan/v1
product_contract_source: ce-brainstorm
execution: code
---

# Roman RAPID Transient Crossmatch - Plan

## Goal Capsule

- **Objective:** A consumer vetting a Rubin transient can see when Roman also detected a transient at the same position, from the same payload, API and chat connector that already carry its Gaia, DES, DELVE, SkyMapper and Euclid matches. This answers GitHub issue scimma/crossmatch-service#148 ("Investigate use of LSDB Roman data").
- **Means:** a new `roman_rapid_rally` catalog entry read from the SLAC and UW copies through the existing multi-URL failover, behind a per-catalog switch that defaults to off (KTD1, KTD2).
- **Product authority:** Only the RAPID diaObject table is in scope. The Roman commissioning prompt catalogs, the RAPID injected test sets and RAPID diaSource-level matching are not active scope (see Scope Boundaries).
- **Open blockers:** None for planning or for turning the catalog on in DEV. Turning it on in PROD waits on R12.
- **Stop conditions:** stop and ask if neither Roman copy is reachable from the DEV or PROD clusters, if the published diaObject schema drops a column R6 names, or if meeting a requirement would need a new dependency (which would require re-pinning against the Dask cluster).
- **Execution profile:** two deliveries. The app PR on scimma/crossmatch-service (U1-U4). Then one gitops MR on ncsa-caps-rse/crossmatch-service-k8s-gitops (U5), which waits on the app PR's merge because its CI pins the app's deploy contract to a merged commit. The release tag, the DEV image bump and the later PROD switch-on (R12) follow the usual release flow and are not units here.
- **Product Contract preservation:** Product Contract unchanged. Its four Outstanding Questions, all deferred to planning (catalog name and release label, footprint order, filterable columns, CHANGELOG and column reference), are answered by KTD1, KTD3, KTD4 and U4 and were removed from the contract.
- **Who finishes:** Claude implements, pushes feature branches to the `bot` remotes and opens the upstream PR and GitLab MR. The maintainer merges, tags the release and decides the PROD switch-on.

---

## Product Contract

### Summary

Roman RAPID diaObject becomes a new crossmatch catalog, so a Rubin transient that coincides with a Roman difference-imaging transient carries that Roman object as a match.
Each Rubin object keeps only the nearest Roman diaObject within the service's match radius, with Roman's summary of that object and no light curve.
The catalog is off by default, on in DEV with the release, and on in PROD only when the maintainer flips it after a clean DEV night.

### Problem Frame

Roman's RAPID pipeline has started publishing difference-imaging transients, and the LSDB team imported them to data.lsdb.io on 2026-12-10. Some Rubin transients in the COSMOS and Euclid Deep Field South (EDFS) Deep Drilling Fields were also caught by Roman. A detection by a second, independent observatory is strong evidence that a Rubin transient is real and worth follow-up, and today the service gives a consumer no way to see it.

The overlap is narrow. As of 2026-12-13, PROD had seen 1,098,377 Rubin objects. 6,685 of them fall in the COSMOS and EDFS fields, and 1,796 of those (about 0.2% of all PROD objects) have a RAPID diaObject within 1 arcsec. No other Roman field overlaps a Rubin alert so far, and the northern fields (Kepler, M13) never can, since Rubin's northernmost object is at Dec +9.7.

The data is young. data.lsdb.io labels the RAPID output "preliminary, unvetted" and rebuilt it in place on 2026-12-10. RAPID's association is also fragmented. At one Rubin position there are often many Roman diaObjects within 1 arcsec, most with a single detection from the same night: 76% of matched rows had one detection, and one position had 44 diaObjects.

### Key Decisions

- **Match Roman RAPID transients, not the commissioning source catalogs.** A Rubin-plus-Roman transient coincidence is the most useful joint signal. The commissioning catalogs are static per-visit detections that STScI recommends for testing only. Governs R1. (session-settled: user-directed — chosen over findings-only, the commissioning catalogs, and both families: the transient coincidence is the joint Rubin-Roman value, and the commissioning data is test-grade and repeats each source once per visit)
- **Keep the single nearest diaObject, whatever its detection count.** The service makes no science cut on unvetted data. The detection count and time span in the payload let consumers judge a one-detection fragment. Governs R3, R4. (session-settled: user-directed — chosen over nearest-with-2+-detections and over several-per-object: simplest, no cut that would need revisiting once RAPID is vetted, and no stored near-duplicates)
- **Payload is Roman's per-object summary plus per-filter mean fluxes, with no light curve.** The service holds no light curves; the diaObject ID lets a consumer go to RAPID for them. Governs R6, R7. (session-settled: user-directed — chosen over summary-only and over flattening the light curve into the payload: per-filter means and photo-z help vetting, light curves break the service's no-light-curve line)
- **Off by default; on in DEV with the release; PROD on the maintainer's call after a clean DEV night.** There is no external trigger to wait for. Governs R10, R11, R12. (session-settled: user-directed — chosen over waiting for vetted RAPID data and over turning on in both clusters at once: early DEV exposure without putting unvetted data in front of PROD consumers by default)
- **Read the SLAC copy first and the UW copy (data.lsdb.io) second.** Same reasoning as Gaia DR4: the UW servers have repeatedly failed to serve SkyMapper. Governs R8.
- **Stored matches are not re-checked when RAPID is rebuilt.** A match records the diaObject that existed when the batch ran. The describe and connector text warning (R9) is the mitigation, not re-matching.

### Requirements

**Matching**

- R1. The service crossmatches each Rubin batch against the Roman RAPID Rally diaObject table as one more catalog, alongside the existing catalogs.
- R2. Matching uses the service's existing match radius (`CROSSMATCH_RADIUS_ARCSEC`, 1 arcsec today); the Roman catalog gets no radius of its own.
- R3. A Rubin object stores at most one Roman match: the nearest diaObject within the radius.
- R4. No diaObject is excluded for its detection count, its survey (`dataset`), or its reliability.
- R5. A batch with no objects in a Roman field skips the Roman read, as other catalogs do when the batch misses their footprint.

**Payload**

- R6. A Roman match carries: the diaObject ID, its RA and Dec, its survey (`dataset`), its detection and alert counts, its first and last detection MJD, its photo-z and photo-z error, and its mean PSF flux and mean-flux error in each of Roman's eight filters (F062, F087, F106, F129, F146, F158, F184, F213).
- R7. A Roman match carries no per-detection or forced-photometry light curve.

**Data source**

- R8. The catalog is read from the SLAC copy first and the data.lsdb.io (UW) copy second, through the existing multi-URL failover.

**Describing the catalog**

- R9. The API describe output and the chat connector text name the Roman catalog and state that it is preliminary and unvetted, covers only the Roman Rally fields (in practice, the COSMOS and EDFS Deep Drilling Fields for Rubin), may be rebuilt upstream, and is matched nearest-only, so a match may be a single-detection fragment.

**Rollout**

- R10. A per-catalog switch turns the Roman catalog on or off; when it is off, the service behaves as it does today.
- R11. The switch defaults to off. DEV turns it on in the gitops change that ships the release.
- R12. PROD turns it on in its own gitops change, only after DEV has run at least one Rubin night that included COSMOS or EDFS alerts, with no Roman read errors and matches stored as R6 describes.

### Acceptance Examples

- AE1. **Covers R3, R4.** **Given** a Rubin object with twelve Roman diaObjects within 1 arcsec, most with one detection, **when** the batch runs, **then** exactly one Roman match is stored, the nearest, even if it has a single detection.
- AE2. **Covers R1, R5.** **Given** a batch whose objects are all outside the Roman Rally fields, **when** it runs, **then** no Roman data is read and no Roman matches are stored, and the batch otherwise behaves as before.
- AE3. **Covers R10.** **Given** the switch is off, **when** a batch with COSMOS objects runs, **then** no Roman matches are stored, and the describe output and chat connector text do not list the Roman catalog.
- AE4. **Covers R8.** **Given** the SLAC copy is unreachable, **when** a batch with EDFS objects runs, **then** the Roman catalog is read from data.lsdb.io and matches are stored as usual.
- AE5. **Covers R6, R7.** **Given** a stored Roman match, **when** a consumer reads it through the API, **then** it shows the R6 fields and no light-curve arrays.

### Scope Boundaries

- Roman commissioning prompt catalogs (13 programs). Deferred: they cover only a few small fields, repeat each source once per visit (a median of 4 to 18 rows per Rubin object), and STScI says they are for testing only.
- RAPID injected test sets (`roman_rapid_rally_injected_dia_object`, `roman_rapid_rally_injected_dia_source`). Never matched; they are synthetic.
- RAPID diaSource-level matching. Deferred; the diaObject summary covers it.
- Detection-count, survey or reliability cuts on Roman matches. Revisit once RAPID is vetted.
- Re-matching or invalidating stored Roman matches when RAPID is rebuilt.
- A comment on issue #148. This plan is the record of the investigation unless the maintainer asks for one.

### Dependencies / Assumptions

- The RAPID diaObject table stays at its current data.lsdb.io paths: `http://slac.data.lsdb.io:10942/lsdb/roman/roman_rapid_rally_dia_object` and `https://data.lsdb.io/hats/roman_rapid_rally_dia_object`. A rebuild in place keeps the paths but may change diaObject IDs and values.
- Both copies are reachable from the DEV and PROD clusters. Gaia DR4 already reads from the same SLAC host from DEV; reachability from PROD is to be checked before R12.
- As RAPID adds fields, coverage grows without a code change, and the R9 text about which fields are covered becomes stale.

### Sources / Research

- Grounding dossier, with the catalog list, field extents, PROD overlap counts and the fragmentation numbers: `docs/grounding/roman-lsdb-data.md`.
- data.lsdb.io catalog entries: astronomy-commons/data.lsdb.io `data/Roman/Rapid/Rally_alerts,_diaObject_with_light_curves/catalog.json`.
- Precedent for a switched, multi-URL catalog: `docs/plans/2026-12-10-1509-feat-gaia-dr4-crossmatch-plan.md` (scimma/crossmatch-service#153).
- Per-catalog payload column convention: `docs/solutions/conventions/catalog-specific-payload-columns.md`.

---

## Planning Contract

### Key Technical Decisions

- KTD1. **One new `CROSSMATCH_CATALOGS` entry, `roman_rapid_rally`, appended after the Euclid catalogs.** The name is the data product (RAPID's Roman Rally output), so a later vetted RAPID survey release can be a different catalog without a rename. Release label default `Roman RAPID Rally (preliminary)`. It follows the Gaia DR4 entry's shape in `crossmatch/project/settings.py` with no new matching code: `match_mode` stays the default `nearest` (R3, R4), and `source_id_column` is `diaObjectId`, so the Roman ID lands in `catalog_source_id` as a decimal string, as other int64 IDs do (`crossmatch/tasks/crossmatch.py:252`).
- KTD2. **Switch and URL settings mirror Gaia DR4.** `ROMAN_RAPID_RALLY_ENABLED = _env_enabled(..., default=False)`, `ROMAN_RAPID_RALLY_HATS_URL` defaulting to `http://slac.data.lsdb.io:10942/lsdb/roman/roman_rapid_rally_dia_object,https://data.lsdb.io/hats/roman_rapid_rally_dia_object`, and `ROMAN_RAPID_RALLY_RELEASE`. The entry is added only when the switch is on, so every surface that reads `CROSSMATCH_CATALOGS` (matching, provenance, describe, chat, web) omits it when off (R10, R11). Covers R8.
- KTD3. **Footprint coverage-map order 11 (about 1.7 arcmin), matching the catalog's own coverage map.** `footprint_moc_order` changes no matching; `/api/describe` reports it as the resolution at which `searched` was judged, so it must equal the max order of the catalog's `hc_structure.moc`, which comes from its order-11 point map (43 KB, `hats_skymap_order=11`). The U1 live check confirms the value. The point map is small, so no `skip_point_map` is needed. R5 needs no new code: lsdb raises "Catalogs do not overlap" from partition metadata before reading data, and `crossmatch/matching/failover.py` already treats that as a served read with no matches.
- KTD4. **Filterable columns: `nDiaSources` (unit `count`) and `photoZ` (unit `dimensionless`).** Filtering on `nDiaSources` lets a consumer apply the detection cut the service deliberately does not make (R4). Chat key columns: `nDiaSources`, `firstDiaSourceMjd`, `lastDiaSourceMjd`, `dataset`, `photoZ`.
- KTD5. **The R9 caveats live in two places that already exist for per-catalog text.** `_SOURCE_ID_MEANINGS['roman_rapid_rally']` in `crossmatch/api/discovery.py` says the ID is a Roman RAPID diaObjectId, unrelated to Rubin's diaObjectId, and carries the preliminary/unvetted, Rally-fields-only, rebuilt-upstream and single-detection-fragment warnings. `catalog_names_text()` in `crossmatch/chat_mcp/tools.py` gains a note, shown only when the catalog is in service, that the Roman catalog is preliminary and unvetted, covers only the Roman Rally fields, may be rebuilt upstream, and lists only the nearest Roman transient, which may be a single-detection fragment. No new describe field is added.
- KTD6. **Tests see the switched-on catalog list through a generic subprocess helper.** `crossmatch/tests/gaia_dr4.py` builds the list with one env var set; this work generalizes that into a helper that takes the switch names, keeps `catalogs_with_gaia_dr4()` as a thin wrapper, and adds `catalogs_with_roman_rapid_rally()`.

### Assumptions

- PSF flux units follow RAPID's own schema; the column reference generated in U4 records whatever units the build declares, and the payload passes values through unchanged.
- `lsdb.open_catalog(url, columns="all")` on this nested catalog lists the flat object columns R6 names, so `_get_catalog`'s up-front column check works unchanged; U1's live check confirms it.
- SLAC egress from DEV is already proven for Gaia DR4 (same host and port). PROD egress is checked before R12, as it was for Gaia DR4.

### Risks

| Risk | Mitigation |
|---|---|
| RAPID is rebuilt with a changed schema and a payload column disappears | `_get_catalog` fails loudly naming the column; the batch records the catalog as failed and the other catalogs still publish. The switch can turn the catalog off without a release. |
| UW host flakiness (the SkyMapper problem) | SLAC is first in the failover list (KTD2). |
| Consumers read a one-detection fragment as a confirmed Roman transient | R9 caveats (KTD5) and `nDiaSources` in the payload and filters (KTD4). |

---

## Implementation Units

### U1. Settings entry and switch

- **Goal:** `roman_rapid_rally` exists in `CROSSMATCH_CATALOGS` exactly when `ROMAN_RAPID_RALLY_ENABLED` is true.
- **Requirements:** R1-R8, R10, R11; KTD1-KTD4.
- **Files:** `crossmatch/project/settings.py`, `crossmatch/tests/gaia_dr4.py` (generalized per KTD6), new `crossmatch/tests/roman_rapid_rally.py`, `crossmatch/tests/test_catalog_config.py`.
- **Approach:** add the URL, release, MOC order and enabled settings beside Gaia DR4's; append the entry when enabled. Settings name columns in upstream-native case (as every catalog entry does); published payload keys and public filter names are those names lowercased (`ndiasources`, `photoz`, `f062psffluxmean`). The payload columns are `ra`, `dec`, `dataset`, `nDiaSources`, `nAlerts`, `firstDiaSourceMjd`, `lastDiaSourceMjd`, `photoZ`, `photoZErr` and `F{062,087,106,129,146,158,184,213}PsfFluxMean` plus `...PsfFluxMeanErr` (upstream-native case). The existing validators run on it unchanged.
- **Test scenarios:**
  - Default settings: no `roman_rapid_rally` entry, catalog list identical to today.
  - Switch on: one entry, last in the list, `match_mode` nearest, `source_id_column` `diaObjectId`, `hats_urls` SLAC then UW, release label and MOC order 11.
  - Payload columns are exactly the 25 R6 columns, with no nested light-curve column (R7).
  - Filter and key columns validate (each is a payload column; units present).
  - `ROMAN_RAPID_RALLY_ENABLED=maybe` raises `ImproperlyConfigured`.
  - `ROMAN_RAPID_RALLY_HATS_URL` override with one URL yields one-entry `hats_urls`.
- **Verification:** the U1 tests pass, and the live check in the Verification Contract passes.

### U2. Describe and chat connector text

- **Goal:** consumers see the R9 caveats wherever the catalog is named, and nothing changes when it is off.
- **Requirements:** R9, R10; KTD5.
- **Files:** `crossmatch/api/discovery.py`, `crossmatch/chat_mcp/tools.py`, `crossmatch/tests/test_api_describe.py`, `crossmatch/tests/test_chat_mcp_tools.py`.
- **Approach:** add the source-id meaning; extend `catalog_names_text()` with the Roman note behind a name check, following the Euclid note.
- **Test scenarios:**
  - Switch on: `/api/describe` lists `roman_rapid_rally` with `match_mode` nearest, its filterable fields, and a source-id description that names Rubin's diaObjectId as unrelated and says preliminary, unvetted, Rally fields only, may be rebuilt, and may be a single-detection fragment.
  - Switch on: `catalog_names_text()` includes the release label and a Roman note that says preliminary, unvetted, Rally fields only, may be rebuilt upstream, and nearest-only so possibly a single-detection fragment (each asserted).
  - Switch off: neither describe nor `catalog_names_text()` mentions Roman.
- **Verification:** the U2 tests pass.

### U3. Filters, web page and provenance surfaces

- **Goal:** the API filter registry, web catalog list and provenance carry the Roman catalog when on.
- **Requirements:** R1, R6, R10; KTD4.
- **Files:** `crossmatch/tests/test_api_filters.py` (also the AE5 API read-back scenario), `crossmatch/tests/test_web_pages.py`, `crossmatch/tests/test_provenance_builder.py`. No production code change is expected; these surfaces read `CROSSMATCH_CATALOGS`.
- **Approach:** tests only, using the KTD6 helper with `override_settings`, mirroring the Gaia DR4 tests in the same files.
- **Test scenarios:**
  - A filter on the Roman catalog's `ndiasources` with a minimum of 2 is accepted and keeps only objects whose Roman match has `ndiasources` of 2 or more; `photoz` filters as a number.
  - The web page lists the Roman release label when on and omits it when off.
  - A stored `roman_rapid_rally` match whose payload holds the R6 keys is returned through the object lookup API with exactly those keys under `catalog_payload` and no array-valued field (AE5).
  - Provenance records `{name: roman_rapid_rally, release: Roman RAPID Rally (preliminary), match_mode: nearest}` when on and nothing for it by default; no HATS URL appears (provenance never carries URLs; see `crossmatch/core/provenance.py` `catalog_releases`).
- **Verification:** the U3 tests pass.

### U4. Deploy wiring and documentation

- **Goal:** clusters can set the switch and URL, and the catalog is documented.
- **Requirements:** R8, R10, R11.
- **Files:** `deploy-contract.yaml`, `docker/docker-compose.yaml` (both services; enabled default false), `docker/.env.example`, `kubernetes/charts/crossmatch-service/values.yaml`, `kubernetes/charts/crossmatch-service/templates/_helpers.yaml`, `kubernetes/dev-overrides.yaml.example`, `scripts/dump_catalog_columns.py`, new `docs/references/roman_rapid_rally-columns.md`, `CONCEPTS.md` (HATS catalog entry), `scimma_crossmatch_service_design.md` (catalog sections and env list), `docs/solutions/conventions/catalog-specific-payload-columns.md`, `CHANGELOG.md` (`[Unreleased]`).
- **Approach:** mirror each Gaia DR4 wiring line; generate the column reference with `scripts/dump_catalog_columns.py`. In the design doc's description of the published match message, state for stream consumers that `roman_rapid_rally` matches are preliminary and unvetted, cover only the Rally fields, may cite a diaObjectId a later upstream rebuild removes, and may be single-detection fragments, and that `catalog_payload.ndiasources` is the field to filter on. The published message itself gains no caveat field (the payload is settled per R6).
- **Test expectation:** none -- config and docs; the deploy-contract is checked by the gitops `env-contract` CI job in U5.
- **Verification:** `docker compose config` renders; the full suite passes in the container.

### U5. Gitops wiring (ncsa-caps-rse/crossmatch-service-k8s-gitops)

- **Waits on:** the app PR (U1-U4) merging, because `.gitlab-ci.yml` `CONTRACT_REF` must name a merged app commit. The MR can open earlier and take the `CONTRACT_REF` bump as a follow-up commit.
- **Goal:** DEV turns the catalog on and PROD keeps it off explicitly (R11, R12).
- **Requirements:** R8, R11, R12.
- **Files:** `apps/crossmatch-service/templates/_helpers.yaml` (`provenance.env`: URL, release, enabled), `apps/crossmatch-service/values.yaml` (defaults, enabled false), `apps/crossmatch-service/values-dev.yaml` (enabled true), `apps/crossmatch-service/values-prod.yaml` (enabled false), `.gitlab-ci.yml` (`CONTRACT_REF`).
- **Approach:** mirror gitops commit c0bbee7 (the Gaia DR4 wiring). Older images ignore the new variables, so merge order against the image bump does not matter.
- **Test expectation:** none -- config; the MR pipeline (`env-contract`, alert rules) is the check.
- **Verification:** MR pipeline green.

---

## Verification Contract

| Check | Command | Applies to |
|---|---|---|
| Full test suite | `docker compose --env-file docker/.env -f docker/docker-compose.yaml run --rm --no-deps celery-worker sh -c 'pip install -q -r requirements.dev.txt && python -m pytest'` | U1-U4 |
| Formatting | `black` on new or changed Python files only, without reformatting untouched code | U1-U4 |
| Live catalog check | one-off script in the app image with the switch on, not committed. (a) For each copy alone and for the default two-URL list: open through `_get_catalog`, confirm `hc_structure.moc` max order is 11, crossmatch the PROD DDF sample through the matching entry point, and build match records with the `tasks/crossmatch.py` record builder; expect one record per matched object, each the minimum-separation candidate among all diaObjects within 1 arcsec (checked against an `n_neighbors=100` crossmatch), with exactly the R6 payload keys and no array values (AE1, AE5). (b) Positions outside every Rally field return no matches and no failed-catalog outcome (AE2). (c) A URL list whose first entry is unreachable (`http://127.0.0.1:9/x`) followed by the UW copy reads from UW (AE4). | U1 |
| Compose render | `docker compose -f docker/docker-compose.yaml config` | U4 |
| Upstream CI | GitHub Actions on the app PR, including lock-drift | U1-U4 |
| Gitops CI | MR pipeline on ncsa-caps-rse/crossmatch-service-k8s-gitops | U5 |

---

## Definition of Done

- U1-U4 merged upstream with CI green; U5 MR open with a green pipeline and `CONTRACT_REF` pointing at the app merge commit.
- With the switch off, the service's catalog list, describe output and connector text are unchanged (AE3).
- With the switch on, the live check passes parts (a)-(c): one nearest Roman match record per matched DDF object with the R6 payload and no light curve, no read for non-Rally positions, and UW fallback when the first copy is unreachable (AE1, AE2, AE4, AE5 at the record level). The U3 API test covers AE5 at the API.
- `CHANGELOG.md` `[Unreleased]` names the new catalog and switch.
- No abandoned-attempt code or debug scripts remain in the diff.

---

## Deferred / Open Questions

### From 2026-12-13 review

- **Does the public Hopskotch stream need an in-band caveat before PROD switch-on (R12)?** Published match messages carry `catalog_name` and `catalog_payload` but no release label or provenance, so stream consumers who never read `/api/describe` see Roman matches with no in-band warning. This plan documents the caveats for stream consumers (U4) and keeps the published message unchanged, as the settled payload decision (R6) requires. Adding an in-band marker would revisit that decision and change the shape of a public message, so it is the maintainer's call at R12, not part of this implementation. It does not block U1-U5.
