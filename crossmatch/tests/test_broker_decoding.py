"""Alert ingest decodes under pandas 3 (lsdb 0.11 upgrade plan U3, R13).

The replay only exercises the crossmatch step, and alerts are paused, so these
tests are the pandas 3 coverage for ingest. Each drives the broker client's own
decoding the way the consumer receives an alert, then the normalizer and
ingest_alert. Fixtures are schema-faithful rather than recorded: retention has
nulled stored broker payloads.
"""

import io
import json
import zlib
from datetime import timedelta
from pathlib import Path
from unittest import mock

import pytest

from brokers import ingest_alert
from brokers.normalize import (
    _MJD_EPOCH,
    antares_locus_first_detection_mjd,
    normalize_antares,
    normalize_babamul,
    normalize_fink,
    normalize_lasair,
    normalize_pittgoogle,
    passes_reliability_cut,
    select_antares_rubin_alert,
)
from core.models import Alert, AlertDelivery

FIXTURES = Path(__file__).parent / "fixtures" / "brokers"


def _fixture(name):
    return json.loads((FIXTURES / name).read_text())


class _KafkaMessage:
    """The two methods antares-client's stream decoder calls on a Kafka message."""

    def __init__(self, value):
        self._value = value

    def error(self):
        return None

    def value(self):
        return self._value


def _antares_locus(message=None, drop_oldest=False):
    """Decode a locus message through antares-client's stream decoder."""
    from antares_client import stream

    if message is None:
        message = _fixture("antares_locus.json")
    if drop_oldest:
        del message["data"]["attributes"]["properties"]["oldest_alert_observation_time"]
    raw = zlib.compress(stream.bson.dumps(message))
    return stream._parse_message(_KafkaMessage(raw))


def _antares_alerts(name="antares_alerts.json"):
    """Build the client's Alert models from an alerts fixture (API order)."""
    from antares_client.models import Alert as AntaresAlert

    return [
        AntaresAlert(
            alert_id=item["id"],
            mjd=item["attributes"]["mjd"],
            properties=item["attributes"]["properties"],
        )
        for item in _fixture(name)["data"]
    ]


def _no_network():
    """Fail any HTTP request the ANTARES client would make."""
    return mock.patch(
        "httpx.Client.send", side_effect=AssertionError("unexpected HTTP request")
    )


@pytest.mark.django_db
def test_antares_locus_decodes_normalizes_and_ingests():
    locus = _antares_locus()

    with _no_network(), mock.patch(
        "antares_client.search.get_locus_alerts", return_value=_antares_alerts()
    ) as fetch:
        raw = locus.alerts[0].properties

    fetch.assert_called_once_with("ANT2026abcdefg")
    first_mjd = antares_locus_first_detection_mjd(locus)
    assert first_mjd == 60940.1
    canonical = normalize_antares(raw, locus_first_detection_mjd=first_mjd)
    assert canonical["lsst_diaObject_diaObjectId"] == 170433143923278190
    assert canonical["ra_deg"] == 238.986105
    assert ingest_alert(canonical, "antares") is True
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=170433143923278190)
    assert alert.lsst_diaSource_diaSourceId == 170433143923278191
    assert alert.event_time == _MJD_EPOCH + timedelta(days=60940.1)
    assert alert.event_time_basis == Alert.EventTimeBasis.FIRST_DETECTION


def test_antares_fetched_lightcurve_gives_first_detection_without_property():
    """antares-client 2.x streams no lightcurve; the fallback fetches it (v2)."""
    import pandas as pd

    locus = _antares_locus(drop_oldest=True)
    # The v2 locus endpoint returns the lightcurve as CSV, parsed with read_csv.
    csv = _fixture("antares_locus.json")["data"]["attributes"]["lightcurve"]
    fetched = mock.Mock(lightcurve=pd.read_csv(io.StringIO(csv)))

    with _no_network(), mock.patch(
        "antares_client.search.get_by_id", return_value=fetched
    ) as fetch:
        # The second lightcurve row has no magnitude (not a detection).
        assert antares_locus_first_detection_mjd(locus) == 60940.1

    fetch.assert_called_once_with("ANT2026abcdefg")


