---
title: "Alert values a later broker delivery may fill: conditional UPDATE on every non-create path, tested with a stale row"
date: 2026-12-18
category: design-patterns
module: crossmatch/brokers
problem_type: design_pattern
component: background_job
severity: medium
applies_when:
  - "adding an Alert read-model value that some brokers never carry, so the first delivery may not have it"
  - "changing ingest_alert in crossmatch/brokers/__init__.py, its fast path, or its get_or_create fallback"
  - "writing tests that claim a stored Alert value is never overwritten"
related_components: [database]
tags: [ingest-alert, read-model, first-seen, conditional-update, race-condition, get-or-create, multi-broker, template-instrument]
---

# Alert values a later broker delivery may fill: conditional UPDATE on every non-create path, tested with a stale row

## Context

`ingest_alert` in `crossmatch/brokers/__init__.py` writes most Alert read-model values strictly first-seen. `reliability`, `event_time`, `event_time_basis` and `healpix_ipix` go into the `get_or_create` defaults, and a repeat delivery of the same object never touches the row. That is right for values every broker carries.

The template instrument pair (`template_instrument`, `mixed_instruments`, added by scimma/crossmatch-service#181 for issue #142) is different. Lasair's filter exposes no template field, and Lasair is often the first broker to deliver an object. Under strict first-seen, every Lasair-first object would keep the pair null even when ANTARES, Babamul or Fink delivered it minutes later. So the pair follows a second rule: the first delivery that carries it sets it, a later delivery fills it while both columns are still NULL, and nothing overwrites a held pair.

Getting that second rule right took two corrections that review caught before merge. Neither would be obvious to the next person who adds a fillable value.

1. **The fill has two entry points, not one.** The first draft of the plan ran the fill only "on the fast path, when the row already existed", meaning when `Alert.objects.get` found the row. But `ingest_alert` also reaches an existing row when `get` misses and `get_or_create` then finds a row another consumer created in between (the lost create race). That path ignores the new delivery's defaults. So a delivery with a pair that lost the race to a pairless Lasair delivery dropped its pair.
2. **The in-memory pre-check hid the SQL guard from the tests.** `_fill_template_pair` returns early when the fetched row already holds a value, and only then runs the conditional UPDATE. Every never-overwrite test re-read the row before ingesting, so the early return always answered first. The UPDATE's `isnull` filters, the only thing that protects a pair written by a concurrent consumer after this delivery read the row, could be deleted with the whole suite green.

## Guidance

For an Alert value that a later delivery may fill:

- **Write it in two places.** Put it in the `get_or_create` defaults, so the first delivery that carries it sets it. Fill it whenever this call did *not* create the row. `ingest_alert` tracks that as `created_alert` from `get_or_create`'s second return value, so the fill runs after the fast-path `get` hit and after a lost create race.
- **Make the write itself the guard.** Use one conditional UPDATE filtered on every column of the value being NULL, as `_fill_template_pair` does with `template_instrument__isnull=True, mixed_instruments__isnull=True`. That is atomic in Postgres and cannot overwrite a value another consumer stored first. The in-memory check on the fetched row is only a shortcut that saves a query on the common repeat delivery. It is not the guard.
- **Fill related columns as a unit.** The pair is written only when the delivery carries both valid values (`_template_pair` in `crossmatch/brokers/normalize.py` returns both or neither), and filled only while both are NULL. Filling each column separately could join one detection's instrument with another detection's flag.
- **Leave status and queue time alone.** A fill must not re-queue the object or change its status. Matches already published keep what they published, and only later reads (the next batch, the API's `detail=full`) see the filled value.
- **Test each guard so it is the deciding check.** Cover the lost create race by patching `Alert.objects.get` to raise `Alert.DoesNotExist` after a pairless delivery created the row. Cover the concurrent overwrite by patching `Alert.objects.get` to return a *stale* instance (fetched before another consumer stored a value), so the in-memory early return cannot answer and only the conditional UPDATE stands between the delivery and an overwrite. Then delete each guard in a scratch copy and watch its test fail.

## Why This Matters

Both gaps fail silently. A dropped pair publishes null, which is also the documented "no broker supplied it" value, so nothing looks wrong. A lost guard only matters when two consumers deliver the same object within milliseconds, which tests never do by accident, and when it fires it overwrites a stored value with a different detection's.

The fill also has a bounded payoff, which is worth knowing before adding another fillable value. Measured on DEV over the 14 days to 2026-12-18 (plan `docs/plans/2026-12-18-0431-feat-template-instrument-in-payload-plan.md`): Lasair delivered 9,942 objects first. Another broker later delivered 7,678 of them, but only 1,825 (18%) before the object's batch ran. A fill that lands after publish reaches only the API, never the already-sent Hopskotch message.

## When to Apply

- A new Alert value comes from a field some brokers do not carry, such as a Lasair-filter column gap or a broker that strips part of the diaSource.
- `ingest_alert`'s structure changes, for example removing the fast path, moving work into the consumers, or adding another create path. Every non-create path must still reach the fill. ORM writes also belong inside `ingest_alert`, after its `close_old_connections()` recycle (see `docs/solutions/runtime-errors/consumer-loop-stale-db-connection.md`).
- A test claims a stored value is never overwritten. Check whether an in-memory shortcut answers before the guard it means to test.

Do not use this rule for values every broker carries. Strict first-seen is simpler and keeps the value from the object's first detection.

## Examples

The fill call sits after both ways of obtaining the row:

```python
created_alert = False
try:
    alert_obj = Alert.objects.get(lsst_diaObject_diaObjectId=alert_id)
except Alert.DoesNotExist:
    alert_obj, created_alert = Alert.objects.get_or_create(..., defaults=dict(
        ..., template_instrument=..., mixed_instruments=...))
if not created_alert:          # fast-path hit OR lost create race
    _fill_template_pair(alert_obj, canonical)
```

The guard is the UPDATE's filter, not the Python check before it:

```python
Alert.objects.filter(
    pk=alert_obj.pk,
    template_instrument__isnull=True,
    mixed_instruments__isnull=True,
).update(template_instrument=instrument, mixed_instruments=mixed)
```

The tests that pin each path are `test_delivery_that_loses_the_create_race_still_fills_the_pair` and `test_concurrent_delivery_with_a_stale_row_never_overwrites_the_pair` in `crossmatch/tests/test_ingest.py`.

Related: `docs/solutions/runtime-errors/catalog-failover-stale-success-race.md` is another shared-state write where a stale reader must not undo a newer one.
