"""Failover between a catalog's copies within one read.

``read_with_failover`` tries the catalog's URLs in the state's attempt order,
records each outcome, and returns the result with the config of the copy that
served it. A transient failure moves on to the next copy; a deterministic error
fails loud on the current copy and is a copy mismatch on a fallback; "no
overlap" is a served read; a batch soft time limit is recorded against the URL
being read and always re-raised as itself.
"""

from unittest import mock

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from django.test import override_settings
from django.utils import timezone

import matching.catalog as catalog_mod
from matching.failover import (
    CatalogCopyMismatch,
    CatalogUrlsUnavailable,
    read_with_failover,
)
from matching.url_state import DatabaseUrlState

GAIA = {
    'name': 'gaia',
    'hats_url': 'https://slac/g',
    'hats_urls': ['https://slac/g', 'https://uw/g'],
}
TRANSIENT = TypeError("'ServerDisconnectedError' object is not subscriptable")


class RecordingState:
    """A URL state that records calls and serves a fixed order and current URL."""

    def __init__(self, order, current=None, fail_on=None):
        self.order = list(order)
        self.current = current if current is not None else (order[0] if order else None)
        self.calls = []
        self.fail_on = fail_on

    def attempt_order(self, cfg):
        return list(self.order)

    def current_url(self, cfg):
        return self.current

    def _record(self, name, *args):
        if self.fail_on == name:
            raise RuntimeError('state store down')
        self.calls.append((name, *args))

    def now(self):
        return timezone.now()

    def record_read_success(self, cfg, url, started_at):
        self._record('success', url)

    def record_failure(self, cfg, url, reason):
        self._record('failure', url, reason)

    def record_copy_mismatch(self, cfg, url):
        self._record('mismatch', url)


def _reader(outcomes):
    """A read function returning or raising per URL, recording what it read."""
    seen = []

    def read(cfg):
        seen.append(cfg['hats_url'])
        outcome = outcomes[cfg['hats_url']]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    read.seen = seen
    return read


def test_soft_time_limit_is_recorded_against_the_url_and_reraised_as_itself():
    # Covers AE7: a host that hangs is cut off by the batch time limit.
    state = RecordingState(GAIA['hats_urls'])
    read = _reader({'https://slac/g': SoftTimeLimitExceeded()})

    with pytest.raises(SoftTimeLimitExceeded):
        read_with_failover(GAIA, state, read)

    assert state.calls == [('failure', 'https://slac/g', 'time_limit')]
    assert read.seen == ['https://slac/g']


def test_soft_time_limit_chained_from_a_transient_is_still_reraised():
    state = RecordingState(GAIA['hats_urls'])

    def read(cfg):
        try:
            raise TRANSIENT
        except TypeError:
            raise SoftTimeLimitExceeded()

    with pytest.raises(SoftTimeLimitExceeded):
        read_with_failover(GAIA, state, read)
    assert state.calls == [('failure', 'https://slac/g', 'time_limit')]


def test_a_failing_recorder_never_replaces_the_soft_time_limit():
    state = RecordingState(GAIA['hats_urls'], fail_on='failure')
    read = _reader({'https://slac/g': SoftTimeLimitExceeded()})

    with pytest.raises(SoftTimeLimitExceeded):
        read_with_failover(GAIA, state, read)


def test_a_transient_failure_fails_over_to_the_next_copy():
    # Covers AE1.
    state = RecordingState(GAIA['hats_urls'])
    read = _reader({'https://slac/g': TRANSIENT, 'https://uw/g': 'rows'})

    result, served = read_with_failover(GAIA, state, read)

    assert result == 'rows'
    assert served['hats_url'] == 'https://uw/g'
    assert served['hats_urls'] == GAIA['hats_urls']
    assert state.calls == [
        ('failure', 'https://slac/g', 'retries_exhausted'),
        ('success', 'https://uw/g'),
    ]