def test_antares_rubin_alert_is_newest_rubin_not_first_or_last():
    """ANTARES lists a locus's alerts oldest-first, often ZTF at both ends."""
    alerts = _antares_alerts("antares_alerts_ztf_history.json")

    chosen = select_antares_rubin_alert(alerts)

    assert chosen.alert_id == "lsst:170525491642502484"
    assert chosen.properties["lsst_diaSource_diaSourceId"] == 170525491642502484


def test_antares_rubin_alert_tie_takes_later_in_api_order():
    from antares_client.models import Alert as AntaresAlert

    first = AntaresAlert("lsst:1", 61185.35, {"lsst_diaObject_diaObjectId": 7})
    second = AntaresAlert("lsst:2", 61185.35, {"lsst_diaObject_diaObjectId": 7})

    assert select_antares_rubin_alert([first, second]) is second


def test_antares_rubin_alert_single_rubin_alert():
    alerts = _antares_alerts()

    assert select_antares_rubin_alert(alerts) is alerts[0]


def test_antares_rubin_alert_none_without_rubin_alerts():
    alerts = _antares_alerts("antares_alerts_ztf_history.json")
    ztf_only = [a for a in alerts if a.alert_id.startswith("ztf")]

    assert select_antares_rubin_alert(ztf_only) is None
    assert select_antares_rubin_alert([]) is None


def test_antares_newer_stream_format_decodes():
    """2.x also decodes the top-level message shape that 1.14 rejected."""
    attributes = _fixture("antares_locus.json")["data"]["attributes"]
    message = {
        "id": "ANT2026abcdefg",
        "ra": attributes["ra"],
        "dec": attributes["dec"],
        "properties": attributes["properties"],
        "tags": [],
        "catalogs": [],
    }

    locus = _antares_locus(message)

    assert locus.locus_id == "ANT2026abcdefg"
    assert (locus.ra, locus.dec) == (attributes["ra"], attributes["dec"])
    assert locus.properties == attributes["properties"]


@pytest.mark.django_db
def test_pittgoogle_alert_decodes_normalizes_and_ingests():
    import pittgoogle
    from google.cloud.pubsub_v1.types import PubsubMessage

    payload = _fixture("pittgoogle_alert.json")
    msg = PubsubMessage(
        data=json.dumps(payload).encode(),
        attributes={"diaObject_diaObjectId": str(payload["diaObject"]["diaObjectId"])},
    )
    alert = pittgoogle.Alert.from_msg(msg, schema_name="default")

    canonical = normalize_pittgoogle(alert)

    assert canonical["lsst_diaObject_diaObjectId"] == 170433143923278192
    assert canonical["reliability"] == 0.81
    assert canonical["event_time"] == _MJD_EPOCH + timedelta(days=60939.5)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.FIRST_DETECTION
    assert ingest_alert(canonical, "pittgoogle") is True
    assert Alert.objects.filter(lsst_diaObject_diaObjectId=170433143923278192).exists()


@pytest.mark.django_db
def test_lasair_alert_decodes_normalizes_and_ingests():
    raw = json.loads((FIXTURES / "lasair_alert.json").read_bytes())

    canonical = normalize_lasair(raw)

    assert canonical["lsst_diaObject_diaObjectId"] == 170433143923278194
    assert canonical["dec_deg"] == -45.25
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.FIRST_DETECTION
    assert ingest_alert(canonical, "lasair") is True
    assert Alert.objects.filter(lsst_diaObject_diaObjectId=170433143923278194).exists()


@pytest.mark.django_db
def test_babamul_alert_decodes_normalizes_and_ingests():
    import fastavro

    from tests.babamul_avro import encode, fixture_record

    data = encode(fixture_record())
    record = next(fastavro.reader(io.BytesIO(data)))

    canonical = normalize_babamul(record, "babamul.lsst.no-ztf-match.hostless")

    assert canonical["lsst_diaObject_diaObjectId"] == 170433143923278196
    assert canonical["reliability"] == 0.83
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.FIRST_DETECTION
    assert "cutoutScience" not in canonical["payload"]
    json.dumps(canonical["payload"], allow_nan=False)
    assert ingest_alert(canonical, "babamul") is True
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=170433143923278196)
    assert alert.lsst_diaSource_diaSourceId == 170433143923278197
    assert (alert.ra_deg, alert.dec_deg) == (210.5, -12.25)


