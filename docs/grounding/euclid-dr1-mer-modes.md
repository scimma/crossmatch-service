# Grounding: Euclid DR1 MER Deep and Wide, for adding mer_catalogue_deep_mode / mer_catalogue_wide_mode

Extraction only. Quotes are verbatim from this repo; line numbers are repo-relative.
The two proposed collections are not in the repo; nothing here proposes a design.

## 1. How the existing Euclid catalogs were added (plan)

Plan: `docs/plans/2026-11-12-1429-feat-euclid-dr1-crossmatch-plan.md`

- L15-16: "Scope, the multi-match behavior and the payload were settled with the maintainer on 2026-11-12. Both the Euclid MER Deep and MER Wide catalogs are in scope. Other Euclid DR1 tables are not."
- L30-31: "Add Euclid DR1 MER Deep and Euclid DR1 MER Wide as two new crossmatch catalogs, read from IRSA's public HATS copies."
- L36-39: "IRSA published its MER object catalogs in HATS format, so LSDB can read them directly." / "at Euclid's depth, a single Rubin source can correspond to several Euclid sources, and there is no reason not to return all matches within some tolerance."
- L43-50 (footprint measurement): "Measured against 999,162 PROD alerts at HEALPix order 6, which slightly overcounts at field edges:" and "| PROD alerts in footprint, all time | 21,820 (2.2%) | 14,823 (1.5%) |"
- L55: "Wide-only sky has produced no alerts yet and will matter as Rubin's main survey reaches the southern Euclid Wide area."
- L59 (Key Decision): "**Add both Deep and Wide in one change.** Deep covers every Euclid-overlapping alert so far at about 5% of Wide's size, so deferring it would have deferred most of the value."
- L60: "**Return every source within the radius for Euclid only.** The other four catalogs keep nearest-only, so what existing subscribers receive does not change."
- L61: "**Keep the shared 1.0 arcsec radius.**" (host association at wider radii "is a different product")
- L63: "**Publish Wide and Deep matches side by side, unmerged.** Where the catalogs overlap, one galaxy can appear in both under different Euclid IDs; each catalog's measurements stand on their own, and Deep's are deeper."
- L64: "**Record the matching mode in provenance.**"
- L70-72 (R1-R3): R1 "two new catalogs, Euclid DR1 MER Deep and Euclid DR1 MER Wide, each with its own catalog name and release label." R2 "read anonymously from IRSA's public HATS collections in the `nasa-irsa-euclid-dr1` S3 bucket, including their 10 arcsec margin caches." R3 "Stored and published Euclid coordinates are each source's measured position (`ra`, `dec`), and matching agrees with that measured position, not merely with the position decoded from its object ID."
- L76-79 (multi-match): R4 "Each catalog declares whether matching keeps only the nearest source within the radius or every source within it." R5 "Both Euclid catalogs keep every source within the radius, up to a per-alert safety cap, and each kept source is a separate match." R6 "Euclid matching uses the shared `CROSSMATCH_RADIUS_ARCSEC`, currently 1.0 arcsec." R7 "Each catalog's matching mode is part of the recorded provenance, so a mode change produces a new provenance set."
- L83 (R8): "Each Euclid match carries `object_id`, `ra`, `dec`, VIS PSF and Y/J/H template-fit fluxes with their errors (uJy), `point_like_prob`, `point_like_flag`, `spurious_prob`, `spurious_flag`, `det_quality_flag`, `ellipticity`, `kron_radius`, `fwhm`, `mu_max` and `has_spectrum`."
- L84 (R9): "Every surface that shows matches presents all of an alert's Euclid matches, ordered by separation."
- L85 (R10): "Where Deep and Wide both match the same object, both matches are published as-is. The catalog documentation and the chat tool text say that this can happen and why."
- L89 (R11): "Every place that lists the service's catalogs names the two Euclid catalogs and what their source IDs mean. That includes the chat tool text, the MCP server instructions, the API discovery output, `CONCEPTS.md` and the design document."
- L90 (R12): "The catalog documentation and the web catalogs page credit Euclid and IRSA and cite the dataset DOIs their READMEs ask for."
- L94 (R13): "Euclid goes live on DEV first. PROD follows only after a real Rubin night on DEV shows `crossmatch_batch` runtime staying within the existing soft and hard time limits, and Dask worker memory staying within limits, with both Euclid catalogs active. That measurement covers only the Deep-Field footprint, so the runtime and memory check is repeated the first time PROD batches contain alerts in Wide-only coverage."
- L100 (AE3): "one galaxy appears in both Deep and Wide ... one Euclid Deep match and one Euclid Wide match are published, each with its own object ID and measurements."
- L106 (Success Criteria): "On DEV, the first Rubin night with Euclid active completes every batch without a soft or hard time-limit hit or Dask worker OOM."
- L112-115 (Scope): "Deferred: multi-match for Gaia, DES, DELVE or SkyMapper." / "Deferred: other Euclid DR1 tables, such as spectra, photometric redshifts and morphology catalogs, and Euclid DR1 data products beyond MER." / "Out of scope: changing `CROSSMATCH_BATCH_MAX_SIZE`. It is set through consultation with the LSDB developers."
- L158 (KTD1): "Use the default LSDB matching; no custom algorithm." / "The Euclid entries set `ra_column`/`dec_column` to `ra`/`dec`."
- L159 (KTD2): "A per-catalog `match_mode` with a fixed cap ... `all` requires `max_matches`. Euclid uses `max_matches: 10`."
- L162-167 (KTD4): "Env vars: `EUCLID_DR1_MER_DEEP_*` and `EUCLID_DR1_MER_WIDE_*` (`_HATS_URL`, `_RELEASE`, `_FOOTPRINT_MOC_ORDER`). The URLs default to the IRSA collection roots ... MOC order defaults to 8, as for Gaia and SkyMapper." / "`key_columns`: `flux_vis_psf`, `point_like_prob`, `has_spectrum`. No `filter_columns`." / "Only the payload columns are loaded, plus the partitioning columns lsdb always adds."
- L171 (KTD5): "`crossmatch.nearest_source_per_catalog` ... becomes true only when every configured catalog is `nearest`, so it is false once Euclid is configured. `CONTRACT_VERSION` goes from 1.0.0 to 1.1.0."
- L174 (KTD8): "A per-catalog enable switch for the Euclid entries. `EUCLID_DR1_MER_DEEP_ENABLED` and `EUCLID_DR1_MER_WIDE_ENABLED` default to true ... This lets the maintainer switch Wide off on PROD through gitops if Wide reads threaten the batch time limit, without a new image."
- L424 (Risks): "**Wide read time.** Reading 6 columns of one 1 GiB Wide partition took 5-20 s from outside the cluster. About 20 payload columns per touched partition, inside a 480 s soft limit, is the main runtime risk."
- L410-417 (Operational / Rollout Notes), item 1: "**Gitops, DEV.** Add `euclid_dr1_mer_{deep,wide}_hats_url` and `_release` values to `apps/crossmatch-service/values.yaml` ... bump `CONTRACT_REF` in `.gitlab-ci.yml` past the app commit that adds them to `deploy-contract.yaml`, because the contract check fails on contract vars missing from the render."
- Item 3: "**Measure one Rubin night (R13).** `crossmatch_batch` runtime against the 480 s soft and 600 s hard limits, next to the 3.0-4.3 min baseline; peak Dask worker memory against the 8Gi limit; Euclid matches in EDF-South and EDF-Fornax, including some objects with several matches from one catalog."
- Item 5: "**Wide-only re-check.** ... set `EUCLID_DR1_MER_WIDE_ENABLED=false` in the PROD gitops values (KTD8) while the cause is investigated."

