# Runbook: rolling out the Fink broker

Fink is a fourth Rubin broker. The service reads Fink's livestream topic
`remove_unlikely_transients` over plain Kafka and applies its own reliability
cut (`MIN_DIASOURCE_RELIABILITY`) to each message, as it does for Babamul.
Fink is there for redundancy: objects that only one of the other brokers
delivers keep being crossmatched when that broker goes quiet.

This runbook takes Fink from registration to PROD. It covers the Fink
credentials, the gitops changes, one measured DEV night, the PROD promotion and
a PROD night check, and the overlap report that says how much backup Fink
gives.

What the app release that adds Fink contains:

- A switch, `FINK_ENABLED`, off by default. In the chart, `fink_consumer.enabled`
  sets both whether the `fink-consumer` StatefulSet is rendered and the switch,
  as `babamul_consumer.enabled` does for Babamul. With it on, the Brokers page,
  the reliability cuts in service provenance (Fink as service-enforced), the
  chat connector and the `/api/summary` per-broker counts name Fink. With it
  off, Fink is not named as a current broker, but its past deliveries stay
  counted.
- The consumer (`python manage.py run_fink_ingest`, started by
  `entrypoints/run_fink_ingest.sh`). Its settings:

  | Setting | Default | Source |
  |---|---|---|
  | `FINK_KAFKA_SERVER` | empty (the consumer exits) | `fink` secret |
  | `FINK_GROUP_ID` | empty (the consumer exits) | `fink` secret; Fink's login identity |
  | `FINK_USERNAME` | empty | `fink` secret; logged only, not sent to Kafka |
  | `FINK_TOPIC` | `fink_remove_unlikely_transients_lsst` | chart value |
  | `FINK_MAX_PARTITION_FETCH_BYTES` | `1048576` (1 MiB) | chart value |
  | `FINK_OBJECT_URL_TEMPLATE` | `https://lsst.fink-portal.org/{diaObjectId}` | app default; empty means no Fink link |

  A new consumer group starts at the latest offset, so the first night starts
  with no backlog. Offsets are stored only once a message reaches a final
  outcome (at-least-once).
- Three metrics from the consumer, scraped like the other consumers' metrics:
  - `crossmatch_fink_messages_total{outcome}`: messages handled, by outcome
    (`ingested`, `duplicate`, `below_cut`, `no_object`, `undecodable`, `error`).
  - `crossmatch_fink_bytes_total`: bytes received, message key plus value.
  - `crossmatch_fink_consumer_lag_messages{partition}`: per assigned partition,
    the high watermark minus the consumed position, refreshed about once a
    minute.
- A detection count on every broker delivery (`AlertDelivery.detection_count`,
  migration `0015`). Deliveries recorded before the migration carry none.
- A read-only command, `python manage.py fink_overlap_report`, that reports
  how much of the other brokers' objects Fink also delivered.

Everything below happens at Fink, in the gitops repo
(`crossmatch-service-k8s-gitops`), and on the clusters. No step puts a Fink
credential in git in plain text.

## Order matters

1. The `fink` SealedSecret must be in the cluster's sealed-secret template
   (Step 3) **before** that cluster turns the consumer on. It is gated on the
   same switch, so it renders with the consumer; until the controller has
   unsealed it, the pod shows `CreateContainerConfigError`, and it starts on
   its own once the Secret exists. Without the entry the pod never starts.
2. The env-contract checker must know the `fink-consumer` component, and be
   able to skip it while it is switched off, **in the same MR** that moves
   `CONTRACT_REF` to an app commit whose `deploy-contract.yaml` names
   `fink-consumer`. Otherwise every gitops MR fails CI.
3. The image that carries Fink must run on a cluster **before or with** the
   change that turns the consumer on there; older images have no
   `run_fink_ingest.sh`.
4. PROD turns Fink on only **after** a full DEV Rubin night on which the Fink
   consumer keeps up (Step 6). If it does not, PROD stays off.
5. Check the Fink object link in a browser (Step 8) **before** PROD turns Fink
   on, because the link reaches chat-connector users as soon as the switch is
   on.

## Step 1: register with Fink, once per cluster

DEV and PROD need separate credentials, so their consumer groups (their read
positions) never collide. Fill in Fink's registration form once for DEV and
once for PROD:

<https://forms.gle/2td4jysT4e9pkf889>

Ask for Rubin (LSST) livestream access to the `remove_unlikely_transients`
topic. For each cluster, Fink sends a bootstrap server, a username and a group
ID. The livestream uses no password; the group ID is the identity. Keep all
three in the password manager, one entry per cluster. They go into the cluster
only through the sealed secret in Step 3.

