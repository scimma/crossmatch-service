"""Report how much of the other brokers' objects Fink also delivered.

Read-only. Run after a night, once Fink's later deliveries have landed; the
default window is the 24 hours ending one day before now. See
``core/overlap.py`` for how objects are selected and counted.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone as dt_timezone

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.overlap import MIN_DETECTIONS, OverlapReport, Share, fink_overlap

_LABELS = {'antares': 'ANTARES', 'lasair': 'Lasair', 'babamul': 'Babamul'}


def _parse_when(raw: str) -> datetime:
    """Parse an ISO 8601 datetime; a value without an offset is taken as UTC.

    Args:
        raw: The command-line value.

    Returns:
        A timezone-aware datetime.

    Raises:
        CommandError: The value is not an ISO 8601 datetime.
    """
    try:
        parsed = parse_datetime(raw)
    except ValueError:
        parsed = None
    if parsed is None:
        raise CommandError(f'not an ISO 8601 datetime: {raw!r}')
    if timezone.is_naive(parsed):
        parsed = parsed.replace(tzinfo=dt_timezone.utc)
    return parsed


def _row(label: str, share: Share) -> str:
    """One table row: label, objects, Fink also delivered, share."""
    fraction = share.fraction
    shown = '-' if fraction is None else f'{fraction:.1%}'
    return f'{label:<34} {share.objects:>9} {share.fink:>11} {shown:>8}'


def render(report: OverlapReport) -> str:
    """Render the report as a plain-text table.

    Args:
        report: The measured overlap.

    Returns:
        The table, newline-terminated.
    """
    utc = dt_timezone.utc
    lines = [
        'Fink overlap report',
        f'Objects by event time: {report.since.astimezone(utc).isoformat()} '
        f'to {report.until.astimezone(utc).isoformat()} (end exclusive)',
        f'Shares count objects with at least {MIN_DETECTIONS} detections, '
        'by ANTARES, Lasair and Babamul counts only.',
        '',
        f'{"Objects delivered by":<34} {"objects":>9} {"Fink also":>11} '
        f'{"share":>8}',
        _row('ANTARES, Lasair or Babamul', report.pooled),
    ]
    for broker, share in report.only.items():
        lines.append(_row(f'only {_LABELS.get(broker, broker)}', share))
    lines.append(_row('unknown detection count (any)', report.unknown_count))
    lines.append('')
    lines.append(f'Objects only Fink delivered: {report.fink_only}')
    return '\n'.join(lines) + '\n'


class Command(BaseCommand):
    help = (
        'Read-only: report what share of the objects ANTARES, Lasair and '
        'Babamul delivered Fink also delivered, over an event-time window'
    )

    def add_arguments(self, parser: CommandParser) -> None:
        """Declare ``--since`` and ``--until``."""
        parser.add_argument(
            '--since',
            help='Window start, ISO 8601 (UTC if no offset). Default: --until '
            'minus 24 hours',
        )
        parser.add_argument(
            '--until',
            help='Window end (exclusive), ISO 8601 (UTC if no offset). Default: '
            'one day before now',
        )

    def handle(self, *args: object, **options: object) -> None:
        """Measure the overlap over the window and print the table."""
        until = (
            _parse_when(str(options['until']))
            if options.get('until')
            else timezone.now() - timedelta(days=1)
        )
        since = (
            _parse_when(str(options['since']))
            if options.get('since')
            else until - timedelta(hours=24)
        )
        if since >= until:
            raise CommandError('--since must be earlier than --until')
        self.stdout.write(render(fink_overlap(since, until)), ending='')
