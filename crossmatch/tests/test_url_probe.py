"""The periodic probe of failing catalog URLs.

Every probe interval the beat task dispatches one probe per URL that is in a
failure period. A probe opens the copy without its point map and reads a row of
real data. Success ends the failure period and clears a long-failed mark, never
failing back over a working current copy; failure keeps the outage clock
running and marks the URL long-failed once it is past the threshold.
"""

from datetime import timedelta
from unittest import mock

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from django.test import override_settings
from django.utils import timezone

import matching.url_probe as probe_mod
import tasks.schedule as schedule_mod
from core.models import CatalogUrlHealth
from matching.url_state import DatabaseUrlState

GAIA = {
    'name': 'gaia',
    'hats_url': 'https://slac/g',
    'hats_urls': ['https://slac/g', 'https://uw/g'],
    'source_id_column': 'source_id',
    'ra_column': 'ra',
    'dec_column': 'dec',
}
SKY = {
    'name': 'sky',
    'hats_url': 'https://uw/s',
    'hats_urls': ['https://uw/s'],
    'source_id_column': 'object_id',
    'ra_column': 'raj2000',
    'dec_column': 'dej2000',
    'skip_point_map': True,
}

pytestmark = pytest.mark.django_db


def _row(catalog, url):
    return CatalogUrlHealth.objects.get(catalog=catalog, url=url)


def _fail(catalog, url, since=None, long_failed=False):
    DatabaseUrlState().attempt_order(GAIA if catalog == 'gaia' else SKY)
    CatalogUrlHealth.objects.filter(catalog=catalog, url=url).update(
        failing_since=since or timezone.now(), long_failed=long_failed
    )


@override_settings(CROSSMATCH_CATALOGS=[SKY])
def test_a_long_failed_url_that_answers_is_cleared():
    # Covers AE3.
    _fail('sky', 'https://uw/s', long_failed=True)
    with mock.patch.object(probe_mod, 'probe_url') as probe:
        probe_mod.probe_and_record('sky', 'https://uw/s')

    probe.assert_called_once()
    row = _row('sky', 'https://uw/s')
    assert not row.long_failed and row.failing_since is None


@override_settings(
    CROSSMATCH_CATALOGS=[SKY], CROSSMATCH_CATALOG_LONG_FAILED_SECONDS=3600
)
def test_a_failing_url_past_the_threshold_becomes_long_failed():
    _fail('sky', 'https://uw/s', since=timezone.now() - timedelta(hours=2))
    with mock.patch.object(
        probe_mod, 'probe_url', side_effect=FileNotFoundError('gone')
    ):
        probe_mod.probe_and_record('sky', 'https://uw/s')

    row = _row('sky', 'https://uw/s')
    assert row.long_failed
    assert row.last_failure_reason == 'probe_failed'


@override_settings(CROSSMATCH_CATALOGS=[GAIA])
def test_a_probe_success_on_a_fallback_never_fails_back():
    DatabaseUrlState().attempt_order(GAIA)
    DatabaseUrlState().record_failure(GAIA, 'https://slac/g', 'retries_exhausted')
    DatabaseUrlState().record_read_success(GAIA, 'https://uw/g', timezone.now())

    with mock.patch.object(probe_mod, 'probe_url'):
        probe_mod.probe_and_record('gaia', 'https://slac/g')

    assert _row('gaia', 'https://uw/g').is_current
    assert _row('gaia', 'https://slac/g').failing_since is None


@override_settings(CROSSMATCH_CATALOGS=[GAIA])
def test_a_batch_failure_during_a_probe_is_not_cleared_by_the_probe():
    _fail('gaia', 'https://uw/g', since=timezone.now() - timedelta(minutes=5))

    def batch_fails_meanwhile(cfg, url):
        DatabaseUrlState().record_failure(GAIA, url, 'retries_exhausted')

    with mock.patch.object(probe_mod, 'probe_url', side_effect=batch_fails_meanwhile):
        probe_mod.probe_and_record('gaia', 'https://uw/g')

    assert _row('gaia', 'https://uw/g').failing_since is not None


@override_settings(CROSSMATCH_CATALOGS=[GAIA, SKY])
def test_the_beat_task_dispatches_one_probe_per_failing_url_only():
    _fail('gaia', 'https://uw/g')
    _fail('sky', 'https://uw/s', long_failed=True)

    with mock.patch.object(schedule_mod.probe_catalog_url, 'delay') as delay:
        schedule_mod.probe_catalog_urls()

    assert sorted(call.args for call in delay.call_args_list) == [
        ('gaia', 'https://uw/g'),
        ('sky', 'https://uw/s'),
    ]


