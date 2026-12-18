# Grounding: template instrument per Rubin alert (scimma/crossmatch-service#142)

Extraction only. Quotes from the repo; no interpretation. Searches for
`templateInstrument`, `mixedInstruments`, `templateMjd`, `templateVersion` in code, fixtures and docs
(excluding this file): zero hits in crossmatch/ and docs/.

## 1. Reliability flow: broker -> canonical -> Alert row

Per-broker normalizers (crossmatch/brokers/normalize.py):
- :164 ANTARES  `'reliability': raw_alert.get('lsst_diaSource_reliability'),`  (:166 `'payload': raw_alert,`)
- :186 Lasair   `'reliability': raw_alert.get('latestR'),`  (:187 `'payload': raw_alert,`)
- :266 Pitt-Google `'reliability': dia_source.get('reliability'),`  (:268 `'payload': payload,` where `payload = alert.dict`)
- :390 Babamul  `'reliability': _finite(candidate.get('reliability')),`
- :455 Fink     `'reliability': _finite(source.get('reliability')),`

Babamul/Fink store a reduced payload (normalize.py:393-):
```
'payload': {
    'objectId': record.get('objectId', record.get('object_id')),
    'candid': record.get('candid', record.get('_id')),
    'topic': topic,
    'candidate': _json_safe(candidate),
},
```
Fink (normalize.py:457-):
```
'payload': {
    'diaSource': _json_safe(source),
    'detection_count': detection_count,
},
```

Cut helper (normalize.py:277-293): `def passes_reliability_cut(reliability, threshold: float) -> bool:` ... 
`return math.isfinite(reliability) and reliability >= threshold`

Ingest / first-seen semantics (crossmatch/brokers/__init__.py:30-35):
```
Read-model columns are populated first-seen: ``reliability`` (the broker's
real/bogus score, or None when absent) and ``healpix_ipix`` (derived from
the coordinates) are written only when the Alert row is first created, via
the ``get_or_create`` defaults. ``event_time`` and ``event_time_basis`` are
first-seen the same way. Repeat deliveries of the same object leave all of
them unchanged.
```
brokers/__init__.py:65 `reliability=canonical.get('reliability'),` ; :67 `payload=canonical['payload'],`
brokers/__init__.py:24-27 canonical keys: `lsst_diaObject_diaObjectId, ra_deg, dec_deg, lsst_diaSource_diaSourceId, event_time, event_time_basis, reliability, payload` plus optional `detection_count`.

Core model (crossmatch/core/models.py):
- :104-105 `# DOUBLE PRECISION NULL    LSST real/bogus score, captured first-seen (read model)` / `reliability = models.FloatField(null=True)`
- :112 `models.Index(fields=['reliability'], name='core_alert_reliability_idx'),`
- :81-82 `# INTEGER NOT NULL    alert schema version` / `schema_version = models.IntegerField(null=False, default=1)`
  (only other uses: tests/factories.py:33 `schema_version = 1`; no code under crossmatch/brokers reads or sets it)

## 2. Raw DiaSource fields carried per broker (fixtures)

- ANTARES, crossmatch/tests/fixtures/brokers/antares_alerts.json:9-15 (flattened `properties`):
  `lsst_diaObject_diaObjectId`, `lsst_diaObject_ra`, `lsst_diaObject_dec`, `lsst_diaSource_diaSourceId`, `lsst_diaSource_reliability`, `ant_time_received`
- Lasair, tests/fixtures/brokers/lasair_alert.json:1 (filter SQL columns only):
  `{"diaObjectId": 170433143923278194, "ra": 12.5, "decl": -45.25, "firstDiaSourceMjdTai": 60940.75, "latestR": 0.77}`
- Pitt-Google, tests/fixtures/brokers/pittgoogle_alert.json:2-3:
  `"diaSource": {"diaSourceId": ..., "midpointMjdTai": 60941.25, "reliability": 0.81},`
- Babamul, tests/fixtures/brokers/babamul_alert.json (`candidate`): `diaSourceId, visit, detector, diaObjectId, ssObjectId, midpointMjdTai, ra, dec, reliability, jd, jdstarthist, band`
- Fink, tests/fixtures/brokers/fink_alert.json:3-20 (`diaSource`): `diaSourceId, visit, detector, diaObjectId, ssObjectId, midpointMjdTai, ra, raErr, dec, decErr, band, psfFlux, psfFluxErr, snr, extendedness, reliability, reliabilityVersion: "0.3", isDipole`
- Fink Avro test schema (tests/fink_avro.py:154) lists a top-level `_field('lsst_schema_version', 'string'),` next to `fink_broker_version`, `fink_science_version`.
  `reliabilityVersion` also at tests/fink_avro.py:49. No normalizer reads either.