Dossier the plan cites: `docs/grounding/euclid-dr1-mer.md`
- L1: "# Grounding: add Euclid DR1 MER Wide Survey HATS catalog as a crossmatch catalog" (original Wide dossier).
- L145: "## Addendum 2026-11-12: Euclid DR1 MER Deep"
- L149: "Footprint about 114 deg2 (136 order-6 pixels; 89 also hold Wide sources). Density about 454k/deg2 vs Wide 360k/deg2."
- Addendum (bullet after L149): "every Wide-pixel alert is also in a Deep pixel; 6,997 Deep-only." and "Fields hit: EDF-South (RA ~61, Dec ~-48, ~14,650 alerts) and EDF-Fornax/CDFS (RA ~53, Dec ~-28, ~7,170)."

## 2. Where the Euclid catalogs are wired

### crossmatch/project/settings.py
- L43-50: `EUCLID_DR1_MER_DEEP_HATS_URL = os.getenv(` ... default `'s3://nasa-irsa-euclid-dr1/contributed/dr1/hats/reformatted_catalogs/mer_catalogue_deep_survey'`; Wide identical with `mer_catalogue_wide_survey`.
- L52-54: "Catalog release labels reported as provenance (KTD7). Configured labels, not read from the HATS build ... Change a label together with its HATS URL when a new release is served."
- L60-61: `EUCLID_DR1_MER_DEEP_RELEASE = os.getenv('EUCLID_DR1_MER_DEEP_RELEASE', 'Euclid DR1 MER Deep')` (Wide: `'Euclid DR1 MER Wide'`).
- L92-94: "Per-catalog switches for the Euclid catalogs, so a cluster can drop one (for example Wide, whose large partitions dominate read time) without a new image. A disabled catalog is left out of CROSSMATCH_CATALOGS entirely."
- L96-97: `EUCLID_DR1_MER_DEEP_ENABLED = _env_enabled('EUCLID_DR1_MER_DEEP_ENABLED')` (Wide identical).
- L132-140: footprint MOC order comment: "reported by api/describe ... the crossmatch footprint test uses that coverage map, so an object in a footprint hole or near an edge ..."
- L146-150: `EUCLID_DR1_MER_DEEP_FOOTPRINT_MOC_ORDER = _env_moc_order(` ... `'EUCLID_DR1_MER_DEEP_FOOTPRINT_MOC_ORDER', 6` (Wide identical, default 6).
- L382-390 (multi-match comment): "one Rubin source can line up with several Euclid sources at Euclid's depth, so both catalogs keep every source within the radius (up to max_matches per object) rather than only the nearest. Deep and Wide overlap around the Euclid Deep Fields, where the same galaxy can appear in both under different object_ids."
- L392-408: `_EUCLID_MER_PAYLOAD_COLUMNS` list (starts `'ra', 'dec',`).
- L410-417: `_EUCLID_CREDIT` text: "Euclid DR1 MER catalogue (ESA, Euclid Consortium), HATS copy published by the NASA/IPAC Infrared Science Archive (IRSA). Cite and acknowledge per the Euclid and IRSA guidelines."
- L419-447: loop appending entries when enabled (`if not _enabled: continue`); entry keys include `'source_id_column': 'object_id'`, `'ra_column': 'ra'`, `'dec_column': 'dec'`, `'match_mode': 'all'`, `'max_matches': 10`, `'key_columns': ['flux_vis_psf', 'point_like_prob', 'has_spectrum']`, `'filter_columns': {}`, `'credit': dict(_EUCLID_CREDIT)`.
- L559-582: `_validate_footprint_moc_orders(catalogs)` runs at import.
- L100: `GAIA_DR4_ENABLED = _env_enabled('GAIA_DR4_ENABLED', default=False)`.

