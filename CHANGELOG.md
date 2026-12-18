# Changelog

All notable changes to this application will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project (mostly) adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

- `Added` for new features.
- `Changed` for changes in existing functionality.
- `Deprecated` for soon-to-be removed features.
- `Removed` for now removed features.
- `Fixed` for any bug fixes.
- `Security` in case of vulnerabilities.

## [Unreleased]

## [0.27.0] - 2026-12-18

### Added

- Every published match, and every match at the API's `detail=full`, now says which instrument provided the difference-imaging template behind the object's alert (#142). Rubin began building some alerts against DECam templates, which produce more alerts and more false ones, and its v11.2 alert schema says which. The new top-level keys `templateInstrument` (for example `LSSTCam` or `DECam`) and `mixedInstruments` keep Rubin's own names and values. They come from the first broker delivery of the object that carries both; a later delivery fills them only while they are empty and never overwrites them. Both are always present and `null` when no broker supplied them, which is always the case for an object only Lasair delivered, since Lasair's filter exposes no template field. The service only reports the values and changes nothing because of them. The API contract version moves to 1.2.0. Migration 0017 adds the two columns to the alert table.

## [0.26.3] - 2026-12-18

### Fixed

- `/catalogs` now shows a credit line, with a link to the survey's own acknowledgement and citation instructions, for Gaia DR3, Gaia DR4, DES Y6 Gold, DELVE DR3 Gold and SkyMapper DR4 (#158). Only the Euclid and Roman catalogs had one. A config test now fails for any catalog entry, switched on or off, that lacks a credit.

- Worker logs no longer show lsdb's "Right catalog does not have a margin cache" warning on every batch that reads DELVE DR3 Gold (#157). DELVE really has no margin (MAST publishes it as a bare catalog; checked 2026-12-17), so the warning only added noise. It is silenced for DELVE alone through a new per-catalog `no_margin` key; any other catalog that lacks a margin still logs it. The design doc's margin table now also shows that SkyMapper DR4 has a 5 arcsec margin.

- Catalog failover no longer switches back to a copy that just failed when two reads of one catalog overlap (#159). A successful read or probe that started before a newer failure of its copy is now ignored, and a read that started before another worker switched the catalog no longer switches it again. Each copy's row in `catalog_url_health` records when it last failed in a new `last_failure_at` column (migration `0016`, applied at consumer start as usual).

## [0.26.2] - 2026-12-17

### Fixed

- The Celery worker's zero counter series from 0.26.1 now reach Prometheus. The worker deleted every metric file in its metrics directory at start, including its own, which it had already opened when the metrics module was imported; it then went on writing its zero series to that deleted file, so a worker's first publish after a restart could still read as none. The worker now keeps its own file and removes only files left by processes that no longer exist, and `entrypoints/run_celery_worker.sh` clears the directory before the worker starts, which removes a restarted container's old files even when the new worker reuses the old PID. The broker consumers' zero series were not affected.

## [0.26.1] - 2026-12-17

### Fixed

- A worker's or consumer's first counted event after a restart no longer goes unseen by Prometheus. Labeled counter series used to appear only at their first event, already counted, and `increase()` takes a new series' first sample as its baseline. On 2026-12-17 this made a DEV worker's first publish since its restart (911 notifications) read as none and fired a false `CrossmatchPublishStalled`. The Celery worker now creates its publish, batch, record-failure and per-catalog match and skip series at zero when it starts, and each broker consumer does the same for its ingest counter. The same change means the first publish failure, batch failure or catalog skip after a restart now counts toward `CrossmatchPublishFailing`, `CrossmatchBatchesFailing` and `CrossmatchCatalogSkipped`; before, it was missed. The last-success gauge is still created only by a real ingest, because `BrokerSilent` relies on its absence.

## [0.26.0] - 2026-12-16

### Added

- Alerts can be crossmatched against two more Euclid catalogs, Euclid DR1 MER Deep Mode (`euclid_dr1_mer_deep_mode`) and Euclid DR1 MER Wide Mode (`euclid_dr1_mer_wide_mode`), read from IRSA's public HATS collections `mer_catalogue_deep_mode` and `mer_catalogue_wide_mode`. Both are off unless a cluster sets `EUCLID_DR1_MER_DEEP_MODE_ENABLED` / `EUCLID_DR1_MER_WIDE_MODE_ENABLED=true`. They cover sky the Euclid DR1 MER Deep and Wide catalogs do not: Deep Mode chiefly the COSMOS field, a Rubin deep drilling field where about as many alerts have fallen as in the Deep and Wide footprints together; Wide Mode fields where no Rubin alerts have fallen yet. They match like the other Euclid catalogs (every source within the radius, up to 10, with the same payload columns), and the web catalogs page links each one's dataset DOI. The chat text and `/api/describe` now say a galaxy can appear in more than one Euclid catalog and name the Euclid catalogs the cluster serves, instead of saying "both".

### Fixed

- `docs/runbooks/fink-rollout.md` Step 6 misread the `new`/`duplicate` split of `crossmatch_alerts_ingested_total` as overlap with other brokers; it counts Fink's first deliveries against its re-deliveries. The step now gives a query for the real overlap and says to run the overlap report a day after the night. The runbook also records the first DEV night and the Step 8 and Step 9 outcomes.

## [0.25.0] - 2026-12-15

### Added

- Fink is a fourth Rubin broker, switched per cluster by `FINK_ENABLED` and off by default. Its consumer (`run_fink_ingest`) reads Fink's `remove_unlikely_transients` livestream topic (`FINK_TOPIC`, default `fink_remove_unlikely_transients_lsst`) over plain Kafka, with the server, group id and username from a `fink` secret, because Fink's group id is the login. The service applies its own reliability cut (`MIN_DIASOURCE_RELIABILITY`), so provenance records Fink's cut as service-enforced, and only the diaSource and the detection count are stored: Fink's cutouts, classifications and crossmatch are not. While the switch is on, the Brokers page, provenance, `/api/summary` and the chat connector name Fink, and the chat connector links to the object's Fink page (`FINK_OBJECT_URL_TEMPLATE`; empty means no link). The consumer exports its messages by outcome (`crossmatch_fink_messages_total`), bytes received (`crossmatch_fink_bytes_total`) and per-partition lag (`crossmatch_fink_consumer_lag_messages`), and its per-partition fetch size is a setting (`FINK_MAX_PARTITION_FETCH_BYTES`, default 1 MiB). In the chart, `fink_consumer.enabled` controls both the consumer and the switch; locally it is the `fink` compose profile. `docs/runbooks/fink-rollout.md` covers registration, the gitops changes, the DEV measurement night that must pass before PROD, and the PROD checks.
- Every broker delivery now records the object's detection count where the broker supplies one (`alert_deliveries.detection_count`, migration `0015`), raised when the same broker re-delivers the object with a higher count. ANTARES, Pitt-Google, Babamul and Fink supply it; Lasair does not. Deliveries recorded before this release carry none.
- `manage.py fink_overlap_report` reports, for objects first detected in a window (`--since`/`--until`; default the 24 hours ending one day ago), what share of the objects ANTARES, Lasair and Babamul delivered Fink also delivered, the same share for each broker's sole deliveries, and how many objects only Fink delivered. It is read-only.

## [0.24.0] - 2026-12-15

### Added

- Pitt-Google is now a per-cluster choice, switched by `PITTGOOGLE_ENABLED` and off by default, because its Google Cloud Pub/Sub subscription is billed to our project. In the chart, `pittgoogle_consumer.enabled` (now `false` by default) controls both whether the consumer runs and the switch, as `babamul_consumer.enabled` does for Babamul. With it off, the Brokers page, the reliability cuts in service provenance, and the chat connector stop naming Pitt-Google as a current broker. `docs/runbooks/pittgoogle-switch-off.md` gives the gitops and GCP steps to switch it off on a cluster and delete its subscription, and to switch it back on.

### Changed

- A switched-off broker's past deliveries stay visible. `/api/summary` and the chat summary tool count every current broker, plus any switched-off broker that delivered in the window, and `broker=` accepts every supported broker. This applies to Babamul too: previously a disabled Babamul dropped out of summaries and was rejected as a filter. The OpenAPI summary schema requires only the current brokers.
- The local compose Pitt-Google consumer now starts only with `--profile pittgoogle`, so a plain `docker compose up` no longer creates a Pub/Sub subscription.

## [0.23.0] - 2026-12-13

### Added

- Alerts can be crossmatched against Roman RAPID Rally (`roman_rapid_rally`): Roman's preliminary RAPID difference-imaging transients for the Roman Rally fields, of which the COSMOS and Euclid Deep Field South deep drilling fields overlap Rubin. It is off unless a cluster sets `ROMAN_RAPID_RALLY_ENABLED=true`, and it is read from data.lsdb.io's SLAC copy first and its UW copy second (`ROMAN_RAPID_RALLY_HATS_URL`). Each object keeps only the nearest Roman diaObject, with its survey dataset, detection and alert counts, first and last detection MJD, photo-z, and the mean PSF flux and error in each of Roman's eight filters; the light curves are not carried. RAPID often splits one source into several single-detection diaObjects and the data is unvetted, so `roman_rapid_rally.ndiasources` and `roman_rapid_rally.photoz` are new filters, and `/api/describe` and the chat connector say the catalog is preliminary, covers only the Rally fields, may be rebuilt upstream, and may return a single-detection fragment.

## [0.22.0] - 2026-12-10

### Added

- Alerts can be crossmatched against Gaia DR4 (`gaia_dr4`) alongside Gaia DR3, which is unchanged. Gaia DR4 is off unless a cluster sets `GAIA_DR4_ENABLED=true`, and it stays off on PROD until the LSDB team declares its DR4 import published (data.lsdb.io still calls it provisional). It has no S3 copy, so it is read from data.lsdb.io's SLAC copy first and its UW copy second through the catalog URL failover (`GAIA_DR4_HATS_URL`). Each match carries the Gaia DR3 payload columns that DR4 still has (DR4 dropped `astrometric_excess_noise_sig`) plus `phot_variable_flag`, `phot_variable_best_class`, `phot_variable_score`, `unreliable_astrometry` and `unreliable_g_photometry`. `gaia_dr4.phot_variable_score` is a new filter, and `gaia_dr4.parallax_over_error` filters on DR4's own stored value. Many Gaia DR4 sources keep their Gaia DR3 `source_id` but not all do, so `/api/describe` warns that an equal `source_id` in the two Gaia catalogs is not guaranteed to be the same source; DR4 positions are at epoch J2017.5.

## [0.21.0] - 2026-12-08

### Added

- A catalog can be served from several identical copies. Each `*_HATS_URL` env var now takes a comma-separated list of URLs in preference order; a single URL works as before, so no config change is needed. When a batch's reads from the catalog's current copy fail (retries exhausted, or cut off by the batch time limit), the same batch tries the next copy, and the service stays on whichever copy works rather than moving back when the first recovers. A copy failing for longer than `CROSSMATCH_CATALOG_LONG_FAILED_SECONDS` (default 24 h) is no longer tried by batches until an hourly probe (`CROSSMATCH_CATALOG_PROBE_INTERVAL_SECONDS`) finds it answering. A fallback copy whose schema does not match skips only that catalog for the batch. Copy health is kept in a new `catalog_url_health` table (migration `0014`) shared by every worker, and switches, long-failed copies and mismatched copies are logged. Deploy note: the email alerts for these read that table through the postgres exporter and ship in a separate gitops change, which must merge only after this release is deployed to the cluster it targets.

## [0.20.0] - 2026-12-07

### Changed

- Upgrade LSDB from 0.11.0 to 0.12.0, which moves hats to 0.12.0 and nested-pandas to 0.7.4; pyarrow moves transitively from 24.0.0 to 26.0.1 because nested-pandas requires `pyarrow>=26`. numpy, pandas and dask are unchanged. The crossmatch code path is unchanged. hats 0.12 no longer reads a catalog's legacy `properties` file; every catalog this service reads publishes `hats.properties`. The app and the Dask cluster must run the same image; validate with the replay before promoting to PROD (see `docs/runbooks/crossmatch-replay.md`).

### Fixed

- One failed catalog read no longer wedges a crossmatch batch. The Dask scheduler keeps a failed task's error while the worker's client holds its future, and a retry or a re-dispatched batch rebuilds the same task keys, so it got the stored error back in milliseconds without re-reading. On DEV a single SkyMapper read failure on 2026-12-06 failed the same 4678-alert batch about 500 times over 35 hours. A failed read now releases its failed futures before the next attempt, so retries and re-dispatched batches read again.
- An HTTP error response from a catalog host mid read (aiohttp's `ClientResponseError`, which fsspec wraps as `TypeError: 'ClientResponseError' object is not subscriptable`) is treated as a transient read failure: it is retried, and if it persists the catalog is skipped for the batch (`partial` payload) instead of failing the batch.

## [0.19.1] - 2026-11-16

### Fixed

- SkyMapper DR4 is read from `https://data.lsdb.io/hats/skymapper_dr4` by default. On 2026-10-27 data.lsdb.io rebuilt SkyMapper DR4 as a HATS collection, and the old `.../skymapper_dr4/catalog` URL now returns 404, so every crossmatch batch since then skipped SkyMapper as a transient read failure. SkyMapper matches from the collection are identical to those published before (same `object_id`, payload values and separation), and the release label stays `SkyMapper DR4`. The collection loads a 5 arcsec margin, which the old catalog URL did not, so an alert near a partition edge can now get a SkyMapper match it would previously have missed. A local `docker/.env` that sets `SKYMAPPER_HATS_URL` to the old URL needs updating; DEV and PROD take the URL from gitops.
- Opening the SkyMapper DR4 collection no longer exhausts a Celery worker's memory. lsdb builds a catalog's coverage map from its `point_map.fits`, and the collection's point map is a 1.6 GB HEALPix order-12 image that takes about 6 GB to decode; on DEV, whose workers are limited to 4 GiB, the first SkyMapper read in each worker would be OOM-killed. SkyMapper is now opened without its point map (new per-catalog `skip_point_map` setting), in about 5 seconds and under 400 MB, and its coverage map comes from its order-6 skymap, as Euclid's does. Matches are unchanged. SkyMapper's declared `footprint_moc_order` (`SKYMAPPER_FOOTPRINT_MOC_ORDER`) drops from 8 to 6 to match, so `/api/describe` reports 55 arcmin coverage pixels instead of 13.7; objects near the footprint edge can be recorded as searched where the order-12 map would have said outside.

## [0.19.0] - 2026-11-13

### Added

- Alerts are crossmatched against Euclid DR1 MER Deep and Euclid DR1 MER Wide (`euclid_dr1_mer_deep`, `euclid_dr1_mer_wide`), read anonymously from IRSA's public HATS collections on S3. Each match carries VIS and Y/J/H fluxes (uJy), point-like and spurious classification, quality flags, shape (`ellipticity`, `kron_radius`, `fwhm`, `mu_max`) and `has_spectrum`, at the measured `ra`/`dec`. Where the two overlap, around the Euclid Deep Fields, the same galaxy can be matched in both under different `object_id`s.
- A catalog can keep every source within the crossmatch radius instead of only the nearest (`match_mode: 'all'` with a `max_matches` cap). Both Euclid catalogs do, up to 10 sources per alert, because at Euclid's depth one Rubin source can line up with several Euclid sources. Each source is its own match and its own Hopskotch message. Gaia, DES, DELVE and SkyMapper still keep only the nearest source.
- `EUCLID_DR1_MER_DEEP_ENABLED` / `EUCLID_DR1_MER_WIDE_ENABLED` (default `true`) leave either Euclid catalog out on a cluster without a new image.
- A catalog whose HATS build has no coverage map gets one from its skymap, so per-object footprint outcomes are recorded for it. The Euclid catalogs report footprint order 6.

### Changed

- API contract 1.1.0: `/api/describe` reports each catalog's `match_mode` and `max_matches`, and `crossmatch.nearest_source_per_catalog` is `true` only when every catalog keeps only the nearest source (so it is `false` with the Euclid catalogs). The nearest-source rule text in describe, the OpenAPI document and llms.txt now explains both modes.
- Object lookups and recent crossmatches list each object's matches nearest first across catalogs, not grouped by catalog name.
- Each catalog's provenance entry records its `match_mode` (and `max_matches`), so the first batch after deploying this release records a new provenance set. The replay tool compares an all-mode catalog source by source.
- Deploy note: deliver `EUCLID_DR1_MER_{DEEP,WIDE}_HATS_URL` (and optionally `_RELEASE`, `_ENABLED`) to every workload that reports provenance before moving the gitops contract ref past this release.

## [0.18.0] - 2026-11-13

### Added

- Babamul is a fourth alert broker, off by default and switched on per cluster with `BABAMUL_ENABLED`. A new consumer (`run_babamul_ingest`, workload `babamul-consumer`) reads six Babamul LSST Kafka topics: `babamul.lsst.{no-ztf-match,ztf-match}.{hosted,hostless,unknown}` (the `stellar` topics are not read). It applies the service's own reliability cut (`MIN_DIASOURCE_RELIABILITY`), as for Pitt-Google, because Babamul's topics are split by class rather than reliability. Babamul sends the triggering diaSource but no diaObject, so an object that Babamul delivers first is placed at that diaSource's position. Its time is the earliest LSST detection the alert carries.
- With `BABAMUL_ENABLED` on, Babamul appears on the web brokers page, in `/api/summary` broker counts and the `broker` filter, in the reliability-cut provenance (as service-enforced), and in the chat connector. Chat answers link each object's Babamul page, which needs a free Babamul account. With it off, every surface reads exactly as before.
- `crossmatch_babamul_messages_total{topic,outcome}` counts Babamul messages by outcome: `ingested`, `duplicate`, `below_cut`, `no_object`, `undecodable` or `error`.
- Deploy note:
  - The consumer needs a `babamul` secret with `BABAMUL_KAFKA_USERNAME` and `BABAMUL_KAFKA_PASSWORD` and a `BABAMUL_GROUP_ID` suffix, and it exits non-zero without them.
  - Deliver `BABAMUL_ENABLED` to every workload that reports provenance, not only the consumer. Turning it on changes the reliability-cut table, so the next crossmatch batch on that cluster records a new provenance set. Objects crossmatched earlier keep the three-broker set.
  - Locally, start the consumer with `docker compose --profile babamul`.

## [0.17.0] - 2026-10-28

### Added

- `GET /api/summary` answers "what came in" questions over Rubin observing nights: the number of distinct objects per night, per delivering broker (with the overlap between brokers), per catalog match outcome, the reliability distribution, and the most reliable objects. A window is one night (`night=YYYY-MM-DD`, a Rubin dayObs), the most recent nights (`last_nights=N`), or a UTC `start`/`end` span, up to 14 nights (`SUMMARY_MAX_NIGHTS`); with no window it covers the latest night whose observing has begun. Optional `broker`, `catalog` and `catalog_match=with|without` filters narrow every number, and a "without a match" answer reports each reason (searched with nothing found, outside the footprint, read failed, and so on) separately. Every answer names its unit (objects, not alerts or deliveries), its clock (observation time), its window and filters, the moment it was computed, and the request that reproduces it; all numbers come from one database snapshot. `/api/describe` publishes the night limit as `max_summary_nights`.
- The chat connector gains a fourth tool, `summarize_rubin_transients_by_night`, which projects the summary for Claude.ai and ChatGPT: "last night" needs no date math, "this week" is `last_nights=7`, and the most reliable objects carry string diaObjectIds, Lasair and ANTARES links, and a hint to look them up.
- New objects record how their observation time was obtained (`event_time_basis`: first detection, later detection, broker receive, or ingest time; migration `0013`, a nullable column with no backfill). Summaries count objects per basis so answers say which objects may sit in a later night than their first detection.
- Deploy note: before promoting to PROD, add `summary` to the query-route list in the gitops `apps/crossmatch-service/templates/ingress.yaml` (`range list "lookup" "cone" "tns"`), so `/api/summary` carries the stricter per-IP `crossmatch-api-query-ratelimit` instead of only the general API limit; a 14-night filtered summary takes about 2.5 s, so the general limit lets one source occupy the web pods. Migration `0013` applies when the ingest consumers start; roll them before or with the web and Celery pods, which read the new column.

### Changed

- The ANTARES consumer uses antares-client 2.0.2, which talks to ANTARES's v2 API. ANTARES stops supporting its v1 API on 2026-11-04, and the consumer fetched each streamed locus's alerts over v1, so without this upgrade ANTARES ingest stops at the cutoff. The upgrade drops marshmallow and marshmallow-jsonapi from the lock and moves no other pin.
- ANTARES-delivered objects are now placed by the earliest Rubin detection in their ANTARES locus (`oldest_alert_observation_time`, or the earliest detection row of the locus lightcurve) instead of ANTARES's receive time, and Pitt-Google-delivered objects by the earliest detection their alert carries. Other surveys' history in a locus is ignored. Objects already stored keep their existing times.
- An impossible date in a `recent-crossmatches` `start`/`end` (for example month 13) now returns `400 invalid_parameter` instead of a server error.

### Fixed

- The ANTARES consumer no longer skips Rubin alerts on loci with older ZTF history. ANTARES lists a locus's alerts oldest-first, and the consumer read the first one as the newest, so any locus whose oldest alert was from ZTF was dropped as having no `lsst_diaObject_diaObjectId` (on PROD from 2026-10-14 to 2026-10-26: 4,209 skips against 9 ANTARES deliveries). It now ingests the locus's newest alert that carries a diaObjectId.
- A stream message that antares-client cannot decode is now skipped on the same connection. Under 2.x such a message tore down the ANTARES Kafka client and reconnected with backoff.

## [0.16.2] - 2026-10-13

### Fixed

- The chat connector's ANTARES links now open the object. They pointed at `https://antares.noirlab.edu/loci?search=<diaObjectId>`, but ANTARES ignores a `search` parameter, so every link opened its unfiltered object list. The default `ANTARES_OBJECT_URL_TEMPLATE` is now ANTARES's documented lookup route, `https://antares.noirlab.edu/loci/lookup/<diaObjectId>`, which finds the object by its LSST diaObjectId.

## [0.16.1] - 2026-10-08

### Fixed

- The TNS snapshot refresh no longer fails on a quiet hour. TNS serves the hourly delta for an hour with no new or changed objects as a file holding only its time-range line, with no header row; the parser treated that as a garbled export, so the refresh logged `tns_refresh_failed`, the snapshot epoch stopped advancing, and after `TNS_SNAPSHOT_MAX_AGE_SECONDS` TNS-name lookups answered "TNS unavailable" until the next full re-download. Such a file now parses to no records and the refresh advances the epoch; a file with content beyond that line but no header still fails.

## [0.16.0] - 2026-10-07

### Added

- Chat connector: a public, read-only MCP (Model Context Protocol) endpoint at `POST /mcp` lets researchers ask Claude.ai or ChatGPT about Rubin transients and get this service's answer in the chat, with no login. It serves three tools that answer from the same lookup code as the API: `lookup_rubin_transients` (TNS names and `diaObjectId`s, up to 100 identifiers per call), `search_rubin_transients_near_position` (RA/Dec in degrees, default radius 10 arcsec, at most `API_MAX_CONE_RADIUS_ARCSEC`, nearest first), and `describe_crossmatch_service` (catalogs and releases, crossmatch radius, brokers and reliability cuts, TNS snapshot freshness, newest alert, and service status). Each answer summarizes at most 20 objects, with their coincident sources grouped by catalog, the stored TNS association, provenance basis, and TNS, Lasair and ANTARES links; an oversized answer returns the first part, says it is truncated and how many results exist, and carries a ready-to-run API request for the full set. Every tool declares itself read-only, and an unanswerable question returns an explicit reason (unknown TNS name, no Rubin object for a TNS name, not in the service, crossmatch pending, TNS unavailable, service unavailable). The JSON-RPC transport is hand-written (no new dependency), with an optional signed `Mcp-Session-Id`, an `Origin` check, and one `mcp tool call` log line per call (tool, inputs, result counts, truncation, outcome, latency).
- Connector setup docs: `/llms.txt`, `/api-docs.md`, and the HTML `/api-docs` page share a "Connect from a chat assistant" section built by the docs builder, with the absolute connector URL, the paid-plan requirement, and short Claude.ai (custom connector) and ChatGPT (Developer mode, including the workspace-admin note) setup steps. `GET /api/describe` gains an additive `mcp` block naming the endpoint's path, method, transport, authentication (`none`), and tools, documented in the OpenAPI document.
- New settings for the chat connector: `MCP_MAX_IDENTIFIERS` (default 100), `MCP_MAX_OBJECTS` (20), `MCP_MATCHES_PER_CATALOG` (3), and `MCP_MAX_RESULT_CHARS` (30000) bound each answer; `MCP_API_BASE_URL` (`https://crossmatch.scimma.org`) is the host in the ready-to-run API request; `LASAIR_OBJECT_URL_TEMPLATE` (`https://lasair.lsst.ac.uk/objects/{diaObjectId}/`) and `ANTARES_OBJECT_URL_TEMPLATE` (`https://antares.noirlab.edu/loci?search={diaObjectId}`) build the broker links; `MCP_ALLOWED_ORIGINS` (empty) lists browser origins allowed to call `/mcp`; `MCP_SESSION_MAX_AGE_SECONDS` (86400) bounds a session ID's life; and `MCP_CLIENT_IP_HEADER` (`X-Real-Ip`), `MCP_PROVIDER_CIDRS` (`160.79.104.0/21`, Anthropic's egress range), `MCP_SESSION_RATE` (2/s burst 10 per provider session), `MCP_IP_RATE` (2/s burst 10 per other client IP), `MCP_PROVIDER_RATE` (10/s burst 50 for a provider range's session-less calls), `MCP_MAX_CONCURRENT` (6 tool calls in flight cluster-wide), and `MCP_MAX_CONCURRENT_PER_KEY` (2 per session or client) limit tool calls on the shared cache; a limited call is a tool error with a retry-after, not an HTTP 429. Each `CROSSMATCH_CATALOGS` entry gains an optional `key_columns` list, the few catalog values a chat answer shows per coincident source; each must be one of the catalog's `payload_columns`, checked at startup.
- Lookups at `detail=matches` and `detail=full` include a per-object `tns` block: the stored TNS association as of the snapshot it came from (`checked: false` or `null` means the object has not been checked against TNS, not that it has no TNS counterpart). The field is additive and documented in the OpenAPI document; no existing field changes.

### Changed

- The cone-search code gains an internal nearest-first listing order used by the chat connector; the public `GET /api/cone` order and paging are unchanged.
- The API request guard (per-request budget and database-unavailable handling) is refactored into a reusable `run_guarded` helper shared by the API views and the MCP tools, with no change in behavior.
- Deploy note: the gitops change routes `/mcp` to the web pods through its own Ingress and Traefik middleware (a generous per-IP ceiling; the fine-grained limits are the app's), rendered only when the API is public; passes the MCP settings to the web tier (set `MCP_API_BASE_URL` to the DEV host on DEV, and add OpenAI's published ChatGPT connector egress ranges to `MCP_PROVIDER_CIDRS`); and wires `TNS_BOT_*` credentials into celery-worker and celery-beat as optional secret refs, so it can deploy before the TNS secret is sealed. Until the maintainer seals TNS bot credentials on each cluster, TNS-name lookups answer "TNS unavailable". Confirm the Lasair and ANTARES link templates against the live sites before launch. The default cache now sets one-second Valkey socket and connect timeouts, so a stalled Valkey raises and the MCP limits fail open instead of hanging web threads; an unresolvable Valkey host can still take several seconds per call because name lookup is outside those timeouts.

### Fixed

- The `RefreshTnsSnapshot` periodic task now stays enabled across restarts: the ingest consumers' `locked_init` no longer turns it off, so the TNS snapshot keeps refreshing and TNS-name lookups stay available once credentials are present.

## [0.15.0] - 2026-10-01

### Added

- Object lookup by `diaObjectId`: `GET /api/objects/<diaObjectId>` for one object and `POST /api/lookup` for an ordered batch of tagged inputs (`id`, `position`, or `tns`). Every input produces exactly one result, in input order, echoing the input as sent; a malformed input is reported as `invalid_input` in its own result without failing the rest. Each object reports a fixed status code (`not_in_service`, `crossmatch_pending`, `coincident_sources`, `no_coincident_source`, `not_searched`), its per-catalog search outcomes, and its coincident sources. IDs are accepted as JSON integers or decimal strings, and every object carries `diaObjectId_str` beside the integer `diaObjectId` for JavaScript clients.
- Position queries: `GET /api/cone` pages every Rubin object the service has seen within a radius of a position (matched or not), bounded across pages by an `as_of` limit on ingest time (a bound, not a snapshot: an alert whose ingest commits mid-walk with an ingest time at or before `as_of` can still appear on a later page), and `position` inputs in `POST /api/lookup` search many positions in one request.
- TNS-name lookup: `GET /api/tns/<name>` (and `tns` inputs in `POST /api/lookup`) resolves a TNS designation such as `2026abc` or `SN 2026abc` against the local TNS snapshot and returns the Rubin objects around it; a name absent from a current snapshot reports `tns_name_not_found`, and a stale or missing snapshot reports `resolver_unavailable`.
- Per-object crossmatch provenance: from release 0.15.0 on, each crossmatch records, per object, the crossmatch radius, catalog releases, per-broker reliability cuts, per-catalog search outcome (checked against each catalog's HATS coverage map), and the brokers that had delivered the object. Lookups report it with each object and match, through a shared `provenance_sets` map; objects crossmatched before recording started report `not_recorded`, name the release that started recording, and are offered the current settings as a labeled best guess. The published Hopskotch payload is unchanged.
- Catalog-property filters and counts on the new queries: catalog-qualified `_min`/`_max` bounds (for example `gaia_dr3.parallax_over_error_min`) plus generic `catalog`, `separation_arcsec_max`, and `reliability_min`/`_max` filters mark every result `qualifies: true|false` with a reason instead of dropping inputs, and `response=count` returns counts by status and qualification without objects.
- `GET /api/status` (service and database availability, version, TNS-resolution availability; always `200`) and `GET /api/describe` (catalogs with releases, what `catalog_source_id` means per catalog, filterable fields with units, per-request limits, detail levels, and the reliability-cut table).
- Agent-facing documentation: a complete OpenAPI 3.1 document at `/openapi.json` (every operation, parameter, response field, status value, and error code, with units), `/llms.txt`, and the API reference as Markdown at `/api-docs.md`, all rendered from the same builders as the HTML `/api-docs` page.
- Every successful API response carries a service-level `provenance` block (service version, contract version, crossmatch radius, catalog releases, and per-broker reliability cuts), and every API error carries a fixed `code`, a `message`, the offending `param` or `params`, and `retryable`.
- New settings: `API_REQUEST_BUDGET_SECONDS` (default 5 s), `API_MAX_IDS` (1000), `API_MAX_POSITIONS` (200), `API_MAX_CONE_RADIUS_ARCSEC` (60), `API_MAX_OBJECTS_PER_POSITION` (100), and `API_MAX_OBJECTS_PER_REQUEST` (5000) bound each API request; `GAIA_RELEASE`, `DES_RELEASE`, `DELVE_RELEASE`, and `SKYMAPPER_RELEASE` label the catalog releases in service; `GAIA_FOOTPRINT_MOC_ORDER`, `DES_FOOTPRINT_MOC_ORDER`, `DELVE_FOOTPRINT_MOC_ORDER`, and `SKYMAPPER_FOOTPRINT_MOC_ORDER` report each catalog's coverage-map resolution; and `ANTARES_DECLARED_MIN_RELIABILITY` / `LASAIR_DECLARED_MIN_RELIABILITY`, each with a matching `_AS_OF` date, declare the reliability cuts those brokers enforce before alerts arrive (unset reports `not_declared`).
- Migration `0011` adds the provenance-set and per-object crossmatch-record tables. Migration `0012` builds an index on the lowercased TNS object name with `CREATE INDEX CONCURRENTLY`; if it is interrupted, drop the INVALID `core_tns_name_lower_idx` index on `tns_objects` and restart one ingest consumer to re-apply it.

### Changed

- `GET /api/recent-crossmatches` gains the response contract without changing any existing field: pages add the `provenance` block, an `as_of` pin, and `diaObjectId_str` beside each integer `diaObjectId`, and a page's `next_cursor` now pins the walk to alerts ingested at or before `as_of` (cursors issued before the upgrade keep working and continue the walk). Error bodies keep the `error` string with the same text and add `code`, `message`, `param`, and `retryable`. The endpoint now runs under the per-request budget, answering `400 query_too_expensive` when a request overruns it and `503 service_unavailable` with `Retry-After` when the database is unreachable; its page-size defaults are unchanged, so a very large page at `detail=full` can overrun the budget and should be requested smaller.
- `GET /api/recent-crossmatches` now returns `400 unsupported_parameter` for a filter-named parameter or `response`, which it previously ignored, so unfiltered results are never mistaken for filtered ones; every other unknown parameter is still ignored.
- The web tier runs gunicorn with threaded workers (`--worker-class gthread`, `WEB_THREADS`, default 4) and an explicit `--timeout` (`WEB_TIMEOUT`, default 30 s), so `/healthz` and the HTML pages are not queued behind slow API requests, and sets `DATABASE_CONNECT_TIMEOUT` (default 3 s) for the web tier only, so an unreachable database fails fast into a structured `503`.
- Deploy note: before promoting to PROD, the gitops repo needs one shared environment block for every provenance input (`MIN_DIASOURCE_RELIABILITY`, `CROSSMATCH_RADIUS_ARCSEC`, the HATS URLs, the catalog release overrides, and the declared ANTARES and Lasair cuts) included in the Pitt-Google consumer, Celery worker, beat, and web containers, so recorded and reported provenance agree; and a stricter edge rate limit for `api/lookup`, `api/cone`, and `api/tns`. Migrations `0011` and `0012` apply when the ingest consumers start.

## [0.14.0] - 2026-09-25

### Changed

- Upgrade LSDB from 0.10.4 to 0.11.0, which moves hats to 0.11.0, nested-pandas to 0.7.2, and pandas from 2.3.3 to 3.0.6 (lsdb 0.11's hats and nested-pandas require pandas 3); db-dtypes moves transitively from 1.6.0 to 1.7.1. numpy, pyarrow and dask are unchanged. The app and the Dask cluster must run the same image; validate with the replay before promoting to PROD (see `docs/runbooks/crossmatch-replay.md`).
- The crossmatch replay runbook no longer sets `CROSSMATCH_REPLAY_ENABLED` or `--image-tag` on the command line: the gitops chart now enables replay in the DEV pods only and sets `APP_VERSION` on every app pod, so a replay against PROD is refused regardless of what the operator types and each snapshot records the deployed image tag automatically.

## [0.13.1] - 2026-09-24

### Fixed

- `replay_export_sample` no longer hashes and sorts every qualifying row: each coverage category now walks its index from a seed-derived starting diaObjectId (wrapping around), so an export takes seconds on production-sized tables instead of running for many minutes. The same seed over the same data still reproduces the sample. A new `--statement-timeout` (default 120 s) cancels any single query that runs longer, so an export can never hold a long query on the PROD database.

## [0.13.0] - 2026-09-24

### Added

- Crossmatch replay tool for validating dependency upgrades without live alerts: `replay_export_sample` exports a read-only coverage sample of historical alerts (PROD), `replay_run` replays it through the production crossmatch compute step on the Dask cluster without writing or publishing anything (DEV only, gated by the new `CROSSMATCH_REPLAY_ENABLED` setting), and `replay_compare` diffs two snapshots into a grouped Markdown report. See `docs/runbooks/crossmatch-replay.md`.

### Changed

- `crossmatch_batch` now delegates its in-memory work to a shared `compute_crossmatch` step and persists through callbacks at the same points as before; batch behavior, write order, and metrics are unchanged. The Dask version-alignment check is callable without the startup fail-fast (`check_cluster_alignment`); the Celery startup guard behaves as before.

## [0.12.0] - 2026-08-19

### Added

- TNS (Transient Name Service) cross-link on published matches: when an alert's position coincides with a known TNS object (within `TNS_MATCH_RADIUS_ARCSEC`), the payload gains a `tns` block (name, object-page link, classification, redshift, separation, objid) plus a `tns_checked` / `tns_snapshot_epoch` enrichment indicator. Backed by a periodically refreshed local snapshot of TNS's public objects (new tables via migration `0010`); best-effort, so a missing or stale snapshot never blocks a crossmatch batch. Deploy note: the refresh task stays disabled until the TNS bot credentials (`TNS_BOT_ID` / `TNS_BOT_NAME` / `TNS_BOT_API_KEY`) are provisioned as a per-cluster secret.

## [0.11.0] - 2026-08-12

### Changed

- Upgraded `lsdb` to 0.10.4 (with aligned `hats` 0.10.4 and `nested-pandas` 0.6.10) across all pin sites; no serialization-critical package moved.

### Added

- Cluster-side lsdb/hats version guard in `core/dask.py`. `distributed`'s `get_versions()` omits lsdb, so an app/cluster skew was previously silent; the guard queries workers via `client.run` and fails fast on drift. Deploy note: the Dask cluster image tag must advance in lockstep with the app, or the guard CrashLoops on skew.

## [0.10.1] - 2026-08-10

### Added

- Footer reports (and, for a tagged release, links) the running version by wiring `APP_VERSION` from the deployed image tag, instead of showing `0.0.0`.

### Changed

- NSF acknowledgment wording updated to "findings and conclusions".

## [0.10.0] - 2026-08-10

### Added

- Web frontend (Django MVC) served alongside the API, deployed at `crossmatch[-dev].scimma.org/`.

## [0.9.1] - 2026-08-10

### Fixed

- Hardened database migration application at deploy time so migrations apply cleanly under the startup advisory lock (robust `locked_init`).

## [0.9.0] - 2026-07-22

### Added

- Alert payload retention: a periodic sweep ages out stored alert payloads past a configurable grace period.

## [0.8.0] - 2026-07-21

### Fixed

- Recover crossmatch batches killed mid-run: an interrupted batch (e.g. worker kill) is returned to a retryable state instead of being stranded.

## [0.7.0] - 2026-07-21

### Fixed

- Single-catalog resilience: one catalog failing (no spatial overlap or a read error) no longer discards the whole batch's matches; the batch continues across the remaining catalogs.

## [0.6.2] - 2026-07-20

### Fixed

- DES Y6 Gold and DELVE DR3 Gold catalog access over S3.

## [0.6.1] - 2026-07-20

### Fixed

- Correct accounting of asynchronous Hopskotch delivery so publish success and failure are tracked accurately.

## [0.6.0] - 2026-07-14

### Added

- Pagination for the recent-crossmatch read-model API.

## [0.5.0] - 2026-07-13

### Added

- Recent-crossmatch API endpoint exposing recent matches to the public science community.

## [0.4.0] - 2026-07-13

### Added

- Scientist-facing read model backing the public API.

## [0.3.3] - 2026-07-10

### Fixed

- Treat a catalog-read `FileNotFoundError` as a transient error and retry it.
- Recover batches stuck in QUEUED using `queued_at` timing.

## [0.3.2] - 2026-07-10

### Fixed

- Retry transient catalog-read errors during crossmatch.

## [0.3.1] - 2026-07-10

### Fixed

- Recycle broker-consumer database connections to avoid stale or closed-connection errors.

## [0.3.0] - 2026-07-06

### Added

- Application metrics instrumentation and a monitoring dashboard.

## [0.2.0] - 2026-06-30

### Added

- pytest-django + factory_boy test harness covering the crossmatch to notify pipeline (notify transition, MATCHED/notify ordering and atomicity, fail-loud crossmatch, payload/catalog validation, ingest idempotency, batch dispatch thresholds, stuck-QUEUED recovery).
- CI: a pytest workflow (builds the image, runs against Postgres) and a lock-drift guard.
- `requirements.lock` as the reproducible dependency source of truth.

### Changed

- Crossmatch now fails loud on catalog open/compute errors (the batch reverts to INGESTED and retries) instead of silently zero-matching.

## [0.1.3] - 2026-06-29

### Fixed

- Race where a notify could fire before the batch reached MATCHED.

## [0.1.2] - 2026-06-29

### Fixed

- Correct the NOTIFIED status transition.

## [0.1.1] - 2026-06-29

### Fixed

- Pin `hats` to 0.9.0 to match the Dask cluster and avoid version skew.

## [0.1.0] - 2026-06-12

Initial release of the crossmatch service.

### Added

- Alert ingestion and normalization from the ANTARES, Lasair, and Pitt-Google brokers, including auto-creation of the local Hopskotch topic in development.
- LSDB crossmatch (lsdb 0.9.0) of alert coordinates against HATS catalogs on a remote Dask cluster: Gaia DR3, DES Y6 Gold, DELVE DR3 Gold, and SkyMapper DR4.
- Catalog-specific published payloads with per-catalog column mapping.
- Match publication over Hopskotch (Kafka) via hop-client.
- Fail-fast Dask version check to catch app/cluster version skew.
- Kubernetes/Helm deployment charts and a GHCR container-image build/publish pipeline.
- `structlog` structured logging.

### Changed

- Version-pinned Python dependencies.
- Adopted Valkey (replacing RabbitMQ) for Celery, with a `VALKEY_SERVICE` / `VALKEY_PORT` env contract harmonized across Docker, Kubernetes, and Django settings.

### Fixed

- Register the correct Celery task modules (`tasks.crossmatch`, `tasks.schedule`) and remove the stale `tasks/tasks.py`, resolving unregistered-task errors in the workers and beat.
- Postgres init race condition on startup.
- diaSourceId reliability filtering.

[Unreleased]: https://github.com/scimma/crossmatch-service/compare/v0.27.0...HEAD
[0.27.0]: https://github.com/scimma/crossmatch-service/compare/v0.26.3...v0.27.0
[0.26.3]: https://github.com/scimma/crossmatch-service/compare/v0.26.2...v0.26.3
[0.26.2]: https://github.com/scimma/crossmatch-service/compare/v0.26.1...v0.26.2
[0.26.1]: https://github.com/scimma/crossmatch-service/compare/v0.26.0...v0.26.1
[0.26.0]: https://github.com/scimma/crossmatch-service/compare/v0.25.0...v0.26.0
[0.25.0]: https://github.com/scimma/crossmatch-service/compare/v0.24.0...v0.25.0
[0.24.0]: https://github.com/scimma/crossmatch-service/compare/v0.23.0...v0.24.0
[0.23.0]: https://github.com/scimma/crossmatch-service/compare/v0.22.0...v0.23.0
[0.22.0]: https://github.com/scimma/crossmatch-service/compare/v0.21.0...v0.22.0
[0.21.0]: https://github.com/scimma/crossmatch-service/compare/v0.20.0...v0.21.0
[0.20.0]: https://github.com/scimma/crossmatch-service/compare/v0.19.1...v0.20.0
[0.19.1]: https://github.com/scimma/crossmatch-service/compare/v0.19.0...v0.19.1
[0.19.0]: https://github.com/scimma/crossmatch-service/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/scimma/crossmatch-service/compare/v0.17.0...v0.18.0
[0.17.0]: https://github.com/scimma/crossmatch-service/compare/v0.16.2...v0.17.0
[0.16.2]: https://github.com/scimma/crossmatch-service/compare/v0.16.1...v0.16.2
[0.16.1]: https://github.com/scimma/crossmatch-service/compare/v0.16.0...v0.16.1
[0.16.0]: https://github.com/scimma/crossmatch-service/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/scimma/crossmatch-service/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/scimma/crossmatch-service/compare/v0.13.1...v0.14.0
[0.13.1]: https://github.com/scimma/crossmatch-service/compare/v0.13.0...v0.13.1
[0.13.0]: https://github.com/scimma/crossmatch-service/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/scimma/crossmatch-service/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/scimma/crossmatch-service/compare/v0.10.1...v0.11.0
[0.10.1]: https://github.com/scimma/crossmatch-service/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/scimma/crossmatch-service/compare/v0.9.1...v0.10.0
[0.9.1]: https://github.com/scimma/crossmatch-service/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/scimma/crossmatch-service/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/scimma/crossmatch-service/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/scimma/crossmatch-service/compare/v0.6.2...v0.7.0
[0.6.2]: https://github.com/scimma/crossmatch-service/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/scimma/crossmatch-service/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/scimma/crossmatch-service/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/scimma/crossmatch-service/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/scimma/crossmatch-service/compare/v0.3.3...v0.4.0
[0.3.3]: https://github.com/scimma/crossmatch-service/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/scimma/crossmatch-service/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/scimma/crossmatch-service/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/scimma/crossmatch-service/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/scimma/crossmatch-service/compare/v0.1.3...v0.2.0
[0.1.3]: https://github.com/scimma/crossmatch-service/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/scimma/crossmatch-service/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/scimma/crossmatch-service/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/scimma/crossmatch-service/releases/tag/v0.1.0