- Pitt-Google normalizer docstring (normalize.py:236-241): "alert.dict returns the parsed JSON payload, which preserves the LSST Avro schema's nested structure (diaObject, diaSource)."
- Design doc, scimma_crossmatch_service_design.md:129: "Each message is one schemaless Avro record whose writer schema is JSON in the Kafka message key. The record carries the LSST alert layout: `diaSource` is the triggering detection and gives the diaObjectId, position and reliability."
- Design doc :131: "Stores only the diaSource and the detection count (`diaObject.nDiaSources`, else previous detections plus one); Fink's cutouts, classifications and crossmatch are not stored."
- Lasair consumer docstring (brokers/lasair/consumer.py:4-6): "Topic: lasair_366SCiMMA_reliability_moderate" / "Filter: reliability_moderate — latestR > 0.6, nDiaSources >= 1, lastDiaSource < 1 day ago"

## 3. Is the raw alert stored?

- core/models.py:83-87 (Alert): `# JSONB NULL    raw payload; nulled by the retention sweep after the grace period` / `# once the alert is terminal (its result lives in catalog_matches /` / `# core_notification). NULL means the payload has been reclaimed. See` / `# tasks/retention.py.` / `payload = models.JSONField(null=True)`
- Contents per broker (see section 1): ANTARES and Lasair `raw_alert` whole; Pitt-Google `alert.dict` whole; Babamul `candidate` subset (`_json_safe`); Fink `diaSource` subset (`_json_safe`).
- tasks/retention.py:3 "Nulls the raw ``payload`` of terminal alerts and sent notifications once they are"
- Retention grace per CHANGELOG/memory: PROD grace=30 days, DEV 3 (not in repo code quoted here).
- Notification.payload (core/models.py:244-247): `# JSONB NULL    published payload; nulled by the retention sweep after the grace` ... `payload = models.JSONField(null=True)`

## 4. Provenance / reliability-cut surfacing

core/provenance.py:201-221:
```
def reliability_cuts() -> list[dict[str, Any]]:
    """The reliability cut per broker and where it is enforced (R20).
    Returns:
        One entry per current broker (``antares``, ``lasair``, plus
        ``pittgoogle``, ``babamul`` and ``fink`` when their switches are on), each with
        ``broker``, ``min_reliability``, ``enforced_by``, ``status``, and
        ``as_of``.
    """
    ...
        cuts.append({
            'broker': broker,
            'min_reliability': service_min_reliability(),
            'enforced_by': CutEnforcedBy.SERVICE.value,
            'status': CutStatus.SERVICE_SETTING.value,
            'as_of': None,
        })
```
- core/provenance.py:224-238 `service_provenance()` returns `service_version, contract_version, crossmatch_radius_arcsec, catalogs, reliability_cuts`.
- project/settings.py:1068-1074 `_min_reliability = float(os.environ.get('MIN_DIASOURCE_RELIABILITY', '0.6'))` (bounds-checked to [0.0, 1.0]); `MIN_DIASOURCE_RELIABILITY = _min_reliability`
- project/settings.py:1424-1428 "apply their own reliability filter before alerts reach this service, so the service cannot observe the value; the maintainer declares it here with the date it was confirmed (ISO YYYY-MM-DD)... Pitt-Google's cut is MIN_DIASOURCE_RELIABILITY, enforced by this service".
- Cut stored with each crossmatched object: core/models.py:405-406 `reliability_cuts = models.JSONField(null=False)` (ProvenanceSet); tasks/crossmatch.py:391 `'reliability_cuts': reliability_cuts(),`
- Web config: web/config.py:183 `'min_diasource_reliability': _present(provenance.service_min_reliability()),` ; :228 `'reliability_cuts': ref['reliability_cuts'],`
- web/templates/web/brokers.html:12-21: "Reliability filter" / "Across every broker, an alert is admitted only when the latest diaSource for its diaObject has a real/bogus reliability score at or above the configured threshold:" / "Minimum diaSource reliability:"
- web/templates/web/api.html:63-64 "Minimum LSST reliability per broker:" loops `api.reliability_cuts`.
- api/openapi.py:190-191 "...and the minimum LSST reliability per broker is: " + `cuts_text(current['reliability_cuts'])`
- api/contract.py:103-104 "the object failed a reliability cut or does not exist in Rubin: reliability filtering happens before alerts reach the service."

