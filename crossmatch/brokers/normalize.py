"""Alert normalization — maps broker-specific alert schemas to the internal canonical format."""

import math
from datetime import datetime, timedelta, timezone

from core.log import get_logger
from core.models import Alert

logger = get_logger(__name__)

# MJD epoch in UTC: 1858-11-17 00:00:00 UTC.
# TAI-UTC offset (~37 s) is negligible for alert event-time purposes.
_MJD_EPOCH = datetime(1858, 11, 17, tzinfo=timezone.utc)

# ANTARES lightcurve rows that are not detections carry one of these markers in
# their alert_id (e.g. ztf_upper_limit:..., lsst_forced_source:...).
_ANTARES_NON_DETECTION_MARKERS = ('upper_limit', 'forced')
_ANTARES_RUBIN_ALERT_PREFIX = 'lsst:'

Basis = Alert.EventTimeBasis


def _mjd(value) -> float | None:
    """Return ``value`` as a finite MJD float, or None if it is not one.

    Args:
        value: A candidate MJD from a broker payload, of any type.

    Returns:
        The MJD as a float, or None for missing, non-numeric, non-finite, or
        out-of-range values (bools are rejected).
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value):
        return None
    try:
        _mjd_to_datetime(value)
    except (OverflowError, ValueError):
        return None
    return value


def _mjd_to_datetime(mjd: float) -> datetime:
    """Convert an MJD to a UTC datetime via the _MJD_EPOCH pattern."""
    return _MJD_EPOCH + timedelta(days=mjd)


def antares_locus_first_detection_mjd(locus) -> float | None:
    """Return the locus-level first-detection MJD of an ANTARES locus.

    Prefers the locus property ``oldest_alert_observation_time`` when the
    locus's ``oldest_alert_id`` is a Rubin (``lsst:``) alert; otherwise the
    minimum ``ant_mjd`` over Rubin lightcurve rows that are detections (a
    non-null ``ant_mag`` and an ``alert_id`` that is not an upper-limit or
    forced-photometry row). A locus can also hold other surveys' history (e.g.
    ZTF), which must never place a Rubin object. Never raises: anything
    malformed yields None so the normalizer falls through to the alert's own
    time.

    Args:
        locus: An antares-client Locus (or any object with ``properties`` and
            ``lightcurve``).

    Returns:
        The first-detection MJD, or None when the locus offers none.
    """
    try:
        properties = locus.properties or {}
        oldest_id = str(properties.get('oldest_alert_id') or '').lower()
        if oldest_id.startswith(_ANTARES_RUBIN_ALERT_PREFIX):
            oldest = _mjd(properties.get('oldest_alert_observation_time'))
            if oldest is not None:
                return oldest
    except Exception as err:
        logger.warning('ANTARES locus properties unreadable', error=str(err))
    try:
        lightcurve = locus.lightcurve
        if (
            lightcurve is None
            or 'ant_mjd' not in lightcurve
            or 'ant_mag' not in lightcurve
        ):
            return None
        if 'alert_id' not in lightcurve:
            return None
        rows = lightcurve[lightcurve['ant_mag'].notna()]
        alert_ids = rows['alert_id'].astype(str).str.lower()
        rubin = alert_ids.str.startswith(_ANTARES_RUBIN_ALERT_PREFIX)
        non_detection = alert_ids.str.contains('|'.join(_ANTARES_NON_DETECTION_MARKERS))
        rows = rows[rubin & ~non_detection]
        mjds = [m for m in (_mjd(v) for v in rows['ant_mjd'].tolist()) if m is not None]
        return min(mjds) if mjds else None
    except Exception as err:
        logger.warning('ANTARES locus lightcurve unreadable', error=str(err))
        return None


def select_antares_rubin_alert(alerts: list) -> object | None:
    """Return the newest Rubin alert on an ANTARES locus, or None.

    ANTARES lists a locus's alerts oldest-first, and a locus can hold years
    of other surveys' history (e.g. ZTF) at either end, so neither the first
    nor the last alert is reliably the Rubin one. Among alerts whose
    properties carry ``lsst_diaObject_diaObjectId``, pick the greatest
    ``mjd``; on a tie, the one later in the API's order.

    Args:
        alerts: The locus's antares-client Alert models, in API order.

    Returns:
        The chosen Alert, or None when no alert is a Rubin alert.
    """
    chosen = None
    for alert in alerts:
        if 'lsst_diaObject_diaObjectId' not in (alert.properties or {}):
            continue
        if chosen is None or alert.mjd >= chosen.mjd:
            chosen = alert
    return chosen


def normalize_antares(
    raw_alert: dict, locus_first_detection_mjd: float | None = None
) -> dict:
    """Normalize an ANTARES alert to the internal canonical format.

    ANTARES alerts carry LSST-native field names prefixed with lsst_diaObject_
    and lsst_diaSource_, plus ant_* ANTARES annotations.

    event_time is the locus first-detection time when the consumer supplies
    one (basis first_detection), else the alert's own midpoint (later_detection),
    else ant_time_received (broker_receive).

    Args:
        raw_alert: The alert's properties dict.
        locus_first_detection_mjd: The locus-level first-detection MJD, from
            antares_locus_first_detection_mjd(), or None.

    Returns:
        The canonical alert dict, including event_time and event_time_basis.
    """
    first_mjd = _mjd(locus_first_detection_mjd)
    own_mjd = _mjd(raw_alert.get('lsst_diaSource_midpointMjdTai'))
    if own_mjd is None:
        own_mjd = _mjd(raw_alert.get('ant_mjd'))
    if first_mjd is not None:
        event_time, basis = _mjd_to_datetime(first_mjd), Basis.FIRST_DETECTION
    elif own_mjd is not None:
        event_time, basis = _mjd_to_datetime(own_mjd), Basis.LATER_DETECTION
    else:
        event_time = datetime.fromtimestamp(
            raw_alert['ant_time_received'], tz=timezone.utc
        )
        basis = Basis.BROKER_RECEIVE
    return {
        'lsst_diaObject_diaObjectId': raw_alert['lsst_diaObject_diaObjectId'],
        'ra_deg': raw_alert['lsst_diaObject_ra'],
        'dec_deg': raw_alert['lsst_diaObject_dec'],
        'lsst_diaSource_diaSourceId': raw_alert['lsst_diaSource_diaSourceId'],
        'event_time': event_time,
        'event_time_basis': basis,
        'reliability': raw_alert.get('lsst_diaSource_reliability'),
        **_template_pair(
            raw_alert.get('lsst_diaSource_templateInstrument'),
            raw_alert.get('lsst_diaSource_mixedInstruments'),
        ),
        'detection_count': _count(raw_alert.get('lsst_diaObject_nDiaSources')),
        'payload': raw_alert,
    }


def normalize_lasair(raw_alert: dict) -> dict:
    """Normalize a Lasair alert to the internal canonical format.

    Lasair Kafka messages contain the filter SQL columns:
    diaObjectId, firstDiaSourceMjdTai, ra, decl.
    No diaSource ID is provided.

    event_time is derived from firstDiaSourceMjdTai (MJD-TAI) converted to UTC.
    """
    return {
        'lsst_diaObject_diaObjectId': raw_alert['diaObjectId'],
        'ra_deg': raw_alert['ra'],
        'dec_deg': raw_alert['decl'],
        'lsst_diaSource_diaSourceId': None,
        'event_time': _MJD_EPOCH + timedelta(days=raw_alert['firstDiaSourceMjdTai']),
        'event_time_basis': Basis.FIRST_DETECTION,
        'reliability': raw_alert.get('latestR'),
        'payload': raw_alert,
    }


def _source_mjd(source: dict) -> float | None:
    """A diaSource's midpoint MJD-TAI (either schema spelling), or None."""
    return _mjd(source.get('midpointMjdTai') or source.get('midPointTai'))


