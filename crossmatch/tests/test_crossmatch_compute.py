"""The shared crossmatch compute step (replay tool plan U1).

``compute_crossmatch`` runs the in-memory half of ``crossmatch_batch``: alert-frame
build, per-catalog crossmatch with skip/no-overlap classification, TNS enrichment,
and payload construction. Called without callbacks (as the replay tool does) it
must leave the database and the production metrics untouched (R6); production
persists through the ``on_tns`` / ``on_catalog`` callbacks so its write order is
unchanged (R7, KTD1).

The Dask/LSDB path is mocked at the same seams the ``crossmatch_batch`` tests use.
"""

import math
from datetime import timedelta
from unittest.mock import MagicMock

import pandas as pd
import pytest
from celery.exceptions import SoftTimeLimitExceeded
from django.test import override_settings
from django.utils import timezone

import tasks.crossmatch as crossmatch_mod
from core.healpix import radec_to_ipix
from core.metrics import CATALOG_SKIPS, CROSSMATCH_MATCHES
from core.models import (
    Alert,
    CatalogMatch,
    Notification,
    TnsAssociation,
    TnsObject,
    TnsSnapshotMeta,
)
from tasks.crossmatch import (
    CATALOG_EMPTY,
    CATALOG_MATCHED,
    CATALOG_NO_OVERLAP,
    CATALOG_SKIPPED,
    compute_crossmatch,
    crossmatch_batch,
)
from tests.factories import AlertFactory

_BASE = {
    "hats_url": "x",
    "source_id_column": "source_id",
    "ra_column": "ra",
    "dec_column": "dec",
    "payload_columns": ["mag"],
}
ONE_CATALOG = [{**_BASE, "name": "cat_a"}]
TWO_CATALOGS = [{**_BASE, "name": "cat_a"}, {**_BASE, "name": "cat_b", "hats_url": "y"}]


@pytest.fixture(autouse=True)
def _mock_lsdb(monkeypatch):
    monkeypatch.setattr(
        crossmatch_mod.lsdb, "from_dataframe", lambda *a, **k: MagicMock()
    )


def _rows(*alerts):
    """Alert rows in the shape crossmatch_batch loads them (values_list tuples)."""
    return [(a.uuid, a.lsst_diaObject_diaObjectId, a.ra_deg, a.dec_deg) for a in alerts]


def _match_row(alert, source_id="cat-0", mag=18.2):
    return pd.DataFrame(
        [
            {
                "lsst_diaObject_diaObjectId": alert.lsst_diaObject_diaObjectId,
                "source_id": source_id,
                "_dist_arcsec": 0.4,
                "ra": 180.0,
                "dec": -30.0,
                "mag": mag,
            }
        ]
    )


def _seed_current_tns(ra=180.0, dec=-30.0):
    now = timezone.now()
    TnsSnapshotMeta.objects.create(pk=1, last_refresh_epoch=now)
    TnsObject.objects.create(
        objid=1,
        name="2026abc",
        name_prefix="SN",
        ra_deg=ra,
        dec_deg=dec,
        type="SN Ia",
        redshift=0.05,
        healpix_ipix=radec_to_ipix(ra, dec),
    )


def _transient(*a, **k):
    raise TypeError("can't concat ServerDisconnectedError to bytes")