## 5. Where per-alert reliability surfaces to users

- Published Hopskotch/HTTP payload: matching/payload.py:162-173 keys are `diaObjectId, ra, dec, catalog_name, catalog_source_id, separation_arcsec, catalog_payload, catalogs_skipped, partial, tns_checked, tns_snapshot_epoch` (+ `tns`). No reliability or other alert-side field. Docstring :121-123: "Single source of truth for the published payload shape, called by both the crossmatch publish path (``tasks/crossmatch.py``) and the read-model API's ``full`` detail level".
- Notifier modules: notifier/impl_hopskotch.py (":27 ``payload`` is written as one Kafka message"), impl_http.py, lsst_return.py, dispatch.py. grep for reliab in notifier/: none.
- REST API object lookup: api/lookup.py:617-621 `.values('lsst_diaObject_diaObjectId', 'status', 'ra_deg', 'dec_deg', 'reliability', 'ingest_time', 'event_time',)`; :705 `obj['reliability'] = _to_json_scalar(row['reliability'])` (only when `detail != 'ids'`).
- REST filters: api/filters.py:16-17 "``reliability_min`` / ``reliability_max``: inclusive bounds on the object's stored LSST reliability. An object filter."; :420 `object_terms.append('a.reliability >= %s')`. api/filters.py:223 "...reliability; an object with none does not qualify."
- Summary: api/summary.py:568 "Each object's reliability is the score captured once, from whichever..."; reliability histogram/min/median/max/no_score at :704-720.
- MCP: chat_mcp/projection.py:687 `'reliability': top['reliability'],` (top-N most reliable objects); :733-739 summary `reliability` {min, median, max, no_score, histogram}; :632 `'reliability_cuts': describe['reliability_cuts'],`. chat_mcp/tools.py:440-441 "...the reliability distribution, and the most reliable objects."
- Web frontend: no per-alert reliability column found; only the service-wide cut (brokers.html, config.py above).

## 6. Docs

- CONCEPTS.md:52-60 "### Reliability: The LSST real/bogus score for a detection: a 0-to-1 estimate of the probability that a diaSource is a genuine astrophysical transient rather than an imaging artifact. A minimum-reliability filter is applied before delivery... The value is per-diaSource and, where the read model persists it, is captured once, from the object's first delivery: the delivering broker's score at that time (for Lasair, its latest detection's score)."
- CONCEPTS.md:41-44 "### Provenance: The record of the rules a crossmatch ran under (the match radius, the catalog releases searched, and each **Broker**'s reliability cut and who enforces it), stored with every object a **Batch** crossmatched".
- CONCEPTS.md:137-140 "### Payload: The per-Match JSON record published to the public astronomy community over Hopskotch. It is built from a per-catalog selection of catalog columns..."
- scimma_crossmatch_service_design.md:168-178: "**The latest diaSource associated with the diaObject must have `reliability >= 0.6`.**"; "`reliability` is the LSST DM real/bogus classification score on the DiaSource record... RBTransiNet ... renamed to `reliability` under ticket DM-39378."
- Same doc :182-188 table of per-broker field aliases (ANTARES `lsst_diaSource_reliability`; Lasair `objects.latestR`; Pitt-Google `data.diaSource.reliability`; Babamul `candidate.reliability`; Fink `diaSource.reliability`). :190 "Alerts whose latest diaSource has missing or null `reliability` fail the predicate and are dropped".
- docs/plans/2026-11-11-1007-feat-babamul-broker-plan.md:114 "Babamul's LSST alert schema carries diaObjectId, diaSourceId, reliability, the diaSource position, `midpointMjdTai` and prior detections."; :172-177 KTD6 (normalize_babamul stores a JSON-safe subset).
- docs/plans/2026-12-15-1646-feat-fink-broker-plan.md:55 R3 "The service applies its configured minimum reliability (`MIN_DIASOURCE_RELIABILITY`) to Fink alerts itself, and provenance records Fink's c..."
- docs/solutions/design-patterns/provenance-settings-are-frozen-into-every-batch.md; docs/solutions/conventions/catalog-specific-payload-columns.md (payload column conventions).
- Existing dossiers: docs/grounding/babamul.md, docs/grounding/new-rubin-broker.md (broker wiring points, reliability standard).
- Hits for "alert schema|schema version" in docs are in Lasair/Pitt-Google/Babamul plans and brainstorms (broker message layouts); none mention a Rubin alert schema version number (e.g. v11) or template fields.
