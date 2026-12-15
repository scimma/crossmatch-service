# Grounding: add Euclid DR1 MER Wide Survey HATS catalog as a crossmatch catalog

Extraction only. Paths relative to repo root `crossmatch-service (this repo)`
unless prefixed `gitops/` (= sibling `../crossmatch-service-k8s-gitops/`). No existing "euclid" mention anywhere in the repo (grep -i).

## 1. Catalog configuration (crossmatch/project/settings.py)
- settings.py:26-29 per-catalog URL env vars:
  `GAIA_HATS_URL = os.getenv('GAIA_HATS_URL', 's3://stpubdata/gaia/gaia_dr3/public/hats')`
  `DES_HATS_URL = ... 's3://stpubdata/mast/public/des/hats/des_y6_gold'`
  `DELVE_HATS_URL = ... 's3://stpubdata/mast/public/delve/hats/delve_dr3_gold'`
  `SKYMAPPER_HATS_URL = os.getenv('SKYMAPPER_HATS_URL', 'https://data.lsdb.io/hats/skymapper_dr4/catalog')`
- settings.py:30-36 release labels: "Catalog release labels reported as provenance (KTD7). Configured labels, not
  read from the HATS build, so the web tier and API never open LSDB to report them. Change a label together with its
  HATS URL when a new release is served." e.g. `SKYMAPPER_RELEASE = os.getenv('SKYMAPPER_RELEASE', 'SkyMapper DR4')`
- settings.py:66-77 footprint MOC order: "Max HEALPix order of each served catalog's HATS coverage map
  (hc_structure.moc), reported by api/describe ... Configured, like the release labels ... change it together with the
  HATS URL. Order 8 is about 14 arcmin pixels, 6 about 55, 10 about 3.4." Defaults: Gaia 8, DES 6, DELVE 10, SkyMapper 8.
- settings.py:78 `CROSSMATCH_RADIUS_ARCSEC = float(os.getenv('CROSSMATCH_RADIUS_ARCSEC', '1.0'))`
- settings.py:80-240 `CROSSMATCH_CATALOGS` entry shape (gaia_dr3 shown at :81-131): keys `name`, `hats_url`, `release`,
  `footprint_moc_order`, `source_id_column`, `ra_column`, `dec_column`, `payload_columns`, `key_columns`,
  `filter_columns`, optional `derived_filter_columns`.
  - :89-90 "Core payload columns (upstream-native case; Gaia is lowercase). Lowercasing for the published payload happens at build time."
  - :103-105 key_columns: "Key values shown per coincident source by the chat connector (KTD10): a subset of payload_columns"
  - :109-111 filter_columns: "Columns the API can filter on (R13; KTD9): a subset of payload_columns (upstream-native case)
    with their units, served as gaia_dr3.<column>_min/_max over the stored (lowercased) payload keys."
- settings.py:213-239 smallest entry (SkyMapper):
  ```
  'name': 'skymapper_dr4', 'hats_url': SKYMAPPER_HATS_URL, 'release': SKYMAPPER_RELEASE,
  'footprint_moc_order': SKYMAPPER_FOOTPRINT_MOC_ORDER,
  'source_id_column': 'object_id', 'ra_column': 'raj2000', 'dec_column': 'dej2000',
  # ... Only PSF photometry exists here; no shape or photo-z columns.
  'payload_columns': [ # brightness / location / classification / quality groups ... ],
  'key_columns': ['g_psf', 'r_psf', 'class_star'],
  # No filterable columns (R13 names none for SkyMapper).
  'filter_columns': {},
  ```
- settings.py:243-373 import-time validators: `_validate_catalog_releases` ("needs a non-empty 'release' label"),
  `_validate_footprint_moc_orders`, `_validate_filter_columns`, `_validate_key_columns`.
- settings.py:452-459 "Resilience for transient remote HATS catalog reads (data.lsdb.io drops connections mid parquet
  read ...)" `CROSSMATCH_READ_RETRIES` default 3, `CROSSMATCH_READ_RETRY_BACKOFF_SECONDS` default 1.0.

