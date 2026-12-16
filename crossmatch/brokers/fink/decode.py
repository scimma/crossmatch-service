"""Decode Fink livestream Kafka messages.

Each Fink message is one schemaless Avro record. Its writer schema travels as
JSON text in the Kafka message key, as ``fink-client`` reads it, so the
consumer needs no schema registry and no ``fink-client`` dependency. Parsed
schemas are cached by the key bytes: the key changes only when Fink changes
its alert schema.
"""

import io
import json

import fastavro

# Parsed writer schemas, keyed by the raw message key.
_SCHEMAS: dict[bytes, dict] = {}


class FinkDecodeError(ValueError):
    """A Fink message whose key or value cannot be decoded."""


def _schema(key: bytes) -> dict:
    """Return the parsed writer schema carried in ``key``, cached by its bytes.

    Args:
        key: The Kafka message key, the writer schema as JSON text.

    Returns:
        The parsed fastavro schema.

    Raises:
        Exception: Any JSON or fastavro error for a key that is not a schema.
    """
    key = bytes(key)
    schema = _SCHEMAS.get(key)
    if schema is None:
        schema = fastavro.parse_schema(json.loads(key))
        _SCHEMAS[key] = schema
    return schema


def decode_message(key: bytes | None, value: bytes | None) -> dict:
    """Decode one Fink message with the writer schema carried in its key.

    Args:
        key: The Kafka message key (the writer schema, as JSON).
        value: The Kafka message value (one schemaless Avro record).

    Returns:
        The decoded alert record.

    Raises:
        FinkDecodeError: If the key holds no usable schema, or the value does
            not decode to a record under it.
    """
    if not key:
        raise FinkDecodeError('message has no schema key')
    if not value:
        raise FinkDecodeError('message has no value')
    try:
        record = fastavro.schemaless_reader(io.BytesIO(value), _schema(key))
    except Exception as err:
        raise FinkDecodeError(f'message does not decode: {err!r}') from err
    if not isinstance(record, dict):
        raise FinkDecodeError('message does not decode to a record')
    return record
