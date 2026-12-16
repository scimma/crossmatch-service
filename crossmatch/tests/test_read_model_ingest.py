"""U3 / R2, R3, R4, R5: per-broker reliability extraction at normalize time, and
first-seen reliability + computed healpix_ipix at ingest.

- AE1: reliability read from the broker-specific path; null when the key is absent.
- AE2: first delivery's reliability is frozen; later deliveries do not update it.
- AE3 (storage half): a payload lacking the key persists reliability=None.
"""

import json
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

import pandas as pd
import pytest
from django.utils import timezone

from brokers import ingest_alert
from brokers.normalize import (
    antares_locus_first_detection_mjd,
    normalize_antares,
    normalize_babamul,
    normalize_lasair,
    normalize_pittgoogle,
    passes_reliability_cut,
)
from core.healpix import radec_to_ipix
from core.models import Alert, AlertDelivery
from tests.babamul_avro import fixture_record


class _PittGoogleAlert:
    """Minimal stand-in for the Pitt-Google client alert (exposes .dict)."""

    def __init__(self, payload):
        self.dict = payload


def _antares_raw(reliability=0.8):
    raw = {
        "lsst_diaObject_diaObjectId": 9_200_000_001,
        "lsst_diaObject_ra": 180.0,
        "lsst_diaObject_dec": -30.0,
        "lsst_diaSource_diaSourceId": 9_200_000_002,
        "ant_time_received": 1_700_000_000.0,
    }
    if reliability is not None:
        raw["lsst_diaSource_reliability"] = reliability
    return raw


def _lasair_raw(reliability=0.75):
    raw = {
        "diaObjectId": 9_300_000_001,
        "ra": 12.0,
        "decl": -5.0,
        "firstDiaSourceMjdTai": 60000.0,
    }
    if reliability is not None:
        raw["latestR"] = reliability
    return raw


def _pittgoogle_payload(reliability=0.9):
    dia_source = {"diaSourceId": 9_400_000_002, "midpointMjdTai": 60000.0}
    if reliability is not None:
        dia_source["reliability"] = reliability
    return {
        "diaObject": {"diaObjectId": 9_400_000_001, "ra": 200.0, "dec": 10.0},
        "diaSource": dia_source,
    }


# ── AE1: per-broker extraction path map ──────────────────────────────────────

def test_antares_reliability_from_flat_key():
    assert normalize_antares(_antares_raw(0.83))["reliability"] == 0.83


def test_lasair_reliability_from_latestr():
    assert normalize_lasair(_lasair_raw(0.71))["reliability"] == 0.71


def test_pittgoogle_reliability_from_nested_key():
    alert = _PittGoogleAlert(_pittgoogle_payload(0.92))
    assert normalize_pittgoogle(alert)["reliability"] == 0.92


def test_missing_reliability_key_yields_none():
    assert normalize_antares(_antares_raw(None))["reliability"] is None
    assert normalize_lasair(_lasair_raw(None))["reliability"] is None
    assert normalize_pittgoogle(_PittGoogleAlert(_pittgoogle_payload(None)))["reliability"] is None


# ── AE2: first-seen reliability freeze + ipix at ingest ──────────────────────

def _canonical(dia_id=9_500_000_001, reliability=None, ra_deg=100.0, dec_deg=-45.0):
    return {
        "lsst_diaObject_diaObjectId": dia_id,
        "ra_deg": ra_deg,
        "dec_deg": dec_deg,
        "lsst_diaSource_diaSourceId": dia_id + 1,
        "event_time": timezone.now(),
        "reliability": reliability,
        "payload": {"x": 1},
    }


@pytest.mark.django_db
def test_reliability_is_frozen_first_seen():
    # Covers AE2.
    ingest_alert(_canonical(reliability=0.70), "antares")
    ingest_alert(_canonical(reliability=0.90), "lasair")
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=9_500_000_001)
    assert alert.reliability == 0.70


