# Grounding: expose Alertmanager (and maybe Prometheus) UI behind CILogon

G = ../crossmatch-service-k8s-gitops (main). A = app repo crossmatch-service.
Extraction only.

## 1. Grafana exposure today (pattern to copy)
- G apps/monitoring/templates/ingress.yaml:6-8 -- `name: grafana` / `cert-manager.io/cluster-issuer: {{ .Values.ingress.clusterIssuer }}`
- ingress.yaml:10-13 -- "# Gate: Traefik forwardAuth + errors chain -> central oauth2-proxy (CILogon). ... the gate is now the sole access control." / `traefik.ingress.kubernetes.io/router.middlewares: {{ .Release.Namespace }}-grafana-oauth@kubernetescrd`
- ingress.yaml:17-32 -- tls hosts `{{ .Values.ingress.host }}`, `secretName: grafana-tls`; path `/` Prefix -> service `{{ .Release.Name }}-grafana` port 80. Template renders ONE Ingress (Grafana only); `.Values.ingress` is a single-host block.
- middleware-oauth.yaml:44-50 -- Middleware `grafana-forwardauth`: `forwardAuth.address: {{ .Values.oauth2.authUrl }}`, `trustForwardHeader: false`
- middleware-oauth.yaml:58-72 -- Middleware `grafana-oauth-errors`: `status: ["401"]`, service oauth2-proxy (cross-namespace), `query: "/oauth2/sign_in?rd={url}"`, `statusRewrites: "401": 302`. Comment: "Scoped to status 401 ONLY, so a not-allowlisted user's callback 403 stays a terminal denial (no redirect loop)."
- middleware-oauth.yaml:76-84 -- Middleware `grafana-oauth`: chain [grafana-oauth-errors, grafana-forwardauth]. Middleware names are Grafana-specific.
- middleware-oauth.yaml:37-38 -- "The errors middleware's `service` references oauth2-proxy in another namespace, which needs Traefik allowCrossNamespace (argocd-apps/traefik.yaml)."
- values.yaml:228-231 -- `ingress: enabled: false / clusterIssuer: letsencrypt-production / # host set per-environment`
- values.yaml:241-248 -- `oauth2: enabled: false`, `authUrl: http://oauth2-proxy.oauth2-proxy.svc.cluster.local:4180/oauth2/auth`, service name/namespace `oauth2-proxy`
- values-dev.yaml:25-38 -- "Grafana access (U2). A subdomain of the crossmatch-dev host; it needs a DNS A record -> the cluster floating IP (149.165.169.255 ...)" / `host: grafana.crossmatch-dev.scimma.org` / `oauth2: enabled: true` ("Phase 2 of the KTD8 cutover: the pre-auth IPAllowList was retired ... per-user identity is now the sole gate.")
- values-prod.yaml:25-35 -- `host: grafana.crossmatch.scimma.org`, `clusterIssuer: letsencrypt-production`, `oauth2: enabled: true` ("same posture as DEV")
- values.yaml:149-158 -- "Anonymous Viewer behind the oauth2-proxy gate (KTD7): ... an allowlisted user sees read-only dashboards with no second Grafana login." `auth.anonymous: enabled: true, org_role: Viewer`
- G README.md:33-34 -- "- Grafana (hosts above) -- behind the CILogon gate, anonymous Viewer once through." / "- Prometheus and Alertmanager -- **no Ingress at all.** Port-forward only."

