# Grounding: backup/restore for a different Kubernetes cluster

Extraction only. `gitops:` = crossmatch-service-k8s-gitops; unprefixed = app repo. Line numbers are approximate to the greps/reads made 2026-11-18.

## 1. Postgres (django-db)
- gitops:apps/crossmatch-service/templates/database.yaml:4-15 -- `kind: PersistentVolumeClaim`, name `{{ .Values.database.clusterName }}-data`, `accessModes: ReadWriteOnce`, `storageClassName` only if set, `storage: {{ .Values.database.storage.size }}`
- gitops:.../database.yaml:21-25 -- `replicas: 1` / `# Recreate: a single RWO Cinder PVC cannot be mounted by two pods during a rolling update.`
- gitops:apps/crossmatch-service/values.yaml:572-583 -- `database: enabled: true, imageTag: "18.3", clusterName: "django-db", initdb: database "scimma_crossmatch_service", username "crossmatch_service_admin", existingSecret: "database"`; `storageClass: ""` ("Empty string uses the cluster's default Cinder StorageClass"); `size: "200Gi"`
- gitops:values.yaml:576-583 -- "5Gi filled in ~21h of alert ingestion ... Expanded to 50Gi (cinder allowVolumeExpansion=true). PVCs cannot shrink ... Later 50Gi also filled and increased aggain to 200Gi."
- gitops:apps/monitoring/templates/prometheusrule-symptom.yaml:69-70 -- alert on `persistentvolumeclaim="django-db-data"` free space.
- gitops:apps/crossmatch-service/values-prod.yaml / values-dev.yaml -- no database size/storageClass override found (grep).
- Tables (db_table): crossmatch/core/models.py:141 `alert_deliveries`; :175 `catalog_matches`; :300 `tns_objects`; :324 `tns_snapshot_meta`; :385 `tns_associations`; :409 `provenance_sets`; :443 `object_crossmatch_records`. Models without explicit db_table (Django default names): `Alert` (:41, `core_alert`), `CrossmatchRun` (:189), `Notification` (:224).
- crossmatch/core/models.py:67 `lsst_diaObject_diaObjectId = models.BigIntegerField(unique=True ...)`; :89 `status`; :103 `notified_at = models.DateTimeField(null=True, blank=True)`
- crossmatch/core/models.py:41-45 Alert.Status = INGESTED, QUEUED, MATCHED, NOTIFIED; :224-228 Notification.State = pending, sent, failed
- crossmatch/project/settings.py:645 `'django_celery_beat',`; :721 `CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"` (beat schedule lives in Postgres)
- docs/runbooks/payload-retention-ops.md:115 -- "`VACUUM FULL core_alert; VACUUM FULL core_notification;` ... (from ~61% toward single digits)"
- Migrations: gitops:README.md:110 -- "app auto-applies migrations on startup ... roll-forward-only; rollback needs a compensating migration or a DB restore." Memory/docs: migrations run via `manage.py locked_init` under an advisory lock.

## 2. Redis / Valkey
- gitops:apps/crossmatch-service/values.yaml:585-589 -- `valkey: fullnameOverride: "redis", service.serverPort: 6379, haMode: enabled: false`
- gitops:values.yaml:~592 -- valkey values carry only podLabels/affinity/topologySpread; no persistence/PVC setting found in the chart values (grep for persist/PVC in values.yaml finds none for valkey).
- docker/docker-compose.yaml:10 -- `valkey-data: {}` (dev compose named volume only).

## 3. Other PVCs / volumes
- gitops:apps/monitoring/values.yaml:59-71 -- "Durable TSDB on Cinder (Retain, expandable). Pinned explicitly: the cluster has TWO StorageClasses marked default (cinder + local-path), so an unqualified default is ambiguous, and local-path is node-local ephemeral"; `storageClassName: cinder`, `storage: 10Gi`
- gitops:apps/monitoring/values-dev.yaml:12-23 -- "15 days or 8GB ... on a 10Gi Cinder volume (Retain + allowVolumeExpansion ...)", `retention: 15d`, `retentionSize: 8GB`; values-prod.yaml:19-23 `storageClassName: cinder`, `storage: 50Gi`
- gitops:apps/monitoring/values.yaml:155-156 -- Grafana `persistence: enabled: false`; :95-96 Alertmanager "No PVC: silences ... need not survive a restart"
- gitops:apps/crossmatch-service/templates/statefulset.yaml:123,170 -- `prometheus-multiproc` is `emptyDir: {}` ("fresh per pod")
- Loki: no mention found. Uploaded files / media volume: no mention found in gitops templates (only database PVC + emptyDir).
- TNS snapshot storage: docs/plans/2026-08-14-001-feat-tns-crosslink-plan.md:108 -- "Snapshot held as a Postgres table with an order-16 healpix column (`TnsObject`), refreshed by seed-daily-full + merge-hourly-deltas, upserted"; :204 "a download/auth/parse failure logs and returns, leaving the prior snapshot intact"; :95 "~160k-row `TnsObject` table"
- gitops values.yaml: no PVC for kafka (`templates/local-kafka.yaml` exists, dev-only local broker; contents not read).