def _lsst_event_time(
    dia_object: dict, dia_source: dict, history
) -> tuple[datetime, str]:
    """Best-available first-detection time for an LSST-layout alert.

    diaObject.firstDiaSourceMjdTai (first_detection), else the earliest
    midpoint over the previous diaSources and the diaSource when the history
    holds any usable entry (first_detection), else the diaSource midpoint
    (later_detection), else now (ingest_time). Malformed history falls
    through to the next source rather than raising.

    Args:
        dia_object: The alert's diaObject, or an empty dict when absent.
        dia_source: The triggering diaSource.
        history: The alert's prvDiaSources, as received.

    Returns:
        The event time and its basis.
    """
    source_mjd = _source_mjd(dia_source)
    history_mjds = []
    if isinstance(history, list):
        for entry in history:
            if isinstance(entry, dict):
                mjd = _source_mjd(entry)
                if mjd is not None:
                    history_mjds.append(mjd)

    object_first_mjd = _mjd(dia_object.get('firstDiaSourceMjdTai'))
    if object_first_mjd is not None:
        return _mjd_to_datetime(object_first_mjd), Basis.FIRST_DETECTION
    if history_mjds:
        earliest = min(history_mjds + ([source_mjd] if source_mjd is not None else []))
        return _mjd_to_datetime(earliest), Basis.FIRST_DETECTION
    if source_mjd is not None:
        return _mjd_to_datetime(source_mjd), Basis.LATER_DETECTION
    return datetime.now(tz=timezone.utc), Basis.INGEST_TIME


