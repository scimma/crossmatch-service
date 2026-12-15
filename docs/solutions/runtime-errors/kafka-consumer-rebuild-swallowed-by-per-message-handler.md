---
title: "A Kafka consumer rebuild raised during a database retry is swallowed by the per-message handler, and the alert is skipped"
date: 2026-12-15
category: docs/solutions/runtime-errors/
module: crossmatch/brokers
problem_type: runtime_error
component: background_job
symptoms:
  - "An alert whose database write never succeeded has its Kafka offset stored, so it is never redelivered"
  - "Log shows 'Database unavailable, retrying ...' followed by 'Error ingesting ... alert' with error='Local: All broker connections are down' for the same offset"
  - "No consumer rebuild happens even though a fatal or all-brokers-down Kafka error was seen"
root_cause: logic_error
resolution_type: code_fix
severity: high
related_components: [database]
tags: [kafka, confluent-kafka, kafka-consumer, at-least-once, store-offsets, exception-handling, control-flow-exception, babamul, fink]
---

# A Kafka consumer rebuild raised during a database retry is swallowed by the per-message handler, and the alert is skipped

## Problem

The Kafka broker consumers signal "close the consumer and build it again" by raising a private `_Rebuild` exception, which subclasses `Exception`. When that exception is raised inside the per-message work, the loop's broad per-message `except Exception` catches it, counts the message as an ordinary `error`, and stores its offset. The alert was never ingested, so it is lost: at-least-once delivery silently becomes at-most-once for exactly the case it exists to protect.

## Symptoms

- An alert held during a database outage never reaches the database, and its offset is committed anyway.
- The log pairs a "Database unavailable, retrying" warning with an "Error ingesting" error whose text is a Kafka transport error, not a database error.
- The consumer keeps the same Kafka client instead of rebuilding it.

## Root cause

Three pieces of the consumer combine (see `consume_alerts`, `_ingest_with_retry`, `_keep_alive` and `_check_error` in `crossmatch/brokers/fink/consumer.py` and `crossmatch/brokers/babamul/consumer.py`):

1. On a database `OperationalError`/`InterfaceError`, `_ingest_with_retry` pauses the assignment and keeps polling through `_keep_alive`, so the group does not evict the consumer while the database is down.
2. `_keep_alive` passes any polled error message to `_check_error`, which raises `_Rebuild` for a fatal error or `KafkaError._ALL_BROKERS_DOWN`. A pod-level network loss takes out the database and Kafka together, so this is the realistic trigger.
3. `_Rebuild` propagates out of `_handle` into `consume_alerts`, where the per-message `try: outcome = _handle(...) except Exception: outcome = 'error'` catches it, and the next line calls `kafka.store_offsets(message=message)`.

The broad handler exists so that one malformed or failing alert does not stop the stream, which is correct for data errors. It is wrong for a control-flow exception that means "this message was not processed; reconnect".

## What didn't work

The consumer was copied from the Babamul consumer, whose tests cover a database outage (pause, keep polling, resume, ingest the held message) and a rebuild from the main poll loop, separately. Neither test combined them, so the gap passed review of the original consumer and was copied into the Fink consumer unchanged. It was found by code review of the Fink broker change (a correctness reviewer and an independent cross-model reviewer both raised it), not by a failing test.

## Solution

Let `_Rebuild` bypass the per-message handler so the outer reconnect handler sees it and no offset is stored:

```python
try:
    outcome = _handle(message, kafka)
except _Rebuild:
    # Raised while a database retry kept the consumer alive:
    # the message was never ingested, so leave its offset
    # unstored and let the rebuild read it again.
    raise
except Exception as err:
    ...
    outcome = 'error'
kafka.store_offsets(message=message)
```

The Fink consumer carries this fix and the test `test_rebuild_during_db_retry_leaves_the_held_message_unstored` in `crossmatch/tests/test_fink_consumer.py`. That test fails without the fix (the held message's offset is stored on the first consumer and the consumer is not rebuilt).

As of this writing the Babamul consumer (`crossmatch/brokers/babamul/consumer.py`, the same per-message `except Exception` in `consume_alerts`) still has the bug; its fix is pending.

## Why this works

`store_offsets` is the only place a message becomes "done" for Kafka. Re-raising `_Rebuild` skips that call, the outer handler closes and rebuilds the consumer, and the new consumer resumes from the last stored offset, which is before the held message, so the alert is read and ingested again.

## Prevention

- In any consumer loop that stores offsets after a broad per-message `except`, list control-flow exceptions (rebuild, exit) in an earlier `except ...: raise` clause. `SystemExit` is safe only because it is not an `Exception`.
- Test the combination, not just each path: a database outage during which the keep-alive poll returns a fatal Kafka error must leave the held offset unstored.
- The two consumers duplicate this plumbing (`_Rebuild`, `_check_error`, `_keep_alive`, `_ingest_with_retry`, the rebuild loop). Moving it into one shared module owned by both brokers would make a fix land once; until then, a fix to one consumer must be checked against the other.
- The same class of bug, a control-flow exception handled as an ordinary error by a broad handler, is in `docs/solutions/integration-issues/soft-time-limit-swallowed-by-exception-classifier.md`.

## Related

- `docs/solutions/runtime-errors/consumer-loop-stale-db-connection.md` (the same consumer loops, database connection recycling)
- `docs/solutions/integration-issues/soft-time-limit-swallowed-by-exception-classifier.md`
