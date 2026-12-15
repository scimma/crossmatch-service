# Grounding dossier: catalog URL failover (scimma/crossmatch-service#149)

Extraction only. Verbatim repo text as of 2026-12-08 (branch fix/release-erred-dask-futures-on-read-retry). Untracked file.

## 1. How catalog URLs are configured

settings.py:26-29 (one env var and one default string per catalog; no list type):
```
GAIA_HATS_URL = os.getenv('GAIA_HATS_URL', 's3://stpubdata/gaia/gaia_dr3/public/hats')
DES_HATS_URL = os.getenv('DES_HATS_URL', 's3://stpubdata/mast/public/des/hats/des_y6_gold')
DELVE_HATS_URL = os.getenv('DELVE_HATS_URL', 's3://stpubdata/mast/public/delve/hats/delve_dr3_gold')
SKYMAPPER_HATS_URL = os.getenv('SKYMAPPER_HATS_URL', 'https://data.lsdb.io/hats/skymapper_dr4')
```
settings.py:31 and :35: `EUCLID_DR1_MER_DEEP_HATS_URL`, `EUCLID_DR1_MER_WIDE_HATS_URL` (both `s3://nasa-irsa-euclid-dr1/...`).
settings.py:73-75: a disabled catalog (`*_ENABLED`) "is left out of CROSSMATCH_CATALOGS entirely".

settings.py:126-129 and :260-268 (each `CROSSMATCH_CATALOGS` entry carries one string):
```
        'name': 'skymapper_dr4',
        'hats_url': SKYMAPPER_HATS_URL,
```
settings.py:267: `'skip_point_map': True,`

settings.py:39-41: "Change a label together with its HATS URL when a new release is served."

settings.py:622-624 (the only read-retry knobs):
```
CROSSMATCH_READ_RETRIES = int(os.getenv('CROSSMATCH_READ_RETRIES', '3'))
CROSSMATCH_READ_RETRY_BACKOFF_SECONDS = float(
    os.getenv('CROSSMATCH_READ_RETRY_BACKOFF_SECONDS', '1.0')
```

docker/docker-compose.yaml:225-230 and :375-380 (same defaults with `:-`), e.g. :228:
```
      SKYMAPPER_HATS_URL: "${SKYMAPPER_HATS_URL:-https://data.lsdb.io/hats/skymapper_dr4}"
```
kubernetes/charts/crossmatch-service/values.yaml:167-172, e.g. :170 `skymapper_hats_url: "https://data.lsdb.io/hats/skymapper_dr4"`.
kubernetes/charts/crossmatch-service/templates/_helpers.yaml:177-178: `- name: SKYMAPPER_HATS_URL` / `value: {{ .Values.crossmatch.skymapper_hats_url | quote }}`.
kubernetes/dev-overrides.yaml.example:33: same key as values.yaml.
deploy-contract.yaml:202-203: `- name: SKYMAPPER_HATS_URL` / `source: plain`.
scripts/dump_catalog_columns.py:17: "For networks that cannot reach AWS S3, the data.lsdb.io mirror at"; :35-53 is a second hard-coded URL dict (:46 `"SKYMAPPER_HATS_URL", "https://data.lsdb.io/hats/skymapper_dr4"`).
scimma_crossmatch_service_design.md:130: "the other defaults point at `https://data.lsdb.io/hats/...` mirrors." Its Gaia default, `s3://stpubdata/hats/gaia/dr3/`, differs from settings.py:26.

## 2. Opening a catalog

crossmatch/matching/catalog.py:213-235 `_open_catalog`:
```
    url = catalog_config['hats_url']
    if not catalog_config.get('skip_point_map'):
        return lsdb.open_catalog(url, columns=columns)
    return _read_dataset(hats.read_hats(url, read_moc=False), columns=columns)
```
catalog.py:182 `_catalog_cache = {}`. catalog.py:238-274 `_get_catalog` caches by catalog `name`, logs `'Loading HATS catalog', catalog=name, url=url`, and checks columns against `_open_catalog(catalog_config, "all")` (:263) first.

## 3. Failure classification and retry

catalog.py:23-40 (comments, verbatim excerpts):
```
# FileNotFoundError is included deliberately: when data.lsdb.io is slow/flaky
# under a large batch's concurrent range reads, fsspec surfaces the dropped read
# as FileNotFoundError(url) even though the parquet file exists (a direct GET
# returns HTTP 200). Retrying recovers it.
# ClientResponseError is an HTTP error response from the catalog host mid range
# read. ... the status code is lost in the wrapping, so it is treated
# like FileNotFoundError: retried, then the catalog is skipped rather than failing
# every future batch loud.
_TRANSIENT_READ_SIGNATURES = (   # catalog.py:40
    'ClientResponseError', 'ServerDisconnectedError', 'ServerTimeoutError',
    'ClientConnectionError', 'ClientOSError', 'ClientPayloadError',
    'ConnectionResetError', 'FileNotFoundError',
)
```
catalog.py:52 `_transient_read_signature` matches class name or message over the cause chain; catalog.py:75 `is_transient_read_error`.

catalog.py:138 `_read_with_retry`: "retrying only on transient remote-read disconnects with linear backoff." It re-runs the same `read_fn` with the same `catalog_config`; the URL is not changed between attempts.

tasks/crossmatch.py:35-38: `CATALOG_MATCHED = 'matched'`, `CATALOG_EMPTY = 'empty'`, `CATALOG_NO_OVERLAP = 'no_overlap'`, `CATALOG_SKIPPED = 'skipped'`.