def _counter(metric, **labels):
    return metric.labels(**labels)._value.get()


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=ONE_CATALOG)
def test_compute_without_callbacks_has_no_side_effects(monkeypatch):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    _seed_current_tns()
    monkeypatch.setattr(
        crossmatch_mod, "crossmatch_alerts", lambda *a, **k: _match_row(alert)
    )
    matches_before = _counter(CROSSMATCH_MATCHES, catalog="cat_a")

    result = compute_crossmatch(_rows(alert))

    assert len(result.records) == 1
    record = result.records[0]
    assert record.dia_object_id == alert.lsst_diaObject_diaObjectId
    assert record.catalog_name == "cat_a"
    assert record.source_id == "cat-0"
    assert record.catalog_payload == {"mag": 18.2}
    assert record.published_payload["catalog_payload"] == {"mag": 18.2}
    assert record.published_payload["tns_checked"] is True
    assert record.published_payload["tns"]["objid"] == 1
    assert result.catalog_outcomes == {"cat_a": CATALOG_MATCHED}
    assert result.tns.current is True

    assert CatalogMatch.objects.count() == 0
    assert Notification.objects.count() == 0
    assert TnsAssociation.objects.count() == 0
    alert.refresh_from_db()
    assert alert.status == Alert.Status.QUEUED
    assert alert.notified_at is None
    assert _counter(CROSSMATCH_MATCHES, catalog="cat_a") == matches_before


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=ONE_CATALOG)
def test_compute_payload_matches_what_production_publishes(monkeypatch):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    monkeypatch.setattr(
        crossmatch_mod, "crossmatch_alerts", lambda *a, **k: _match_row(alert)
    )

    computed = compute_crossmatch(_rows(alert)).records[0].published_payload
    crossmatch_batch([str(alert.uuid)])

    assert Notification.objects.get(alert=alert).payload == computed


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=TWO_CATALOGS)
def test_compute_marks_skipped_catalog_and_stamps_partial(monkeypatch):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    skips_before = _counter(CATALOG_SKIPS, catalog="cat_b")

    def _xmatch(alerts_catalog, cfg):
        if cfg["name"] == "cat_b":
            _transient()
        return _match_row(alert)

    monkeypatch.setattr(crossmatch_mod, "crossmatch_alerts", _xmatch)

    result = compute_crossmatch(_rows(alert))

    assert result.catalog_outcomes == {
        "cat_a": CATALOG_MATCHED,
        "cat_b": CATALOG_SKIPPED,
    }
    payload = result.records[0].published_payload
    assert payload["partial"] is True
    assert payload["catalogs_skipped"] == ["cat_b"]
    # The skip counter belongs to production's callback, not to compute.
    assert _counter(CATALOG_SKIPS, catalog="cat_b") == skips_before


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=TWO_CATALOGS)
def test_compute_records_no_overlap_as_its_own_outcome(monkeypatch):
    # Covers AE5.
    alert = AlertFactory(status=Alert.Status.QUEUED)

    def _xmatch(alerts_catalog, cfg):
        if cfg["name"] == "cat_a":
            raise RuntimeError("Catalogs do not overlap")
        return pd.DataFrame()

    monkeypatch.setattr(crossmatch_mod, "crossmatch_alerts", _xmatch)

    result = compute_crossmatch(_rows(alert))

    assert result.catalog_outcomes == {
        "cat_a": CATALOG_NO_OVERLAP,
        "cat_b": CATALOG_EMPTY,
    }
    assert result.records == []


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=TWO_CATALOGS)
def test_compute_raises_when_every_catalog_fails(monkeypatch):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    monkeypatch.setattr(crossmatch_mod, "crossmatch_alerts", _transient)

    with pytest.raises(RuntimeError, match="catalogs failed to read"):
        compute_crossmatch(_rows(alert))


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=ONE_CATALOG)
def test_compute_with_no_valid_coordinates_touches_nothing(monkeypatch):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    called = []
    monkeypatch.setattr(
        crossmatch_mod, "crossmatch_alerts", lambda *a, **k: called.append(1)
    )

    result = compute_crossmatch(
        [(alert.uuid, alert.lsst_diaObject_diaObjectId, math.nan, math.nan)]
    )

    assert result.alert_count == 1
    assert result.crossmatched_count == 0
    assert result.records == []
    assert called == []
    alert.refresh_from_db()
    assert alert.status == Alert.Status.QUEUED
    assert alert.notified_at is None


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=[])
def test_compute_with_no_rows_returns_empty_result():
    result = compute_crossmatch([])

    assert result.alert_count == 0
    assert result.records == []


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=TWO_CATALOGS)
def test_callbacks_run_tns_first_then_each_catalog_in_order(monkeypatch):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    monkeypatch.setattr(
        crossmatch_mod, "crossmatch_alerts", lambda *a, **k: _match_row(alert)
    )
    calls = []

    compute_crossmatch(
        _rows(alert),
        on_tns=lambda tns: calls.append("tns"),
        on_catalog=lambda name, outcome, records: calls.append(
            (name, outcome, len(records))
        ),
    )

    assert calls == [
        "tns",
        ("cat_a", CATALOG_MATCHED, 1),
        ("cat_b", CATALOG_MATCHED, 1),
    ]


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=ONE_CATALOG)
def test_soft_time_limit_mid_row_propagates(monkeypatch):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    monkeypatch.setattr(
        crossmatch_mod, "crossmatch_alerts", lambda *a, **k: _match_row(alert)
    )

    def _soft(*a, **k):
        raise SoftTimeLimitExceeded()

    monkeypatch.setattr(crossmatch_mod, "build_published_payload", _soft)

    with pytest.raises(SoftTimeLimitExceeded):
        compute_crossmatch(_rows(alert))


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=ONE_CATALOG)
def test_stale_tns_snapshot_is_reported_not_current(monkeypatch):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    TnsSnapshotMeta.objects.create(
        pk=1, last_refresh_epoch=timezone.now() - timedelta(days=2)
    )
    monkeypatch.setattr(
        crossmatch_mod, "crossmatch_alerts", lambda *a, **k: _match_row(alert)
    )

    result = compute_crossmatch(_rows(alert))

    assert result.tns.current is False
    assert result.tns.epoch is None
    assert result.records[0].published_payload["tns_checked"] is False


