# Grounding dossier: adding a new Rubin alert broker

Repo: crossmatch-service (v0.24.0, 2026-12-15).
Extraction only. Quotes are verbatim; pointers are file:line.

## 1. Fink / ALeRCE / AMPEL

No code, settings, CONCEPTS, CHANGELOG or plan mentions them. Only docs/ideation:
- docs/ideation/2026-07-08-scientist-facing-data-products-ideation.md:35
  "...uniform** across ANTARES, ALeRCE, Lasair, Fink, Pitt-Google, Babamul..."
- docs/ideation/2026-07-08-scientist-facing-data-products-ideation.md:66
  "every broker ships a REST API + pip client (`antares-client`, `alerce`, `lasair`, `fink-client`)"
- docs/ideation/2026-07-08-scientist-facing-data-products-ideation.md:102
  "Fink names each user filter as its own Kafka topic"

## 2. Broker identifiers and layout

- crossmatch/core/provenance.py:43-44
  "# Broker identifiers as stored in ``AlertDelivery.broker``, in reporting order."
  "_BROKER_ENFORCED = ('antares', 'lasair')"
  "_SERVICE_ENFORCED = ('pittgoogle', 'babamul')"
- Layout: crossmatch/brokers/{antares,lasair,pittgoogle,babamul}/consumer.py; shared crossmatch/brokers/normalize.py and crossmatch/brokers/__init__.py.
- crossmatch/brokers/lasair/consumer.py:1-7
  "Lasair broker: lasair-lsst-kafka.lsst.ac.uk:9092"
  "Topic: lasair_366SCiMMA_reliability_moderate"
  "Auth: no credentials required for ingest path"
  "Filter: reliability_moderate -- latestR > 0.6, nDiaSources >= 1, lastDiaSource < 1 day ago"
- crossmatch/brokers/pittgoogle/consumer.py:7-9
  "1. attribute filter 'attributes:diaObject_diaObjectId' (drops alerts without diaObjectId)"
  "2. SMT JavaScript UDF reliabilityFilter (drops alerts whose latest diaSource"
  "   has reliability < settings.MIN_DIASOURCE_RELIABILITY or missing/null reliability)"
- crossmatch/brokers/babamul/consumer.py:1-9
  "Babamul broker: kaboom.caltech.edu:9093, SASL_PLAINTEXT with SCRAM-SHA-512."
  "Each message value is an Avro Object Container File holding one LSST alert,"
  "with its schema embedded. The service applies its own reliability cut"
  "(``MIN_DIASOURCE_RELIABILITY``) because Babamul's topics are split by class,"
  "not by reliability."

## 3. Ingest path (shared)

- crossmatch/brokers/__init__.py:13 "def ingest_alert(canonical: dict, broker: str) -> bool:"
- crossmatch/brokers/__init__.py:15-19
  "Two-step atomic ingest gate (section 5.3).
   Step 1: upsert the Alert row by lsst_diaObject_diaObjectId.
   Step 2: record delivery for this broker; if already recorded, skip."
- crossmatch/brokers/__init__.py:21-25 canonical keys:
  "lsst_diaObject_diaObjectId, ra_deg, dec_deg,
   lsst_diaSource_diaSourceId, event_time, event_time_basis, reliability,
   payload (event_time_basis may be absent, which stores NULL)"
- crossmatch/brokers/__init__.py:74 "'alert already delivered by this broker, skipping'"; :78 `record_ingest_success(broker, 'duplicate')`
- Callers, each `ingest_alert(canonical, broker=BROKER_NAME)`: lasair/consumer.py:56, antares/consumer.py:72, pittgoogle/consumer.py:105, babamul/consumer.py:136.
- crossmatch/brokers/normalize.py normalizers:
  - :124 "def normalize_antares(" ("ANTARES alerts carry LSST-native field names prefixed with lsst_diaObject_ and lsst_diaSource_, plus ant_* ANTARES annotations.")
  - :169 "def normalize_lasair(raw_alert: dict) -> dict:"; reliability :185 `'reliability': raw_alert.get('latestR'),`
  - :195 "def normalize_pittgoogle(alert) -> dict:"; reliability :243
  - :291 "def normalize_babamul(record: dict, topic: str) -> dict | None:"; reliability :350 `'reliability': _finite(candidate.get('reliability')),`