## 2. oauth2-proxy (G apps/oauth2-proxy/)
- README.md:3-12 -- "A single oauth2-proxy Deployment authenticates the two exposed DEV operator surfaces (Grafana at `grafana.crossmatch-dev.scimma.org`, Flower at `crossmatch-dev.scimma.org/flower`) against CILogon, via Traefik ForwardAuth." / "Auth host: `auth.crossmatch-dev.scimma.org` serves `/oauth2/*`." / "Authorization: a static allowlist of CILogon `sub` values (the `oauth2-proxy-roster` ConfigMap). Authentication succeeds for any CILogon user; the roster is what grants access."
- values.yaml:15-19 -- "Authorization keys on the `sub` claim (--oidc-email-claim=sub + the roster ConfigMap); email is a display label only and is never a key (it is reassigned upstream)."
- values.yaml:27-30 -- "BOTH the apex and the leading-dot subdomain form are required: the leading-dot form matches only subdomains, so the bare apex host (Flower) must be listed explicitly or its post-login `rd` return URL is discarded."
- values-dev.yaml:58-66 -- `redirectUrl: "https://auth.crossmatch-dev.scimma.org/oauth2/callback"`, `cookieDomain: "crossmatch-dev.scimma.org"`, `whitelistDomains: ["crossmatch-dev.scimma.org", ".crossmatch-dev.scimma.org"]`, ingress host `auth.crossmatch-dev.scimma.org`
- values-prod.yaml:83-94 -- `redirectUrl: "https://auth.crossmatch.scimma.org/oauth2/callback"`, `cookieDomain: "crossmatch.scimma.org"`, whitelist `crossmatch.scimma.org` + `.crossmatch.scimma.org`, ingress host `auth.crossmatch.scimma.org`
- templates/deployment.yaml:32-35 -- "Authorize on `sub` ...; NO --email-domain -- it would OR to allow-all and silently bypass the roster. NO issuer/audience/discovery skip flag"
- deployment.yaml (grep) -- flags `--oidc-email-claim=sub`, `--authenticated-emails-file=/etc/oauth2-proxy/authenticated-emails`, `--reverse-proxy=true`, `--upstream=static://200`, `--cookie-domain=...`, `--whitelist-domain=...`, `--cookie-secure=true --cookie-httponly=true --cookie-samesite=lax`
- templates/ingress.yaml:3-7 -- "Path-pinned to /oauth2 (Prefix) -- NOT root ... HTTP-01 issuance needs the CoreDNS split-horizon rewrite for this host (manual cluster artifact ...)"
- templates/configmap-allowlist.yaml:33-42 -- roster is "a plain, directly-edited ConfigMap (KTD4) ... one `sub` per line ... The label is NEVER used for authorization". (Roster is one list for all gated surfaces; no per-surface roles.)
- A docs/plans/2026-07-06-003-feat-oauth2-proxy-cilogon-auth-plan.md:200-214 -- KTD1 "Dedicated auth host + Traefik ForwardAuth ... Each protected app carries a **chain of two** ... Middlewares"; "`/oauth2/auth` **never returns 403**; a not-allowlisted user is denied earlier, at `/oauth2/callback`".
- same plan:271-275 -- "**Callback URIs are cheap and must not drive architecture.** Adding or changing a redirect URI on the CILogon client is a trivial, low-latency edit ... decide topology on its own merits and register whatever URIs it needs."
- (Single central redirect URI on the auth host; a new subdomain under the cookie/whitelist domain reuses it -- per values above.)

## 3. Alertmanager / Prometheus external URL settings
- No `externalUrl`, `routePrefix`, or Alertmanager/Prometheus `ingress` key is set in any G apps/monitoring/values*.yaml (grep: no hits outside vendored chart).
- Vendored kube-prometheus-stack-87.5.1 values.yaml:637-638 -- alertmanager `ingress: enabled: false`; :1081-1090 -- "The external URL the Alertmanager instances will be available under. This is necessary to generate correct URLs." `externalUrl:` (empty), `routePrefix: /`; prometheus :3854-3855 `ingress: enabled: false`, :4247-4248 `externalUrl: ""`.
- G values.yaml:92-100 -- "No PVC: silences need not survive a restart on DEV (chart default is emptyDir)." / "every alert routes to the built-in 'null' receiver -- visible in the Alertmanager UI, nothing sent externally."
- G values.yaml:114-119 -- `alertmanagerSpec: alertmanagerConfigMatcherStrategy: type: None` (resources/affinity only otherwise).
- G README.md:204-209 -- "**Prometheus and Alertmanager** are port-forward only:" `kubectl -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090` / `... svc/monitoring-kube-prometheus-alertmanager 9093`
- G README.md:159-171 -- "Everything else ... stays visible only in the Alertmanager UI. Neither Prometheus nor Alertmanager has an Ingress ... Silence it for the shutdown (no Ingress, so from the pod):" `kubectl -n monitoring exec sts/alertmanager-monitoring-kube-prometheus-alertmanager -c alertmanager -- amtool --alertmanager.url=http://localhost:9093 silence add alertname=AllBrokersSilent --duration=7d --author=<you> --comment="Rubin shutdown"`
- G README.md:334-335 -- README must be updated when "Alertmanager routing changes, or Prometheus or Alertmanager gains an Ingress -- this invalidates the first paragraph of Health"
- G docs/disaster-recovery-runbook.md:31 -- "**Not backed up:** Prometheus history, Grafana state and Alertmanager silences"

