"""How much of the other brokers' objects Fink also delivered, over a window.

Objects are selected by ``Alert.event_time`` in ``[since, until)``, as
``/api/summary`` selects them, and every delivery of a selected object counts
whenever it arrived: Fink usually delivers later than the first-detection
brokers, so filtering deliveries by their own time would undercount it.

An object is eligible for the shares when the largest detection count among
its ANTARES, Lasair and Babamul deliveries is at least two. Fink's own count
never decides eligibility: Fink's topic passes only objects already detected
twice, so letting it count would pull exactly the objects Fink caught into
the denominator. Objects with no known count from those three brokers (Lasair
supplies none; deliveries recorded before counts existed carry none either)
form their own bucket, with the Fink-delivered fraction shown without the
two-detection rule. Pitt-Google deliveries are ignored throughout.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from django.db import connection

from core.models import Alert, AlertDelivery

FINK = 'fink'
# The brokers Fink's backup value is measured against, in reporting order.
REFERENCE_BROKERS: tuple[str, ...] = ('antares', 'lasair', 'babamul')
MIN_DETECTIONS = 2


@dataclass
class Share:
    """A set of objects and how many of them Fink also delivered."""

    objects: int = 0
    fink: int = 0

    @property
    def fraction(self) -> float | None:
        """The Fink-delivered fraction, or None for an empty set."""
        return self.fink / self.objects if self.objects else None

    def add(self, count: int, fink: bool) -> None:
        """Add ``count`` objects, all delivered by Fink or all not."""
        self.objects += count
        if fink:
            self.fink += count


@dataclass
class OverlapReport:
    """The overlap of Fink with the reference brokers over one window.

    Attributes:
        since: Window start (inclusive), on ``Alert.event_time``.
        until: Window end (exclusive).
        pooled: Eligible objects delivered by at least one reference broker.
        only: Per reference broker, eligible objects delivered by that broker
            and by neither of the other two reference brokers.
        unknown_count: Objects delivered by at least one reference broker
            whose reference-broker detection counts are all unknown.
        fink_only: Objects delivered by Fink and by no reference broker.
    """

    since: datetime
    until: datetime
    pooled: Share = field(default_factory=Share)
    only: dict[str, Share] = field(
        default_factory=lambda: {broker: Share() for broker in REFERENCE_BROKERS}
    )
    unknown_count: Share = field(default_factory=Share)
    fink_only: int = 0


def fink_overlap(since: datetime, until: datetime) -> OverlapReport:
    """Measure Fink's overlap with ANTARES, Lasair and Babamul over a window.

    Read-only: one aggregate ``SELECT`` over the window's objects.

    Args:
        since: Window start on ``Alert.event_time`` (inclusive, timezone-aware).
        until: Window end on ``Alert.event_time`` (exclusive, timezone-aware).

    Returns:
        The report; every count is zero for a window with no objects.
    """
    alerts = Alert._meta.db_table
    oid = Alert._meta.get_field('lsst_diaObject_diaObjectId').column
    deliveries = AlertDelivery._meta.db_table
    delivery_oid = AlertDelivery._meta.get_field('alert').column
    flags = ',\n'.join(
        f'bool_or(d.broker = %s) AS b{i}' for i in range(len(REFERENCE_BROKERS))
    )
    flag_names = ', '.join(f'o.b{i}' for i in range(len(REFERENCE_BROKERS)))
    group_by = ', '.join(str(i) for i in range(1, len(REFERENCE_BROKERS) + 3))
    sql = f'''
        WITH o AS (
            SELECT {flags},
                   bool_or(d.broker = %s) AS fink,
                   max(d.detection_count)
                       FILTER (WHERE d.broker = ANY(%s)) AS detections
            FROM {alerts} a
            JOIN {deliveries} d ON d.{delivery_oid} = a.{oid}
            WHERE a.event_time >= %s AND a.event_time < %s
            GROUP BY a.{oid}
        )
        SELECT {flag_names}, o.fink,
               CASE WHEN o.detections IS NULL THEN 'unknown'
                    WHEN o.detections >= %s THEN 'eligible'
                    ELSE 'few' END,
               count(*)
        FROM o
        GROUP BY {group_by}
    '''
    params = [
        *REFERENCE_BROKERS,
        FINK,
        list(REFERENCE_BROKERS),
        since,
        until,
        MIN_DETECTIONS,
    ]
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        rows = cursor.fetchall()

    report = OverlapReport(since=since, until=until)
    n = len(REFERENCE_BROKERS)
    for row in rows:
        delivered = [b for b, hit in zip(REFERENCE_BROKERS, row[:n]) if hit]
        fink = bool(row[n])
        bucket = row[n + 1]
        count = int(row[n + 2])
        if not delivered:
            if fink:
                report.fink_only += count
            continue
        if bucket == 'unknown':
            report.unknown_count.add(count, fink)
        elif bucket == 'eligible':
            report.pooled.add(count, fink)
            if len(delivered) == 1:
                report.only[delivered[0]].add(count, fink)
    return report
