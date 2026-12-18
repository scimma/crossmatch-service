---
title: Settings that feed provenance are frozen into every crossmatch batch
date: 2026-12-15
category: design-patterns
module: crossmatch/core
problem_type: design_pattern
component: background_job
severity: medium
applies_when:
  - adding or flipping a setting that core/provenance.py reads (a broker switch such as PITTGOOGLE_ENABLED, BABAMUL_ENABLED or FINK_ENABLED, a catalog switch, the crossmatch radius, MIN_DIASOURCE_RELIABILITY)
  - planning a rollout or switch-off whose new value could reach celery workers while alerts are still ingested or queued
  - treating a broker switch as presentation only
tags: [provenance, reliability-cuts, broker-switch, pittgoogle, babamul, rollout-ordering, crossmatch-batch]
---

# Settings that feed provenance are frozen into every crossmatch batch

## Context

The Pitt-Google switch (`PITTGOOGLE_ENABLED`) was planned as a presentation change. Turning it off would stop the service from naming Pitt-Google as a current broker. Past deliveries would stay counted. Code review found a second effect. The broker list behind that presentation, `reliability_cuts()` in `crossmatch/core/provenance.py`, is also what every crossmatch batch records as its provenance. So the switch changes stored data, not only what pages show.

`_provenance_content()` in `crossmatch/tasks/crossmatch.py` builds each batch's provenance from three live readings: `crossmatch_radius_arcsec()`, `catalog_releases()` and `reliability_cuts()`. It hashes them and persists the set alongside every object's crossmatch record in that batch. The batch reads them when it runs, not when its alerts were ingested. `reliability_cuts()` skips a service-enforced broker whose switch is off (`_broker_enabled()` in the same module).

## Guidance

Treat any setting that `crossmatch/core/provenance.py` reads as part of the record. When such a setting changes, objects already ingested but not yet crossmatched are recorded under the new value.

- A broker switch turned off while that broker's alerts are queued records those objects without its reliability cut. Their own deliveries, however, still name the broker.
- The same holds for a catalog switch, the radius, or the reliability threshold. Those are less surprising, because a catalog switch also changes which catalogs a batch searches.
- An image that defaults a switch to off, rolled out before the deploy config sets the switch, has the same effect for as long as the consumer keeps ingesting.

The operational rule this branch adopted for Pitt-Google is in `docs/runbooks/pittgoogle-switch-off.md`:

- The chart emits the variable before any cluster runs the new image.
- The switch-off happens in the daytime, once no alert is `INGESTED` or `QUEUED`.

The runbook gives the database query for that check.

A code-level fix was considered and left for the maintainer. It would record the cut of every broker that delivered an alert in the batch, whatever the switch says now, while keeping the service-wide list (the API envelope, the web Brokers page) filtered to current brokers. It changes what stored provenance means, so it needs a decision rather than a review fix. It was recorded as an unapplied review finding on scimma/crossmatch-service#164, which merged without it, so `reliability_cuts()` still filters by the current switches.

## Why This Matters

Provenance is the service's answer to "what rules produced this match". An object whose record omits a cut its delivering broker applied is under-described from then on (this capture found no path that rebuilds a recorded set). Lookups present that recorded provenance as authoritative. For objects with no recorded provenance set, they fall back to a best-guess provenance built from the current settings (`_best_guess_key()` in `crossmatch/api/lookup.py`), so a switched-off broker's cut is missing there too.

## When to Apply

- Before planning any change that reads a new setting inside `crossmatch/core/provenance.py`.
- Before flipping a broker or catalog switch on a cluster that is ingesting.
- When ordering a rollout where the image and its deploy config land separately (this repo's chart is not the one ArgoCD deploys; the gitops repo carries its own copy).

## Examples

A plan that says "switch off = hide from the current-broker list" and stops there misses the stored-data effect. One that also says "flip during the day after the queue drains, and land the env var before the image" covers it.