### crossmatch/matching/catalog.py
- L307-309 (`catalog_moc` docstring): "A catalog built without a coverage map (IRSA's Euclid HATS builds, or one opened with `skip_point_map`, such as SkyMapper DR4) falls back to the populated pixels of its HATS skymap."

### Environment, chart, contract
- `docker/.env.example:127-131`: URL lines, "# Set to false to leave a Euclid catalog out of the crossmatch", `EUCLID_DR1_MER_DEEP_ENABLED=true`, `EUCLID_DR1_MER_WIDE_ENABLED=true`.
- `docker/docker-compose.yaml:282-285` and `:442-445`: `EUCLID_DR1_MER_DEEP_ENABLED: "${EUCLID_DR1_MER_DEEP_ENABLED:-true}"`.
- `kubernetes/charts/crossmatch-service/values.yaml:194-198`: `euclid_dr1_mer_deep_hats_url`, `euclid_dr1_mer_wide_hats_url`, "# Set false to leave a Euclid catalog out of the crossmatch on this cluster.", `euclid_dr1_mer_deep_enabled: true`, `euclid_dr1_mer_wide_enabled: true`.
- `kubernetes/charts/crossmatch-service/templates/_helpers.yaml:209-216`: env entries mapping the four Euclid values (`{{ .Values.crossmatch.euclid_dr1_mer_deep_hats_url | quote }}` and so on). No `*_RELEASE` env var for Euclid in the chart.
- `kubernetes/dev-overrides.yaml.example:38-39`: `euclid_dr1_mer_deep_hats_url`, `euclid_dr1_mer_wide_hats_url`.
- `deploy-contract.yaml:240-253`: four Euclid env vars; the two `*_ENABLED` marked `optional: true  # settings default the Euclid catalogs to on`.