# --- pandas 3 (lsdb 0.11 upgrade plan U2) --------------------------------------


@pytest.mark.django_db
@override_settings(
    CROSSMATCH_CATALOGS=[
        {**_BASE, "name": "cat_a", "payload_columns": ["name", "flags"]}
    ]
)
def test_compute_publishes_pandas3_string_and_na_values_as_json(monkeypatch):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    result_df = pd.DataFrame(
        {
            "lsst_diaObject_diaObjectId": [alert.lsst_diaObject_diaObjectId],
            "source_id": ["src-1"],
            "_dist_arcsec": [0.4],
            "ra": [180.0],
            "dec": [-30.0],
            "name": ["Gaia DR3 42"],
            "flags": pd.array([None], dtype="Int64"),
        }
    )
    monkeypatch.setattr(crossmatch_mod, "crossmatch_alerts", lambda *a, **k: result_df)

    record = compute_crossmatch(_rows(alert)).records[0]

    assert record.catalog_payload == {"name": "Gaia DR3 42", "flags": None}
    assert record.published_payload["catalog_payload"] == {
        "name": "Gaia DR3 42",
        "flags": None,
    }
    assert record.published_payload["diaObjectId"] == alert.lsst_diaObject_diaObjectId
    assert record.source_id == "src-1"


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=ONE_CATALOG)
def test_alert_frame_keeps_string_uuids_and_exact_ids(monkeypatch):
    alert = AlertFactory(
        status=Alert.Status.QUEUED, lsst_diaObject_diaObjectId=2**62 + 7
    )
    seen = {}

    def _capture(frame, **kwargs):
        seen["frame"] = frame
        return MagicMock()

    monkeypatch.setattr(crossmatch_mod.lsdb, "from_dataframe", _capture)
    monkeypatch.setattr(
        crossmatch_mod, "crossmatch_alerts", lambda *a, **k: pd.DataFrame()
    )

    compute_crossmatch(_rows(alert))

    frame = seen["frame"]
    row = next(frame.itertuples(index=False))
    assert row.uuid == str(alert.uuid)
    assert isinstance(row.uuid, str)
    assert int(row.lsst_diaObject_diaObjectId) == 2**62 + 7