@override_settings(CROSSMATCH_CATALOGS=[GAIA, SKY])
def test_one_catalogs_error_does_not_stop_the_others_or_reach_beat():
    _fail('sky', 'https://uw/s')
    real = DatabaseUrlState.failing_urls

    def failing_urls(self, cfg):
        if cfg['name'] == 'gaia':
            raise RuntimeError('state store hiccup')
        return real(self, cfg)

    with mock.patch.object(
        DatabaseUrlState, 'failing_urls', failing_urls
    ), mock.patch.object(schedule_mod.probe_catalog_url, 'delay') as delay:
        schedule_mod.probe_catalog_urls()

    assert [call.args for call in delay.call_args_list] == [('sky', 'https://uw/s')]


@override_settings(CROSSMATCH_CATALOGS=[GAIA])
def test_a_probe_cut_off_by_its_time_limit_records_a_failure_and_others_still_succeed():
    DatabaseUrlState().attempt_order(GAIA)
    _fail('gaia', 'https://slac/g')
    _fail('gaia', 'https://uw/g')

    def probe(cfg, url):
        if url == 'https://slac/g':
            raise SoftTimeLimitExceeded()

    with mock.patch.object(probe_mod, 'probe_url', side_effect=probe):
        probe_mod.probe_and_record('gaia', 'https://slac/g')
        probe_mod.probe_and_record('gaia', 'https://uw/g')

    assert _row('gaia', 'https://slac/g').last_failure_reason == 'probe_time_limit'
    assert _row('gaia', 'https://slac/g').failing_since is not None
    assert _row('gaia', 'https://uw/g').failing_since is None


@override_settings(CROSSMATCH_CATALOGS=[GAIA])
def test_a_url_no_longer_configured_is_not_probed():
    with mock.patch.object(probe_mod, 'probe_url') as probe:
        probe_mod.probe_and_record('gaia', 'https://gone/g')
        probe_mod.probe_and_record('removed_catalog', 'https://slac/g')
    probe.assert_not_called()


def test_a_probe_opens_the_copy_without_its_point_map():
    catalog = mock.MagicMock()
    with mock.patch.object(probe_mod.hats, 'read_hats') as read_hats, mock.patch.object(
        probe_mod, '_read_dataset', return_value=catalog
    ) as read_dataset:
        probe_mod.probe_url(SKY, 'https://uw/s')

    read_hats.assert_called_once_with('https://uw/s', read_moc=False)
    assert read_dataset.call_args.kwargs['columns'] == ['object_id']
    catalog.head.assert_called_once()


def test_the_probe_is_registered_at_the_configured_interval(settings):
    probe = next(
        task
        for task in schedule_mod.periodic_tasks
        if task.task_handle == 'probe_catalog_urls'
    )
    assert (
        probe.task_frequency_seconds
        == settings.CROSSMATCH_CATALOG_PROBE_INTERVAL_SECONDS
    )
    assert probe.task_initially_enabled


@override_settings(CROSSMATCH_READ_RETRIES=1, CROSSMATCH_READ_RETRY_BACKOFF_SECONDS=0)
def test_a_second_probe_rereads_instead_of_replaying_the_first_failure(tmp_path):
    # On a real Dask cluster a failed probe leaves erred futures; the next
    # hourly probe of the same copy rebuilds the same graph and must re-read.
    import lsdb
    import numpy as np
    import pandas as pd
    from distributed import Client, LocalCluster

    rng = np.random.default_rng(2)
    df = pd.DataFrame(
        {
            'object_id': np.arange(200),
            'ra': rng.uniform(0, 360, 200),
            'dec': rng.uniform(-60, 60, 200),
        }
    )
    root = tmp_path / 'copy'
    lsdb.from_dataframe(df, ra_column='ra', dec_column='dec').write_catalog(root)
    parquet = sorted(root.rglob('Npix=*.parquet'))
    assert parquet
    hidden = [(path, path.with_suffix('.hidden')) for path in parquet]
    for path, aside in hidden:
        path.rename(aside)
    cfg = {**SKY, 'name': 'copy', 'hats_url': str(root), 'hats_urls': [str(root)]}

    with LocalCluster(
        n_workers=1, threads_per_worker=1, processes=False, dashboard_address=None
    ) as cluster, Client(cluster):
        with pytest.raises(Exception):
            probe_mod.probe_url(cfg, str(root))
        for path, aside in hidden:
            aside.rename(path)
        probe_mod.probe_url(cfg, str(root))
