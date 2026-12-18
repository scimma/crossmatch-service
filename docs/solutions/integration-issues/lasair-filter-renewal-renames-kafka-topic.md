---
title: "Renewing a Lasair filter silently moves it to a new Kafka topic"
date: 2026-12-15
category: docs/solutions/integration-issues/
module: crossmatch/brokers
problem_type: integration_issue
component: background_job
symptoms:
  - "BrokerSilent (broker=lasair) fires the morning after a night Rubin observed while the other brokers delivered"
  - "No new alert_deliveries rows with broker='lasair' on DEV and PROD, both stopping at the same instant"
  - "lasair-consumer-0 stays Running and Ready with no restarts and no [error] lines"
  - "Consumer log shows only rdkafka SESSTMOUT/REQTMOUT heartbeat and fetch timeouts to lasair-lsst-kafka_pub.lsst.ac.uk:9092"
root_cause: config_error
resolution_type: config_change
severity: high
retire_when: "Lasair stops renaming a filter's topic when it is saved; check the dated note on https://lasair-lsst.readthedocs.io/en/main/core_functions/alert-streams.html"
tags: [lasair, kafka, broker-silent, filter-renewal, topic-rename, lasair-consumer]
---

# Renewing a Lasair filter silently moves it to a new Kafka topic

## Problem

Lasair expires an active filter after 180 days and emails the owner beforehand, asking them to open the filter, click "Settings", then "Save". Since September 2026, saving an active filter also moves its Kafka stream to an obfuscated topic name, even when nothing in the filter changed. The email does not mention this. Our consumers kept reading the old topic, which simply stopped receiving messages, so Lasair ingest stopped on DEV and PROD with no error.

In December 2026 the filter `SCiMMA_reliability_moderate` (filter 384, Lasair account 366) moved from `lasair_366SCiMMA_reliability_moderate` to `lasair_366418cb1cb`. Rubin was mostly dark that week, so two nights of Lasair deliveries were missed before `BrokerSilent` drew attention to it.

## Symptoms

- `BrokerSilent` for `broker="lasair"` the morning after a night Rubin observed. (The morning-after rule went live on DEV on 2026-12-17; until it is promoted, the older rule fires within hours, while another broker keeps delivering.)
- The last Lasair delivery is at the same instant on DEV and PROD. That points at the topic, not at one cluster.
- The consumer looks healthy. Its only log lines are rdkafka heartbeat and fetch timeouts, which an idle topic produces. They are noise, not the cause.

## What Didn't Work

- Reading the timeouts as a network fault. DNS, TCP and a Kafka metadata request to `lasair-lsst-kafka.lsst.ac.uk:9092` all succeed from the consumer pod, and the timeouts persist after the fix.
- Looking at the filter's web page. Filters are private, so the page says "This filter is private and not visible to you" unless you are signed in as the owner.
- Suspecting the filter SQL. The columns it uses (`latestR`, `lastDiaSourceMjdTai`, `nDiaSources`) are still in Lasair's schema browser, and Lasair's status page showed its filters running on about 200,000 alerts that night.

## Solution

Find the renamed topic and point the consumer at it.

1. Confirm the old topic is dead rather than unread. From inside `lasair-consumer-0`, compare the consumer group's committed offsets with the high watermarks, without joining the group. Lag 0 with the last message days old means Lasair stopped writing.
2. List the account's topics. Topic names start with `lasair_` and the account ID (`lasair_366...`). The renamed topic carries the same message fields as the old one (`UTC`, `decl`, `diaObjectId`, `firstDiaSourceMjdTai`, `latestR`, `ra`), starts at offset 0, and its first message comes from just after the save. Another filter on the same account will have different fields.
3. Change `lasair_consumer.topic` in the gitops repo's `apps/crossmatch-service/values.yaml`. DEV and PROD share that file. DEV syncs on merge; PROD needs a `prod-*` tag and the manual Application apply (gitops `docs/prod-promotion-runbook.md`). This landed as `ncsa-caps-rse/crossmatch-service-k8s-gitops!68` (DEV) and `!69` (PROD, tag `prod-2026-12-15`).

The app's own default, `LASAIR_TOPIC` in `crossmatch/project/settings.py`, only matters when the environment does not set it; DEV and PROD always set it from the gitops values.

## Why This Works

The consumer subscribes by topic name, so it can only follow a rename through configuration. The switch also recovers the missed nights: our consumer groups have no committed offset on a new topic, and the `lasair` client library starts new groups at the oldest retained message (`auto.offset.reset: smallest`). In December 2026 that backfilled about 8,300 deliveries on each cluster in a few minutes. Every one of those objects had already arrived through another broker, so no crossmatch results were lost; only Lasair's own delivery records were.

Lasair keeps about 7 days of messages, so the switch has to happen within a week of the first missed night to backfill it.

## Prevention

- The next renewal email arrives about 180 days after the last save; the December 2026 save puts it around mid-June 2027. After renewing, list the account's `lasair_366*` topics straight away and update the gitops value in the same sitting, rather than waiting for `BrokerSilent`.
- When Lasair goes quiet on both clusters at once, check for a renamed topic before debugging the consumer or the network.

## Related Issues

- `docs/solutions/runtime-errors/consumer-loop-stale-db-connection.md`: a different way a consumer can look healthy while ingesting nothing.
- `docs/solutions/conventions/argocd-apps-applied-manually.md`: why the PROD half of the fix needs a manual apply.