## 4. Retention (bounds data volume)
- crossmatch/project/settings.py:590-597 -- `CROSSMATCH_RETENTION_GRACE_DAYS` default '30'; `_MAX_ROWS` '10000'; `_INTERVAL_SECONDS` '3600'
- crossmatch/tasks/retention.py:1-5,23-25 -- nulls payloads, "keeping the rows (their result lives in catalog_matches ...)"; "Alerts anchor on ``notified_at`` ... In-flight alerts (``notified_at`` NULL) and PENDING/FAILED [keep payloads]"
- docs/runbooks/payload-retention-ops.md:12-17 -- "A `retention_sweep` Celery Beat task that nulls terminal payloads past the grace ... DEV overrides the grace to 3 days"; :40-46 sweep only nulls rows older than grace; DEV core_alert spanned ~3 weeks
- gitops:apps/crossmatch-service/values-dev.yaml:98-100 -- retention grace 3 days on DEV; PROD "30" (runbook:35-37 `-f values-prod.yaml` renders "30")
- Rows are not deleted by retention (only payload columns nulled); no row-deletion mechanism found.

## 5. Secrets (names only)
- gitops:apps/crossmatch-service/templates/sealedsecret-prod.yaml:28-122 -- SealedSecrets named `django`, `database`, `antares`, `hopskotch`, `gcp-pittgoogle` (key `key.json`), `tns`; all with `sealedsecrets.bitnami.com/namespace-wide: "true"`. sealedsecret-dev.yaml has the same set (django, database, antares, hopskotch, gcp-pittgoogle, tns, ...; babamul sealed on DEV per memory).
- Other sealed files: gitops:apps/oauth2-proxy/templates/sealedsecret-prod.yaml; gitops:apps/monitoring/templates/sealedsecret-dev.yaml and sealedsecret-prod.yaml
- gitops:docs/prod-bootstrap-steps.md:172-176 -- "Sealed secrets are PER-CLUSTER (R11): the PROD controller has its own key pair, and DEV-sealed ciphertext is NOT reusable."
- gitops:docs/prod-bootstrap-steps.md:177-182 -- `kubectl get secret -n kube-system -l sealedsecrets.bitnami.com/sealed-secrets-key=active -o yaml > prod-controller-key-backup.yaml   # store OUT OF BAND, do not commit`
- gitops:docs/dev-bootstrap-steps.md:103-120 -- "The committed SealedSecrets are only decryptable by this controller's private key. ... If the controller is ever reinstalled or its key rotated, all existing SealedSecrets must be re-sealed against the new key. Per-environment keys: each environment (DEV/test/prod) uses its own controller and key pair"
- gitops:docs/prod-bootstrap-steps.md:184-190 -- "ships with placeholder ciphertext that will not decrypt -- deliberately fail-closed. Re-seal ... replacing every `PLACEHOLDER-reseal-against-PROD-controller-key`"
- gitops:docs/kubeseal-workflow.md:8-17 -- controller `sealed-secrets` in `kube-system`; `kubeseal --controller-name sealed-secrets --controller-namespace kube-system --scope namespace-wide --format yaml`; "Source plaintext values from a password manager / secret store"

## 6. Cluster bootstrap / hand-applied objects
- gitops argocd-apps/: cert-manager, crossmatch-service-{dev,prod}, dask-{dev,prod}, monitoring-{dev,prod}, oauth2-proxy-{dev,prod}, sealed-secrets, traefik, traefik-prod (.yaml)
- gitops:docs/prod-bootstrap-steps.md:105-113 -- `kubectl apply -f argocd-apps/sealed-secrets.yaml`, `traefik-prod.yaml`, `cert-manager.yaml`; :258 `kubectl apply -f argocd-apps/dask-prod.yaml`; step headings: 1 register repo with ArgoCD, 2 infrastructure, 2a CoreDNS, 3 back up key, 4 re-seal, 5 cut release tag, 6 Dask, 7 remaining workloads
- gitops:docs/prod-bootstrap-steps.md:52-56 -- "This is a manual, out-of-gitops `coredns-custom` ConfigMap, the same as DEV, and must be re-applied on any cluster rebuild (DEV or PROD)."
- gitops:docs/prod-bootstrap-steps.md:150-156 -- `kubectl create configmap coredns-custom -n kube-system --from-literal=crossmatch.override='rewrite name <host> traefik.traefik.svc.cluster.local' ...` then `rollout restart deployment coredns` (hosts: crossmatch, auth.crossmatch, grafana.crossmatch under scimma.org)
- gitops:docs/prod-bootstrap-steps.md:122 -- "On Jetstream2 a pod cannot reach its own cluster's floating IP (OpenStack hairpin NAT)"; traefik-prod.yaml carries a floating IP placeholder (:44)
- gitops:docs/prod-bootstrap-steps.md:207-227 -- release tag `prod-<YYYY-MM-DD>`; all four prod Applications must name the same `targetRevision`
- gitops:docs/prod-bootstrap-steps.md:38-44 -- "Execution-time values to resolve first" (floating IP, hosts)
- Runbooks present: gitops docs/{dev-bootstrap-steps,prod-bootstrap-steps,prod-promotion-runbook,prod-hopskotch-cutover-runbook,kubeseal-workflow}.md; app docs/runbooks/{crossmatch-replay,payload-retention-ops}.md. Cluster-maintenance-shutdown runbook: not on main (memory index says local unpushed branch only).
- gitops:docs/plans/2026-07-21-001-docs-readme-operational-handoff-plan.md:45 -- "Cluster bootstrap is out of the README's job. (session-settled: user-directed ...)"
- gitops:docs/solutions/performance-issues/control-plane-diskpressure-undersized-cinder-boot-volume.md:154 -- k3s node boot-volume sizing note.