@pytest.mark.django_db
def test_ipix_computed_at_ingest_and_frozen_first_seen():
    ingest_alert(_canonical(reliability=0.70, ra_deg=100.0, dec_deg=-45.0), "antares")
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=9_500_000_001)
    expected = radec_to_ipix(100.0, -45.0)
    assert alert.healpix_ipix == expected
    # A repeat delivery reporting DIFFERENT coordinates does not recompute or
    # change ipix — it stays frozen at the first delivery's position.
    ingest_alert(_canonical(reliability=0.90, ra_deg=250.0, dec_deg=10.0), "lasair")
    alert.refresh_from_db()
    assert alert.healpix_ipix == expected
    assert alert.healpix_ipix != radec_to_ipix(250.0, 10.0)


@pytest.mark.django_db
def test_null_reliability_persists_as_none():
    # Covers AE3 (storage half): a payload with no reliability stores NULL.
    ingest_alert(_canonical(reliability=None), "lasair")
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=9_500_000_001)
    assert alert.reliability is None
    assert alert.healpix_ipix is not None


@pytest.mark.django_db
def test_out_of_range_coordinate_stores_null_ipix_without_dropping_alert():
    # A declination beyond the pole must not abort ingest (cdshealpix would
    # raise/panic); healpix_ipix degrades to NULL and the alert still persists.
    assert (
        ingest_alert(
            _canonical(dia_id=9_600_000_001, ra_deg=10.0, dec_deg=95.0), "antares"
        )
        is True
    )
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=9_600_000_001)
    assert alert.healpix_ipix is None


# ── R20 / KTD9: event time and its observation-time basis ────────────────────

_EPOCH = datetime(1858, 11, 17, tzinfo=dt_timezone.utc)


def _mjd(days):
    return _EPOCH + timedelta(days=days)


class _Locus:
    """Minimal stand-in for an antares-client Locus (properties + lightcurve)."""

    def __init__(self, properties=None, lightcurve=None):
        self.properties = properties or {}
        self.lightcurve = lightcurve


def _lightcurve(rows):
    return pd.DataFrame(rows, columns=["alert_id", "ant_mjd", "ant_mag"])


def test_lasair_event_time_is_first_detection():
    canonical = normalize_lasair(_lasair_raw())
    assert canonical["event_time"] == _mjd(60000.0)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.FIRST_DETECTION


def test_pittgoogle_object_first_detection_wins():
    payload = _pittgoogle_payload()
    payload["diaObject"]["firstDiaSourceMjdTai"] = 59990.0
    payload["prvDiaSources"] = [{"midpointMjdTai": 59995.0}]
    canonical = normalize_pittgoogle(_PittGoogleAlert(payload))
    assert canonical["event_time"] == _mjd(59990.0)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.FIRST_DETECTION


def test_pittgoogle_history_gives_earliest_midpoint_as_first_detection():
    # Covers AE10 (second object): history shows an earlier detection.
    payload = _pittgoogle_payload()
    payload["prvDiaSources"] = [
        {"midpointMjdTai": 59998.5},
        {"midpointMjdTai": 59997.25},
    ]
    canonical = normalize_pittgoogle(_PittGoogleAlert(payload))
    assert canonical["event_time"] == _mjd(59997.25)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.FIRST_DETECTION


def test_pittgoogle_without_history_uses_diasource_as_later_detection():
    # Covers AE10 (first object): no history, triggering detection only.
    for history in (None, []):
        payload = _pittgoogle_payload()
        payload["prvDiaSources"] = history
        canonical = normalize_pittgoogle(_PittGoogleAlert(payload))
        assert canonical["event_time"] == _mjd(60000.0)
        assert canonical["event_time_basis"] == Alert.EventTimeBasis.LATER_DETECTION


def test_pittgoogle_without_midpoint_or_history_uses_ingest_time():
    payload = _pittgoogle_payload()
    del payload["diaSource"]["midpointMjdTai"]
    before = timezone.now()
    canonical = normalize_pittgoogle(_PittGoogleAlert(payload))
    assert canonical["event_time"] >= before
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.INGEST_TIME


def test_pittgoogle_malformed_history_falls_back_without_raising():
    for history in (["junk", {"midpointMjdTai": "x"}, {"other": 1}, None], "junk", {"a": 1}):
        payload = _pittgoogle_payload()
        payload["prvDiaSources"] = history
        canonical = normalize_pittgoogle(_PittGoogleAlert(payload))
        assert canonical["event_time"] == _mjd(60000.0)
        assert canonical["event_time_basis"] == Alert.EventTimeBasis.LATER_DETECTION