def normalize_pittgoogle(alert) -> dict:
    """Normalize a Pitt-Google alert to the internal canonical format.

    Subscribes to the lsst-alerts-json topic. alert.dict returns the parsed
    JSON payload, which preserves the LSST Avro schema's nested structure
    (diaObject, diaSource). The .objectid/.sourceid/.ra/.dec convenience
    accessors are not used because they require schema_name='lsst' (Avro
    Confluent-wire deserialization), which doesn't apply to the JSON topic.

    event_time is the best-available first-detection time, converted with the
    same _MJD_EPOCH pattern as normalize_lasair(): diaObject.firstDiaSourceMjdTai
    (first_detection), else the earliest midpoint over prvDiaSources and the
    diaSource when the history holds any usable entry (first_detection), else
    the diaSource midpoint (later_detection), else now (ingest_time). Malformed
    history falls through to the next source rather than raising.
    """
    payload = alert.dict
    dia_object = payload['diaObject']
    dia_source = payload['diaSource']

    event_time, basis = _lsst_event_time(
        dia_object, dia_source, payload.get('prvDiaSources')
    )

    return {
        'lsst_diaObject_diaObjectId': dia_object['diaObjectId'],
        'ra_deg': dia_object['ra'],
        'dec_deg': dia_object['dec'],
        'lsst_diaSource_diaSourceId': dia_source.get('diaSourceId'),
        'event_time': event_time,
        'event_time_basis': basis,
        'reliability': dia_source.get('reliability'),
        **_template_pair(
            dia_source.get('templateInstrument'), dia_source.get('mixedInstruments')
        ),
        'detection_count': _count(dia_object.get('nDiaSources')),
        'payload': payload,
    }


# Julian Date to MJD: MJD = JD - 2400000.5. Babamul carries prior detections
# in JD, unlike the MJD-TAI the other brokers use.
_JD_TO_MJD = 2400000.5


def passes_reliability_cut(reliability, threshold: float) -> bool:
    """Whether a diaSource reliability meets the service's cut.

    Matches the Pitt-Google subscription filter: a missing, null, boolean,
    non-numeric or non-finite score fails, as does any score below the
    threshold.

    Args:
        reliability: The broker-reported reliability, of any type.
        threshold: ``MIN_DIASOURCE_RELIABILITY``.

    Returns:
        True only for a finite number at or above ``threshold``.
    """
    if isinstance(reliability, bool) or not isinstance(reliability, (int, float)):
        return False
    return math.isfinite(reliability) and reliability >= threshold


def _count(value) -> int | None:
    """Coerce a broker-supplied detection count to a non-negative int.

    Args:
        value: The raw count from a broker payload, of any type.

    Returns:
        The count as an int, or None when absent or not a whole number.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float('inf'), float('-inf')) or value < 0:
        return None
    return int(value)


def _finite(value) -> float | None:
    """Return ``value`` as a finite float, or None (bools rejected)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _template_pair(instrument, mixed) -> dict:
    """Return the canonical template-instrument keys for one diaSource.

    Rubin's v11.2 ``templateInstrument`` / ``mixedInstruments`` say which
    instrument provided the difference-imaging template. They are kept only as
    a valid pair, a non-empty string and a real boolean, so a delivery that
    lacks either, or sends a malformed value, supplies neither and a later
    delivery may fill them instead.

    Args:
        instrument: The diaSource's ``templateInstrument``, of any type.
        mixed: The diaSource's ``mixedInstruments``, of any type.

    Returns:
        ``{'template_instrument': str, 'mixed_instruments': bool}`` for a valid
        pair, else both values None.
    """
    if isinstance(instrument, str) and instrument and isinstance(mixed, bool):
        return {'template_instrument': instrument, 'mixed_instruments': mixed}
    return {'template_instrument': None, 'mixed_instruments': None}


