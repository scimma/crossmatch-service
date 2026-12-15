# Runbook: switching Pitt-Google off (and back on)

Pitt-Google delivers alerts through a Google Cloud Pub/Sub subscription that
lives in our GCP project, so we pay for it. This runbook stops those charges on
DEV and PROD while keeping Pitt-Google a configuration choice. It also covers
turning it back on.

What the app does once the switch is off (`PITTGOOGLE_ENABLED=false`):

- The `pittgoogle-consumer` StatefulSet is not rendered at all, because the
  chart value `pittgoogle_consumer.enabled` controls both the consumer and the
  switch.
- The web Brokers page, the service provenance's reliability cuts, and the chat
  connector stop naming Pitt-Google as a current broker.
- Past Pitt-Google deliveries stay visible. `/api/summary` still counts
  Pitt-Google for any window it delivered in, `broker=pittgoogle` still works,
  and per-object lookups still list it.

The app change ships in the crossmatch-service release that adds
`PITTGOOGLE_ENABLED`. Everything below happens in the gitops repo
(`crossmatch-service-k8s-gitops`), on the clusters, and in GCP.

## Order matters

1. The gitops chart must emit `PITTGOOGLE_ENABLED` **before** any cluster runs
   the new image. The app defaults the switch to off. If a cluster runs the new
   image while its chart does not set the variable, a still-running Pitt-Google
   consumer keeps ingesting, but provenance stops listing Pitt-Google. Every
   batch crossmatched in that window then records a provenance set without
   Pitt-Google's reliability cut.
2. The env-contract checker must tolerate an un-rendered consumer **before**
   the DEV overlay turns the consumer off, or every gitops MR fails CI.
3. Delete a subscription only **after** that cluster's consumer is gone. A
   running consumer recreates its subscription when it starts or retries.

## Step 1: gitops chart emits the switch (consumer still on)

In `apps/crossmatch-service/templates/_helpers.yaml`, add the switch next to
`BABAMUL_ENABLED` in the `provenance.env` block:

```yaml
- name: PITTGOOGLE_ENABLED
  value: {{ .Values.pittgoogle_consumer.enabled | quote }}
```

Every workload that reports broker lists (web, celery-worker, celery-beat,
flower) and the Pitt-Google consumer already include `provenance.env`, so this
one block is enough. Do not also add the variable to `pittgoogle.env`; the
consumer would then define it twice. Leave `pittgoogle_consumer.enabled: true`
in `values.yaml` for now.

Check the render locally:

```bash
cd ../crossmatch-service-k8s-gitops
git switch -c feat/pittgoogle-switch-env main
helm template t apps/crossmatch-service -f apps/crossmatch-service/values.yaml \
  -f apps/crossmatch-service/values-dev.yaml | grep -A1 'name: PITTGOOGLE_ENABLED' | sort | uniq -c
```

Expected: several `value: "true"` lines, one per workload that includes those
blocks, and no `"false"`.

Open the MR and merge it. DEV syncs on merge. Then confirm on DEV that the
running pods carry the variable:

```bash
export KUBECONFIG=<path to PHY260484-crossmatch-dev.kubeconfig>
for d in deploy/web statefulset/celery-worker statefulset/pittgoogle-consumer; do
  echo "$d: $(kubectl -n crossmatch-service exec $d -- printenv PITTGOOGLE_ENABLED)"
done
```

Expected: `true` for each. If a workload name differs, list them with
`kubectl -n crossmatch-service get deploy,statefulset`.

Promote the same commit to PROD with the usual promotion tag
(`docs/prod-promotion-runbook.md` in the gitops repo), and run the same check
with the PROD kubeconfig.

## Step 2: env-contract checker tolerates an absent component

`ci/check_env_contract.py` reads each contract component's env from the
render. A component that is not rendered at all, such as `pittgoogle-consumer`
once it is switched off, currently reports every one of its variables as
missing. Make the checker skip a contract component only when its chart value
switches it off (for `pittgoogle-consumer`, `pittgoogle_consumer.enabled:
false`), and print a line saying it was skipped. Any other component missing
from the render must still fail the check, so a workload that disappears by
accident (a template error, a values typo) is caught rather than skipped.

In the same MR, bump `CONTRACT_REF` in `.gitlab-ci.yml` to the app's merged
commit that added `PITTGOOGLE_ENABLED` to `deploy-contract.yaml`:

```bash
cd ../crossmatch-service
git fetch upstream main
git log --oneline -1 upstream/main -- deploy-contract.yaml
```

Expected: the merge commit of the Pitt-Google switch PR. Use its full SHA
(`git rev-parse <short-sha>`).

The env-contract job must pass on the MR before you merge it.

## Step 3: turn the consumer off and roll the new image

Do this in the daytime, after the last Rubin night's alerts have all been
crossmatched (no alerts left ingested or queued but not yet matched). A
Pitt-Google alert ingested before the switch-off but crossmatched after it is
recorded with provenance that leaves out Pitt-Google's reliability cut, because
the workers then read the switch as off. With nothing queued, no object is
affected. Check from the DEV (or PROD) database:

```bash
kubectl -n crossmatch-service exec statefulset/celery-worker -- python manage.py shell -c \
  "from core.models import Alert; print(Alert.objects.filter(status__in=[Alert.Status.INGESTED, Alert.Status.QUEUED]).count())"
```

Expected: `0`. If not, wait for the next batch (they run about every 15
minutes) and check again.

DEV first. In `apps/crossmatch-service/values-dev.yaml`:

```yaml
pittgoogle_consumer:
  enabled: false
  subscription: "scimma-crossmatch-dev-lsst-alerts-json"
```

In the same MR, bump `common.image.tag` to the app release that carries the
switch. Merge; DEV syncs.

PROD: the same change in `values-prod.yaml`, then a promotion tag, per
`docs/prod-promotion-runbook.md`.

## Step 4: confirm the consumer is gone and nothing alerts

```bash
export KUBECONFIG=<path to PHY260484-crossmatch-dev.kubeconfig>
kubectl -n crossmatch-service get statefulset pittgoogle-consumer
```

Expected: `Error from server (NotFound): statefulsets.apps "pittgoogle-consumer" not found`.

```bash
kubectl -n crossmatch-service exec deploy/web -- printenv PITTGOOGLE_ENABLED
```

Expected: `false`.

The consumer alerts (`BrokerConsumerDown`, `BrokerSilent`, `AllBrokersSilent`)
look only at consumer StatefulSets that exist, so none should fire for
Pitt-Google. Check Alertmanager:

```bash
kubectl -n monitoring get svc | grep alertmanager
kubectl -n monitoring port-forward svc/<alertmanager-service> 9093:9093 &
curl -s localhost:9093/api/v2/alerts | python3 -m json.tool | grep -E '"alertname"|"statefulset"'
kill %1
```

Expected: no `BrokerConsumerDown` for `pittgoogle-consumer`.

Repeat with the PROD kubeconfig after the PROD promotion.

## Step 5: delete the Pub/Sub subscriptions

Find our GCP project ID (the project the subscriptions live in). It is stored
in the `gcp-pittgoogle` secret:

```bash
export KUBECONFIG=<path to PHY260484-crossmatch-dev.kubeconfig>
export GCP_PROJECT=$(kubectl -n crossmatch-service get secret gcp-pittgoogle \
  -o jsonpath='{.data.GOOGLE_CLOUD_PROJECT}' | base64 -d)
echo "$GCP_PROJECT"
```

List the subscriptions in our project:

```bash
gcloud pubsub subscriptions list --project="$GCP_PROJECT" \
  --format="table(name, topic)"
```

Expected: rows for `scimma-crossmatch-dev-lsst-alerts-json` and
`scimma-crossmatch-lsst-alerts-json`, both on
`projects/pitt-alert-broker/topics/lsst-alerts-json`. Note any other
subscription on that topic (for example a local-development one such as
`scimma-crossmatch-lsst-alerts-json-reliability-0.6`). This runbook does not
delete those. Decide on each separately, because something else may still
use it.

Delete DEV's subscription once Step 4 confirmed the DEV consumer is gone, and
PROD's once Step 4 confirmed the PROD consumer is gone:

```bash
gcloud pubsub subscriptions delete scimma-crossmatch-dev-lsst-alerts-json --project="$GCP_PROJECT"
gcloud pubsub subscriptions delete scimma-crossmatch-lsst-alerts-json --project="$GCP_PROJECT"
```

Expected for each: `Deleted subscription [projects/<project>/subscriptions/<name>].`

Run the list command again. Neither name should appear. If one reappears
later, a consumer is still running somewhere; find it before deleting again.

Local development: the compose `pittgoogle-consumer` now starts only with
`--profile pittgoogle`, so a plain `docker compose up` cannot recreate a
subscription.

## Step 6: confirm the charges stop

After one billing cycle, open the GCP billing report for the project and
filter by the Pub/Sub service. Charges should be near zero. If they are not,
list the subscriptions again (Step 5): a leftover subscription on Pitt-Google's
topic is the likely cause. Any other Pub/Sub use in the project would also show
up here.

## Turning Pitt-Google back on

1. Set `pittgoogle_consumer.enabled: true` in the cluster's overlay (DEV
   `values-dev.yaml`, PROD `values-prod.yaml` plus a promotion tag). The
   `gcp-pittgoogle` sealed secret stays in place, so no secret work is needed.
2. On sync, the consumer starts and recreates its subscription (with the
   attribute filter and reliability transform) in our project. Charges resume
   from then on.
3. Alerts Pitt-Google published while the switch was off are not recovered. A
   new subscription starts from the time it is created.
4. Confirm `printenv PITTGOOGLE_ENABLED` is `true` on the web pod and that the
   Brokers page lists Pitt-Google again.