def test_antares_locus_first_detection_from_oldest_observation_time():
    locus = _Locus({"oldest_alert_id": "lsst:1", "oldest_alert_observation_time": 59950.5})
    mjd = antares_locus_first_detection_mjd(locus)
    assert mjd == 59950.5
    canonical = normalize_antares(_antares_raw(), locus_first_detection_mjd=mjd)
    assert canonical["event_time"] == _mjd(59950.5)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.FIRST_DETECTION


def test_antares_locus_first_detection_from_lightcurve_detections():
    locus = _Locus(lightcurve=_lightcurve([
        ("lsst:2", 59961.0, 21.5),
        ("lsst:1", 59960.0, 22.0),
    ]))
    assert antares_locus_first_detection_mjd(locus) == 59960.0


def test_antares_lightcurve_skips_earlier_upper_limit_and_forced_rows():
    locus = _Locus(lightcurve=_lightcurve([
        ("lsst:0", 59950.0, None),
        ("ztf_upper_limit:5", 59951.0, 19.0),
        ("lsst_forced_source:7", 59952.0, 23.0),
        ("lsst:1", 59960.0, 22.0),
    ]))
    assert antares_locus_first_detection_mjd(locus) == 59960.0


def test_antares_ignores_other_surveys_history():
    # A locus can also hold ZTF history from years before Rubin; it must never
    # place a Rubin object.
    locus = _Locus(
        {"oldest_alert_id": "ztf_candidate:9", "oldest_alert_observation_time": 58000.0},
        lightcurve=_lightcurve([
            ("ztf_candidate:9", 58000.0, 18.0),
            ("lsst:1", 59960.0, 22.0),
        ]),
    )
    assert antares_locus_first_detection_mjd(locus) == 59960.0


def test_antares_lightcurve_without_detections_falls_through_to_alert_midpoint():
    locus = _Locus(lightcurve=_lightcurve([("lsst:0", 59950.0, None)]))
    mjd = antares_locus_first_detection_mjd(locus)
    assert mjd is None
    raw = _antares_raw()
    raw["lsst_diaSource_midpointMjdTai"] = 59970.0
    canonical = normalize_antares(raw, locus_first_detection_mjd=mjd)
    assert canonical["event_time"] == _mjd(59970.0)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.LATER_DETECTION


def test_out_of_range_mjds_fall_through_instead_of_raising():
    # A finite but impossible MJD must not drop the delivery.
    raw = _antares_raw()
    raw["lsst_diaSource_midpointMjdTai"] = 59970.0
    canonical = normalize_antares(raw, locus_first_detection_mjd=1e20)
    assert canonical["event_time"] == _mjd(59970.0)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.LATER_DETECTION

    payload = _pittgoogle_payload()
    payload["prvDiaSources"] = [{"midpointMjdTai": -1e9}]
    canonical = normalize_pittgoogle(_PittGoogleAlert(payload))
    assert canonical["event_time"] == _mjd(60000.0)


def test_antares_locus_extraction_never_raises():
    class _Broken:
        @property
        def properties(self):
            raise RuntimeError("boom")

        @property
        def lightcurve(self):
            raise RuntimeError("boom")

    assert antares_locus_first_detection_mjd(_Broken()) is None
    assert antares_locus_first_detection_mjd(_Locus(lightcurve=pd.DataFrame())) is None


def test_antares_alert_midpoint_then_receive_time():
    raw = _antares_raw()
    raw["ant_mjd"] = 59971.0
    canonical = normalize_antares(raw)
    assert canonical["event_time"] == _mjd(59971.0)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.LATER_DETECTION

    canonical = normalize_antares(_antares_raw())
    assert canonical["event_time"] == datetime.fromtimestamp(1_700_000_000.0, tz=dt_timezone.utc)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.BROKER_RECEIVE


