"""Fink consumer loop: per-message outcomes, offsets, errors, backoff and lag.

A fake confluent-kafka Consumer feeds the real consume_alerts() loop with
(schema key, schemaless Avro value) pairs built the way Fink publishes them,
so the real decoder, normalizer and ingest path run with no Kafka broker or
network.
"""

from unittest import mock

import pytest
from confluent_kafka import OFFSET_INVALID, KafkaError, TopicPartition
from django.db import OperationalError
from django.test import override_settings
from structlog.testing import capture_logs

from brokers import ingest_alert
from brokers.fink import consumer
from brokers.normalize import normalize_lasair
from core.metrics import FINK_BYTES, FINK_CONSUMER_LAG, FINK_MESSAGES
from core.models import Alert, AlertDelivery
from tests.fink_avro import KEY, encode, fixture_record

TOPIC = 'fink_remove_unlikely_transients_lsst'
OBJECT_ID = 171198362438074455

SETTINGS = dict(
    FINK_KAFKA_SERVER='fink.example.org:24499',
    FINK_GROUP_ID='scimma-crossmatch-test',
    FINK_USERNAME='scimma',
    FINK_TOPIC=TOPIC,
    FINK_MAX_PARTITION_FETCH_BYTES=262144,
    MIN_DIASOURCE_RELIABILITY=0.6,
)


class _Stop(BaseException):
    """Ends the consumer's infinite loop; BaseException escapes its handlers."""


class _Message:
    _next_offset = 0

    def __init__(self, key=None, value=None, topic=TOPIC, error=None, partition=0):
        self._key = key
        self._value = value
        self._topic = topic
        self._error = error
        self._partition = partition
        _Message._next_offset += 1
        self._offset = _Message._next_offset

    def error(self):
        return self._error

    def key(self):
        return self._key

    def value(self):
        return self._value

    def topic(self):
        return self._topic

    def partition(self):
        return self._partition

    def offset(self):
        return self._offset


def _alert(**source):
    # The fixture's own reliability (0.589) is below the 0.6 cut.
    source.setdefault('reliability', 0.9)
    key, value = encode(fixture_record(**source))
    return _Message(key, value)


def _kafka_error(code, fatal=False):
    return _Message(error=KafkaError(code, fatal=fatal))


class _FakeConsumer:
    """Plays a shared script of poll() results, then stops the loop."""

    instances = []
    # partition -> (consumed position, high watermark)
    offsets = {0: (OFFSET_INVALID, -1)}

    def __init__(self, config, script):
        self.config = config
        self.script = script
        self.topics = None
        self.stored = []
        self.closed = False
        self.paused = False
        self.paused_polls = 0
        self.pause_calls = []
        self.resume_calls = []
        self.seeks = []
        self.during_pause = []
        self.watermark_calls = []
        _FakeConsumer.instances.append(self)

    def subscribe(self, topics):
        self.topics = topics

    def assignment(self):
        return [TopicPartition(TOPIC, p) for p in sorted(self.offsets)]

    def position(self, partitions):
        return [
            TopicPartition(tp.topic, tp.partition, self.offsets[tp.partition][0])
            for tp in partitions
        ]

    def get_watermark_offsets(self, partition, timeout=None, cached=False):
        self.watermark_calls.append(cached)
        return (0, self.offsets[partition.partition][1])

    def pause(self, partitions):
        self.paused = True
        self.pause_calls.append(partitions)

    def resume(self, partitions):
        self.paused = False
        self.resume_calls.append(partitions)

    def seek(self, partition):
        self.seeks.append((partition.topic, partition.partition, partition.offset))

    def poll(self, timeout=None):
        if self.paused:
            self.paused_polls += 1
            return self.during_pause.pop(0) if self.during_pause else None
        if not self.script:
            raise _Stop()
        return self.script.pop(0)

    def store_offsets(self, message=None):
        self.stored.append(message.offset())

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def _reset_fake_offsets():
    _FakeConsumer.offsets = {0: (OFFSET_INVALID, -1)}
    yield


def _run(script, expect=_Stop):
    _FakeConsumer.instances = []
    script = list(script)
    with mock.patch.object(
        consumer, 'Consumer', side_effect=lambda config: _FakeConsumer(config, script)
    ), mock.patch.object(consumer.time, 'sleep') as sleep:
        with pytest.raises(expect) as raised:
            consumer.consume_alerts()
    return sleep, raised


def _count(outcome):
    return FINK_MESSAGES.labels(outcome=outcome)._value.get()