@pytest.mark.django_db
def test_tns_enrichment_loop_under_pandas3_frame():
    near = AlertFactory(ra_deg=180.0, dec_deg=-30.0)
    far = AlertFactory(ra_deg=10.0, dec_deg=10.0)
    _seed_current_tns(ra=180.0, dec=-30.0)
    frame = pd.DataFrame(
        _rows(near, far),
        columns=["uuid", "lsst_diaObject_diaObjectId", "ra_deg", "dec_deg"],
    )
    frame["uuid"] = frame["uuid"].astype(str)

    tns = crossmatch_mod._compute_tns_enrichment(frame)

    assert tns.current is True
    near_block = tns.enrichment[near.lsst_diaObject_diaObjectId]
    far_block = tns.enrichment[far.lsst_diaObject_diaObjectId]
    assert near_block["tns"]["objid"] == 1
    assert near_block["tns_checked"] is True
    assert far_block["tns"] is None
    assert far_block["tns_checked"] is True
    assert TnsAssociation.objects.count() == 0


MULTI_AND_NEAREST = [
    {**_BASE, "name": "multi", "match_mode": "all", "max_matches": 10},
    {**_BASE, "name": "near", "hats_url": "y"},
]


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=MULTI_AND_NEAREST)
def test_several_sources_from_one_catalog_each_become_a_match_and_a_message(
    monkeypatch,
):
    alert = AlertFactory(status=Alert.Status.QUEUED)

    def _xmatch(alerts_catalog, cfg):
        if cfg["name"] == "multi":
            return pd.concat(
                [_match_row(alert, source_id=f"m{i}") for i in range(3)],
                ignore_index=True,
            )
        return _match_row(alert, source_id="n0")

    monkeypatch.setattr(crossmatch_mod, "crossmatch_alerts", _xmatch)

    crossmatch_batch([str(alert.uuid)])

    stored = sorted(
        CatalogMatch.objects.values_list("catalog_name", "catalog_source_id")
    )
    assert stored == [("multi", "m0"), ("multi", "m1"), ("multi", "m2"), ("near", "n0")]
    assert Notification.objects.filter(alert=alert).count() == 4


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=TWO_CATALOGS)
def test_batch_publishes_each_object_template_pair(monkeypatch):
    with_pair = AlertFactory(
        status=Alert.Status.QUEUED,
        template_instrument="DECam",
        mixed_instruments=False,
    )
    without_pair = AlertFactory(status=Alert.Status.QUEUED)
    both = pd.concat([_match_row(with_pair), _match_row(without_pair, "cat-1")])
    monkeypatch.setattr(crossmatch_mod, "crossmatch_alerts", lambda *a, **k: both)

    crossmatch_batch([str(with_pair.uuid), str(without_pair.uuid)])

    def pairs(alert):
        return {
            (n.payload["templateInstrument"], n.payload["mixedInstruments"])
            for n in Notification.objects.filter(alert=alert)
        }

    assert Notification.objects.filter(alert=with_pair).count() == 2
    assert pairs(with_pair) == {("DECam", False)}
    assert pairs(without_pair) == {(None, None)}


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=ONE_CATALOG)
def test_template_pair_stays_out_of_the_crossmatched_alert_frame(monkeypatch):
    alert = AlertFactory(
        status=Alert.Status.QUEUED,
        template_instrument="LSSTCam",
        mixed_instruments=False,
    )
    seen = {}

    def _capture(frame, **kwargs):
        seen["columns"] = list(frame.columns)
        return MagicMock()

    monkeypatch.setattr(crossmatch_mod.lsdb, "from_dataframe", _capture)
    monkeypatch.setattr(
        crossmatch_mod, "crossmatch_alerts", lambda *a, **k: _match_row(alert)
    )

    crossmatch_batch([str(alert.uuid)])

    assert seen["columns"] == [
        "uuid",
        "lsst_diaObject_diaObjectId",
        "ra_deg",
        "dec_deg",
    ]
    assert Notification.objects.get(alert=alert).payload["templateInstrument"] == (
        "LSSTCam"
    )