def _json_safe(value):
    """Copy a decoded Avro value with non-finite floats as None and bytes dropped."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items() if not isinstance(v, bytes)}
    if isinstance(value, list):
        return [_json_safe(v) for v in value if not isinstance(v, bytes)]
    return value


def normalize_babamul(record: dict, topic: str) -> dict | None:
    """Normalize a decoded Babamul LSST alert to the internal canonical format.

    The alert's ``candidate`` is the triggering diaSource: it carries the
    diaObjectId, the diaSource id, reliability and position. Babamul sends no
    diaObject record, so the position is the diaSource's.

    event_time is the earliest of the LSST prior detections (``prv_candidates``,
    in JD) and the candidate midpoint when any prior detection is usable
    (first_detection), else the candidate midpoint (later_detection), else now
    (ingest_time). ``jdstarthist``, forced photometry and ``survey_matches``
    are never used: on ZTF-matched topics they can carry ZTF history, which
    must not date a Rubin object.

    Args:
        record: The decoded Avro record.
        topic: The Kafka topic it arrived on, kept in the stored payload.

    Returns:
        The canonical dict, or None when the alert has no diaObjectId or no
        finite position (a skip, not an error).
    """
    candidate = record.get('candidate') if isinstance(record, dict) else None
    if not isinstance(candidate, dict):
        return None
    dia_object_id = candidate.get('diaObjectId')
    ra = _finite(candidate.get('ra'))
    dec = _finite(candidate.get('dec'))
    if isinstance(dia_object_id, bool) or not isinstance(dia_object_id, int):
        return None
    if ra is None or dec is None:
        return None

    source_mjd = _mjd(candidate.get('midpointMjdTai'))
    history_mjds = []
    history = record.get('prv_candidates')
    if isinstance(history, list):
        for entry in history:
            if isinstance(entry, dict):
                jd = _finite(entry.get('jd'))
                mjd = _mjd(jd - _JD_TO_MJD) if jd is not None else None
                if mjd is not None:
                    history_mjds.append(mjd)

    if history_mjds:
        earliest = min(history_mjds + ([source_mjd] if source_mjd is not None else []))
        event_time, basis = _mjd_to_datetime(earliest), Basis.FIRST_DETECTION
    elif source_mjd is not None:
        event_time, basis = _mjd_to_datetime(source_mjd), Basis.LATER_DETECTION
    else:
        event_time, basis = datetime.now(tz=timezone.utc), Basis.INGEST_TIME

    return {
        'lsst_diaObject_diaObjectId': int(dia_object_id),
        'ra_deg': ra,
        'dec_deg': dec,
        'lsst_diaSource_diaSourceId': candidate.get('diaSourceId'),
        'event_time': event_time,
        'event_time_basis': basis,
        'reliability': _finite(candidate.get('reliability')),
        **_template_pair(
            candidate.get('templateInstrument'), candidate.get('mixedInstruments')
        ),
        # Previous detections plus the triggering one; unknown without a list.
        'detection_count': len(history) + 1 if isinstance(history, list) else None,
        'payload': {
            'objectId': record.get('objectId', record.get('object_id')),
            'candid': record.get('candid', record.get('_id')),
            'topic': topic,
            'candidate': _json_safe(candidate),
        },
    }


def normalize_fink(record: dict) -> dict | None:
    """Normalize a decoded Fink LSST alert to the internal canonical format.

    Fink carries the LSST alert layout: ``diaSource`` is the triggering
    detection and holds the diaObjectId, position and reliability;
    ``diaObject`` and ``prvDiaSources`` give the object's history. Fink's own
    classification and crossmatch blocks (``clf``, ``pred``, ``xm``), the
    cutouts and the previous detections are never stored: the payload keeps
    only the diaSource and the detection count.

    event_time follows normalize_pittgoogle(): diaObject.firstDiaSourceMjdTai
    (first_detection), else the earliest midpoint over prvDiaSources and the
    diaSource when the history holds any usable entry (first_detection), else
    the diaSource midpoint (later_detection), else now (ingest_time).

    Args:
        record: The decoded Avro record.

    Returns:
        The canonical dict, or None when the alert has no usable diaObjectId
        or no finite position (a skip, not an error).
    """
    source = record.get('diaSource') if isinstance(record, dict) else None
    if not isinstance(source, dict):
        return None
    dia_object_id = source.get('diaObjectId')
    ra = _finite(source.get('ra'))
    dec = _finite(source.get('dec'))
    if isinstance(dia_object_id, bool) or not isinstance(dia_object_id, int):
        return None
    if dia_object_id <= 0:
        # Rubin uses 0 for "no object"; ingesting it would merge every such
        # alert into one stored object.
        return None
    if ra is None or dec is None:
        return None

    dia_object = record.get('diaObject')
    if not isinstance(dia_object, dict):
        dia_object = {}
    history = record.get('prvDiaSources')
    event_time, basis = _lsst_event_time(dia_object, source, history)
    detection_count = _count(dia_object.get('nDiaSources'))
    if detection_count is None and isinstance(history, list):
        detection_count = len(history) + 1

    return {
        'lsst_diaObject_diaObjectId': int(dia_object_id),
        'ra_deg': ra,
        'dec_deg': dec,
        'lsst_diaSource_diaSourceId': source.get('diaSourceId'),
        'event_time': event_time,
        'event_time_basis': basis,
        'reliability': _finite(source.get('reliability')),
        **_template_pair(
            source.get('templateInstrument'), source.get('mixedInstruments')
        ),
        'detection_count': detection_count,
        'payload': {
            'diaSource': _json_safe(source),
            'detection_count': detection_count,
        },
    }