def _lag(partition):
    return FINK_CONSUMER_LAG.labels(partition=str(partition))._value.get()


def _lag_partitions():
    return {
        sample.labels['partition']
        for metric in FINK_CONSUMER_LAG.collect()
        for sample in metric.samples
    }


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_alert_above_cut_is_ingested_as_fink_and_its_offset_stored():
    before = _count('ingested')
    message = _alert()

    _run([None, message])

    delivery = AlertDelivery.objects.get(broker='fink')
    assert delivery.alert.lsst_diaObject_diaObjectId == OBJECT_ID
    assert _count('ingested') == before + 1
    assert _FakeConsumer.instances[0].stored == [message.offset()]


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_offset_is_stored_only_after_ingest():
    message = _alert()
    real_ingest = consumer.ingest_alert
    stored_at_ingest = []

    def spy(canonical, broker):
        stored_at_ingest.append(list(_FakeConsumer.instances[0].stored))
        return real_ingest(canonical, broker=broker)

    with mock.patch.object(consumer, 'ingest_alert', side_effect=spy):
        _run([message])

    assert stored_at_ingest == [[]]
    assert _FakeConsumer.instances[0].stored == [message.offset()]


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_consumer_config_has_no_sasl_and_subscribes_to_one_topic():
    _run([])

    fake = _FakeConsumer.instances[0]
    assert fake.config['bootstrap.servers'] == 'fink.example.org:24499'
    assert fake.config['group.id'] == 'scimma-crossmatch-test'
    assert fake.config['auto.offset.reset'] == 'latest'
    assert fake.config['enable.auto.offset.store'] is False
    assert fake.config['max.partition.fetch.bytes'] == 262144
    assert not any(k.startswith('sasl.') for k in fake.config)
    assert 'security.protocol' not in fake.config
    assert fake.topics == [TOPIC]


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_alert_below_cut_is_counted_not_ingested_and_its_offset_stored():
    # Reliability 0.55 against a 0.6 threshold.
    before = _count('below_cut')
    message = _alert(reliability=0.55)

    _run([message])

    assert not Alert.objects.exists()
    assert _count('below_cut') == before + 1
    assert _FakeConsumer.instances[0].stored == [message.offset()]


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_object_lasair_delivered_stays_one_alert_and_is_not_requeued():
    lasair = normalize_lasair(
        {
            'diaObjectId': OBJECT_ID,
            'ra': 346.96406,
            'decl': -9.38449,
            'firstDiaSourceMjdTai': 61356.01492125496,
            'latestR': 0.9,
        }
    )
    assert ingest_alert(lasair, 'lasair') is True
    Alert.objects.update(status=Alert.Status.MATCHED)
    before = _count('ingested')

    _run([_alert()])

    alert = Alert.objects.get()
    assert alert.status == Alert.Status.MATCHED
    assert alert.queued_at is None
    brokers = AlertDelivery.objects.filter(alert=alert).values_list('broker', flat=True)
    assert set(brokers) == {
        'lasair',
        'fink',
    }
    assert _count('ingested') == before + 1


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_alert_without_dia_object_is_skipped():
    before = _count('no_object')

    _run([_alert(diaObjectId=None), _alert()])

    assert _count('no_object') == before + 1
    assert AlertDelivery.objects.filter(broker='fink').count() == 1


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_repeat_delivery_is_counted_as_duplicate():
    before = _count('duplicate')

    _run([_alert(), _alert()])

    assert _count('duplicate') == before + 1
    assert len(_FakeConsumer.instances[0].stored) == 2


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_undecodable_message_is_counted_stored_and_the_loop_continues():
    before = _count('undecodable')
    garbage = _Message(KEY, b'\xff\xff not avro')
    no_key = _Message(None, b'value without a schema key')

    with capture_logs() as logs:
        sleep, _ = _run([garbage, no_key, _alert()])

    assert len(_FakeConsumer.instances) == 1
    sleep.assert_not_called()
    assert _count('undecodable') == before + 2
    assert _FakeConsumer.instances[0].stored[:2] == [
        garbage.offset(),
        no_key.offset(),
    ]
    assert AlertDelivery.objects.filter(broker='fink').count() == 1
    skips = [e for e in logs if 'undecodable' in e['event']]
    assert [e['log_level'] for e in skips] == ['warning', 'warning']


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_bytes_counter_grows_by_key_and_value_size_of_each_message():
    before = FINK_BYTES._value.get()
    good = _alert()
    garbage = _Message(KEY, b'\xff\xff not avro')
    no_value = _Message(KEY, None)

    _run([good, garbage, no_value, _kafka_error(KafkaError._PARTITION_EOF)])

    expected = (
        len(good.key()) + len(good.value()) + len(KEY) + len(garbage.value()) + len(KEY)
    )
    assert FINK_BYTES._value.get() == before + expected


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_db_outage_pauses_keeps_polling_then_ingests_the_held_message():
    message = _alert()
    real_ingest = consumer.ingest_alert
    calls = []

    def flaky(canonical, broker):
        calls.append(broker)
        if len(calls) <= 2:
            raise OperationalError('connection is closed')
        return real_ingest(canonical, broker=broker)

    with mock.patch.object(consumer, 'ingest_alert', side_effect=flaky):
        sleep, _ = _run([message])

    assert calls == ['fink'] * 3
    fake = _FakeConsumer.instances[0]
    assert len(_FakeConsumer.instances) == 1
    assert [c.args[0] for c in sleep.call_args_list] == [1, 2]
    assert len(fake.pause_calls) == 1
    assert fake.paused_polls == 2
    assert len(fake.resume_calls) == 1 and fake.paused is False
    assert fake.stored == [message.offset()]
    assert AlertDelivery.objects.filter(broker='fink').count() == 1


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_rebuild_during_db_retry_leaves_the_held_message_unstored():
    message = _alert()
    real_ingest = consumer.ingest_alert
    calls = []

    def flaky(canonical, broker):
        calls.append(broker)
        if len(calls) == 1:
            _FakeConsumer.instances[0].during_pause.append(
                _kafka_error(KafkaError._ALL_BROKERS_DOWN, fatal=True)
            )
            raise OperationalError('connection is closed')
        return real_ingest(canonical, broker=broker)

    script = [message, message]
    with mock.patch.object(consumer, 'ingest_alert', side_effect=flaky):
        _run(script)

    first, second = _FakeConsumer.instances
    assert first.stored == [] and first.closed
    assert second.stored == [message.offset()]
    assert AlertDelivery.objects.filter(broker='fink').count() == 1


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_message_from_rebalanced_partition_during_db_retry_is_rewound():
    message = _alert()
    stray = _alert(diaObjectId=170433143923278200)
    real_ingest = consumer.ingest_alert
    calls = []

    def flaky(canonical, broker):
        calls.append(canonical['lsst_diaObject_diaObjectId'])
        if len(calls) == 1:
            _FakeConsumer.instances[0].during_pause.append(stray)
            raise OperationalError('connection is closed')
        return real_ingest(canonical, broker=broker)

    with mock.patch.object(consumer, 'ingest_alert', side_effect=flaky):
        _run([message])

    fake = _FakeConsumer.instances[0]
    assert fake.seeks == [(TOPIC, 0, stray.offset())]
    assert len(fake.pause_calls) == 2
    assert fake.stored == [message.offset()]


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_non_transient_ingest_error_is_final_and_processing_continues():
    before = _count('error')
    bad, good = _alert(), _alert(diaObjectId=170433143923278200)
    real_ingest = consumer.ingest_alert

    def boom_once(canonical, broker):
        if canonical['lsst_diaObject_diaObjectId'] == OBJECT_ID:
            raise ValueError('bad value')
        return real_ingest(canonical, broker=broker)

    with capture_logs() as logs, mock.patch.object(
        consumer, 'ingest_alert', side_effect=boom_once
    ):
        _run([bad, good])

    assert _count('error') == before + 1
    assert _FakeConsumer.instances[0].stored == [bad.offset(), good.offset()]
    assert AlertDelivery.objects.filter(broker='fink').count() == 1
    error = next(e for e in logs if e['log_level'] == 'error')
    assert (error['topic'], error['partition'], error['offset']) == (
        TOPIC,
        0,
        bad.offset(),
    )


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_retriable_kafka_errors_keep_polling_on_the_same_consumer():
    script = [
        _kafka_error(KafkaError._TRANSPORT),
        _kafka_error(KafkaError.UNKNOWN_TOPIC_OR_PART),
        _kafka_error(KafkaError._PARTITION_EOF),
        _alert(),
    ]
    sleep, _ = _run(script)

    assert len(_FakeConsumer.instances) == 1
    sleep.assert_not_called()
    assert AlertDelivery.objects.filter(broker='fink').count() == 1


