"""Shared health state of each catalog's URLs (copies).

The database state store decides which copy a batch reads first, starts and
ends a copy's outage clock, marks a copy long-failed past the threshold, and
switches the current copy without ever failing back to a working one. These
tests drive it through its public methods against the test database.
"""

import threading
from datetime import timedelta

import pytest
from django.db import connection
from django.test import override_settings
from django.utils import timezone

from core.models import CatalogUrlHealth
from matching.url_state import DatabaseUrlState, InMemoryUrlState

GAIA = {
    "name": "gaia",
    "hats_url": "https://slac/g",
    "hats_urls": ["https://slac/g", "https://uw/g"],
}
THREE = {"name": "trio", "hats_url": "a", "hats_urls": ["a", "b", "c"]}


class Clock:
    """A settable clock for the state store's ``now``."""

    def __init__(self):
        self.now = timezone.now()

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        self.now += timedelta(**kwargs)


def _row(cfg, url):
    return CatalogUrlHealth.objects.get(catalog=cfg["name"], url=url)


def _current(cfg):
    return CatalogUrlHealth.objects.get(catalog=cfg["name"], is_current=True).url


pytestmark = pytest.mark.django_db


def test_first_use_seeds_every_url_with_the_first_listed_current():
    state = DatabaseUrlState()
    assert state.attempt_order(GAIA) == ["https://slac/g", "https://uw/g"]
    rows = CatalogUrlHealth.objects.filter(catalog="gaia").order_by("url")
    assert {r.url for r in rows} == {"https://slac/g", "https://uw/g"}
    assert _current(GAIA) == "https://slac/g"
    assert _row(GAIA, "https://slac/g").became_current_at is None


def test_a_failing_current_url_goes_last_and_long_failed_urls_are_left_out():
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(THREE)
    state.record_failure(THREE, "a", "retries_exhausted")
    assert state.attempt_order(THREE) == ["b", "c", "a"]

    CatalogUrlHealth.objects.filter(catalog="trio", url="b").update(
        long_failed=True, failing_since=clock.now
    )
    assert state.attempt_order(THREE) == ["c", "a"]


def test_a_failing_fallback_keeps_its_list_position():
    state = DatabaseUrlState()
    state.attempt_order(THREE)
    state.record_failure(THREE, "b", "retries_exhausted")
    assert state.attempt_order(THREE) == ["a", "b", "c"]


def test_a_read_success_on_a_fallback_switches_and_stamps_the_switch():
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(GAIA)
    state.record_failure(GAIA, "https://slac/g", "retries_exhausted")
    state.record_read_success(GAIA, "https://uw/g", state.now())

    assert _current(GAIA) == "https://uw/g"
    assert _row(GAIA, "https://uw/g").became_current_at == clock.now
    assert _row(GAIA, "https://slac/g").failing_since is not None


def test_a_read_success_on_the_current_url_only_ends_its_failure_period():
    state = DatabaseUrlState()
    state.attempt_order(GAIA)
    state.record_failure(GAIA, "https://slac/g", "time_limit")
    state.record_read_success(GAIA, "https://slac/g", state.now())

    row = _row(GAIA, "https://slac/g")
    assert row.is_current and row.failing_since is None
    assert row.became_current_at is None


def test_no_fail_back_after_the_old_current_recovers():
    state = DatabaseUrlState()
    state.attempt_order(GAIA)
    state.record_failure(GAIA, "https://slac/g", "retries_exhausted")
    state.record_read_success(GAIA, "https://uw/g", state.now())
    state.record_probe_success(GAIA, "https://slac/g", state.now())

    assert _current(GAIA) == "https://uw/g"
    assert _row(GAIA, "https://slac/g").failing_since is None
    assert state.attempt_order(GAIA) == ["https://uw/g", "https://slac/g"]


def test_a_probe_success_switches_when_the_current_url_is_failing():
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(GAIA)
    state.record_failure(GAIA, "https://uw/g", "retries_exhausted")
    state.record_failure(GAIA, "https://slac/g", "retries_exhausted")
    state.record_probe_success(GAIA, "https://uw/g", state.now())

    assert _current(GAIA) == "https://uw/g"
    assert _row(GAIA, "https://uw/g").became_current_at == clock.now


