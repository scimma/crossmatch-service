"""Fink livestream Kafka alert consumer.

The consumer reads one Fink topic (``FINK_TOPIC``) over plain Kafka; Fink
authenticates a consumer by its group id, which is the Fink login, so there is
no SASL. Each message is one schemaless Avro record with its writer schema in
the message key (see ``brokers.fink.decode``). The service applies its own
reliability cut (``MIN_DIASOURCE_RELIABILITY``).

Delivery is at-least-once: a message's offset is stored only once it reaches
a final outcome, so a transient database error retries the message in place
and nothing is skipped. Configuration problems (missing settings, a group or
topic the login may not use) exit non-zero so the pod restarts visibly instead
of idling.

The consumer also reports what it receives and how far behind it is: bytes
received, and per assigned partition the high watermark minus the consumed
position, refreshed about once a minute.
"""

import time

from confluent_kafka import Consumer, KafkaError, TopicPartition
from django.conf import settings
from django.db import InterfaceError, OperationalError

from brokers import ingest_alert
from brokers.fink.decode import FinkDecodeError, decode_message
from brokers.normalize import normalize_fink, passes_reliability_cut
from core.log import get_logger
from core.metrics import FINK_BYTES, FINK_CONSUMER_LAG, FINK_MESSAGES

logger = get_logger(__name__)

BROKER_NAME = 'fink'
_BACKOFF_INITIAL = 1  # seconds
_BACKOFF_MAX = 60  # seconds
_POLL_TIMEOUT = 20  # seconds
_LAG_INTERVAL = 60  # seconds between lag refreshes
_WATERMARK_TIMEOUT = 10  # seconds per partition watermark query

# Errors a rebuild cannot fix: the login or its grants are wrong.
_EXIT_CODES = frozenset(
    {
        KafkaError._AUTHENTICATION,
        KafkaError.TOPIC_AUTHORIZATION_FAILED,
        KafkaError.GROUP_AUTHORIZATION_FAILED,
    }
)

# Partitions whose lag is currently exported, so a partition that leaves the
# assignment stops reporting a stale value.
_lag_partitions: set[str] = set()


class _Rebuild(Exception):
    """The consumer must be closed and built again after a backoff."""


def _exit(reason: str, **fields) -> None:
    logger.error(reason, **fields)
    raise SystemExit(1)


def _check_error(err: KafkaError) -> None:
    """Exit on configuration errors, rebuild on fatal ones, else log and go on.

    Args:
        err: The error from a message or the error callback.

    Raises:
        SystemExit: For an error a rebuild cannot fix.
        _Rebuild: For a fatal error or all brokers down.
    """
    code = err.code()
    if code in _EXIT_CODES:
        _exit(
            'Fink rejected the consumer configuration',
            error=err.str(),
            code=err.name(),
        )
    if err.fatal() or code == KafkaError._ALL_BROKERS_DOWN:
        raise _Rebuild(err.str())
    if code != KafkaError._PARTITION_EOF:
        logger.warning('Fink Kafka error', error=err.str(), code=err.name())


def _keep_alive(kafka) -> None:
    """Poll once while partitions are paused, so the group keeps this member.

    A partition assigned by a rebalance during the pause is not paused yet, so
    a message from it is rewound to be read again later, and that partition is
    paused too.

    Args:
        kafka: The consumer whose partitions are paused.
    """
    message = kafka.poll(0)
    if message is None:
        return
    if message.error():
        _check_error(message.error())
        return
    kafka.seek(TopicPartition(message.topic(), message.partition(), message.offset()))
    kafka.pause(kafka.assignment())


def _ingest_with_retry(canonical: dict, kafka) -> bool:
    """Ingest, retrying transient database errors in place until it succeeds.

    While it retries, the assigned partitions are paused and the consumer keeps
    polling. Without the polls, an outage longer than max.poll.interval.ms
    would evict the consumer, and a partition with no committed offset would
    rejoin at the latest offset and skip the alerts that arrived meanwhile.

    Args:
        canonical: The normalized alert.
        kafka: The consumer the alert came from.

    Returns:
        True for a new delivery, False for a repeat.
    """
    backoff = _BACKOFF_INITIAL
    paused = False
    try:
        while True:
            try:
                return ingest_alert(canonical, broker=BROKER_NAME)
            except (OperationalError, InterfaceError) as err:
                logger.warning(
                    'Database unavailable, retrying Fink alert', error=str(err)
                )
                if not paused:
                    kafka.pause(kafka.assignment())
                    paused = True
                time.sleep(backoff)
                _keep_alive(kafka)
                backoff = min(backoff * 2, _BACKOFF_MAX)
    finally:
        if paused:
            kafka.resume(kafka.assignment())