- normalize.py:253 "def passes_reliability_cut(reliability, threshold: float) -> bool:"
  "Matches the Pitt-Google subscription filter: a missing, null, boolean, non-numeric or non-finite score fails, as does any score below the threshold."

## 4. Settings and env vars (crossmatch/project/settings.py)

- :959-961 "# Single rule applied across every broker (ANTARES, Lasair, Pitt-Google, Babamul):" / "# the latest diaSource for a diaObject must have reliability >= this"
- :967 `_min_reliability = float(os.environ.get('MIN_DIASOURCE_RELIABILITY', '0.6'))`
- Lasair :946-954: LASAIR_KAFKA_SERVER, :953 LASAIR_TOPIC default 'lasair_366SCiMMA_reliability_moderate', LASAIR_GROUP_ID.
- Pitt-Google :990-1001: "# Pitt-Google Pub/Sub consumer"; PITTGOOGLE_TOPIC, PITTGOOGLE_SUBSCRIPTION, PITTGOOGLE_PUBLISHER_PROJECT.
  :995-996 "# PITTGOOGLE_ENABLED is the one switch for Pitt-Google on a cluster, as"
  :1001 `PITTGOOGLE_ENABLED = os.getenv('PITTGOOGLE_ENABLED', 'false').lower() in (`
- Babamul :1011-1033: :1013-1014 "# BABAMUL_ENABLED is the one switch for Babamul on a cluster: it gates the" / "# consumer's deployment and every place the service names Babamul (provenance,"
  :1017 `BABAMUL_ENABLED = os.getenv('BABAMUL_ENABLED', 'false').lower() in ('true', '1', 'yes')`
  :1018-1023 BABAMUL_KAFKA_SERVER, _USERNAME, _PASSWORD, BABAMUL_GROUP_ID ("No timestamped fallback: Babamul keeps offsets per group."); :1024-1033 BABAMUL_TOPICS.
- Link templates :1091-1102: LASAIR_OBJECT_URL_TEMPLATE 'https://lasair.lsst.ac.uk/objects/{diaObjectId}/'; ANTARES_OBJECT_URL_TEMPLATE 'https://antares.noirlab.edu/loci/lookup/{diaObjectId}'; :1098-1099 "# Babamul's object page requires a (free) Babamul login and, like ANTARES, the"; BABAMUL_OBJECT_URL_TEMPLATE 'https://babamul.caltech.edu/objects/LSST/{diaObjectId}'.
- :1298-1302 "# Declared broker-enforced reliability cuts (R20, KTD8). ANTARES and Lasair"
  "# apply their own reliability filter before alerts reach this service, so the"
  "# service cannot observe the value; ... Pitt-Google's cut is"
  :1351 `_declared_cut('ANTARES')`, :1353 `_declared_cut('LASAIR')`.

## 5. Enable switches

- crossmatch/core/provenance.py:47-49 "def babamul_enabled() -> bool:" / "Whether Babamul is a broker on this cluster (``BABAMUL_ENABLED``)."
- :52-54 "def pittgoogle_enabled() -> bool:" / "Whether Pitt-Google is a broker on this cluster (``PITTGOOGLE_ENABLED``)."
- :57-61 `def _broker_enabled(broker: str) -> bool:` / "Whether ``broker`` is a current broker; ANTARES and Lasair always are." / `switches = {'pittgoogle': pittgoogle_enabled, 'babamul': babamul_enabled}`
- :64-73 supported_broker_names(): "A switched-off broker is still supported: its past deliveries stay in the database and stay visible in summaries and lookups."
- :76-82 enabled_broker_names(): "The brokers this cluster currently reads from, in reporting order."
- Helm/gitops: kubernetes/charts/crossmatch-service/values.yaml:50 "# BABAMUL_KAFKA_PASSWORD). The same value sets BABAMUL_ENABLED for the"; values.yaml:77 "# it needs the 'gcp-pittgoogle' secret. The same value sets PITTGOOGLE_ENABLED"; templates/_helpers.yaml:118-119 `- name: PITTGOOGLE_ENABLED` / `value: {{ .Values.pittgoogle_consumer.enabled | quote }}`; :92 and :171 BABAMUL_ENABLED.

## 6. Pitt-Google off switch (docs/plans/2026-12-15-1113-feat-pittgoogle-off-switch-plan.md)