def test_an_older_read_success_does_not_switch_back_to_a_copy_that_failed_since():
    # Issue #159: batch A starts on slac; batch B then finds slac failing and
    # switches to uw; A's read, begun before that failure, finishes last.
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(GAIA)
    a_started = state.now()
    clock.advance(seconds=30)
    state.record_failure(GAIA, "https://slac/g", "retries_exhausted")
    state.record_read_success(GAIA, "https://uw/g", state.now())
    clock.advance(seconds=30)
    state.record_read_success(GAIA, "https://slac/g", a_started)

    assert _current(GAIA) == "https://uw/g"
    assert _row(GAIA, "https://slac/g").failing_since is not None


def test_an_older_read_success_does_not_clear_a_repeat_failure():
    # slac was already failing when A started reading it, so B's repeat
    # failure leaves failing_since alone; only last_failure_at shows it.
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(GAIA)
    state.record_failure(GAIA, "https://slac/g", "retries_exhausted")
    clock.advance(seconds=30)
    a_started = state.now()
    clock.advance(seconds=30)
    state.record_failure(GAIA, "https://slac/g", "retries_exhausted")
    clock.advance(seconds=30)
    state.record_read_success(GAIA, "https://slac/g", a_started)

    assert _row(GAIA, "https://slac/g").failing_since is not None


def test_an_older_read_success_does_not_undo_a_newer_switch():
    # a is failing; A starts on b; meanwhile a probe of c switches the catalog
    # to c. A's success on b ends nothing (b never failed) and must not
    # switch away from c.
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(THREE)
    state.record_failure(THREE, "a", "retries_exhausted")
    clock.advance(seconds=30)
    a_started = state.now()
    clock.advance(seconds=30)
    state.record_probe_success(THREE, "c", state.now())
    clock.advance(seconds=30)
    state.record_read_success(THREE, "b", a_started)

    assert _current(THREE) == "c"


def test_an_older_probe_success_does_not_clear_a_newer_failure():
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(GAIA)
    state.record_failure(GAIA, "https://uw/g", "retries_exhausted")
    clock.advance(minutes=1)
    probe_started = state.now()
    clock.advance(seconds=30)
    state.record_failure(GAIA, "https://uw/g", "retries_exhausted")
    clock.advance(seconds=30)
    state.record_probe_success(GAIA, "https://uw/g", probe_started)

    assert _row(GAIA, "https://uw/g").failing_since is not None


def test_a_failure_report_that_reaches_the_lock_late_keeps_the_newer_stamp():
    # Worker A stamps its failure first but takes the row lock after worker B
    # has recorded a later one; last_failure_at must not move backwards, or a
    # read started between the two would clear B's failure.
    clock = Clock()
    early = DatabaseUrlState(now=clock)
    early.attempt_order(GAIA)
    a_stamp = clock.now
    clock.advance(seconds=30)
    read_started = clock.now
    clock.advance(seconds=30)
    early.record_failure(GAIA, "https://slac/g", "retries_exhausted")
    b_stamp = clock.now
    DatabaseUrlState(now=lambda: a_stamp).record_failure(
        GAIA, "https://slac/g", "retries_exhausted"
    )

    assert _row(GAIA, "https://slac/g").last_failure_at == b_stamp
    early.record_read_success(GAIA, "https://slac/g", read_started)
    assert _row(GAIA, "https://slac/g").failing_since is not None


def test_a_failure_stamps_last_failure_at_each_time():
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(GAIA)
    state.record_failure(GAIA, "https://uw/g", "retries_exhausted")
    first = clock.now
    clock.advance(minutes=5)
    state.record_failure(GAIA, "https://uw/g", "time_limit")

    row = _row(GAIA, "https://uw/g")
    assert row.failing_since == first
    assert row.last_failure_at == clock.now


@override_settings(CROSSMATCH_CATALOG_LONG_FAILED_SECONDS=24 * 3600)
def test_outage_clock_survives_a_restart_and_marks_long_failed_at_the_threshold():
    # Covers AE4: the clock started 20 hours ago and is kept by a fresh store.
    clock = Clock()
    DatabaseUrlState(now=clock).attempt_order(GAIA)
    DatabaseUrlState(now=clock).record_failure(
        GAIA, "https://uw/g", "retries_exhausted"
    )
    started = _row(GAIA, "https://uw/g").failing_since

    clock.advance(hours=20)
    DatabaseUrlState(now=clock).record_failure(
        GAIA, "https://uw/g", "retries_exhausted"
    )
    row = _row(GAIA, "https://uw/g")
    assert row.failing_since == started and not row.long_failed

    clock.advance(hours=4, seconds=1)
    DatabaseUrlState(now=clock).record_failure(GAIA, "https://uw/g", "time_limit")
    row = _row(GAIA, "https://uw/g")
    assert row.long_failed
    assert row.failing_since == started
    assert row.last_failure_reason == "time_limit"