## 4. Alert email template
- G apps/monitoring/templates/alertmanagerconfig-email.yaml:42-59 -- receiver `ops-email` `emailConfigs`: to/from/smarthost/authUsername, `authPassword` from `alertmanager-smtp`, `requireTLS`, `sendResolved: true`; only custom header:
  `- key: Subject` / `value: {{ printf "[%s] {{ template \"email.default.subject\" . }}" (upper .Values.environment) | quote }}`
- No `html:`/`text:` override in the emailConfig -> body is Alertmanager's default `email.default.html` (which renders the "View in Alertmanager" link from `.ExternalURL`). No custom per-alert links.
- _alert-email.tpl:1-18 -- only severity leaves (critical/warning, repeatInterval); no URL/link content.
- prometheusrule-*.yaml -- no `runbook_url` or Grafana/dashboard links (grep: no hits). prometheusrule-symptom.yaml:6 -- "render in the Prometheus/Alertmanager UI, so we keep annotations plain"
- values.yaml:369-391 -- `alertEmail` block: SES smarthost `email-smtp.us-west-2.amazonaws.com:587`; allowList (KubePersistentVolumeFillingUp, KubePersistentVolumeErrors, KubeNodeNotReady, KubeNodeUnreachable, TargetDown, PrometheusRuleFailures); "Noisy defaults such as CPUThrottlingHigh and KubeCPUOvercommit stay UI-only."
- values-dev.yaml:40-45 -- `alertEmail: enabled: true, to: scimma-crossmatch-monitor@lists.illinois.edu`

## 5. Prior decisions about exposing Prometheus/Alertmanager UIs
- A docs/brainstorms/2026-06-30-monitoring-spine-requirements.md:100-102 -- "R15. Expose Grafana via the existing Traefik ingress + cert-manager + IPAllowList pattern ... Prometheus and Alertmanager UIs are not publicly exposed (in-cluster / port-forward only)."
- G docs/plans/2026-07-21-001-docs-readme-operational-handoff-plan.md:87 -- "R20. The README states plainly that alerting is pull-only: ... neither Prometheus nor Alertmanager has an Ingress, so nothing pages anyone and both are reachable only by port-forward."
- same plan:254 -- "`helm template apps/monitoring` ... renders exactly one Ingress -- Grafana's ...; no Prometheus or Alertmanager ingress key is set in any monitoring values file, so both fall back to the vendored subchart's disabled default."
- A docs/plans/2026-11-24-0838-feat-alert-email-and-pipeline-alerts-plan.md:114 -- "No new dashboards and no change to how alerts are shown. Existing alerts stay visible in the Alertmanager UI whether or not they are emailed"
- same plan:73 -- "R12. An all-brokers-silent backstop ... During a real Rubin shutdown this alert is expected and is silenced by hand."
- same plan:194 -- "KTD7. The test alert is a synthetic alert posted with `amtool` inside the Alertmanager pod."
- same plan:108 -- "No dead-man's switch. If Prometheus, Alertmanager, or the whole cluster dies, no email is sent"
- No doc found that discusses a silences/write-access policy for a web-exposed Alertmanager.

## 6. DNS / certificates for new subdomains
- G docs/prod-bootstrap-steps.md:54-60 -- "`crossmatch.scimma.org` (app + Flower), `auth.crossmatch.scimma.org` (oauth2-proxy), `grafana.crossmatch.scimma.org` (Grafana). Since 2026-12-04, `crossmatch.scimma.org` is an A record for `149.165.147.60` and the other two are CNAMEs to it, managed in the scimma.org terraform"
- prod-bootstrap-steps.md:61-66 -- "CoreDNS split-horizon rewrite for each prod host, so cert-manager's HTTP-01 self-check resolves the host to Traefik *inside* the cluster ... (pods cannot reach the cluster's own floating IP -- hairpin NAT). This is a manual, out-of-gitops `coredns-custom` ConfigMap ... must be re-applied on any cluster rebuild"
- prod-bootstrap-steps.md:153-165 -- "one `*.override` entry per prod host": `--from-literal=grafana.override='rewrite name grafana.crossmatch.scimma.org traefik.traefik.svc.cluster.local'` ... `kubectl -n kube-system rollout restart deployment coredns`
- G docs/dev-bootstrap-steps.md:188-202 -- DEV "three hosts": `rewrite name crossmatch-dev.scimma.org|grafana.crossmatch-dev.scimma.org|auth.crossmatch-dev.scimma.org traefik.traefik.svc.cluster.local` in one `crossmatch.override` key.
- G apps/monitoring/values-dev.yaml:25-27 -- DEV grafana host "needs a DNS A record -> the cluster floating IP (149.165.169.255, same as crossmatch-dev.scimma.org)"