@pytest.mark.django_db
def test_event_time_and_basis_are_frozen_first_seen():
    first = _canonical()
    first["event_time"] = _mjd(60000.0)
    first["event_time_basis"] = Alert.EventTimeBasis.LATER_DETECTION
    ingest_alert(first, "pittgoogle")
    second = _canonical()
    second["event_time"] = _mjd(59990.0)
    second["event_time_basis"] = Alert.EventTimeBasis.FIRST_DETECTION
    assert ingest_alert(second, "lasair") is True
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=9_500_000_001)
    assert alert.event_time == _mjd(60000.0)
    assert alert.event_time_basis == Alert.EventTimeBasis.LATER_DETECTION


@pytest.mark.django_db
def test_canonical_without_basis_stores_null():
    ingest_alert(_canonical(), "lasair")
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=9_500_000_001)
    assert alert.event_time_basis is None


# ── Babamul ──────────────────────────────────────────────────────────────────

_BABAMUL_TOPIC = "babamul.lsst.ztf-match.hosted"
_JD_MJD_OFFSET = 2400000.5


def _close_to(actual, expected_mjd):
    return abs((actual - _mjd(expected_mjd)).total_seconds()) < 1


def test_babamul_maps_candidate_ids_position_and_reliability():
    canonical = normalize_babamul(fixture_record(), _BABAMUL_TOPIC)
    assert canonical["lsst_diaObject_diaObjectId"] == 170433143923278196
    assert type(canonical["lsst_diaObject_diaObjectId"]) is int
    assert canonical["lsst_diaSource_diaSourceId"] == 170433143923278197
    assert (canonical["ra_deg"], canonical["dec_deg"]) == (210.5, -12.25)
    assert canonical["reliability"] == 0.83


def test_babamul_event_time_is_earliest_lsst_prior_detection():
    # Earliest prior detection jd 2460939.6 -> MJD 60939.1. jdstarthist, the
    # forced photometry and the ZTF survey match are all earlier and ignored.
    canonical = normalize_babamul(fixture_record(), _BABAMUL_TOPIC)
    assert _close_to(canonical["event_time"], 2460939.6 - _JD_MJD_OFFSET)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.FIRST_DETECTION


def test_babamul_without_usable_history_uses_midpoint_as_later_detection():
    for history in (None, [], [{"jd": float("nan")}, {"jd": "x"}, "junk"], "junk"):
        record = fixture_record()
        record["prv_candidates"] = history
        canonical = normalize_babamul(record, _BABAMUL_TOPIC)
        assert _close_to(canonical["event_time"], 60940.3)
        assert canonical["event_time_basis"] == Alert.EventTimeBasis.LATER_DETECTION


def test_babamul_without_midpoint_or_history_uses_ingest_time():
    record = fixture_record(midpointMjdTai=None)
    record["prv_candidates"] = None
    before = timezone.now()
    canonical = normalize_babamul(record, _BABAMUL_TOPIC)
    assert canonical["event_time"] >= before
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.INGEST_TIME


def test_babamul_without_dia_object_or_position_is_skipped():
    # Covers AE3: a null diaObjectId (e.g. a solar-system source) is a skip.
    assert normalize_babamul(fixture_record(diaObjectId=None), _BABAMUL_TOPIC) is None
    assert normalize_babamul(fixture_record(ra=None), _BABAMUL_TOPIC) is None
    assert normalize_babamul(fixture_record(dec=float("nan")), _BABAMUL_TOPIC) is None
    assert normalize_babamul({"candidate": "junk"}, _BABAMUL_TOPIC) is None


def test_babamul_payload_is_json_safe_subset():
    canonical = normalize_babamul(fixture_record(reliability=float("nan")), _BABAMUL_TOPIC)
    payload = canonical["payload"]
    assert set(payload) == {"objectId", "candid", "topic", "candidate"}
    assert payload["topic"] == _BABAMUL_TOPIC
    assert payload["candidate"]["reliability"] is None
    json.dumps(payload, allow_nan=False)


def test_reliability_cut():
    # Covers AE1 (0.55 below a 0.6 threshold).
    assert passes_reliability_cut(0.55, 0.6) is False
    assert passes_reliability_cut(0.6, 0.6) is True
    assert passes_reliability_cut(0.9, 0.6) is True
    for score in (None, True, False, float("nan"), float("inf"), "0.9"):
        assert passes_reliability_cut(score, 0.6) is False