## Step 2: confirm the topic name

The app's default `FINK_TOPIC` is `fink_remove_unlikely_transients_lsst`. Confirm
it against Fink's own topic listing with `fink-client`. fink-client is not a
service dependency; install it in a throwaway venv on a workstation:

```bash
python3 -m venv ~/fink-client-venv
~/fink-client-venv/bin/pip install fink-client
```

Configure the client with the DEV server and group ID as Fink's livestream
page describes (<https://doc.lsst.fink-broker.org/services/livestream/>). Its
registration command and flags vary between fink-client versions, so take them
from that page or from `--help` rather than from this runbook. Then list the
Rubin topics:

```bash
~/fink-client-venv/bin/finkctl topic list -survey lsst
```

Expected: a list that includes `fink_remove_unlikely_transients_lsst`. If the
name differs, use the listed name as `fink_consumer.topic` in Step 4. Delete the
venv afterwards (`rm -r ~/fink-client-venv`), and remove the configuration
file the client wrote (its location is in Fink's docs), since it holds the
group ID.

## Step 3: seal the `fink` secret for DEV and PROD

The secret is named `fink` and has three keys: `FINK_KAFKA_SERVER`,
`FINK_GROUP_ID` and `FINK_USERNAME`. Seal it against each cluster's own
controller, with that cluster's credentials (gitops `docs/kubeseal-workflow.md`).

DEV:

```bash
cd ../crossmatch-service-k8s-gitops
export KUBECONFIG=<path to PHY260484-crossmatch-dev.kubeconfig>
read -r  -p 'DEV Fink bootstrap server: ' FINK_KAFKA_SERVER
read -rs -p 'DEV Fink group ID: ' FINK_GROUP_ID; echo
read -r  -p 'DEV Fink username: ' FINK_USERNAME
kubectl -n crossmatch-service create secret generic fink \
  --from-literal=FINK_KAFKA_SERVER="$FINK_KAFKA_SERVER" \
  --from-literal=FINK_GROUP_ID="$FINK_GROUP_ID" \
  --from-literal=FINK_USERNAME="$FINK_USERNAME" \
  --dry-run=client -o yaml \
| kubeseal --controller-name sealed-secrets --controller-namespace kube-system \
    --scope namespace-wide --format yaml
unset FINK_KAFKA_SERVER FINK_GROUP_ID FINK_USERNAME
```

Expected: a `SealedSecret` named `fink` whose `encryptedData` has the three keys,
each an `Ag...` string. Nothing in plain text.

Add it to `apps/crossmatch-service/templates/sealedsecret-dev.yaml` in the same
shape as the `babamul` entry there, gated on the switch:

```yaml
{{- if .Values.fink_consumer.enabled }}
# Fink livestream credentials (rendered only when fink_consumer.enabled). The
# group id is Fink's login identity; DEV and PROD have separate registrations.
---
apiVersion: bitnami.com/v1alpha1
kind: SealedSecret
metadata:
  annotations:
    sealedsecrets.bitnami.com/namespace-wide: "true"
  name: fink
spec:
  encryptedData:
    FINK_GROUP_ID: <from the kubeseal output>
    FINK_KAFKA_SERVER: <from the kubeseal output>
    FINK_USERNAME: <from the kubeseal output>
  template:
    metadata:
      annotations:
        sealedsecrets.bitnami.com/namespace-wide: "true"
      name: fink
{{- end }}
```

Add `fink: FINK_KAFKA_SERVER, FINK_GROUP_ID, FINK_USERNAME (when
fink_consumer.enabled)` to the key list in the file's header comment.

PROD: repeat with the PROD kubeconfig and the PROD credentials, into
`templates/sealedsecret-prod.yaml`. A value sealed for DEV does not decrypt on
PROD.

Also add a `fink` row to the table in gitops `docs/kubeseal-workflow.md` and
to `docs/secret-inventory.md`.

## Step 4: gitops chart, checker and image (Fink still off)

One MR, on a branch:

```bash
cd ../crossmatch-service-k8s-gitops
git switch main && git pull
git switch -c feat/fink-consumer
```

### 4a. Values

In `apps/crossmatch-service/values.yaml`, after `babamul_consumer`, add a block
that mirrors the app chart's (`kubernetes/charts/crossmatch-service/values.yaml`
in the app repo). `enabled: false` must be written out: the env-contract
checker skips a switched-off component only when the merged values say
`enabled: false` explicitly.

```yaml
fink_consumer:
  # Off by default; enabled per environment. Needs the 'fink' secret
  # (FINK_KAFKA_SERVER, FINK_GROUP_ID, FINK_USERNAME). Fink's group id is its
  # login identity, so it lives in the secret, not here. The same value sets
  # FINK_ENABLED in provenance.env, so every pod agrees with the consumer.
  # The consumer applies MIN_DIASOURCE_RELIABILITY itself.
  enabled: false
  replicaCount: 1
  service:
    host: "fink-consumer"
  topic: "fink_remove_unlikely_transients_lsst"
  # Bytes per partition per fetch. Fink messages carry image cutouts; fetches
  # much above ~2 MB have timed out on slow links. Tuned on DEV (app runbook
  # docs/runbooks/fink-rollout.md).
  max_partition_fetch_bytes: "1048576"
  resources:
    requests:
      cpu: '500m'
      memory: 100Mi
    limits:
      cpu: '2'
      memory: 2Gi
```

### 4b. Env helpers

In `apps/crossmatch-service/templates/_helpers.yaml`, add a `fink.env` block after
`babamul.env`:

```yaml
{{- define "fink.env" -}}
- name: FINK_KAFKA_SERVER
  valueFrom:
    secretKeyRef:
      key: FINK_KAFKA_SERVER
      name: fink
- name: FINK_GROUP_ID
  valueFrom:
    secretKeyRef:
      key: FINK_GROUP_ID
      name: fink
- name: FINK_USERNAME
  valueFrom:
    secretKeyRef:
      key: FINK_USERNAME
      name: fink
- name: FINK_TOPIC
  value: {{ .Values.fink_consumer.topic | quote }}
- name: FINK_MAX_PARTITION_FETCH_BYTES
  value: {{ .Values.fink_consumer.max_partition_fetch_bytes | quote }}
{{- end }}
```

and the switch in the `provenance.env` block, after `PITTGOOGLE_ENABLED`:

```yaml
# The one Fink switch, as for Babamul: it lists Fink (service-enforced cut) in
# the reliability-cut provenance and the broker lists, so every pod that
# reports them must agree with whether the fink-consumer is deployed.
- name: FINK_ENABLED
  value: {{ .Values.fink_consumer.enabled | quote }}
```

Unlike the app repo's chart, the gitops `fink.env` does not set `FINK_ENABLED`:
the consumer also includes `provenance.env`, and defining it in both would
emit it twice.

### 4c. StatefulSet

In `apps/crossmatch-service/templates/statefulset.yaml`, add a block after the
Babamul one. Copy the gitops Babamul block, not the app chart's: it carries the
`app.kubernetes.io/monitored: "true"` label that the metrics scrape selects,
`metrics.env`, the scheduling include and `writerReplicas`.

```yaml
{{- if .Values.fink_consumer.enabled }}
---
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: {{ .Values.fink_consumer.service.host | quote }}
  {{- with .Values.common.annotations }}
  annotations:
    {{- toYaml . | nindent 4 }}
  {{- end }}
spec:
  replicas: {{ include "crossmatch-service.writerReplicas" (list . .Values.fink_consumer.replicaCount) }}
  serviceName: {{ .Values.fink_consumer.service.host | quote }}
  selector:
    matchLabels:
      app: {{ .Values.fink_consumer.service.host | quote }}
  template:
    metadata:
      labels:
        app: {{ .Values.fink_consumer.service.host | quote }}
        app.kubernetes.io/component: fink-consumer
        app.kubernetes.io/part-of: crossmatch-service
        app.kubernetes.io/monitored: "true"
    spec:
      {{- include "crossmatch-service.scheduling" . | nindent 6 }}
      containers:
      - name: fink-consumer
        image: {{ .Values.common.image.repo }}:{{ .Values.common.image.tag }}
        imagePullPolicy: {{ .Values.common.image.imagePullPolicy }}
        command:
        - /bin/bash
        - -c
        - bash entrypoints/run_fink_ingest.sh
        env:
          {{- include "common.env" . | nindent 10 }}
          {{- include "django.env" . | nindent 10 }}
          {{- include "db.env" . | nindent 10 }}
          {{- include "valkey.env" . | nindent 10 }}
          {{- include "celery.env" . | nindent 10 }}
          {{- include "provenance.env" . | nindent 10 }}
          {{- include "fink.env" . | nindent 10 }}
          {{- include "metrics.env" . | nindent 10 }}
        ports:
        - name: metrics
          containerPort: {{ .Values.metrics.port }}
        {{- with .Values.fink_consumer.resources }}
        resources:
          {{- toYaml . | nindent 10 }}
        {{- end }}
{{- end }}
```

`provenance.env` also carries `MIN_DIASOURCE_RELIABILITY`, which the consumer
needs for its cut.

### 4d. Env-contract checker and contract ref

In `ci/check_env_contract.py`, add `fink-consumer` to both maps:

```python
KNOWN_COMPONENTS = {
    ...
    "babamul-consumer": "babamul-consumer",
    "fink-consumer": "fink-consumer",
    ...
}

SWITCHABLE_COMPONENTS = {
    "pittgoogle-consumer": "pittgoogle_consumer",
    "babamul-consumer": "babamul_consumer",
    "fink-consumer": "fink_consumer",
}
```

In `.gitlab-ci.yml`, move `CONTRACT_REF` to the app's merged commit that added
the Fink entries to `deploy-contract.yaml`:

```bash
cd ../crossmatch-service
git fetch upstream main
git log --oneline -1 upstream/main -- deploy-contract.yaml
git rev-parse <short-sha from the line above>
```

Expected: the merge commit of the Fink PR. Paste the full SHA as
`CONTRACT_REF`.

### 4e. Image

Bump `common.image.tag` in `apps/crossmatch-service/values-dev.yaml` to the app
release that carries Fink, and `image.tag` in `apps/dask/values-dev.yaml` to the
same tag (the two stay in lockstep). The release adds migration `0015`; the
consumers' `locked_init` applies it on start, with no manual step.

### 4f. Render checks

```bash
cd ../crossmatch-service-k8s-gitops
helm template t apps/crossmatch-service -f apps/crossmatch-service/values.yaml \
  -f apps/crossmatch-service/values-dev.yaml | grep -c 'name: fink-consumer'
```

Expected: `0` (Fink still off on DEV).

```bash
helm template t apps/crossmatch-service -f apps/crossmatch-service/values.yaml \
  -f apps/crossmatch-service/values-dev.yaml --set fink_consumer.enabled=true \
  | grep -A1 'name: FINK_ENABLED' | sort | uniq -c
helm template t apps/crossmatch-service -f apps/crossmatch-service/values.yaml \
  -f apps/crossmatch-service/values-dev.yaml --set fink_consumer.enabled=true \
  | grep -E 'name: (fink-consumer|fink)$|run_fink_ingest'
```

Expected: one `- name: FINK_ENABLED` line per workload that includes
`provenance.env`, each followed by `value: "true"`, and no workload with it
twice; the second command shows the StatefulSet, the container, the
SealedSecret and the entrypoint.

Run the checker the way CI does, against the contract at the new
`CONTRACT_REF`:

```bash
git -C ../crossmatch-service show <CONTRACT_REF>:deploy-contract.yaml > /tmp/deploy-contract.yaml
python3 ci/check_env_contract.py --contract /tmp/deploy-contract.yaml \
  --chart apps/crossmatch-service \
  --values apps/crossmatch-service/values.yaml \
  --values apps/crossmatch-service/values-dev.yaml
```

Expected: it passes and prints that `fink-consumer` was skipped as switched off.

Commit, push, and open the MR on the canonical gitops project. The
`env-contract` job must pass before merging. DEV syncs on merge, with the new
image and Fink still off.

## Step 5: turn Fink on on DEV

Do this in the daytime, so the consumer is running before the first full night
you will measure. In `apps/crossmatch-service/values-dev.yaml`:

```yaml
fink_consumer:
  enabled: true
```

If Step 2 found a different topic name, add `topic: "<name>"` here (and in
`values-prod.yaml` later). Merge; DEV syncs.

Check the consumer and the switch:

```bash
export KUBECONFIG=<path to PHY260484-crossmatch-dev.kubeconfig>
kubectl -n crossmatch-service get statefulset fink-consumer
kubectl -n crossmatch-service logs statefulset/fink-consumer --since=30m \
  | grep -E 'Connecting to Fink|Listening for Fink|Fink rejected|not configured'
for d in deploy/web statefulset/celery-worker statefulset/fink-consumer; do
  echo "$d: $(kubectl -n crossmatch-service exec $d -- printenv FINK_ENABLED)"
done
```

Expected: `READY 1/1`; a `Connecting to Fink Kafka broker...` line naming the
topic and `max_partition_fetch_bytes`, then `Listening for Fink alerts...`, and
no `Fink rejected the consumer configuration` or `Fink consumer is not
configured`; `true` for each workload.

A `Fink rejected the consumer configuration` line means the group ID or the
topic grant is wrong: check the sealed values against the registration. The pod
restarts until it is fixed.

Once Rubin is observing, confirm the metrics reach Prometheus (Step 6 sets up
`promq`):

```bash
promq 'sum by (outcome) (crossmatch_fink_messages_total)'
promq 'count(crossmatch_fink_consumer_lag_messages)'
```

Expected: non-zero `ingested`, `duplicate` or `below_cut` counts, and the number
of partitions assigned.

Expect `AllBrokersSilent` to stay quiet on DEV for 48 hours after
`fink-consumer` is created: its age gate uses the youngest consumer
StatefulSet.

## Step 6: the DEV measurement night

Fink messages carry image cutouts (about 187 KB each in an earlier
measurement, 284 KB on average on the first DEV night), and the link from
Jetstream2 to Fink had not been measured. This night decides whether PROD can
take Fink. The DEV results are under "Rollout record" at the end.

### Querying Prometheus

Either open the DEV Prometheus UI (<https://prometheus.crossmatch-dev.scimma.org>,
behind CILogon) and paste each query into the Graph tab, or port-forward and
query from a shell:

```bash
export KUBECONFIG=<path to PHY260484-crossmatch-dev.kubeconfig>
kubectl -n monitoring port-forward svc/prometheus-operated 9090:9090 &
promq() { curl -sG localhost:9090/api/v1/query --data-urlencode "query=$1" \
  | python3 -c 'import json,sys; [print(r["metric"], r["value"][1]) for r in json.load(sys.stdin)["data"]["result"]]'; }
promr() { curl -sG localhost:9090/api/v1/query_range --data-urlencode "query=$1" \
  --data-urlencode "start=$(date -u -d '16 hours ago' +%s)" --data-urlencode "end=$(date -u +%s)" \
  --data-urlencode step=1800 \
  | python3 -c 'import json,sys,datetime; [print(datetime.datetime.fromtimestamp(float(t), datetime.timezone.utc).strftime("%H:%MZ"), v) for r in json.load(sys.stdin)["data"]["result"] for t,v in r["values"]]'; }
```

If `svc/prometheus-operated` does not exist, find the Prometheus service with
`kubectl -n monitoring get svc | grep prometheus`. Stop the port-forward with
`kill %1` when done.

Run the queries the morning after the night (the `16h` windows cover the
evening before through the morning).

### What to read

Volume, per hour, by outcome:

```bash
promr 'sum(increase(crossmatch_fink_messages_total[1h]))'
promq 'sum by (outcome) (increase(crossmatch_fink_messages_total[16h]))'
promq 'max_over_time(sum(increase(crossmatch_fink_messages_total[1h]))[16h:15m])'
```

Bandwidth, in bytes per second, and the mean message size:

```bash
promr 'sum(rate(crossmatch_fink_bytes_total[5m]))'
promq 'max_over_time(sum(rate(crossmatch_fink_bytes_total[5m]))[16h:5m])'
promq 'sum(increase(crossmatch_fink_bytes_total[16h])) / sum(increase(crossmatch_fink_messages_total[16h]))'
```

Lag, summed over partitions, across the night:

```bash
promr 'sum(crossmatch_fink_consumer_lag_messages)'
promq 'max_over_time(sum(crossmatch_fink_consumer_lag_messages)[16h:1m])'
promq 'sum(crossmatch_fink_consumer_lag_messages)'
```

Fink's first deliveries against its re-deliveries. `new` counts objects Fink
delivered for the first time, whether or not another broker had already
delivered them; `duplicate` counts Fink delivering an object it had already
delivered (a later detection). Neither measures overlap with the other brokers:

```bash
promq 'sum by (result) (increase(crossmatch_alerts_ingested_total{broker="fink"}[16h]))'
```

Overlap with the other brokers, for every object Fink has delivered so far (how
many another broker also delivered, by broker, and how many only Fink did):

```bash
kubectl -n crossmatch-service exec statefulset/celery-worker -- python manage.py shell -c \
  "from core.models import AlertDelivery as D; from django.db.models import Count; f=set(D.objects.filter(broker='fink').values_list('alert_id', flat=True)); o=D.objects.filter(alert_id__in=f).exclude(broker='fink'); print(len(f), len(f-set(o.values_list('alert_id', flat=True))), list(o.values('broker').annotate(n=Count('alert_id', distinct=True))))"
```

Expected: the number of Fink objects, the number only Fink delivered, then a
list of `{'broker': ..., 'n': ...}` counts. The overlap report (Step 12) is the
measure that counts; it needs a day for Fink's later deliveries to land, so run
it the day after the night, not the morning of it.

Consumer health:

```bash
kubectl -n crossmatch-service get pod fink-consumer-0 \
  -o jsonpath='{.status.containerStatuses[0].restartCount}{"\n"}'
kubectl -n crossmatch-service logs statefulset/fink-consumer --since=16h \
  | grep -cE 'Fink Kafka error|Fink consumer error, reconnecting'
promq 'sum(rate(container_cpu_usage_seconds_total{namespace="crossmatch-service",container="fink-consumer"}[5m]))'
```

Record, for the night: total and peak-hour messages, the outcome split, peak
and typical bytes per second, mean message size, peak summed lag, summed lag at
the end of the night, new versus duplicate, restarts and error-line count.

### The keeps-up rule

The consumer keeps up when the summed lag
(`sum(crossmatch_fink_consumer_lag_messages)`):

- does not grow across the night: in the half-hourly `promr` series it may rise
  and fall with the alert rate, but it does not climb from one hour to the next
  through the night; and
- returns near zero by morning: at the end of the night it is no more than a
  few minutes' worth of the peak hourly message rate.

If the lag climbs steadily through the night, or is still large in the
morning, the consumer does not keep up. **PROD stays off.** Record the numbers
above with the finding, then try Step 7 and measure another night. Fink keeps
alerts for several days, so a backlog from one night is read later rather than
lost, but a consumer that is always behind is not a backup.

## Step 7: tune the fetch limit (only if needed)

`fink_consumer.max_partition_fetch_bytes` caps the bytes fetched per partition
per request. It is a chart value, so changing it needs no app release: edit
`values-dev.yaml`, merge, and the consumer restarts with the new value (its
`Connecting to Fink Kafka broker...` log line shows the value in use).

- Error lines (`Fink Kafka error` with a timeout, or `Fink consumer error,
  reconnecting`) during the night, with bytes per second well below what the
  night needed: fetches are too large for the link. Halve the value
  (`524288`, then `262144`, then `131072`).
- No errors, but lag grows while bytes per second sit flat at a ceiling: the
  link is the limit; a smaller fetch will not help. Record it as the link's
  capacity; that is a finding for PROD, not something to tune away.
- No errors, bytes per second well below the ceiling, lag grows, and the CPU
  query sits near the container's 2-core limit: the consumer is CPU-bound.
  Raise `fink_consumer.resources.limits.cpu`, or set `replicaCount: 2` so two
  pods share the partitions in the same group.
- Do not raise the fetch limit above about 2 MB; larger fetches have exceeded
  librdkafka's 60 s fetch timeout on a slow link.

Put the value that works in `values-prod.yaml` too when promoting (Step 10).

## Step 8: check the Fink object link in a browser

The chat connector offers a Fink link for each object while Fink is on:
`FINK_OBJECT_URL_TEMPLATE`, default `https://lsst.fink-portal.org/{diaObjectId}`,
taken from Fink's API docs. The portal renders in the browser, so an HTTP status
check proves nothing; check the page content.

Get a diaObjectId Fink delivered on DEV:

```bash
export KUBECONFIG=<path to PHY260484-crossmatch-dev.kubeconfig>
kubectl -n crossmatch-service exec statefulset/celery-worker -- python manage.py shell -c \
  "from core.models import AlertDelivery; print(list(AlertDelivery.objects.filter(broker='fink').order_by('-ingest_time').values_list('alert__lsst_diaObject_diaObjectId', flat=True)[:3]))"
```

Expected: a list of three large integers.

In a browser, open `https://lsst.fink-portal.org/<one of those ids>` and
`https://lsst.fink-portal.org/1` (an id that does not exist). Pass when the
first shows that object's page (its id, light curve or detections) and the
second shows Fink's not-found or empty view.

If the pattern is wrong, find the right one on Fink's portal, then set it for
the web workload (which serves the chat connector) in the gitops chart, as an
env entry under `web.env` in `templates/_helpers.yaml`:

```yaml
- name: FINK_OBJECT_URL_TEMPLATE
  value: "<the working pattern, with {diaObjectId}>"
```

If no pattern works, set the value to `""`; the service then offers no Fink
link. Do this before Step 10.

## Step 9: check `BrokerSilent` for Fink

No rule change is needed. `BrokerSilent` (gitops
`apps/monitoring/templates/prometheusrule-pipeline.yaml`) is a morning-after
check: once a day, from 13:00Z, it flags any deployed consumer, Fink and Babamul
included, that delivered nothing for a night Rubin observed or stopped
partway through it. A consumer created during the day is not judged until it
has run through a whole night's delivery window. Its settings and their
calibration are under `alerts.pipeline.brokerSilentCheck` in the gitops
`apps/monitoring/values.yaml`.

After the first full DEV night (with the port-forward from Step 6):

```bash
promq 'max_over_time(ALERTS{alertname="BrokerSilent",broker="fink"}[24h])'
```

- No result: the check judged Fink's night and found it delivering. Nothing to
  do.
- A result: the Fink consumer missed the night or stopped partway. That is a
  true alarm; fix the consumer (Steps 6 and 7) rather than changing the rule.

## Step 10: promote to PROD

Only after a DEV night that keeps up (Step 6), and after Steps 8 and 9.

In `apps/crossmatch-service/values-prod.yaml`:

```yaml
fink_consumer:
  # Separate Fink registration from DEV; the group id is in the 'fink'
  # SealedSecret in templates/sealedsecret-prod.yaml. A new group starts at the
  # latest offset.
  enabled: true
```

plus any `topic` or `max_partition_fetch_bytes` that DEV settled on. In the
same MR, bump `common.image.tag` in `values-prod.yaml` and `image.tag` in
`apps/dask/values-prod.yaml` to the Fink release, if PROD is not on it yet.

Promote with a new PROD tag per gitops `docs/prod-promotion-runbook.md`. The
release adds migration `0015`, so record the promotion as roll-forward-only
(step 1 of that runbook): moving the tag back does not remove the column.

Then check PROD as in Step 5, with the PROD kubeconfig:

```bash
export KUBECONFIG=<path to PHY260484-crossmatch-prod.kubeconfig>
kubectl -n crossmatch-service get statefulset fink-consumer
kubectl -n crossmatch-service logs statefulset/fink-consumer --since=30m \
  | grep -E 'Connecting to Fink|Listening for Fink|Fink rejected|not configured'
kubectl -n crossmatch-service exec deploy/web -- printenv FINK_ENABLED
```

Expected: `READY 1/1`, the two startup lines and no rejection, and `true`.
Open <https://crossmatch.scimma.org/brokers>; Fink is listed with its topic.

Note the UTC time the PROD consumer started; Step 12 needs it.

## Step 11: check the first full PROD night

The morning after Fink's first full Rubin night on PROD, run the Step 6 queries
against PROD Prometheus (<https://prometheus.crossmatch.scimma.org>, or the same
port-forward with the PROD kubeconfig), and apply the keeps-up rule:

```bash
export KUBECONFIG=<path to PHY260484-crossmatch-prod.kubeconfig>
kubectl -n monitoring port-forward svc/prometheus-operated 9090:9090 &
promr 'sum(crossmatch_fink_consumer_lag_messages)'
promq 'max_over_time(sum(crossmatch_fink_consumer_lag_messages)[16h:1m])'
promq 'sum(crossmatch_fink_consumer_lag_messages)'
promq 'sum by (outcome) (increase(crossmatch_fink_messages_total[16h]))'
promq 'max_over_time(sum(rate(crossmatch_fink_bytes_total[5m]))[16h:5m])'
kill %1
```

Pass: the summed lag does not climb through the night and is near zero in the
morning. Keep these numbers with the overlap report from Step 12. If PROD falls
behind where DEV did not, turn Fink off on PROD (below) and compare the two
clusters' bytes per second and CPU before trying again.

## Step 12: the overlap report

`fink_overlap_report` says how much backup Fink gives. It selects objects by
event time (their first detection) in a window, counts every delivery of those
objects whenever it arrived, and reports, for objects with at least two
detections by ANTARES, Lasair or Babamul counts:

- what share of the objects any of ANTARES, Lasair and Babamul delivered Fink
  also delivered;
- for each of those three, what share of the objects only that broker delivered
  Fink also delivered;
- an unknown-detection-count bucket (Lasair supplies no count, and deliveries
  from before migration `0015` carry none), shown without the two-detection
  rule;
- how many objects only Fink delivered.

There is no pass mark; the numbers inform whether to keep Fink.

Start the window after the PROD consumer started (Step 10), so every object in
it was first detected while Fink was being read. End it at least a day before
you run the report, because Fink usually delivers later than the
first-detection brokers. Noon UTC falls between Rubin nights. For example, with
Fink switched on on PROD during the day of 2027-01-05 (UTC), run on 2027-01-09:

```bash
export KUBECONFIG=<path to PHY260484-crossmatch-prod.kubeconfig>
kubectl -n crossmatch-service exec statefulset/celery-worker -- \
  python manage.py fink_overlap_report --since 2027-01-06T12:00:00Z --until 2027-01-08T12:00:00Z
```

Expected: a table headed `Fink overlap report`, rows for `ANTARES, Lasair or
Babamul`, `only ANTARES`, `only Lasair`, `only Babamul` and `unknown detection
count (any)` with object counts, how many Fink also delivered and the share,
then `Objects only Fink delivered: <n>`. A share shows `-` when its bucket is
empty.

Without `--since` and `--until`, the report covers the 24 hours ending one day
before now. Times without an offset are read as UTC. The command only reads.

Keep the report with the PROD night check from Step 11.

## Turning Fink off

1. Set `fink_consumer.enabled: false` in the cluster's overlay (DEV
   `values-dev.yaml`; PROD `values-prod.yaml` plus a promotion tag). The
   StatefulSet and the `fink` SealedSecret stop rendering, and every pod reads
   `FINK_ENABLED=false`.