def _handle(message, kafka) -> str:
    """Process one message and return its final outcome.

    Args:
        message: The Kafka message.
        kafka: The consumer it came from.

    Returns:
        One of ingested, duplicate, below_cut, no_object or undecodable.
    """
    try:
        record = decode_message(message.key(), message.value())
    except FinkDecodeError as err:
        logger.warning(
            'Skipping undecodable Fink message',
            topic=message.topic(),
            partition=message.partition(),
            offset=message.offset(),
            error=str(err),
        )
        return 'undecodable'
    canonical = normalize_fink(record)
    if canonical is None:
        logger.info('Skipping Fink alert without diaObjectId or position')
        return 'no_object'
    if not passes_reliability_cut(
        canonical['reliability'], settings.MIN_DIASOURCE_RELIABILITY
    ):
        return 'below_cut'
    return 'ingested' if _ingest_with_retry(canonical, kafka) else 'duplicate'


def _message_size(message) -> int:
    """Bytes received for one message: its key plus its value."""
    return len(message.key() or b'') + len(message.value() or b'')


def _refresh_lag(kafka) -> None:
    """Export, per assigned partition, the high watermark minus the position.

    A partition with no consumed position yet has no known lag and is not
    reported. A partition no longer assigned stops being reported. A failed
    query is logged and leaves the last values in place; it never stops the
    consumer.

    Args:
        kafka: The consumer whose assignment is measured.
    """
    try:
        lags = {}
        for tp in kafka.position(kafka.assignment()):
            if tp.offset < 0:
                continue
            _, high = kafka.get_watermark_offsets(
                TopicPartition(tp.topic, tp.partition),
                timeout=_WATERMARK_TIMEOUT,
                cached=False,
            )
            if high < 0:
                continue
            lags[str(tp.partition)] = max(high - tp.offset, 0)
    except Exception as err:
        logger.warning('Could not refresh Fink consumer lag', error=str(err))
        return
    for partition in _lag_partitions - lags.keys():
        FINK_CONSUMER_LAG.remove(partition)
    for partition, lag in lags.items():
        FINK_CONSUMER_LAG.labels(partition=partition).set(lag)
    _lag_partitions.clear()
    _lag_partitions.update(lags)


def _consumer_config(errors: list) -> dict:
    return {
        'bootstrap.servers': settings.FINK_KAFKA_SERVER,
        'group.id': settings.FINK_GROUP_ID,
        'client.id': 'scimma-crossmatch',
        'auto.offset.reset': 'latest',
        'enable.auto.commit': True,
        'enable.auto.offset.store': False,
        'max.partition.fetch.bytes': settings.FINK_MAX_PARTITION_FETCH_BYTES,
        'error_cb': errors.append,
    }


def consume_alerts() -> None:
    """Consume Fink's topic and ingest alerts that pass the reliability cut.

    Raises:
        SystemExit: With code 1 on missing configuration or a configuration
            error reported by Fink.
    """
    for name in ('FINK_KAFKA_SERVER', 'FINK_GROUP_ID', 'FINK_TOPIC'):
        if not getattr(settings, name):
            _exit('Fink consumer is not configured', missing=name)

    backoff = _BACKOFF_INITIAL
    while True:
        errors = []
        config = _consumer_config(errors)
        kafka = None
        try:
            logger.info(
                'Connecting to Fink Kafka broker...',
                server=settings.FINK_KAFKA_SERVER,
                username=settings.FINK_USERNAME,
                topic=settings.FINK_TOPIC,
                max_partition_fetch_bytes=settings.FINK_MAX_PARTITION_FETCH_BYTES,
            )
            kafka = Consumer(config)
            kafka.subscribe([settings.FINK_TOPIC])
            logger.info('Listening for Fink alerts...')
            next_lag_refresh = 0.0
            while True:
                message = kafka.poll(_POLL_TIMEOUT)
                while errors:
                    _check_error(errors.pop(0))
                now = time.monotonic()
                if now >= next_lag_refresh:
                    _refresh_lag(kafka)
                    next_lag_refresh = now + _LAG_INTERVAL
                if message is None:
                    backoff = _BACKOFF_INITIAL
                    continue
                if message.error():
                    _check_error(message.error())
                    continue
                backoff = _BACKOFF_INITIAL
                FINK_BYTES.inc(_message_size(message))
                try:
                    outcome = _handle(message, kafka)
                except _Rebuild:
                    # Raised while a database retry kept the consumer alive:
                    # the message was never ingested, so leave its offset
                    # unstored and let the rebuild read it again.
                    raise
                except Exception as err:
                    logger.error(
                        'Error ingesting Fink alert',
                        topic=message.topic(),
                        partition=message.partition(),
                        offset=message.offset(),
                        error=str(err),
                    )
                    outcome = 'error'
                FINK_MESSAGES.labels(outcome=outcome).inc()
                kafka.store_offsets(message=message)
        except Exception as err:
            logger.error('Fink consumer error, reconnecting', error=str(err))
            if kafka is not None:
                try:
                    kafka.close()
                except Exception:
                    pass
            time.sleep(backoff)
            backoff = min(backoff * 2, _BACKOFF_MAX)
