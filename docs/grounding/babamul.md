# Grounding dossier: Babamul as a fourth upstream alert broker

Verbatim extraction only. APP = crossmatch-service (this repo)
GITOPS = ../crossmatch-service-k8s-gitops
Paths are relative to APP unless prefixed GITOPS.

## 1. Existing Babamul footprint

`grep -ri babamul` over APP and GITOPS (excluding .git) returns one hit:

- `docs/ideation/2026-07-08-scientist-facing-data-products-ideation.md:35`
  > The mature-broker query surface is remarkably uniform** across ANTARES, ALeRCE, Lasair, Fink, Pitt-Google, Babamul: ...

No code, config, chart, test, plan, or brainstorm mentions Babamul.

## 2. Broker name literals

- `crossmatch/core/models.py:136-137` (`AlertDelivery`)
  > # 'antares' | 'lasair'
  > broker = models.TextField(null=False)
- `crossmatch/core/provenance.py:42-44`
  > # Broker identifiers as stored in ``AlertDelivery.broker``, in reporting order.
  > _BROKER_ENFORCED = ('antares', 'lasair')
  > _SERVICE_ENFORCED = 'pittgoogle'
- `crossmatch/api/summary.py:365-367` (`broker_names()`, validates the `broker` query param)
  > return [cut['broker'] for cut in reliability_cuts()]
- `crossmatch/api/openapi.py:315`: `'description': 'Broker identifier (e.g. antares).',`
- Consumer constants: `crossmatch/brokers/antares/consumer.py:21` `BROKER_NAME = 'antares'`;
  `crossmatch/brokers/lasair/consumer.py:20` `BROKER_NAME = 'lasair'`;
  `crossmatch/brokers/pittgoogle/consumer.py:34` `BROKER_NAME = 'pittgoogle'`.

## 3. Shared ingest gate

`crossmatch/brokers/__init__.py:13`
> def ingest_alert(canonical: dict, broker: str) -> bool:

`crossmatch/brokers/__init__.py:70-71`
> _, created = AlertDelivery.objects.get_or_create(
>     alert=alert_obj,
>     broker=broker,

`crossmatch/brokers/__init__.py:19-22` canonical keys:
> lsst_diaObject_diaObjectId, ra_deg, dec_deg,
> lsst_diaSource_diaSourceId, event_time, event_time_basis, reliability,
> payload (event_time_basis may be absent, which stores NULL)

Callers: `brokers/antares/consumer.py:72`, `brokers/lasair/consumer.py:56`, `brokers/pittgoogle/consumer.py:105`.

## 4. Normalizers (`crossmatch/brokers/normalize.py`)

`:1`: `"""Alert normalization -- maps broker-specific alert schemas to the internal canonical format."""`

Defined: `normalize_antares` (:124), `normalize_lasair` (:169), `normalize_pittgoogle` (:195).
`normalize_lasair` (:169-187) docstring: "Lasair Kafka messages contain the filter SQL columns:
diaObjectId, firstDiaSourceMjdTai, ra, decl. No diaSource ID is provided." Its return dict maps
`diaObjectId`, `ra`, `decl`, `firstDiaSourceMjdTai`, `latestR` to the canonical keys.

## 5. Consumer and command shape

- `crossmatch/brokers/lasair/consumer.py:1-3` docstring: "Lasair Kafka alert consumer.
  Lasair broker: lasair-lsst-kafka.lsst.ac.uk:9092"
- `crossmatch/project/management/commands/`: `run_antares_ingest.py`, `run_lasair_ingest.py`,
  `run_pittgoogle_ingest.py`. Entrypoints in `crossmatch/entrypoints/run_<broker>_ingest.sh`.

## 6. Settings (`crossmatch/project/settings.py`)

Lasair, `:586-594`:
> # Lasair Kafka consumer
> LASAIR_KAFKA_SERVER = os.environ.get('LASAIR_KAFKA_SERVER', 'lasair-lsst-kafka.lsst.ac.uk:9092')
> LASAIR_TOPIC = os.environ.get('LASAIR_TOPIC', 'lasair_366SCiMMA_reliability_moderate')

ANTARES (`:618-622`) and Pitt-Google (`:630-634`) use the same pattern.

Filter standard, `:599-603`:
> # Single rule applied across every broker (ANTARES, Lasair, Pitt-Google):
> # the latest diaSource for a diaObject must have reliability >= this
> # crossmatch/brokers/<broker>/ consume the same variable.

Declared cuts: `_declared_cut(broker)` (`:902-916`) reads `{broker}_DECLARED_MIN_RELIABILITY`;
called for `'ANTARES'` and `'LASAIR'` only (`:946-950`).

Object-link templates, `:692-698`: `LASAIR_OBJECT_URL_TEMPLATE` (`https://lasair.lsst.ac.uk/objects/{diaObjectId}/`)
and `ANTARES_OBJECT_URL_TEMPLATE` (`https://antares.noirlab.edu/loci/lookup/{diaObjectId}`). No Pitt-Google link.

## 7. Docker compose and Helm chart

- `docker/docker-compose.yaml`: services `antares-consumer` (:13), `lasair-consumer` (:54),
  `pittgoogle-consumer` (:89). Only Pitt-Google mounts a key file, `:128`:
  > - ${GCP_KEY_FILE:-./secrets/gcp-pittgoogle-key.json}:/var/run/secrets/gcp/key.json:ro
- `kubernetes/charts/crossmatch-service/values.yaml:32-39` `lasair_consumer:`
  (`service.host: "lasair-consumer"`, `group_id: "scimma-crossmatch-prod"`).
- `templates/statefulset.yaml:1` `{{- if .Values.antares_consumer.enabled }}`; `:145` `{{- if .Values.lasair_consumer.enabled }}`.
- `templates/_helpers.yaml:74` `define "antares.env"` (secret `antares`); `:96` `define "pittgoogle.env"`
  (secret `gcp-pittgoogle`, `:107`). No `lasair.env` define.

## 8. Deploy contract (APP `deploy-contract.yaml:14-15`)

> #                (antares-consumer, lasair-consumer, pittgoogle-consumer,
> #                 celery-worker, celery-beat, flower, postgres)

## 9. GitOps (`GITOPS/apps/crossmatch-service/`)

- `values.yaml:48` `antares_consumer:`, `:68` `lasair_consumer:`, `:103` `pittgoogle_consumer:`.
- `values.yaml:98-101`: `antares_declared_min_reliability: "0.6"`, `lasair_declared_min_reliability: "0.6"`
  (`_as_of: "2026-10-05"`); comment `:95-97` "Confirmed by the maintainer 2026-10-05 ... both cut at 0.6."
- `values-dev.yaml:48-52`, `values-prod.yaml:78-82`: per-consumer overrides for antares/lasair/pittgoogle.
- `ci/check_env_contract.py:28-30` maps `antares-consumer`, `lasair-consumer`, `pittgoogle-consumer` to workloads.
- `apps/monitoring/templates/prometheusrule-symptom.yaml:101`:
  > "An alert-stream consumer (antares/lasair/pittgoogle) StatefulSet has 0 ready replicas; ingestion from that broker is stalled."

## 10. User-facing broker lists

- `crossmatch/web/config.py:134-149` `brokers()`: `'name': 'ANTARES'`, `'name': 'Lasair'`, `'name': 'Pitt-Google'`.
- `crossmatch/chat_mcp/projection.py:88-90`:
  > 'classifications; the brokers (Lasair, ANTARES, Pitt-Google) serve those.',
- `crossmatch/chat_mcp/projection.py:200-201`: `'lasair': settings.LASAIR_OBJECT_URL_TEMPLATE.format(...)`,
  `'antares': settings.ANTARES_OBJECT_URL_TEMPLATE.format(...)`.
- `crossmatch/chat_mcp/tools.py:362-363`:
  > '(ANTARES, Lasair, Pitt-Google; give broker as antares, lasair or '
  > 'pittgoogle), ...
- `crossmatch/chat_mcp/views.py:52`: "Offer the TNS, Lasair and ANTARES links in each answer for ..."
- `CONCEPTS.md:69-72`:
  > ### Broker
  > An upstream service that delivers the Vera C. Rubin Observatory alert stream — ANTARES,
  > Lasair, and Pitt-Google. Each Broker has its own ingestion and normalization path that
  > maps its wire format onto the common Alert shape.
- `CONCEPTS.md:45-46`: "ANTARES and Lasair enforce it in their own broker-side filters, while the
  Pitt-Google subscription enforces the service's `MIN_DIASOURCE_RELIABILITY`."

## 11. Design docs (APP)

- `docs/brainstorms/2026-03-06-add-lasair-broker-brainstorm.md:3`: `topic: add Lasair as a second alert broker alongside ANTARES`
- `:11-12`: "An extension of the design that adds **Lasair** as a second LSST alert broker alongside
  ANTARES. Both brokers receive the same underlying LSST alert stream..."
- `:50-51`: "Rename `antares/` -> `brokers/antares/` and add `brokers/lasair/`."
- Other onboarding files (names only, not read): `docs/plans/2026-03-06-feat-add-lasair-to-design-doc-plan.md`,
  `docs/plans/2026-03-06-feat-lasair-kafka-consumer-plan.md`,
  `docs/brainstorms/2026-04-03-add-pittgoogle-alert-consumer-requirements.md`,
  `docs/plans/2026-04-03-001-feat-add-pittgoogle-alert-consumer-plan.md`.
- `docs/solutions/`: no file name concerns broker onboarding.

## 12. Gaps (by grep)

No Babamul string in code, config, tests, chart, compose, or docs beyond section 1.
Babamul is absent from `web/config.py:brokers()`, `provenance._BROKER_ENFORCED`,
`summary.broker_names()`, the chat link builder, and the MCP tool descriptions.