## 2. Loading / validating (crossmatch/matching/catalog.py)
- catalog.py:13-15 "The HATS catalogs for DES/DELVE/SkyMapper are served over HTTP from data.lsdb.io, which
  intermittently drops the connection mid parquet range read." (comment predates the DES/DELVE S3 move)
- catalog.py:29-37 `_TRANSIENT_READ_SIGNATURES` = ServerDisconnectedError, ServerTimeoutError, ClientConnectionError,
  ClientOSError, ClientPayloadError, ConnectionResetError, FileNotFoundError.
- catalog.py:119 `_ALERT_COLUMNS = {'uuid', 'lsst_diaObject_diaObjectId', 'ra_deg', 'dec_deg'}` ("guards future additions")
- catalog.py:122-135 `_load_columns`: source-id/RA/Dec triple plus `payload_columns`, deduplicated.
- catalog.py:161-174:
  ```
  # open_catalog with no `columns` loads only the catalog's *default*
  # columns, so introspect the full schema with columns="all".
  available = set(lsdb.open_catalog(url, columns="all").columns)
  ... raise ValueError(f"{name}: requested columns not found in catalog schema: {missing}. Check name/case against docs/references/{name}-columns.md.")
  _catalog_cache[name] = lsdb.open_catalog(url, columns=requested)
  ```
  No `storage_options` passed anywhere (grep of crossmatch/ finds none); `s3fs` is unpinned at requirements.base.txt:38.
- catalog.py:196-218 `catalog_moc`: reads `hc_structure.moc`; raises `CatalogCoverageUnavailable` "HATS catalog has no
  coverage map (moc); per-object footprint outcomes cannot be recorded for it".
- catalog.py:247-256 crossmatch call: `n_neighbors=1, radius_arcsec=settings.CROSSMATCH_RADIUS_ARCSEC,
  suffixes=('_alert', '_catalog'), suffix_method='overlapping_columns'`, run under `_read_with_retry`.

## 3. Batch loop, footprint, resilience (crossmatch/tasks/crossmatch.py)
- crossmatch.py:37 `CATALOG_NO_OVERLAP = 'no_overlap'`
- crossmatch.py:633-639 "Crossmatch against each configured catalog sequentially. Best-effort resilience (R1/R2): one
  persistently-failing catalog is skipped, not fatal. The >=1-success guard (R3) below still fails the whole batch closed
  when EVERY catalog errored"
