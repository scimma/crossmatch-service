"""Shared alert ingest helper used by all broker consumers."""

from django.db import close_old_connections, connection
from django.db.models import Q

from core.models import Alert, AlertDelivery
from core.healpix import radec_to_ipix
from core.log import get_logger
from core.metrics import record_ingest_success

logger = get_logger(__name__)


def ingest_alert(canonical: dict, broker: str) -> bool:
    """Two-step atomic ingest gate (§5.3).

    Step 1: upsert the Alert row by lsst_diaObject_diaObjectId.
    Step 2: record delivery for this broker; if already recorded, skip.

    Alerts remain at status=INGESTED for the Celery Beat batch dispatcher
    to pick up. Returns True on first delivery, False if already delivered.

    canonical keys:
        lsst_diaObject_diaObjectId, ra_deg, dec_deg,
        lsst_diaSource_diaSourceId, event_time, event_time_basis, reliability,
        payload (event_time_basis may be absent, which stores NULL)
        template_instrument, mixed_instruments (optional; the template pair,
        both set or both absent)
        detection_count (optional; the broker's count of the object's
        detections, stored on the delivery and raised on re-delivery)

    Read-model columns are populated first-seen: ``reliability`` (the broker's
    real/bogus score, or None when absent) and ``healpix_ipix`` (derived from
    the coordinates) are written only when the Alert row is first created, via
    the ``get_or_create`` defaults. ``event_time`` and ``event_time_basis`` are
    first-seen the same way. Repeat deliveries of the same object leave all of
    them unchanged.

    The template pair (``template_instrument`` / ``mixed_instruments``) is the
    one read-model value a later delivery may fill: the first delivery carrying
    the pair sets it, and any later delivery that carries one fills it only
    while both are still NULL. A held pair is never overwritten.
    """
    # The broker consumers call this from long-lived management-command loops
    # with no request/response cycle, so Django never fires the signals that
    # normally recycle DB connections. Recycle per work unit (as Django does per
    # request and Celery does per task): drop a stale/dead connection here so a
    # server-side disconnect can't wedge every later query with psycopg's
    # "the connection is closed" until the pod restarts. With CONN_HEALTH_CHECKS
    # and CONN_MAX_AGE set, a healthy connection is validated and reused rather
    # than reopened, keeping the ingest hot path cheap. Skip while a transaction
    # is open on the connection -- closing it mid-transaction would abort it; the
    # consumers call this outside any atomic block.
    if not connection.in_atomic_block:
        close_old_connections()
    alert_id = canonical['lsst_diaObject_diaObjectId']
    created_alert = False
    try:
        # Fast path for repeat deliveries (the common case under multi-broker
        # fan-in): the row already exists, so avoid building defaults and paying
        # the discarded HEALPix computation on the ingest hot path. get_or_create
        # below still handles the first-seen create race.
        alert_obj = Alert.objects.get(lsst_diaObject_diaObjectId=alert_id)
    except Alert.DoesNotExist:
        alert_obj, created_alert = Alert.objects.get_or_create(
            lsst_diaObject_diaObjectId=alert_id,
            defaults=dict(
                ra_deg=canonical['ra_deg'],
                dec_deg=canonical['dec_deg'],
                lsst_diaSource_diaSourceId=canonical.get('lsst_diaSource_diaSourceId'),
                event_time=canonical['event_time'],
                event_time_basis=canonical.get('event_time_basis'),
                reliability=canonical.get('reliability'),
                template_instrument=canonical.get('template_instrument'),
                mixed_instruments=canonical.get('mixed_instruments'),
                healpix_ipix=radec_to_ipix(canonical['ra_deg'], canonical['dec_deg']),
                payload=canonical['payload'],
                status=Alert.Status.INGESTED,
            ),
        )
    if not created_alert:
        _fill_template_pair(alert_obj, canonical)
    detection_count = canonical.get('detection_count')
    delivery, created = AlertDelivery.objects.get_or_create(
        alert=alert_obj,
        broker=broker,
        defaults={'detection_count': detection_count},
    )
    if not created:
        # The conditional UPDATE is atomic, so concurrent consumers cannot
        # lower the stored count.
        if detection_count is not None and (
            delivery.detection_count is None
            or delivery.detection_count < detection_count
        ):
            AlertDelivery.objects.filter(pk=delivery.pk).filter(
                Q(detection_count__isnull=True) | Q(detection_count__lt=detection_count)
            ).update(detection_count=detection_count)
        logger.info(
            'alert already delivered by this broker, skipping',
            alert_id=alert_id,
            broker=broker,
        )
        record_ingest_success(broker, 'duplicate')
        return False
    logger.info(f'New alert ingested: {alert_obj}')
    record_ingest_success(broker, 'new')
    return True


def _fill_template_pair(alert_obj: Alert, canonical: dict) -> None:
    """Fill an existing alert's empty template pair from a later delivery.

    The conditional UPDATE writes both values only where both are still NULL,
    so concurrent deliveries cannot overwrite a held pair. It leaves the
    alert's status and queue time alone: an object already published keeps its
    published payload, and only later reads see the filled pair.

    Args:
        alert_obj: The existing Alert row for this delivery's object.
        canonical: The delivery's canonical dict.
    """
    instrument = canonical.get('template_instrument')
    mixed = canonical.get('mixed_instruments')
    if instrument is None or mixed is None:
        return
    if (
        alert_obj.template_instrument is not None
        or alert_obj.mixed_instruments is not None
    ):
        return
    Alert.objects.filter(
        pk=alert_obj.pk,
        template_instrument__isnull=True,
        mixed_instruments__isnull=True,
    ).update(template_instrument=instrument, mixed_instruments=mixed)