def test_every_copy_failing_raises_urls_unavailable():
    # Covers AE2.
    state = RecordingState(GAIA['hats_urls'])
    read = _reader({'https://slac/g': TRANSIENT, 'https://uw/g': TRANSIENT})

    with pytest.raises(CatalogUrlsUnavailable):
        read_with_failover(GAIA, state, read)
    assert [c[:2] for c in state.calls] == [
        ('failure', 'https://slac/g'),
        ('failure', 'https://uw/g'),
    ]


def test_every_copy_long_failed_attempts_no_read():
    state = RecordingState([], current='https://slac/g')
    read = _reader({})

    with pytest.raises(CatalogUrlsUnavailable):
        read_with_failover(GAIA, state, read)
    assert read.seen == []


def test_a_deterministic_error_on_a_fallback_is_a_copy_mismatch():
    # Covers AE5 (fallback half).
    state = RecordingState(GAIA['hats_urls'])
    read = _reader(
        {
            'https://slac/g': TRANSIENT,
            'https://uw/g': ValueError('gaia: requested columns not found'),
        }
    )

    with pytest.raises(CatalogCopyMismatch):
        read_with_failover(GAIA, state, read)
    assert state.calls == [
        ('failure', 'https://slac/g', 'retries_exhausted'),
        ('mismatch', 'https://uw/g'),
    ]


def test_a_deterministic_error_on_the_current_copy_fails_loud():
    # Covers AE5 (current half).
    state = RecordingState(GAIA['hats_urls'])
    read = _reader({'https://slac/g': ValueError('gaia: requested columns not found')})

    with pytest.raises(ValueError, match='requested columns'):
        read_with_failover(GAIA, state, read)
    assert state.calls == []


def test_no_overlap_from_a_fallback_records_nothing():
    # lsdb raises "Catalogs do not overlap" from a cached catalog's structure
    # without contacting the host, so it proves nothing about the copy's health.
    state = RecordingState(GAIA['hats_urls'])
    read = _reader(
        {
            'https://slac/g': TRANSIENT,
            'https://uw/g': RuntimeError('Catalogs do not overlap'),
        }
    )

    with pytest.raises(RuntimeError, match='do not overlap'):
        read_with_failover(GAIA, state, read)
    assert state.calls == [('failure', 'https://slac/g', 'retries_exhausted')]


def test_no_overlap_from_a_failing_current_copy_does_not_end_its_failure_period():
    state = RecordingState(['https://uw/g', 'https://slac/g'], current='https://slac/g')
    read = _reader(
        {
            'https://uw/g': TRANSIENT,
            'https://slac/g': RuntimeError('Catalogs do not overlap'),
        }
    )

    with pytest.raises(RuntimeError, match='do not overlap'):
        read_with_failover(GAIA, state, read)
    assert ('success', 'https://slac/g') not in state.calls


def test_a_copy_made_current_mid_read_is_still_a_mismatch():
    # The current copy is decided when the reads start: another worker (or the
    # probe) switching to the fallback while this batch reads it must not turn
    # the fallback's deterministic error into a whole-batch failure.
    state = RecordingState(GAIA['hats_urls'])

    def read(cfg):
        if cfg['hats_url'] == 'https://slac/g':
            raise TRANSIENT
        state.current = 'https://uw/g'
        raise ValueError('gaia: requested columns not found')

    with pytest.raises(CatalogCopyMismatch):
        read_with_failover(GAIA, state, read)


@pytest.mark.parametrize(
    'exc',
    [
        type('FSTimeoutError', (Exception,), {})(),
        type('ClientConnectorError', (OSError,), {})('Cannot connect to host uw:443'),
    ],
)
def test_a_stalled_or_refused_connection_fails_over(exc):
    state = RecordingState(GAIA['hats_urls'])
    read = _reader({'https://slac/g': exc, 'https://uw/g': 'rows'})

    result, served = read_with_failover(GAIA, state, read)

    assert result == 'rows'
    assert served['hats_url'] == 'https://uw/g'
    assert state.calls[0] == ('failure', 'https://slac/g', 'retries_exhausted')