@override_settings(**SETTINGS)
def test_all_brokers_down_rebuilds_with_backoff_that_resets():
    script = [
        _kafka_error(KafkaError._ALL_BROKERS_DOWN),
        _kafka_error(KafkaError._ALL_BROKERS_DOWN, fatal=True),
        None,
        _kafka_error(KafkaError._ALL_BROKERS_DOWN),
    ]
    sleep, _ = _run(script)

    assert len(_FakeConsumer.instances) == 4
    assert all(c.closed for c in _FakeConsumer.instances[:3])
    assert [c.args[0] for c in sleep.call_args_list] == [1, 2, 1]


@pytest.mark.parametrize(
    'code',
    [
        KafkaError._AUTHENTICATION,
        KafkaError.TOPIC_AUTHORIZATION_FAILED,
        KafkaError.GROUP_AUTHORIZATION_FAILED,
    ],
)
@override_settings(**SETTINGS)
def test_authorization_errors_exit_non_zero(code):
    with capture_logs() as logs:
        _, raised = _run([_kafka_error(code)], expect=SystemExit)

    assert raised.value.code == 1
    assert any(e['log_level'] == 'error' for e in logs)


@override_settings(**SETTINGS)
def test_error_callback_authorization_error_exits_non_zero():
    def poll_then_auth_error(fake):
        fake.config['error_cb'](KafkaError(KafkaError.GROUP_AUTHORIZATION_FAILED))
        return None

    _FakeConsumer.instances = []
    with mock.patch.object(
        consumer, 'Consumer', side_effect=lambda config: _FakeConsumer(config, [])
    ), mock.patch.object(
        _FakeConsumer, 'poll', lambda self, timeout=None: poll_then_auth_error(self)
    ), pytest.raises(
        SystemExit
    ) as raised:
        consumer.consume_alerts()

    assert raised.value.code == 1