2. The Brokers page, provenance and the chat connector stop naming Fink.
   Fink's past deliveries stay counted in `/api/summary` and lookups.
3. Nothing is billed, so there is nothing to delete at Fink. Keep the
   credentials in the password manager.
4. Turning it back on with the same group resumes from the last committed
   offset if Fink still holds it (several days), so expect a backlog burst and
   lag that falls over the next hours. If that offset is no longer held, the
   consumer starts at the latest message and the gap is not recovered.

## Rollout record

### DEV night 1 (2026-12-15 to 2026-12-16), Step 6: keeps up

Read at 10:40Z on 2026-12-16. Fink delivered from about 03:00Z to 08:30Z, in
the same half-hour bursts as Lasair and Babamul.

| Measure | Value |
|---|---|
| Fink messages | about 1,030: 590 ingested, 388 re-deliveries, 52 below the cut |
| Peak hour | about 707 messages |
| Peak bandwidth | 386 KB/s |
| Mean message size | 284 KB |
| Summed lag | peak 2, 0 at the end of the night |
| Restarts, error lines | 0, 0 |
| Consumer resources | at most 0.03 CPU core and 156 MB |

Every object Fink delivered had already been delivered by another broker (647
of 648 by Lasair), and none was first detected that night, while the other
brokers delivered 2,089 objects that were. This is consistent with the
first-detection gap accepted when choosing `remove_unlikely_transients`. The
overlap report run the same morning showed 0% everywhere, as expected before
Fink's later deliveries land.