### Chat connector (crossmatch/chat_mcp/tools.py)
- L80-87 (docstring): "Names the catalogs that keep every source within the radius (match_mode 'all') as able to list several sources per object, when both Euclid catalogs are in service that a galaxy can appear in both."
- L104-108: `if {'euclid_dr1_mer_deep', 'euclid_dr1_mer_wide'} <= names:` then note "the same galaxy can appear in both Euclid catalogs under different object_ids".

### API discovery (crossmatch/api/discovery.py)
- L115-126 `_SOURCE_ID_MEANINGS`: `'euclid_dr1_mer_deep'`: "The Euclid MER object_id: the unique identifier of the source in the Euclid DR1 MER Deep survey catalogue, served as a decimal string. The same galaxy can also appear in euclid_dr1_mer_wide under a different object_id." (Wide mirrors it.)
- L127-135: `roman_rapid_rally` entry, the model for a "preliminary, unvetted" caveat.

### Web and provenance
- `crossmatch/web/config.py:127`: `'credit': cat.get('credit'),`
- `CHANGELOG.md:80-83`: "Alerts are crossmatched against Euclid DR1 MER Deep and Euclid DR1 MER Wide ..."; "`EUCLID_DR1_MER_DEEP_ENABLED` / `EUCLID_DR1_MER_WIDE_ENABLED` (default `true`) leave either Euclid catalog out on a cluster without a new image."

### Column references and docs
- `docs/references/euclid_dr1_mer_deep-columns.md` (L1-6) and `euclid_dr1_mer_wide-columns.md`: "Total columns: **483**"; "Note: `point_like_flag` is 1 for point-like VIS detections and null otherwise (never 0)."
- `docs/solutions/conventions/catalog-specific-payload-columns.md:66` lists both reference files.
- `docs/developer.md:110-127`: "Rolling a new catalog out (the Euclid catalogs are the worked example):" six steps; step 5: "**Euclid Wide.** Today's Euclid-overlapping alerts sit in the Euclid Deep Fields, so the DEV night reads few of Wide's large (about 1 GiB) partitions."
- `scimma_crossmatch_service_design.md:990-991` (table rows), L1000 (`all` mode, "`max_matches` 10"), L1024 ("Margin caches: Gaia DR3, DES Y6 Gold and both Euclid catalogs ship margin caches"), L1264-1265 (env var lines).
- Test files naming Euclid (grep only): `crossmatch/tests/test_api_describe.py`, `test_chat_mcp_tools.py`, `test_catalog_config.py`, `test_payload.py`, `test_web_pages.py`, `test_crossmatch_provenance.py`, and others.

## 3. Gaia DR4 and Roman RAPID: gates, runtime, rollout

