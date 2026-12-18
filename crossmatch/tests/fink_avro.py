"""Encode Fink fixture alerts the way Fink's livestream topics carry them.

Each Fink message is one schemaless Avro record; its writer schema travels as
JSON text in the Kafka message key, as ``fink-client`` reads it. The schema
here is a minimal, schema-faithful subset of Fink's LSST alert: enough fields
to exercise the decoder and the normalizer, plus the cutout bytes and Fink's
own classification and crossmatch blocks, which the stored payload must drop.
"""

import copy
import io
import json
from pathlib import Path

import fastavro

FIXTURE = Path(__file__).parent / 'fixtures' / 'brokers' / 'fink_alert.json'


def _nullable(avro_type):
    return ['null', avro_type]


def _field(name, avro_type):
    return {'name': name, 'type': _nullable(avro_type), 'default': None}


_DIA_SOURCE = {
    'type': 'record',
    'name': 'diaSource',
    'namespace': 'lsst.v11_2',
    'fields': [
        {'name': 'diaSourceId', 'type': 'long'},
        {'name': 'visit', 'type': 'long'},
        {'name': 'detector', 'type': 'int'},
        _field('diaObjectId', 'long'),
        _field('ssObjectId', 'long'),
        {'name': 'midpointMjdTai', 'type': 'double'},
        {'name': 'ra', 'type': 'double'},
        _field('raErr', 'float'),
        {'name': 'dec', 'type': 'double'},
        _field('decErr', 'float'),
        _field('band', 'string'),
        _field('psfFlux', 'float'),
        _field('psfFluxErr', 'float'),
        _field('snr', 'float'),
        _field('extendedness', 'float'),
        _field('reliability', 'float'),
        _field('reliabilityVersion', 'string'),
        _field('isDipole', 'boolean'),
        _field('templateInstrument', 'string'),
        _field('mixedInstruments', 'boolean'),
    ],
}

_PRV_DIA_SOURCE = {
    'type': 'record',
    'name': 'prvDiaSource',
    'namespace': 'lsst.v11_2',
    'fields': [
        {'name': 'diaSourceId', 'type': 'long'},
        _field('diaObjectId', 'long'),
        {'name': 'midpointMjdTai', 'type': 'double'},
        {'name': 'ra', 'type': 'double'},
        {'name': 'dec', 'type': 'double'},
        _field('band', 'string'),
        _field('psfFlux', 'float'),
        _field('psfFluxErr', 'float'),
        _field('reliability', 'float'),
    ],
}

_DIA_FORCED_SOURCE = {
    'type': 'record',
    'name': 'diaForcedSource',
    'namespace': 'lsst.v11_2',
    'fields': [
        {'name': 'diaForcedSourceId', 'type': 'long'},
        {'name': 'diaObjectId', 'type': 'long'},
        {'name': 'midpointMjdTai', 'type': 'double'},
        {'name': 'ra', 'type': 'double'},
        {'name': 'dec', 'type': 'double'},
        _field('band', 'string'),
        _field('psfFlux', 'float'),
        _field('psfFluxErr', 'float'),
    ],
}

_DIA_OBJECT = {
    'type': 'record',
    'name': 'diaObject',
    'namespace': 'lsst.v11_2',
    'fields': [
        {'name': 'diaObjectId', 'type': 'long'},
        {'name': 'ra', 'type': 'double'},
        {'name': 'dec', 'type': 'double'},
        _field('firstDiaSourceMjdTai', 'double'),
        _field('lastDiaSourceMjdTai', 'double'),
        _field('nDiaSources', 'int'),
    ],
}

_CLF = {
    'type': 'record',
    'name': 'clf',
    'fields': [
        _field('cats_class', 'int'),
        _field('cats_score', 'double'),
        _field('earlySNIa_score', 'double'),
        _field('elephant_kstest_science', 'double'),
        _field('elephant_kstest_template', 'double'),
        _field('snnSnVsOthers_score', 'double'),
    ],
}

_PRED = {
    'type': 'record',
    'name': 'pred',
    'fields': [
        _field('is_cataloged', 'boolean'),
        _field('is_first', 'boolean'),
        _field('is_sso', 'boolean'),
        _field('main_label_classifier', 'int'),
        _field('main_label_crossmatch', 'string'),
    ],
}

_XM = {
    'type': 'record',
    'name': 'xm',
    'fields': [
        _field('gaiadr3_DR3Name', 'string'),
        _field('simbad_otype', 'string'),
        _field('tns_fullname', 'string'),
        _field('tns_type', 'string'),
        _field('legacydr8_zphot', 'double'),
    ],
}

SCHEMA_JSON = {
    'type': 'record',
    'name': 'alert',
    'namespace': 'fink.lsst',
    'fields': [
        {'name': 'diaSourceId', 'type': 'long'},
        {'name': 'diaSource', 'type': _DIA_SOURCE},
        _field('diaObject', _DIA_OBJECT),
        _field('prvDiaSources', {'type': 'array', 'items': _PRV_DIA_SOURCE}),
        _field('prvDiaForcedSources', {'type': 'array', 'items': _DIA_FORCED_SOURCE}),
        _field('cutoutDifference', 'bytes'),
        _field('cutoutScience', 'bytes'),
        _field('cutoutTemplate', 'bytes'),
        _field('clf', _CLF),
        _field('pred', _PRED),
        _field('xm', _XM),
        _field('lsst_schema_version', 'string'),
        _field('fink_broker_version', 'string'),
        _field('fink_science_version', 'string'),
        _field('publisher', 'string'),
        _field('brokerIngestMjd', 'double'),
    ],
}

KEY = json.dumps(SCHEMA_JSON).encode()
SCHEMA = fastavro.parse_schema(SCHEMA_JSON)


def fixture_record(**source_overrides):
    """The fixture alert as a decoded dict, with diaSource fields overridden."""
    record = copy.deepcopy(json.loads(FIXTURE.read_text()))
    record['diaSource'].update(source_overrides)
    record['cutoutDifference'] = b'\x00\x01diff-not-an-image'
    record['cutoutScience'] = b'\x00\x01sci-not-an-image'
    record['cutoutTemplate'] = b'\x00\x01tmpl-not-an-image'
    return record


def encode(record):
    """Encode one alert as Fink sends it: (schema key, schemaless Avro value)."""
    buffer = io.BytesIO()
    fastavro.schemaless_writer(buffer, SCHEMA, record)
    return KEY, buffer.getvalue()