### Step 8: Fink object link (2026-12-16): passed

A Fink object link for a diaObjectId from a DEV delivery opened that object's
page on Fink's portal. The default `FINK_OBJECT_URL_TEMPLATE` stays; no gitops
override is needed.

### Step 9: `BrokerSilent` (2026-12-16): keep Fink in the rule

`fink-consumer` stays covered by `BrokerSilent`, with no change to the rule.

Superseded on 2026-12-17: `BrokerSilent` became a morning-after check that
covers every deployed consumer; see Step 9.

### DEV overlap report (2026-12-16 to 2026-12-17)

Run on 2026-12-20 for the window 2026-12-16T12:00Z to 2026-12-17T12:00Z, three
days after it closed, so Fink's later deliveries had landed.

| Objects delivered by | Objects | Fink also | Share |
|---|---|---|---|
| ANTARES, Lasair or Babamul | 4,521 | 920 | 20.3% |
| only ANTARES | 2 | 1 | 50.0% |
| only Lasair | 0 | 0 | - |
| only Babamul | 134 | 0 | 0.0% |
| unknown detection count (any) | 502 | 141 | 28.1% |

Objects only Fink delivered: 0.

### Step 10: PROD promotion (2026-12-17)

Fink was switched on on PROD with gitops tag `prod-2026-12-17`. The PROD
consumer started at 15:20:29Z on 2026-12-17.