def _fink_canonical(record):
    """Encode a Fink record as Fink sends it, decode it, and normalize it."""
    from brokers.fink.decode import decode_message
    from tests.fink_avro import encode

    return normalize_fink(decode_message(*encode(record)))


@pytest.mark.django_db
def test_fink_alert_decodes_normalizes_and_ingests():
    from tests.fink_avro import fixture_record

    source = _fixture("fink_alert.json")["diaSource"]

    canonical = _fink_canonical(fixture_record())

    assert canonical["lsst_diaObject_diaObjectId"] == 171198362438074455
    assert type(canonical["lsst_diaObject_diaObjectId"]) is int
    assert canonical["ra_deg"] == source["ra"]
    assert canonical["dec_deg"] == source["dec"]
    assert canonical["lsst_diaSource_diaSourceId"] == 171202760056766576
    assert canonical["reliability"] == pytest.approx(source["reliability"])
    assert canonical["detection_count"] == 5
    assert canonical["event_time"] == _MJD_EPOCH + timedelta(days=61356.01492125496)
    assert canonical["event_time_basis"] == Alert.EventTimeBasis.FIRST_DETECTION
    assert ingest_alert(canonical, "fink") is True
    alert = Alert.objects.get(lsst_diaObject_diaObjectId=171198362438074455)
    assert (alert.ra_deg, alert.dec_deg) == (source["ra"], source["dec"])
    delivery = AlertDelivery.objects.get(alert=alert, broker="fink")
    assert delivery.detection_count == 5


def test_fink_diaobjectid_above_float_precision_stays_exact():
    from tests.fink_avro import fixture_record

    big = 2**63 - 1  # above 2**53, so a float round-trip would change it

    canonical = _fink_canonical(fixture_record(diaObjectId=big))

    assert canonical["lsst_diaObject_diaObjectId"] == big
    assert type(canonical["lsst_diaObject_diaObjectId"]) is int
    assert str(big) in json.dumps(canonical["payload"])


def test_fink_payload_keeps_only_diasource_and_count():
    from tests.fink_avro import fixture_record

    canonical = _fink_canonical(fixture_record())

    payload = canonical["payload"]
    assert set(payload) == {"diaSource", "detection_count"}
    assert payload["detection_count"] == 5
    assert payload["diaSource"]["diaSourceId"] == 171202760056766576
    text = json.dumps(payload, allow_nan=False)
    for dropped in ("cutout", "clf", "pred", "xm", "snnSnVsOthers", "prvDiaSources"):
        assert dropped not in text


def test_fink_detection_count_falls_back_to_previous_detections():
    from tests.fink_avro import fixture_record

    record = fixture_record()
    record["diaObject"] = None
    record["prvDiaSources"] = record["prvDiaSources"][:3]

    assert _fink_canonical(record)["detection_count"] == 4


def test_fink_detection_count_prefers_diaobject_ndiasources():
    from tests.fink_avro import fixture_record

    record = fixture_record()
    record["diaObject"]["nDiaSources"] = 7  # four previous detections listed

    assert _fink_canonical(record)["detection_count"] == 7


@pytest.mark.parametrize("reliability", [None, float("nan"), float("inf")])
def test_fink_missing_or_nonfinite_reliability_fails_the_cut(reliability):
    from tests.fink_avro import fixture_record

    canonical = _fink_canonical(fixture_record(reliability=reliability))

    assert canonical["reliability"] is None
    assert passes_reliability_cut(canonical["reliability"], 0.6) is False


@pytest.mark.parametrize(
    "overrides",
    [
        {"diaObjectId": None},
        {"diaObjectId": 0},
        {"ra": float("nan")},
        {"dec": float("inf")},
    ],
)
def test_fink_alert_without_object_id_or_position_is_skipped(overrides):
    from tests.fink_avro import fixture_record

    assert _fink_canonical(fixture_record(**overrides)) is None


def test_fink_decode_parses_each_schema_key_once():
    import fastavro

    from brokers.fink import decode
    from tests.fink_avro import encode, fixture_record

    key, value = encode(fixture_record())
    decode._SCHEMAS.clear()

    with mock.patch.object(
        decode.fastavro, "parse_schema", wraps=fastavro.parse_schema
    ) as parse:
        first = decode.decode_message(key, value)
        second = decode.decode_message(bytes(key), value)

    assert parse.call_count == 1
    assert first == second