### Gaia DR4 (`docs/plans/2026-12-10-1509-feat-gaia-dr4-crossmatch-plan.md`)
- L32: "It is switched on in DEV at once and in PROD once the LSDB team declares DR4 published."
- L81 (R7): "Both copies are confirmed reachable from the DEV and PROD clusters before DR4 is switched on in each."
- L89 (R12): "DR4 is switched on in PROD only after astronomy-commons/data.lsdb.io#106 is closed, or the LSDB team otherwise declares Gaia DR4 published, and DR4 has run cleanly on DEV through at least one Rubin night."
- L96-97 (AE3-AE4): "**Given** DR4 has run cleanly on DEV but data.lsdb.io#106 is still open, **then** PROD stays off."
- L114: "One more Gaia read per batch is acceptable. Batch runtime is catalog-read-bound (measured 3.0-4.3 min for a 100k batch), and batch size is not to be changed to compensate."
- L135 (KTD2): "**`GAIA_DR4_ENABLED` defaults to off in the app; local docker-compose defaults it to on.** An app release can then never turn DR4 on in PROD before gitops opts in."
- L148 (risk): "Measure on DEV under R12's "clean night" gate; the batch-time limit is adjusted only if a DEV night shows it is needed, never by shrinking the batch."
- L153: "fetch `collection.properties` from both copies and expect HTTP 200 and the `obs_collection=gaia_dr4` line." (maintainer reachability check before the gitops MR merges)

### Roman RAPID Rally (`docs/plans/2026-12-13-1454-feat-roman-rapid-crossmatch-plan.md`)
- L32: "The catalog is off by default, on in DEV with the release, and on in PROD only when the maintainer flips it after a clean DEV night."
- L40: "data.lsdb.io labels the RAPID output "preliminary, unvetted" and rebuilt it in place on 2026-12-10. RAPID's association is also fragmented."
- L47: "**Off by default; on in DEV with the release; PROD on the maintainer's call after a clean DEV night.**"
- L78 (R12): "PROD turns it on in its own gitops change, only after DEV has run at least one Rubin night that included COSMOS or EDFS alerts, with no Roman read errors and matches stored as R6 describes."
- L100 and L127: "Both copies are reachable from the DEV and PROD clusters." / "PROD egress is checked before R12, as it was for Gaia DR4."
- L229: "Does the public Hopskotch stream need an in-band caveat before PROD switch-on (R12)? Published match messages carry `catalog_name` and `catalog_payload` but no release label or provenance."

### Euclid
- Gate is R13 (plan L94) plus Operational item 4 (L416-417 region): "**PROD.** Promote all four apps per the gitops `docs/prod-promotion-runbook.md`."
- Replay: the Euclid plan's U2 (`match_mode` in replay compare, plan L242-271) is the only replay item. The Gaia DR4 and Roman plans have no replay-gate text (grep for "replay" returned none in either).

## 4. CONCEPTS.md

- L95-101 "### HATS catalog": "A large astronomical source catalog stored in HATS (Hierarchical Adaptive Tiling Scheme)". L98: "SkyMapper DR4, Euclid DR1 MER Deep, Euclid DR1 MER Wide, and, on clusters that switch it on,".
- L104-110 "### Catalog copy": "One URL at which a **HATS catalog** is served; a catalog may have several copies at ..."
- L112-119 "### Match": "A catalog source found within the crossmatch radius of an Alert, together with its angular separation." L115-116: "Each catalog's matching mode decides how many: *nearest* keeps only the nearest source in the radius, *all* keeps every source in the radius up to a per-catalog cap (the Euclid catalogs), so an Alert can have several Matches from one catalog."
- L121-132 "### Skipped catalog": "A skipped catalog is distinct from a catalog that was searched and held no Match, and from an Alert outside a catalog's sky footprint." (L131-132; the only "footprint" entry in CONCEPTS.md.)
- L10-12 "### Crossmatch": "matching each incoming Alert's sky position against astronomical source catalogs to find known sources nearby. The match is purely" (positional).