@pytest.mark.django_db
def test_babamul_joins_alert_another_broker_created():
    # Covers AE2: one Alert, a Lasair and a Babamul delivery, first-seen fields kept.
    lasair = normalize_lasair({
        "diaObjectId": 170433143923278196, "ra": 210.5, "decl": -12.25,
        "firstDiaSourceMjdTai": 60930.0, "latestR": 0.7,
    })
    assert ingest_alert(lasair, "lasair") is True
    babamul = normalize_babamul(fixture_record(), _BABAMUL_TOPIC)
    assert ingest_alert(babamul, "babamul") is True
    assert ingest_alert(babamul, "babamul") is False
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=170433143923278196)
    assert alert.event_time == _mjd(60930.0)
    assert alert.reliability == 0.7
    assert set(AlertDelivery.objects.filter(alert=alert).values_list("broker", flat=True)) == {
        "lasair", "babamul",
    }


# ── Detection count per delivery ─────────────────────────────────────────────


def test_antares_detection_count_from_ndiasources():
    raw = _antares_raw()
    raw["lsst_diaObject_nDiaSources"] = 4
    assert normalize_antares(raw)["detection_count"] == 4
    assert normalize_antares(_antares_raw()).get("detection_count") is None


def test_pittgoogle_detection_count_from_diaobject():
    payload = _pittgoogle_payload()
    payload["diaObject"]["nDiaSources"] = 3
    assert normalize_pittgoogle(_PittGoogleAlert(payload))["detection_count"] == 3
    assert (
        normalize_pittgoogle(_PittGoogleAlert(_pittgoogle_payload())).get(
            "detection_count"
        )
        is None
    )


def test_lasair_sets_no_detection_count():
    assert normalize_lasair(_lasair_raw()).get("detection_count") is None


def test_babamul_detection_count_is_previous_detections_plus_one():
    # The fixture carries two prv_candidates.
    canonical = normalize_babamul(fixture_record(), _BABAMUL_TOPIC)
    assert canonical["detection_count"] == 3
    record = fixture_record()
    record["prv_candidates"] = []
    assert normalize_babamul(record, _BABAMUL_TOPIC)["detection_count"] == 1
    record["prv_candidates"] = None
    assert normalize_babamul(record, _BABAMUL_TOPIC).get("detection_count") is None


@pytest.mark.django_db
def test_detection_count_stored_and_raised_on_redelivery():
    canonical = _canonical(dia_id=9_600_000_001)
    canonical["detection_count"] = 1
    assert ingest_alert(canonical, "antares") is True
    delivery = AlertDelivery.objects.get(broker="antares")
    assert delivery.detection_count == 1

    canonical["detection_count"] = 3
    assert ingest_alert(canonical, "antares") is False
    delivery.refresh_from_db()
    assert delivery.detection_count == 3


@pytest.mark.django_db
def test_detection_count_not_lowered_or_cleared_on_redelivery():
    canonical = _canonical(dia_id=9_600_000_011)
    canonical["detection_count"] = 3
    ingest_alert(canonical, "antares")
    canonical["detection_count"] = 2
    assert ingest_alert(canonical, "antares") is False
    canonical["detection_count"] = None
    assert ingest_alert(canonical, "antares") is False
    del canonical["detection_count"]
    assert ingest_alert(canonical, "antares") is False
    assert AlertDelivery.objects.get(broker="antares").detection_count == 3


@pytest.mark.django_db
def test_detection_count_filled_when_first_delivery_had_none():
    canonical = _canonical(dia_id=9_600_000_021)
    assert ingest_alert(canonical, "babamul") is True
    assert AlertDelivery.objects.get(broker="babamul").detection_count is None
    canonical["detection_count"] = 2
    assert ingest_alert(canonical, "babamul") is False
    assert AlertDelivery.objects.get(broker="babamul").detection_count == 2


@pytest.mark.django_db
def test_detection_count_is_per_broker():
    canonical = _canonical(dia_id=9_600_000_031)
    canonical["detection_count"] = 5
    ingest_alert(canonical, "antares")
    canonical["detection_count"] = None
    ingest_alert(canonical, "lasair")
    counts = dict(AlertDelivery.objects.values_list("broker", "detection_count"))
    assert counts == {"antares": 5, "lasair": None}