### Step 11: PROD night check (read 2026-12-20): keeps up

The first full PROD night (2026-12-17 to 2026-12-18) was not read in time;
the 16-hour queries no longer covered it. These figures are for the night of
2026-12-19 to 2026-12-20, read at about 14:50Z on 2026-12-20.

| Measure | Value |
|---|---|
| Fink messages (16 h) | about 357: 319 ingested, 10 re-deliveries, 28 below the cut |
| Peak bandwidth | 97 KB/s |
| Summed lag | 0 at every hourly reading through the night, 0 at the end |
| Restarts | 0 |

### Step 12: PROD overlap report (2026-12-18 to 2026-12-19)

Run on 2026-12-20 for the window 2026-12-18T12:00Z to 2026-12-19T12:00Z, which
starts after the PROD consumer started. That night was large: about 54,900
Alerts by observation time.

| Objects delivered by | Objects | Fink also | Share |
|---|---|---|---|
| ANTARES, Lasair or Babamul | 22,796 | 1,796 | 7.9% |
| only ANTARES | 196 | 33 | 16.8% |
| only Lasair | 0 | 0 | - |
| only Babamul | 3,873 | 6 | 0.2% |
| unknown detection count (any) | 11,999 | 67 | 0.6% |

Objects only Fink delivered: 6.

Fink's share is lower on PROD's large night than in DEV's smaller window
(7.9% against 20.3%). In both windows Fink delivered almost none of the objects
only Babamul delivered.
