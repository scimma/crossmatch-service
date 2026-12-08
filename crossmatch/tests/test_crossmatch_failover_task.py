"""Catalog failover inside the crossmatch batch.

``crossmatch_batch`` reads every catalog through the failover loop with the
shared database URL state: a transient failure on the current copy is served
by the next copy in the same batch, a mismatched fallback copy skips only its
catalog, a catalog whose copies are all long-failed is skipped without a read,
and the footprint map comes from the copy that served. The replay path
(``compute_crossmatch`` without a URL state) never touches the shared state.

The Dask/LSDB path is mocked at its seams (``lsdb.from_dataframe``,
``crossmatch_alerts`` and ``catalog_moc``).
"""

from unittest.mock import MagicMock

import pandas as pd
import pytest
from django.test import override_settings
from django.utils import timezone
from mocpy import MOC

import tasks.crossmatch as crossmatch_mod
from core.models import Alert, CatalogMatch, CatalogUrlHealth, ObjectCrossmatchRecord
from tasks.crossmatch import compute_crossmatch, crossmatch_batch
from tests.factories import AlertFactory

GAIA = {
    'name': 'gaia',
    'release': 'gaia r1',
    'hats_url': 'https://slac/g',
    'hats_urls': ['https://slac/g', 'https://uw/g'],
    'source_id_column': 'source_id',
    'ra_column': 'ra',
    'dec_column': 'dec',
    'payload_columns': ['mag'],
}
OTHER = {
    'name': 'other',
    'release': 'other r1',
    'hats_url': 'https://other/o',
    'hats_urls': ['https://other/o'],
    'source_id_column': 'source_id',
    'ra_column': 'ra',
    'dec_column': 'dec',
    'payload_columns': ['mag'],
}
TRANSIENT = TypeError("'ServerDisconnectedError' object is not subscriptable")
FULL_SKY = MOC.from_string('0/0-11')


def _match_row(alert, source='s-1'):
    return pd.DataFrame(
        [
            {
                'lsst_diaObject_diaObjectId': alert.lsst_diaObject_diaObjectId,
                'source_id': source,
                '_dist_arcsec': 0.4,
                'ra': 180.0,
                'dec': -30.0,
                'mag': 18.2,
            }
        ]
    )


@pytest.fixture(autouse=True)
def _mock_lsdb(monkeypatch):
    monkeypatch.setattr(
        crossmatch_mod.lsdb, 'from_dataframe', lambda *a, **k: MagicMock()
    )


@pytest.fixture
def moc_configs(monkeypatch):
    seen = []

    def _moc(cfg):
        seen.append(cfg['hats_url'])
        return FULL_SKY

    monkeypatch.setattr(crossmatch_mod, 'catalog_moc', _moc)
    return seen


def _reads(monkeypatch, outcomes):
    """Route each copy's read to a result or an error, recording what was read."""
    seen = []

    def _dispatch(alerts_catalog, catalog_config):
        url = catalog_config['hats_url']
        seen.append(url)
        outcome = outcomes[url]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(crossmatch_mod, 'crossmatch_alerts', _dispatch)
    return seen


def _row(catalog, url):
    return CatalogUrlHealth.objects.get(catalog=catalog, url=url)


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=[GAIA])
def test_a_failed_current_copy_is_served_by_the_next_in_the_same_batch(
    monkeypatch, moc_configs
):
    # Covers AE1: the batch publishes Gaia matches read from the fallback copy,
    # the fallback becomes current, and the footprint map comes from it.
    alert = AlertFactory(status=Alert.Status.QUEUED)
    _reads(
        monkeypatch, {'https://slac/g': TRANSIENT, 'https://uw/g': _match_row(alert)}
    )

    crossmatch_batch([str(alert.uuid)])

    alert.refresh_from_db()
    assert alert.status == Alert.Status.MATCHED
    assert CatalogMatch.objects.filter(alert=alert, catalog_name='gaia').count() == 1
    assert _row('gaia', 'https://uw/g').is_current
    assert _row('gaia', 'https://slac/g').failing_since is not None
    assert moc_configs == ['https://uw/g']


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=[GAIA, OTHER])
def test_a_mismatched_fallback_skips_only_its_catalog(monkeypatch, moc_configs):
    # Covers AE5: the copy mismatch is recorded, Gaia is skipped for the batch,
    # and the other catalog still publishes.
    alert = AlertFactory(status=Alert.Status.QUEUED)
    _reads(
        monkeypatch,
        {
            'https://slac/g': TRANSIENT,
            'https://uw/g': ValueError("gaia: requested columns not found: ['mag']"),
            'https://other/o': _match_row(alert),
        },
    )

    crossmatch_batch([str(alert.uuid)])

    alert.refresh_from_db()
    assert alert.status == Alert.Status.MATCHED
    assert _row('gaia', 'https://uw/g').last_mismatch_at is not None
    record = ObjectCrossmatchRecord.objects.get(alert=alert)
    assert record.catalog_outcomes == {
        'gaia': 'skipped_read_failure',
        'other': 'searched',
    }


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=[GAIA, OTHER])
def test_a_catalog_whose_copies_are_all_long_failed_is_skipped_without_a_read(
    monkeypatch, moc_configs
):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    seen = _reads(monkeypatch, {'https://other/o': _match_row(alert)})
    for url in GAIA['hats_urls']:
        CatalogUrlHealth.objects.create(
            catalog='gaia',
            url=url,
            is_current=url == 'https://slac/g',
            long_failed=True,
            failing_since=timezone.now(),
        )

    crossmatch_batch([str(alert.uuid)])

    assert seen == ['https://other/o']
    record = ObjectCrossmatchRecord.objects.get(alert=alert)
    assert record.catalog_outcomes['gaia'] == 'skipped_read_failure'


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=[GAIA])
def test_the_replay_compute_path_leaves_url_health_untouched(monkeypatch, moc_configs):
    alert = AlertFactory(status=Alert.Status.QUEUED)
    _reads(
        monkeypatch, {'https://slac/g': TRANSIENT, 'https://uw/g': _match_row(alert)}
    )
    rows = [(alert.uuid, alert.lsst_diaObject_diaObjectId, alert.ra_deg, alert.dec_deg)]

    result = compute_crossmatch(rows)

    assert result.catalog_outcomes == {'gaia': 'matched'}
    assert not CatalogUrlHealth.objects.exists()


@pytest.mark.django_db
@override_settings(CROSSMATCH_CATALOGS=[GAIA, OTHER])
def test_every_copy_failing_skips_only_that_catalog(monkeypatch, moc_configs):
    # Covers AE2: both Gaia copies fail transiently, Gaia is skipped for the
    # batch, both outage clocks start, and the other catalog still publishes.
    alert = AlertFactory(status=Alert.Status.QUEUED)
    _reads(
        monkeypatch,
        {
            'https://slac/g': TRANSIENT,
            'https://uw/g': TRANSIENT,
            'https://other/o': _match_row(alert),
        },
    )

    crossmatch_batch([str(alert.uuid)])

    alert.refresh_from_db()
    assert alert.status == Alert.Status.MATCHED
    record = ObjectCrossmatchRecord.objects.get(alert=alert)
    assert record.catalog_outcomes['gaia'] == 'skipped_read_failure'
    for url in GAIA['hats_urls']:
        assert _row('gaia', url).failing_since is not None