- crossmatch.py:656-663 "No spatial overlap is normal, not an error: the batch footprint misses this catalog's footprint
  (e.g. DES's southern-only sky). Counts as a success" -- matched on `"Catalogs do not overlap" in str(exc)`.
- crossmatch.py:664-669 deterministic errors (bad/missing/colliding column ValueError, version skew) "must still fail loud".
- crossmatch.py:375-391 `_provenance_content`: `'catalogs': catalog_releases()` hashed into the provenance set.
- Plan 2026-07-20-003 (single-catalog resilience) :56-66: R1 skip persistently failing catalog; R2 alerts still
  published; R3 zero successes fails batch; R4 record skipped catalogs per alert; R5 observable to operators.

## 4. Payload columns and publishing
- matching/payload.py:47-66 `build_catalog_payload(values, payload_columns)` -> `col.lower(): _to_json_scalar(values.get(col))`;
  "missing values ... None (stable key set per catalog)".
- docs/solutions/conventions/catalog-specific-payload-columns.md (applies_when: "Adding a new HATS catalog to
  CROSSMATCH_CATALOGS"): "1. Source-native casing in the config." "2. No code-driven derivation." "3. `payload_columns`
  is a load-time gate, not just a publish-time selector." "4. `source_id_column`, `ra_column`, `dec_column` follow the
  same case rule." "5. No collision with alert columns."
- scimma_crossmatch_service_design.md:615 `catalog_payload` keys "are the lowercased upstream-native column names
  declared in settings.CROSSMATCH_CATALOGS[*].payload_columns"; `catalogs_skipped`/`partial` are batch-level fields.
- docs/references/skymapper_dr4-columns.md:1-5 format: "Configured URL", "Resolved catalog root", "Total columns: **122**",
  then `| # | Column | Arrow dtype |` table. Generated by scripts/dump_catalog_columns.py:1-4 ("Reads the HATS
  `_common_metadata` file from every catalog's HATS directory and writes a per-catalog markdown reference").

## 5. How the last additions were done
- docs/plans/2026-03-23-002-feat-add-skymapper-dr4-crossmatch-plan.md:13 "Config-only change following the same pattern
  as DELVE DR3 Gold. No code changes to matching or task modules."
- same plan :19-26 acceptance: env var + CROSSMATCH_CATALOGS entry in settings.py; env in docker/docker-compose.yaml;
  docker/.env.example; Helm `_helpers.yaml` crossmatch.env; Helm values.yaml; kubernetes/dev-overrides.yaml.example;
  design doc §7.3. (DELVE plan 2026-03-23-001 :12-19 identical list.)
- Those 2026-03 additions predate per-catalog `payload_columns` (PR #44), `release`, `footprint_moc_order`,
  `key_columns`, `filter_columns` (see sections 1/6 for where those now surface).
- docs/plans/2026-07-20-002-fix-des-delve-s3-catalog-access-plan.md:45-47 "Gaia DR3 reads reliably ... because it is
  served from a public AWS S3 bucket (`s3://stpubdata/...`), not `data.lsdb.io`. DES Y6 Gold and DELVE DR3 Gold also have
  public (anonymous) S3 mirrors; SkyMapper DR4 does not (HTTPS only)."
- same plan :106-107 "KD2. Anonymous/public S3 access only -- no credentials, secrets, or requester-pays"
- same plan :139-143 "KTD4 -- add `storage_options` only if U1 proves them necessary. If the plain anonymous read fails,
  the likely cause is bucket region (not credentials). Apply any needed options to **both** `open_catalog` calls"
- docs/solutions/integration-issues/hats-catalog-read-flaky-endpoint-filenotfounderror.md:2 "A flaky data.lsdb.io read
  surfaces as FileNotFoundError for a file that exists, and stalls the whole pipeline". (Since consolidated into
  `docs/solutions/integration-issues/hats-catalog-read-transient-disconnect-fsspec-typeerror.md`.)

## 6. Where catalog names surface to users
- core/provenance.py:103-123 `catalog_releases()` -> `[{'name': ..., 'release': ...}]` "in configured order".
- web/config.py:106-125 `catalogs()` -> name, source/ra/dec columns, `published_columns` (lowercased payload_columns).
- web/templates/web/api.html:60-61 and :193 iterate `api.catalogs` (name, release, source_id_column);
  web/templates/web/api.md:26-30; base.html:94-95 "Catalogs" nav page (`web:catalogs`).
- api/discovery.py:87-107 `_SOURCE_ID_MEANINGS` hard-coded per catalog name; "A catalog not listed here is described
  from its configured source-id column."
- api/summary.py:371-373 `catalog_names()` from CROSSMATCH_CATALOGS; used as enum at chat_mcp/tools.py:438.
- chat_mcp/tools.py:77 hard-coded `_CATALOGS = 'Gaia DR3, DES Y6 Gold, DELVE DR3 Gold and SkyMapper DR4'`
- chat_mcp/tools.py:389-391 hard-coded "Catalog names: Gaia DR3 is gaia_dr3, DES is des_y6_gold, DELVE is
  delve_dr3_gold, SkyMapper is skymapper_dr4"
- MCP server instructions (live DEV/PROD) say: "which Gaia DR3, DES Y6 Gold, DELVE DR3 Gold and SkyMapper DR4 sources coincide".
- CONCEPTS.md:75-79 "HATS catalog ... Gaia DR3, DES Y6 Gold, DELVE DR3 Gold, and SkyMapper DR4. Column naming is
  inconsistent across catalogs".
- scimma_crossmatch_service_design.md:3, :130 (env var list), :966-975 margin-cache table, :987-1001 §7.3 registry.
- api/filters.py:11 filter param naming `gaia_dr3.parallax_over_error_min`.

## 7. Deploy plumbing for catalog env vars
- deploy-contract.yaml:192-204 each `*_HATS_URL`: `source: plain`, `components: [celery-worker, celery-beat, flower]`.
  No `*_RELEASE` / `*_FOOTPRINT_MOC_ORDER` entries in deploy-contract.yaml, in-repo chart, or docker-compose (grep).
- kubernetes/charts/crossmatch-service/values.yaml:169-170 `delve_hats_url`, `skymapper_hats_url`;
  templates/_helpers.yaml:175-178 `- name: SKYMAPPER_HATS_URL value: {{ .Values.crossmatch.skymapper_hats_url | quote }}`
- docker/docker-compose.yaml:228 and :374 `SKYMAPPER_HATS_URL: "${SKYMAPPER_HATS_URL:-https://data.lsdb.io/...}"`;
  docker/.env.example:106.
- gitops/apps/crossmatch-service/values.yaml:513-516 `*_hats_url`, :520-523 `gaia_release: "Gaia DR3"` ... `skymapper_release: "SkyMapper DR4"`;
  gitops/apps/crossmatch-service/templates/_helpers.yaml:181-195 HATS_URL and `*_RELEASE` env entries.

## 8. Dask / batch resources and runtime
- gitops/apps/dask/values.yaml:45-50 worker `requests: cpu "1", memory 4Gi`; `limits: cpu "2", memory 8Gi`.
- gitops/apps/dask/values.yaml:36 `replicas: 2`; values-dev.yaml:8 `replicas: 2`; values-prod.yaml:10 `replicas: 4`.
- gitops/apps/dask/values.yaml:37-40 "Each worker requests a whole CPU and the nodes run near full CPU requests ... the
  0.13.0 DEV rollout deadlocked with the new worker Pending."
- kubernetes/charts/crossmatch-service/values.yaml:119-128 celery workers `replicaCount: 2, concurrency: 4`,
  requests cpu 1 / 1Gi, limits cpu 4 / 4Gi.
- settings.py:385-394 soft time limit "Sized from the measured 100k-batch worst case (~4.3 min)": soft 480s, hard 600s;
  :396-414 `CROSSMATCH_BATCH_STUCK_SECONDS` 780 with ordering "soft < hard < stuck" enforced at :436-450.
- design doc :968-977 margin caches: Gaia DR3 Yes, DES Y6 Gold Yes, DELVE DR3 Gold No, SkyMapper DR4 No;
  "At a 1 arcsec crossmatch radius, the practical impact of missing margin caches is small".

## Addendum 2026-11-12: Euclid DR1 MER Deep

- Collection: `s3://nasa-irsa-euclid-dr1/contributed/dr1/hats/reformatted_catalogs/mer_catalogue_deep_survey` (public, us-east-1). Primary table `euclid_dr1_reformatted_catalogs_mer_catalogue_deep_survey-hats`, 10arcsec margin, `object_id` index. Listed at https://data.lsdb.io/Euclid/Euclid_DR1/MER/Catalogue_(Deep_Survey).
- 51,820,952 rows; 483 columns (477 original + 6 HATS, same schema as Wide); 36.3 GiB; 30 partitions (orders 3-6, max ~1.38M rows/partition). `hats_col_ra/dec` = `ra_from_object_id`/`dec_from_object_id`, as for Wide.
- Footprint about 114 deg2 (136 order-6 pixels; 89 also hold Wide sources). Density about 454k/deg2 vs Wide 360k/deg2.
- PROD alerts (999,162) in Deep pixels: 21,820 (2.2%); Wide 14,823 (1.5%); every Wide-pixel alert is also in a Deep pixel; 6,997 Deep-only. Nov 2026: Deep 7.6%, Wide 3.2%.
- Fields hit: EDF-South (RA ~61, Dec ~-48, ~14,650 alerts) and EDF-Fornax/CDFS (RA ~53, Dec ~-28, ~7,170). Both are Rubin deep-drilling fields.
- Caveat: order-6 pixel test (~0.84 deg2 pixels) overcounts at footprint edges.