- :15-16 Goal Capsule: "SCiMMA stops paying Google for the Pitt-Google Pub/Sub feed on DEV and PROD. Pitt-Google remains a broker that a configuration change can turn back on, and the alerts it already delivered stay visible to users."
- :31 Summary: "A single switch turns Pitt-Google on or off for a cluster. When it is off, the consumer is not deployed and the service stops presenting Pitt-Google as a current broker."
- :35 Problem Frame: "Rubin's alert rate keeps rising, and the Pitt-Google broker delivers alerts through Google Cloud Pub/Sub subscriptions that live in SCiMMA's own GCP project. Their cost has become prohibitive."
- :35 (cont.): "Babamul has a whole-service switch, but it hides the broker's history too, and the maintainer does not want that for either broker."
- :39-42 Key Decisions:
  ":39 **One switch per broker, following the Babamul pattern, rather than only a gitops consumer toggle.**"
  ":40 **The switch controls whether a broker is current. It never hides that broker's history, and this applies to Babamul as well.** Months of PROD Pitt-Google deliveries must not drop out of summary counts."
  ":41 **Turning the broker off includes deleting both GCP subscriptions, not just removing the pod.**"
  ":42 **`PITTGOOGLE_ENABLED` defaults to off, as `BABAMUL_ENABLED` does.** A deployment that never sets the switch cannot start paying by accident."
- CHANGELOG.md:21 "Pitt-Google is now a per-cluster choice, switched by `PITTGOOGLE_ENABLED` and off by default, because its Google Cloud Pub/Sub subscription is billed to our project."

## 7. Babamul plan (docs/plans/2026-11-11-1007-feat-babamul-broker-plan.md)

- :15-16 Objective: "Rubin alerts that Babamul passes through are crossmatched and published like those from ANTARES, Lasair and Pitt-Google, and Babamul is named wherever users see the list of brokers."
- :37 Summary: "Add a Babamul consumer that reads six of Babamul's LSST topics, applies the service's reliability cut itself, and feeds the existing alert and delivery records."
- :41 Problem Frame: "Nothing in the app code, its configuration or the gitops chart refers to it."
  ":48 **Link Babamul's object page even though it needs a login.**"
  ":49 **The service enforces the reliability cut for Babamul.** ... So Babamul counts as service-enforced in provenance, like Pitt-Google, rather than broker-enforced like ANTARES and Lasair."
  ":50 **The DEV volume measurement gates PROD.** Nobody knows the nightly rate on these six topics before connecting."
- Requirements:
  ":56 R1. The service consumes exactly these Babamul topics: ..."
  ":57 R2. A Babamul alert is ingested only when its diaSource reliability is at least `MIN_DIASOURCE_RELIABILITY`. An alert with missing or null reliability is dropped, as it is on Pitt-Google today."
  ":60 R4. ... the same canonical fields as the other brokers: diaObjectId, position in degrees, diaSourceId, reliability, and an event time with its basis."
  ":65 R7. The Babamul credentials live only in each cluster's sealed secrets and never in the repository."
  ":71 R10. The web page's broker list includes Babamul and its subscribed topics."
  ":72 R11. `/api/summary` counts Babamul deliveries and accepts `babamul` as a broker filter. The reliability-cut provenance lists Babamul as service-enforced at the service threshold."
  ":73 R12. The chat/MCP tool descriptions and the `CONCEPTS.md` Broker entry name Babamul with the other brokers."
  ":74 R13. Chat answers offer a per-object Babamul link to Babamul's object page and say that the page needs a Babamul account."
  ":78 R14. Babamul is enabled on DEV first, and three quantities are measured over at least one Rubin night before it is enabled on PROD..."
- :109-114 Dependencies: "The maintainer creates the SCiMMA Babamul account at https://babamul.caltech.edu/signup." / "Assumption (unverified): both Jetstream2 clusters can reach Babamul's Kafka endpoint, `kaboom.caltech.edu:9093`."
- Key Technical Decisions:
  :139 KTD1 "Read the stream with `confluent-kafka` and `fastavro` directly; do not use the `babamul` client."
  :160 KTD4 "The consumer group is `<username>-<suffix>`." compose `scimma-crossmatch-local`; DEV `scimma-crossmatch-dev`; PROD `scimma-crossmatch-prod`.
  :166 KTD5 "The event time comes from LSST data only." "Never read `candidate.jdstarthist`, `fp_hists` or `survey_matches`."
  :172 KTD6 "Babamul alerts are normalized in `normalize_babamul` ... and the reliability check lives in a pure helper."
  :181 KTD8 "The Babamul link is `https://babamul.caltech.edu/objects/LSST/{diaObjectId}`"
  :188 KTD10 "`_SERVICE_ENFORCED` in `crossmatch/core/provenance.py` becomes a tuple filtered by enablement."
