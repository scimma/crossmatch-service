"""U6 / AE5: golden-signal metric-emission contract for core.metrics.

Covers the ingest counter + last-success gauge (via brokers.ingest_alert), the
Prometheus text-format exposition, and multiprocess aggregation (the prefork
Celery worker path). The crossmatch/notification counters are exercised through
their own task/notifier tests; here we pin the emission contract itself.
"""

import pytest
from django.utils import timezone

from brokers import ingest_alert
from core import metrics
from core.models import Alert


def _canonical(dia_id=9_200_000_001):
    return {
        "lsst_diaObject_diaObjectId": dia_id,
        "ra_deg": 180.0,
        "dec_deg": -30.0,
        "lsst_diaSource_diaSourceId": dia_id + 1,
        "event_time": timezone.now(),
        "payload": {"x": 1},
    }


def _counter(counter, **labels):
    return counter.labels(**labels)._value.get()


def _gauge(gauge, **labels):
    return gauge.labels(**labels)._value.get()


@pytest.mark.django_db
def test_ingest_increments_counter_and_advances_gauge():
    """Happy path: a successful ingest bumps the per-broker counter and advances
    the last-success gauge to a recent timestamp."""
    c_before = _counter(metrics.ALERTS_INGESTED, broker="antares", result="new")
    g_before = _gauge(metrics.INGEST_LAST_SUCCESS, broker="antares")

    assert ingest_alert(_canonical(), "antares") is True

    assert (
        _counter(metrics.ALERTS_INGESTED, broker="antares", result="new")
        == c_before + 1
    )
    assert _gauge(metrics.INGEST_LAST_SUCCESS, broker="antares") > g_before


@pytest.mark.django_db
def test_duplicate_ingest_counted_as_duplicate():
    """A repeat delivery is a successful processing: it increments the
    result='duplicate' counter (not 'new')."""
    canonical = _canonical(dia_id=9_200_000_050)
    ingest_alert(canonical, "antares")
    c_before = _counter(metrics.ALERTS_INGESTED, broker="antares", result="duplicate")

    assert ingest_alert(canonical, "antares") is False

    assert (
        _counter(metrics.ALERTS_INGESTED, broker="antares", result="duplicate")
        == c_before + 1
    )