## 7. Existing backup / restore / DR mentions
- gitops:docs/prod-promotion-runbook.md:36-40 -- "Before proceeding, have a compensating migration or a DB-restore path ready. Tag rollback is safe recovery only for releases with no migration."
- gitops:docs/plans/2026-07-14-001-feat-prod-gitops-deployment-plan.md:623-626 -- "tag rollback of a migration-bearing release restores old code against a [newer schema] ... (or a restore path) is a broader operational concern beyond this plan."
- gitops:docs/plans/2026-07-14-001-feat-prod-gitops-deployment-plan.md:249 -- "KTD5 -- OQ3 deferred: manual `kubectl apply` retained. App-of-apps ..."
- pg_dump, velero, VolumeSnapshot, scheduled DB backup, disaster recovery: no mention found in either repo (docs, plans, brainstorms, charts).
- Only backup artifact documented: sealed-secrets controller key export (section 5). Replay tool (app docs/plans/2026-09-24-0552-feat-crossmatch-replay-tool-plan.md:173) exports a portable PROD alert sample as JSON ("replay_export_sample"); it is a validation tool, not a backup.

## 8. Broker-side / consumer state
- gitops:apps/crossmatch-service/values.yaml:75,137 and values-prod.yaml:79-81 -- Lasair consumer `group_id: "scimma-crossmatch-prod"`; DEV values-dev.yaml:55-68 `group_id: "scimma-crossmatch-dev"`; values-prod.yaml:77 "environments never share a consumer group (base antares group_id is empty)"
- gitops:values.yaml:59 -- ANTARES `group_id: ""` base (prod overrides to prod group id); settings.py:789-793 -- empty ANTARES_GROUP_ID falls back to `scimma-crossmatch-dev-{int(time)}` (new group per start)
- crossmatch/brokers/lasair/consumer.py:36-40 -- uses `settings.LASAIR_GROUP_ID`; antares/consumer.py:39-45 -- `settings.ANTARES_GROUP_ID`
- gitops:values.yaml:114 / values-prod.yaml:83-85 -- Pitt-Google Pub/Sub `subscription: "scimma-crossmatch-lsst-alerts-json"`, "Prod Pub/Sub subscription -- must be pre-created in the pitt-alert-broker ..."; DEV `scimma-crossmatch-dev-lsst-alerts-json` (values-dev.yaml:65); settings.py:799 default `scimma-crossmatch-lsst-alerts-json`
- crossmatch/brokers/pittgoogle/consumer.py:148-188 -- startup `subscription.touch(...)` creates/verifies subscription and always calls `update_subscription` for the server-side filter/SMT UDF
- gitops:values.yaml:106-107 -- single replica: "Multi-replica would race on subscription provisioning."
- Babamul: crossmatch/brokers/babamul/consumer.py:9 "Delivery is at-least-once: a message's offset is stored only once it reaches ..."; :121-122 "a partition with no committed offset would rejoin at the latest offset and skip the alerts that arrived meanwhile"; :179-187 `'group.id': group_id(username, settings.BABAMUL_GROUP_ID)`, `'auto.offset.reset': 'latest'`, `enable.auto.commit True`, `enable.auto.offset.store False`
- Hopskotch publish state: crossmatch/core/models.py:224-256 Notification state pending/sent/failed with `sent_at`; Alert.notified_at (:103). gitops:values.yaml:515-516 `hopskotch: broker_url: "kafka://kafka.scimma.org"`. gitops:docs/prod-hopskotch-cutover-runbook.md:152 -- "Requeue any post-cutover `FAILED` rows (step 4) so they re-publish". Memory index: no FAILED->PENDING requeue in code.
- Lasair/ANTARES offset-reset settings: lasair/antares consumers' auto.offset.reset not located in the reads made (not confirmed).

## 9. Object storage
- Only S3 use found is anonymous read of public HATS catalogs: gitops:values.yaml:535-550 -- `gaia_hats_url: "s3://stpubdata/gaia/gaia_dr3/public/hats"`, des/delve under `s3://stpubdata/mast/public/...`, Euclid under `s3://nasa-irsa-euclid-dr1/...`; docs/plans/2026-07-20-002-fix-des-delve-s3-catalog-access-plan.md:134 "Gaia already reads `s3://stpubdata` anonymously with no `storage_options`".
- Jetstream2 object store / OpenStack Swift / any own bucket or credentials for backup: no mention found.
