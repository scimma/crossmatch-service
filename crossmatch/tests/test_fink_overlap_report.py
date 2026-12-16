"""The Fink overlap report: shares, eligibility, buckets and windowing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from core.models import AlertDelivery
from core.overlap import OverlapReport, fink_overlap
from tests.factories import AlertDeliveryFactory, AlertFactory

SINCE = datetime(2026, 12, 10, tzinfo=timezone.utc)
UNTIL = SINCE + timedelta(days=1)
INSIDE = SINCE + timedelta(hours=6)


def _object(*deliveries: tuple[str, int | None], event_time: datetime = INSIDE):
    """One alert with a delivery per ``(broker, detection_count)``."""
    alert = AlertFactory(event_time=event_time)
    for broker, count in deliveries:
        AlertDeliveryFactory(alert=alert, broker=broker, detection_count=count)
    return alert


def _report() -> OverlapReport:
    return fink_overlap(SINCE, UNTIL)


def _shares(report: OverlapReport) -> dict[str, tuple[int, int]]:
    """Every share as ``(objects, fink)`` keyed by name, for whole-report asserts."""
    shares = {'pooled': report.pooled, 'unknown': report.unknown_count}
    shares.update({f'only_{b}': s for b, s in report.only.items()})
    return {name: (s.objects, s.fink) for name, s in shares.items()}


EMPTY = {
    'pooled': (0, 0),
    'unknown': (0, 0),
    'only_antares': (0, 0),
    'only_lasair': (0, 0),
    'only_babamul': (0, 0),
}


@pytest.mark.django_db
def test_antares_and_fink_is_caught_in_pooled_and_only_antares():
    _object(('antares', 2), ('fink', 2))
    report = _report()
    assert _shares(report) == {**EMPTY, 'pooled': (1, 1), 'only_antares': (1, 1)}
    assert report.fink_only == 0


@pytest.mark.django_db
def test_antares_alone_is_missed_by_fink():
    _object(('antares', 2))
    report = _report()
    assert _shares(report) == {**EMPTY, 'pooled': (1, 0), 'only_antares': (1, 0)}
    assert report.only['antares'].fraction == 0.0


@pytest.mark.django_db
def test_two_reference_brokers_count_pooled_but_in_no_only_share():
    _object(('antares', 2), ('babamul', 2))
    assert _shares(_report()) == {**EMPTY, 'pooled': (1, 0)}


@pytest.mark.django_db
def test_lasair_alone_with_no_count_is_unknown_not_shared():
    _object(('lasair', None))
    assert _shares(_report()) == {**EMPTY, 'unknown': (1, 0)}


@pytest.mark.django_db
def test_fink_count_does_not_make_a_lasair_object_eligible():
    _object(('lasair', None), ('fink', 3))
    report = _report()
    assert _shares(report) == {**EMPTY, 'unknown': (1, 1)}
    assert report.unknown_count.fraction == 1.0
    assert report.fink_only == 0


@pytest.mark.django_db
def test_single_detection_objects_are_excluded():
    _object(('antares', 1), ('babamul', 1), ('fink', 1))
    _object(('lasair', None), ('antares', 1))
    report = _report()
    assert _shares(report) == EMPTY
    assert report.fink_only == 0


@pytest.mark.django_db
def test_largest_reference_count_decides_eligibility():
    _object(('lasair', None), ('babamul', 1), ('antares', 2))
    assert _shares(_report()) == {**EMPTY, 'pooled': (1, 0)}


@pytest.mark.django_db
def test_fink_alone_is_fink_only():
    _object(('fink', 2))
    _object(('fink', 2), ('pittgoogle', 4))
    report = _report()
    assert report.fink_only == 2
    assert _shares(report) == EMPTY


@pytest.mark.django_db
def test_pittgoogle_is_ignored_for_only_shares():
    _object(('antares', 2), ('pittgoogle', 2))
    assert _shares(_report()) == {**EMPTY, 'pooled': (1, 0), 'only_antares': (1, 0)}


@pytest.mark.django_db
def test_empty_window_is_all_zeros():
    report = _report()
    assert _shares(report) == EMPTY
    assert report.fink_only == 0
    assert report.pooled.fraction is None


@pytest.mark.django_db
def test_fink_delivery_after_the_window_still_counts():
    alert = _object(('lasair', 2), ('fink', 2))
    AlertDelivery.objects.filter(alert=alert, broker='fink').update(
        ingest_time=UNTIL + timedelta(days=2)
    )
    assert _shares(_report()) == {**EMPTY, 'pooled': (1, 1), 'only_lasair': (1, 1)}


@pytest.mark.django_db
def test_object_outside_the_window_is_excluded_whatever_its_delivery_time():
    alert = _object(('antares', 2), ('fink', 2), event_time=SINCE - timedelta(hours=1))
    AlertDelivery.objects.filter(alert=alert).update(ingest_time=INSIDE)
    _object(('babamul', 2), event_time=UNTIL)  # end is exclusive
    report = _report()
    assert _shares(report) == EMPTY
    assert report.fink_only == 0


@pytest.mark.django_db
def test_command_prints_the_table():
    _object(('antares', 2), ('fink', 2))
    _object(('antares', 3))
    _object(('fink', 2))
    out = StringIO()
    call_command(
        'fink_overlap_report',
        since=SINCE.isoformat(),
        until='2026-12-11T00:00:00',
        stdout=out,
    )
    text = out.getvalue()
    lines = text.splitlines()
    assert lines[0] == 'Fink overlap report'
    assert '2026-12-10T00:00:00+00:00 to 2026-12-11T00:00:00+00:00' in text
    assert any(
        line.split()[-3:] == ['2', '1', '50.0%']
        for line in lines
        if line.startswith('ANTARES, Lasair or Babamul')
    )
    assert any(
        line.split()[-3:] == ['0', '0', '-']
        for line in lines
        if line.startswith('only Babamul')
    )
    assert 'Objects only Fink delivered: 1' in lines


@pytest.mark.django_db
def test_command_rejects_an_inverted_window():
    with pytest.raises(CommandError):
        call_command(
            'fink_overlap_report',
            since='2026-12-11T00:00:00Z',
            until='2026-12-10T00:00:00Z',
            stdout=StringIO(),
        )