def test_a_probe_success_clears_long_failed():
    state = DatabaseUrlState()
    state.attempt_order(GAIA)
    CatalogUrlHealth.objects.filter(catalog="gaia", url="https://uw/g").update(
        long_failed=True, failing_since=timezone.now()
    )
    state.record_probe_success(GAIA, "https://uw/g", state.now())
    row = _row(GAIA, "https://uw/g")
    assert not row.long_failed and row.failing_since is None


def test_a_copy_mismatch_is_stamped_without_starting_a_failure_period():
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(GAIA)
    state.record_copy_mismatch(GAIA, "https://uw/g")
    row = _row(GAIA, "https://uw/g")
    assert row.last_mismatch_at == clock.now
    assert row.failing_since is None


NARROWED = {**GAIA, "hats_url": "https://slac/g", "hats_urls": ["https://slac/g"]}


def test_a_removed_url_is_left_out_and_the_first_listed_becomes_current():
    state = DatabaseUrlState()
    state.attempt_order(GAIA)
    state.record_read_success(GAIA, "https://uw/g", state.now())

    assert state.attempt_order(NARROWED) == ["https://slac/g"]
    assert _current(NARROWED) == "https://slac/g"
    # Kept while a worker with the older URL list may still be running.
    assert CatalogUrlHealth.objects.filter(catalog="gaia", url="https://uw/g").exists()


def test_workers_with_different_url_lists_keep_each_others_rows():
    # A rolling change of a *_HATS_URL: an old worker (one URL) and a new one
    # (two URLs) reconcile the same catalog in turn.
    clock = Clock()
    new = DatabaseUrlState(now=clock)
    old = DatabaseUrlState(now=clock)
    new.attempt_order(GAIA)
    new.record_failure(GAIA, "https://uw/g", "retries_exhausted")

    old.attempt_order(NARROWED)
    assert new.attempt_order(GAIA) == ["https://slac/g", "https://uw/g"]
    assert _row(GAIA, "https://uw/g").failing_since is not None


def test_a_configured_row_missing_under_the_lock_is_recreated():
    state = DatabaseUrlState()
    state.attempt_order(GAIA)
    CatalogUrlHealth.objects.filter(catalog="gaia", url="https://uw/g").delete()
    assert state.attempt_order(GAIA) == ["https://slac/g", "https://uw/g"]


def test_an_unconfigured_row_untouched_for_a_day_is_pruned():
    clock = Clock()
    state = DatabaseUrlState(now=clock)
    state.attempt_order(GAIA)
    CatalogUrlHealth.objects.filter(catalog="gaia", url="https://uw/g").update(
        updated_at=clock.now - timedelta(days=1, minutes=1)
    )
    state.attempt_order(NARROWED)
    assert not CatalogUrlHealth.objects.filter(
        catalog="gaia", url="https://uw/g"
    ).exists()


def test_failing_urls_lists_every_url_in_a_failure_period():
    state = DatabaseUrlState()
    state.attempt_order(THREE)
    state.record_failure(THREE, "c", "retries_exhausted")
    CatalogUrlHealth.objects.filter(catalog="trio", url="a").update(
        long_failed=True, failing_since=timezone.now()
    )
    assert state.failing_urls(THREE) == ["a", "c"]


def test_a_config_without_a_url_list_uses_its_single_url():
    single = {"name": "solo", "hats_url": "x"}
    assert DatabaseUrlState().attempt_order(single) == ["x"]
    assert InMemoryUrlState().attempt_order(single) == ["x"]


def test_the_in_memory_state_writes_nothing():
    state = InMemoryUrlState()
    assert state.attempt_order(GAIA) == ["https://slac/g", "https://uw/g"]
    state.record_failure(GAIA, "https://slac/g", "retries_exhausted")
    state.record_read_success(GAIA, "https://uw/g", state.now())
    state.record_copy_mismatch(GAIA, "https://uw/g")
    assert not CatalogUrlHealth.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_simultaneous_first_uses_both_succeed_with_one_current_url():
    barrier = threading.Barrier(2)
    errors = []

    def first_use():
        try:
            barrier.wait()
            DatabaseUrlState().attempt_order(THREE)
        except Exception as exc:  # noqa: BLE001 -- collected for the assertion
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=first_use) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert CatalogUrlHealth.objects.filter(catalog="trio").count() == 3
    assert CatalogUrlHealth.objects.filter(catalog="trio", is_current=True).count() == 1