- Units: :253 U1 settings/switch/provenance; :289 U2 normalizer; :325 U3 consumer, command, metric; :373 U4 user-facing parity; :425 U5 app-repo deploy plumbing; :466 U6 gitops enable DEV; :505 U7 gitops enable PROD.
- CHANGELOG.md:86-89 deploy notes: "The consumer needs a `babamul` secret with `BABAMUL_KAFKA_USERNAME` and `BABAMUL_KAFKA_PASSWORD` and a `BABAMUL_GROUP_ID` suffix, and it exits non-zero without them." / "Turning it on changes the reliability-cut table, so the next crossmatch batch on that cluster records a new provenance set."


## 8. Lasair brainstorm (docs/brainstorms/2026-03-06-add-lasair-broker-brainstorm.md)
- :35-37 "### 1. Motivation: resilience + richer filtering" / "Both brokers run simultaneously. If ANTARES is unavailable, Lasair continues delivering alerts and vice versa. Lasair also provides different science-based filters/annotations that ANTARES does not."
- :40-46 "### 2. Deduplication: track both sources, crossmatch once" / "UPSERT into `alerts` keyed by `lsst_diaObject_diaObjectId` (first arrival wins for the canonical alert row)." / "Record each broker delivery in a new `alert_deliveries` table (one row per broker-per-alert)."
- :124-126 "### 6. Lasair filter criteria (open -- to be defined)" / "...what topic we subscribe to, what Lasair-side filter (if any) we apply..."
- :220 "## Open Questions" / "1. **Lasair Kafka auth**: does `lasair_consumer` require credentials at all?"

## 9. CONCEPTS.md

- :52 "### Reliability" / "A minimum-reliability filter is applied before delivery, so delivered Alerts carry a score above that floor: ANTARES and Lasair enforce it in their own broker-side filters, while the Pitt-Google subscription and the Babamul consumer enforce the service's own configured minimum."
- :86-95 "### Broker": "An upstream service that delivers the Vera C. Rubin Observatory alert stream -- ANTARES, Lasair, Pitt-Google, and Babamul. Pitt-Google and Babamul are switched per cluster (`PITTGOOGLE_ENABLED`, `BABAMUL_ENABLED`). Only enabled Brokers are named as *current* Brokers: the Brokers page, the reliability cuts, the chat connector. A switched-off Broker's past **Deliveries** still count in summaries and lookups. Each Broker has its own ingestion and normalization path that maps its wire format onto the common Alert shape."
- No Fink, ALeRCE or AMPEL entry.

## 10. User-facing surfaces

- Web brokers page, crossmatch/web/config.py:136 `def brokers() -> Any:`; ANTARES and Lasair rows are unconditional (:141-149). :154 `if provenance.babamul_enabled():` appends 'Babamul' with `'topics': topics` (:157-158). The list is hand-built, one branch per broker.
- MCP tools, crossmatch/chat_mcp/tools.py:136-138 `_BROKER_LABELS = {'antares': 'ANTARES', 'lasair': 'Lasair', 'pittgoogle': 'Pitt-Google', 'babamul': 'Babamul',}`; :149 "E.g. 'antares, lasair, pittgoogle or babamul'."; :486 `'enum': broker_names(),`
- Object links, crossmatch/chat_mcp/projection.py:86 `BABAMUL_LINK_NOTE = "Babamul's object pages need a free Babamul account."`; :96-98 `link_names()` joins ['TNS', 'Lasair', 'ANTARES'] plus 'Babamul' when babamul_enabled(); :224-231 `links['babamul'] = settings.BABAMUL_OBJECT_URL_TEMPLATE.format(diaObjectId=object_id)` under `if babamul_enabled():`.
- /api/summary, crossmatch/api/summary.py:126-127 "Normalized broker name (``antares``, ``lasair``, ``pittgoogle``, ``babamul``)."; :366-381 `broker_names()` -> supported_broker_names(); `current_broker_names()` -> enabled_broker_names().
- OpenAPI, crossmatch/api/openapi.py:1911-1912 `brokers = broker_names()` / `current_brokers = current_broker_names()`.
- Provenance: provenance.py service_provenance() returns `'reliability_cuts': reliability_cuts(),` on every API response.
