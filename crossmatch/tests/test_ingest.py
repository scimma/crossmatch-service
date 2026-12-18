"""R8 / AE3: ingest_alert is idempotent per broker — a repeat delivery from the
same broker creates no duplicate, while a second broker records its own delivery."""

import pytest
from django.db import connection
from django.utils import timezone

from brokers import ingest_alert
from core.models import Alert, AlertDelivery


def _canonical(dia_id=9_100_000_001):
    return {
        "lsst_diaObject_diaObjectId": dia_id,
        "ra_deg": 180.0,
        "dec_deg": -30.0,
        "lsst_diaSource_diaSourceId": dia_id + 1,
        "event_time": timezone.now(),
        "payload": {"x": 1},
    }


@pytest.mark.django_db
def test_new_alert_created():
    assert ingest_alert(_canonical(), "antares") is True
    assert Alert.objects.count() == 1
    assert AlertDelivery.objects.count() == 1


@pytest.mark.django_db
def test_duplicate_same_broker_no_duplicate():
    # Covers AE3.
    canonical = _canonical()
    assert ingest_alert(canonical, "antares") is True
    assert ingest_alert(canonical, "antares") is False
    assert Alert.objects.count() == 1
    assert AlertDelivery.objects.filter(broker="antares").count() == 1


@pytest.mark.django_db
def test_second_broker_records_its_own_delivery():
    canonical = _canonical()
    assert ingest_alert(canonical, "antares") is True
    assert ingest_alert(canonical, "lasair") is True
    assert Alert.objects.count() == 1
    assert AlertDelivery.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_ingest_recovers_from_severed_connection():
    """Regression: the broker consumers run as long-lived management-command
    loops with no request/response cycle, so Django never fires the
    request_started/request_finished signals that recycle DB connections. Once
    Postgres severed the cached connection, every later ORM query raised
    psycopg's "the connection is closed" until the pod restarted -- all three
    consumers (lasair, antares, pittgoogle) went dead on the shared ingest path.

    ingest_alert now recycles the connection per work unit, so a severed
    connection is dropped and reopened instead of reused. Sever the socket behind
    Django's back (Django still believes the cached connection is alive), then
    assert the next ingest succeeds. transaction=True runs the test outside a
    wrapping atomic block, matching the consumers' autocommit context so the
    recycle is not skipped by the in_atomic_block guard.
    """
    connection.ensure_connection()
    connection.connection.close()
    assert ingest_alert(_canonical(dia_id=9_100_000_777), "antares") is True
    assert Alert.objects.filter(lsst_diaObject_diaObjectId=9_100_000_777).exists()


# --- Template instrument pair --------------------------------------------------
#
# The template pair is the one read-model value a later delivery may fill: the
# first delivery carrying a pair sets it, and a later one fills it only while
# the object still has neither. A held pair is never overwritten.

LSSTCAM = {"template_instrument": "LSSTCam", "mixed_instruments": False}
DECAM = {"template_instrument": "DECam", "mixed_instruments": False}


def _with(pair, dia_id=9_100_000_001):
    return {**_canonical(dia_id), **pair}


def _stored_pair(dia_id=9_100_000_001):
    return tuple(
        Alert.objects.filter(lsst_diaObject_diaObjectId=dia_id)
        .values_list("template_instrument", "mixed_instruments")
        .get()
    )


@pytest.mark.django_db
def test_first_delivery_stores_the_template_pair():
    ingest_alert(_with(LSSTCAM), "antares")

    assert _stored_pair() == ("LSSTCam", False)


@pytest.mark.django_db
def test_first_delivery_without_a_pair_stores_nulls():
    ingest_alert(_canonical(), "lasair")

    assert _stored_pair() == (None, None)


@pytest.mark.django_db
def test_later_broker_fills_an_empty_pair():
    ingest_alert(_canonical(), "lasair")
    ingest_alert(_with(DECAM), "antares")

    assert _stored_pair() == ("DECam", False)


@pytest.mark.django_db
def test_later_broker_never_overwrites_a_held_pair():
    ingest_alert(_with(LSSTCAM), "antares")
    ingest_alert(_with(DECAM), "fink")

    assert _stored_pair() == ("LSSTCam", False)


@pytest.mark.django_db
def test_same_broker_repeat_fills_an_empty_pair_without_a_new_delivery():
    ingest_alert(_canonical(), "antares")
    assert ingest_alert(_with(LSSTCAM), "antares") is False

    assert _stored_pair() == ("LSSTCam", False)
    assert AlertDelivery.objects.filter(broker="antares").count() == 1


@pytest.mark.django_db
def test_fill_leaves_status_and_queue_time_unchanged():
    ingest_alert(_canonical(), "lasair")
    queued = timezone.now()
    Alert.objects.update(status=Alert.Status.QUEUED, queued_at=queued)

    ingest_alert(_with(DECAM), "antares")

    alert = Alert.objects.get()
    assert (alert.status, alert.queued_at) == (Alert.Status.QUEUED, queued)
    assert _stored_pair() == ("DECam", False)


@pytest.mark.django_db
def test_delivery_that_loses_the_create_race_still_fills_the_pair():
    from unittest import mock

    # A pairless delivery created the row between this delivery's fast-path
    # read and its create, so get_or_create returns the existing row.
    ingest_alert(_canonical(), "lasair")
    with mock.patch.object(Alert.objects, "get", side_effect=Alert.DoesNotExist):
        assert ingest_alert(_with(DECAM), "antares") is True

    assert _stored_pair() == ("DECam", False)


@pytest.mark.django_db
def test_concurrent_delivery_with_a_stale_row_never_overwrites_the_pair():
    from unittest import mock

    # Another consumer stored a pair after this delivery read the row, so the
    # instance it holds still shows both values empty.
    ingest_alert(_canonical(), "lasair")
    stale = Alert.objects.get()
    Alert.objects.update(template_instrument="LSSTCam", mixed_instruments=False)
    with mock.patch.object(Alert.objects, "get", return_value=stale):
        ingest_alert(_with(DECAM), "antares")

    assert _stored_pair() == ("LSSTCam", False)