@pytest.fixture
def _clean_catalog_caches():
    catalog_mod._catalog_cache.clear()
    catalog_mod._skymap_moc_cache.clear()
    yield
    catalog_mod._catalog_cache.clear()
    catalog_mod._skymap_moc_cache.clear()


def test_each_copy_of_a_catalog_is_cached_separately(_clean_catalog_caches):
    cfg = {
        'name': 'gaia',
        'source_id_column': 'source_id',
        'ra_column': 'ra',
        'dec_column': 'dec',
        'payload_columns': [],
    }
    opened = {}

    def fake_open(catalog_config, columns):
        catalog = mock.MagicMock(columns=['source_id', 'ra', 'dec'])
        opened.setdefault(catalog_config['hats_url'], []).append(catalog)
        return catalog

    with mock.patch.object(catalog_mod, '_open_catalog', side_effect=fake_open):
        first = catalog_mod.get_catalog({**cfg, 'hats_url': 'https://slac/g'})
        second = catalog_mod.get_catalog({**cfg, 'hats_url': 'https://uw/g'})
        again = catalog_mod.get_catalog({**cfg, 'hats_url': 'https://slac/g'})

    assert first is not second
    assert again is first


def _fail_while_flag_exists(df, flag_path):
    """Fail like a dropped range read while the flag file exists (shipped by value)."""
    import os

    if len(df) and os.path.exists(flag_path):
        raise TypeError("'ServerDisconnectedError' object is not subscriptable")
    return df


@override_settings(CROSSMATCH_READ_RETRIES=2, CROSSMATCH_READ_RETRY_BACKOFF_SECONDS=0)
def test_a_fallback_read_on_dask_does_not_replay_the_failed_copys_error(tmp_path):
    # The first copy's reads fail on a real Dask cluster and leave erred futures.
    # The fallback copy builds a different graph and must return its own data.
    import lsdb
    import numpy as np
    import pandas as pd
    from distributed import Client, LocalCluster

    rng = np.random.default_rng(1)
    df = pd.DataFrame(
        {'ra': rng.uniform(0, 360, 300), 'dec': rng.uniform(-60, 60, 300)}
    )
    copies = {
        'https://slac/g': lsdb.from_dataframe(df, ra_column='ra', dec_column='dec'),
        'https://uw/g': lsdb.from_dataframe(
            df.copy(), ra_column='ra', dec_column='dec'
        ),
    }
    flags = {
        'https://slac/g': tmp_path / 'slac_down',
        'https://uw/g': tmp_path / 'uw_down',
    }
    flags['https://slac/g'].touch()
    state = RecordingState(GAIA['hats_urls'])

    def read(cfg):
        url = cfg['hats_url']
        catalog = copies[url]
        return catalog_mod._read_with_retry(
            lambda: catalog.map_partitions(
                _fail_while_flag_exists, str(flags[url]), meta=catalog.head(0)
            ).compute(),
            cfg['name'],
        )

    with LocalCluster(
        n_workers=1, threads_per_worker=1, processes=False, dashboard_address=None
    ) as cluster, Client(cluster), mock.patch('matching.catalog.time.sleep'):
        result, served = read_with_failover(GAIA, state, read)

    assert served['hats_url'] == 'https://uw/g'
    assert len(result) == len(df)
    assert state.calls[0][:2] == ('failure', 'https://slac/g')


@pytest.mark.django_db
def test_a_failure_recorded_during_the_read_is_not_cleared_by_its_success():
    state = DatabaseUrlState()
    state.attempt_order(GAIA)

    def read(cfg):
        DatabaseUrlState().record_failure(GAIA, cfg['hats_url'], 'retries_exhausted')
        return 'df'

    assert read_with_failover(GAIA, state, read)[0] == 'df'
    assert state.failing_urls(GAIA) == ['https://slac/g']