@pytest.mark.django_db
def test_ingest_failure_does_not_advance_gauge(monkeypatch):
    """Edge: an ingest that raises before completion must not advance the
    last-success gauge."""
    g_before = _gauge(metrics.INGEST_LAST_SUCCESS, broker="lasair")

    def _boom(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(Alert.objects, "get_or_create", _boom)

    with pytest.raises(RuntimeError):
        ingest_alert(_canonical(dia_id=9_200_000_099), "lasair")

    assert _gauge(metrics.INGEST_LAST_SUCCESS, broker="lasair") == g_before


def test_render_metrics_returns_prometheus_text():
    """The exposition helper returns the registered series in Prometheus text
    format with the correct content type."""
    metrics.ALERTS_INGESTED.labels(broker="pittgoogle", result="new").inc()

    content_type, payload = metrics.render_metrics()
    body = payload.decode()

    assert content_type.startswith("text/plain")
    assert "crossmatch_alerts_ingested_total" in body


def test_multiprocess_render_aggregates(tmp_path, monkeypatch):
    """Multiprocess: two worker processes writing the same counter aggregate
    (sum), rather than one overwriting the other."""
    monkeypatch.setenv("PROMETHEUS_MULTIPROC_DIR", str(tmp_path))
    from prometheus_client import Counter, values

    # Simulate two prefork children by binding the value backend to two pids.
    monkeypatch.setattr(values, "ValueClass", values.MultiProcessValue(lambda: 101))
    Counter("crossmatch_batches_total", "x", ["result"], registry=None).labels(
        result="completed"
    ).inc(2)
    monkeypatch.setattr(values, "ValueClass", values.MultiProcessValue(lambda: 202))
    Counter("crossmatch_batches_total", "x", ["result"], registry=None).labels(
        result="completed"
    ).inc(3)

    _, payload = metrics.render_metrics()
    body = payload.decode()

    assert 'crossmatch_batches_total{result="completed"} 5.0' in body


def _body():
    return metrics.render_metrics()[1].decode()


def test_zero_worker_series_exposes_each_series_before_any_event():
    """Each worker counter series is exported from start, so the first event
    after a restart is an increase Prometheus can see (2026-12-17 false
    CrossmatchPublishStalled)."""
    metrics.zero_worker_series(["zero_series_catalog"])
    body = _body()

    assert 'crossmatch_matches_total{catalog="zero_series_catalog"} 0.0' in body
    assert 'crossmatch_catalog_skips_total{catalog="zero_series_catalog"} 0.0' in body
    for line in (
        'crossmatch_notifications_published_total{result="success"}',
        'crossmatch_notifications_published_total{result="failure"}',
        'crossmatch_batches_total{result="completed"}',
        'crossmatch_batches_total{result="failed"}',
        'crossmatch_record_failures_total{reason="build_failed"}',
        'crossmatch_record_failures_total{reason="missing_table"}',
        'crossmatch_record_failures_total{reason="write_failed"}',
    ):
        assert line in body


def test_zero_ingest_series_leaves_the_last_success_gauge_absent():
    """The ingest counters start at zero, but the last-success gauge stays
    absent: AllBrokersSilent counts only a recent value, so its absence means
    a broker that never ingested."""
    metrics.zero_ingest_series("zero_series_broker")
    body = _body()

    assert (
        'crossmatch_alerts_ingested_total{broker="zero_series_broker",result="new"} 0.0'
        in body
    )
    assert (
        'crossmatch_alerts_ingested_total{broker="zero_series_broker",result="duplicate"} 0.0'
        in body
    )
    assert (
        'crossmatch_alert_last_success_timestamp_seconds{broker="zero_series_broker"}'
        not in body
    )


def test_worker_start_zeroes_series_for_configured_catalogs(settings, monkeypatch):
    """The worker_init hook creates the per-catalog series for the catalogs in
    service before serving metrics."""
    from project import celery as celery_module

    monkeypatch.delenv("PROMETHEUS_MULTIPROC_DIR", raising=False)
    monkeypatch.setattr(metrics, "start_metrics_server", lambda: 0)
    settings.CROSSMATCH_CATALOGS = [{"name": "worker_start_catalog"}]

    celery_module._start_worker_metrics()

    assert 'crossmatch_matches_total{catalog="worker_start_catalog"} 0.0' in _body()


_WORKER_START_SCRIPT = r"""
import os
import sys

from prometheus_client import Counter, values

# A file left by a process that no longer exists, as a container restart or a
# watchmedo restart leaves in the pod's metrics directory.
values.ValueClass = values.MultiProcessValue(lambda: 999999)
Counter("crossmatch_batches_total", "x", ["result"], registry=None).labels(
    result="completed"
).inc(7)
values.ValueClass = values.MultiProcessValue()

import django

django.setup()

# Importing the metrics module creates the unlabeled counters, which opens
# this process's own metric file before the worker_init hook runs, as in a
# real worker.
from core import metrics
from project import celery as celery_module

metrics.start_metrics_server = lambda: 0
celery_module._start_worker_metrics()

files = sorted(os.listdir(os.environ["PROMETHEUS_MULTIPROC_DIR"]))
sys.stdout.write("FILES " + " ".join(files) + "\n")
sys.stdout.write(metrics.render_metrics()[1].decode())
"""


def test_worker_start_zero_series_reach_a_file_prometheus_reads(tmp_path):
    """In real multiprocess mode the worker parent's zero series land in a
    metric file the server aggregates, and only other processes' stale files
    are removed. The parent opens its own file when the metrics module is
    imported, before worker_init; deleting it then left the zero series in an
    unlinked file (DEV, 0.26.1)."""
    import os
    import subprocess
    import sys

    env = dict(os.environ, PROMETHEUS_MULTIPROC_DIR=str(tmp_path))
    env.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")
    result = subprocess.run(
        [sys.executable, "-c", _WORKER_START_SCRIPT],
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr

    assert "counter_999999.db" not in result.stdout
    assert 'crossmatch_notifications_published_total{result="success"} 0.0' in (
        result.stdout
    )
    assert 'crossmatch_batches_total{result="completed"} 0.0' in result.stdout