tasks/crossmatch.py:642-683 (per-catalog loop in `compute_crossmatch`, def at :580):
```
    # Crossmatch against each configured catalog sequentially. Best-effort
    # resilience (R1/R2): one persistently-failing catalog is skipped, not fatal.
    ...
    for catalog_config in settings.CROSSMATCH_CATALOGS:   # :642
            if (isinstance(exc, RuntimeError)             # :660-661
                    and "Catalogs do not overlap" in str(exc)):
                outcome = CATALOG_NO_OVERLAP
            elif not is_transient_read_error(exc):
                logger.exception('Crossmatch failed for catalog', ...)
                raise                                     # :674
            else:
                logger.warning('Catalog skipped after transient read failure',
                               catalog=catalog_name, error=str(exc))  # :681
                outcome = CATALOG_SKIPPED                 # :683
```
tasks/crossmatch.py:710-716 (>=1-success guard):
```
    if len(skipped) == len(result.catalog_outcomes):
        raise RuntimeError(
            f'All {len(settings.CROSSMATCH_CATALOGS)} catalogs failed to read '
            f'for this batch; reverting rather than publishing empty '
```
tasks/crossmatch.py:717: "Mark coverage (R4): stamp each published payload with the catalogs skipped in this batch so a consumer can tell what the crossmatch covered."
crossmatch/matching/payload.py:156: "``partial`` (true iff any catalog was skipped)".

## 4. Persisted per-catalog state

crossmatch/core/models.py:18-22:
```
class CatalogSearchOutcome(models.TextChoices):
    """How one catalog was searched for one crossmatched object."""
    ...
    SKIPPED_READ_FAILURE = 'skipped_read_failure', _('skipped after a read failure')
```
models.py:418-419: "``catalog_outcomes`` maps every catalog in service at crossmatch time to a ``CatalogSearchOutcome`` code." models.py:436: `catalog_outcomes = models.JSONField(null=False)`.
crossmatch/api/contract.py:144: `'skipped_read_failure': 'The catalog was skipped after a read failure.',`

No model, table or column records catalog health, last success, or disabled state. The per-batch outcome (models.py:436) is the only persisted per-catalog state found.

## 5. Incidents recorded in repo text

CHANGELOG.md:20 (verbatim excerpt): "...it is retried, and if it persists the catalog is skipped for the batch (`partial` payload) instead of failing the batch."

CHANGELOG.md:26 (SkyMapper dead URL, verbatim excerpt): "SkyMapper DR4 is read from `https://data.lsdb.io/hats/skymapper_dr4` by default. On 2026-10-27 data.lsdb.io rebuilt SkyMapper DR4 as a HATS collection, and the old `.../skymapper_dr4/catalog` URL now returns 404, so every crossmatch batch since then skipped SkyMapper as a transient read failure. ... A local `docker/.env` that sets `SKYMAPPER_HATS_URL` to the old URL needs updating; DEV and PROD take the URL from gitops."
The recorded fix is a URL change; no second URL is mentioned.

docs/solutions/integration-issues/hats-catalog-read-flaky-endpoint-filenotfounderror.md (since consolidated into
`hats-catalog-read-transient-disconnect-fsspec-typeerror.md`):
- :2 title: "A flaky data.lsdb.io read surfaces as FileNotFoundError for a file that exists, and stalls the whole pipeline"
- :23-27 "The DES / DELVE / SkyMapper HATS catalogs were served over HTTP from `data.lsdb.io` (DES and DELVE have since moved to `s3://stpubdata`; only SkyMapper DR4 is still served from `data.lsdb.io`)."

docs/solutions/integration-issues/hats-catalog-read-transient-disconnect-fsspec-typeerror.md:2 title: "Transient data.lsdb.io disconnects surface as a cryptic fsspec TypeError, not a network error"

docs/solutions/integration-issues/dask-erred-futures-replay-failed-catalog-read.md:
- :2 title: "A failed catalog read wedges a batch: the Dask scheduler hands every retry the stored error"
- :25 "One failed SkyMapper read on DEV (2026-12-06 05:39Z) stopped all crossmatching there for about 35 hours."
- :29 "PublishStalled fires because Gaia, DES and DELVE come before SkyMapper and commit their matches as each catalog finishes, but nothing is published."
Alert rules for those names are not defined in this repo.

## 6. Plans and settled scope

docs/plans/2026-07-20-002-fix-des-delve-s3-catalog-access-plan.md:
- :47 "Gold also have public (anonymous) S3 mirrors; SkyMapper DR4 does not (HTTPS only)."
- :64-68 (R5) "SkyMapper DR4 remains on `data.lsdb.io` HTTPS (no S3 mirror available); its residual exposure is explicitly accepted here. Because one failing catalog still aborts the whole batch (resilience deferred — see KD3), a SkyMapper degradation continues to abort batches..."
- :104-105 (KD1) "Switch DES and DELVE to public S3 mirrors; leave SkyMapper on HTTPS (no S3 mirror exists for it). _(session-settled 2026-07-20.)_"

docs/plans/2026-07-20-003-fix-crossmatch-single-catalog-resilience-plan.md:
- :56-57 (R1) "A catalog whose reads persistently fail (retries exhausted) is skipped for that batch — logged, loop continues — instead of aborting the whole batch."
- :65 (R5) "Catalog-skip events are observable to operators."