@pytest.mark.parametrize(
    'missing', ['FINK_KAFKA_SERVER', 'FINK_GROUP_ID', 'FINK_TOPIC']
)
def test_missing_configuration_exits_before_connecting(missing):
    with override_settings(**{**SETTINGS, missing: ''}), mock.patch.object(
        consumer, 'Consumer'
    ) as kafka, pytest.raises(SystemExit) as raised:
        consumer.consume_alerts()

    assert raised.value.code == 1
    kafka.assert_not_called()


def test_lag_is_high_watermark_minus_position_per_assigned_partition():
    _FakeConsumer.offsets = {0: (10, 15), 1: (5, 5), 2: (OFFSET_INVALID, 40)}
    fake = _FakeConsumer({}, [])

    consumer._refresh_lag(fake)

    assert _lag(0) == 5
    assert _lag(1) == 0
    # No consumed position yet: the lag is unknown, so it is not reported.
    assert '2' not in _lag_partitions()
    # The watermark is asked of the broker, not read from a stats cache.
    assert fake.watermark_calls and not any(fake.watermark_calls)


def test_lag_of_a_partition_no_longer_assigned_is_dropped():
    _FakeConsumer.offsets = {0: (10, 15), 1: (5, 9)}
    fake = _FakeConsumer({}, [])
    consumer._refresh_lag(fake)
    assert {'0', '1'} <= _lag_partitions()

    _FakeConsumer.offsets = {1: (9, 12)}
    consumer._refresh_lag(fake)

    assert '0' not in _lag_partitions()
    assert _lag(1) == 3


def test_lag_refresh_error_is_logged_and_does_not_raise():
    fake = _FakeConsumer({}, [])
    _FakeConsumer.offsets = {0: (10, 15)}

    with mock.patch.object(
        fake, 'get_watermark_offsets', side_effect=RuntimeError('timed out')
    ), capture_logs() as logs:
        consumer._refresh_lag(fake)

    assert any(e['log_level'] == 'warning' for e in logs)


@pytest.mark.django_db
@override_settings(**SETTINGS)
def test_lag_is_refreshed_in_the_loop_about_once_a_minute():
    _FakeConsumer.offsets = {0: (7, 19)}

    with mock.patch.object(
        consumer, '_refresh_lag', wraps=consumer._refresh_lag
    ) as refresh:
        _run([None, None, None])

    # Three polls well inside one minute: one refresh, at the first poll.
    assert refresh.call_count == 1
    assert _lag(0) == 12

    with mock.patch.object(consumer, '_LAG_INTERVAL', 0), mock.patch.object(
        consumer, '_refresh_lag'
    ) as refresh:
        _run([None, None, None])

    assert refresh.call_count >= 3