@pytest.mark.parametrize(
    "key, value",
    [
        (None, "valid"),
        (b"", "valid"),
        (b"not json", "valid"),
        (b'{"type": "record", "name": "x", "fields": [{"name": "a"}]}', "valid"),
        ("valid", b""),
        ("valid", "truncated"),
    ],
)
def test_fink_undecodable_message_raises_decode_error(key, value):
    from brokers.fink.decode import FinkDecodeError, decode_message
    from tests.fink_avro import encode, fixture_record

    good_key, good_value = encode(fixture_record())
    key = good_key if key == "valid" else key
    if value == "valid":
        value = good_value
    elif value == "truncated":
        value = good_value[: len(good_value) // 2]

    with pytest.raises(FinkDecodeError):
        decode_message(key, value)


# --- Template instrument pair -------------------------------------------------
#
# Each normalizer reads Rubin's v11.2 templateInstrument / mixedInstruments from
# the triggering diaSource and keeps them only as a valid pair: a non-empty
# string and a real boolean. Anything less supplies neither, so a malformed
# broker value never reaches subscribers.

_NO_PAIR = (None, None)


def _pair(canonical):
    return (canonical.get("template_instrument"), canonical.get("mixed_instruments"))


def _antares_raw(**overrides):
    raw = dict(_fixture("antares_alerts.json")["data"][0]["attributes"]["properties"])
    raw.update(overrides)
    return {k: v for k, v in raw.items() if v is not _DROP}


def _babamul_canonical(**overrides):
    from tests.babamul_avro import fixture_record

    record = fixture_record()
    record["candidate"].update(overrides)
    record["candidate"] = {
        k: v for k, v in record["candidate"].items() if v is not _DROP
    }
    return normalize_babamul(record, "babamul.lsst.no-ztf-match.hostless")


def _pittgoogle_canonical(**overrides):
    payload = _fixture("pittgoogle_alert.json")
    payload["diaSource"].update(overrides)
    payload["diaSource"] = {
        k: v for k, v in payload["diaSource"].items() if v is not _DROP
    }
    return normalize_pittgoogle(mock.Mock(dict=payload))


_DROP = object()


def test_antares_normalizer_reads_the_template_pair():
    assert _pair(normalize_antares(_antares_raw())) == ("LSSTCam", False)


def test_pittgoogle_normalizer_reads_the_template_pair():
    assert _pair(_pittgoogle_canonical()) == ("LSSTCam", False)


def test_babamul_normalizer_reads_the_template_pair():
    assert _pair(_babamul_canonical()) == ("LSSTCam", False)


def test_fink_normalizer_reads_the_template_pair():
    from tests.fink_avro import fixture_record

    assert _pair(_fink_canonical(fixture_record())) == ("LSSTCam", False)


def test_lasair_normalizer_supplies_no_template_pair():
    raw = json.loads((FIXTURES / "lasair_alert.json").read_bytes())

    assert _pair(normalize_lasair(raw)) == _NO_PAIR


def test_decam_pair_with_mixed_true_passes_through_unchanged():
    canonical = _babamul_canonical(templateInstrument="DECam", mixedInstruments=True)

    assert _pair(canonical) == ("DECam", True)


def test_alert_without_template_fields_supplies_no_pair():
    canonical = normalize_antares(
        _antares_raw(
            lsst_diaSource_templateInstrument=_DROP,
            lsst_diaSource_mixedInstruments=_DROP,
        )
    )

    assert _pair(canonical) == _NO_PAIR


@pytest.mark.parametrize(
    "overrides",
    [
        {"templateInstrument": _DROP},
        {"mixedInstruments": _DROP},
        {"templateInstrument": None},
        {"mixedInstruments": None},
    ],
)
def test_half_a_pair_supplies_neither(overrides):
    assert _pair(_pittgoogle_canonical(**overrides)) == _NO_PAIR


@pytest.mark.parametrize(
    "overrides",
    [
        {"mixedInstruments": 0},
        {"mixedInstruments": "false"},
        {"templateInstrument": ""},
        {"templateInstrument": 7},
    ],
)
def test_malformed_pair_values_supply_neither(overrides):
    assert _pair(_pittgoogle_canonical(**overrides)) == _NO_PAIR
