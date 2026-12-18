---
title: "Central oauth2-proxy + CILogon gate for multiple hosts behind Traefik forwardAuth"
date: 2026-07-07
category: docs/solutions/design-patterns/
module: kubernetes/oauth2-proxy
problem_type: design_pattern
component: authentication
severity: medium
applies_when:
  - "Gating two or more Traefik-fronted hosts behind a single oauth2-proxy that lives in its own namespace"
  - "Using oauth2-proxy as an OIDC client of CILogon (or any OIDC provider) for per-user auth"
  - "Wiring Traefik forwardAuth so an unauthenticated request redirects to the IdP instead of returning a bare 401"
  - "Authorizing a fixed set of people by identity rather than by network/IP"
related_components: [tooling]
tags: [oauth2-proxy, traefik, forwardauth, cilogon, oidc, cross-namespace, authentication]
---

# Central oauth2-proxy + CILogon gate for multiple hosts behind Traefik forwardAuth

## Context

Several Traefik-fronted operator surfaces (here: Grafana, Alertmanager and
Prometheus each on their own subdomain, and Flower under a path on the apex host; the
read-model API, gated by default via `web.auth.enabled`) needed per-user authentication, replacing an IP
allowlist. The chosen shape is ONE oauth2-proxy Deployment, in its own `oauth2-proxy`
namespace, acting as a confidential OIDC client of CILogon, with a dedicated auth host
serving `/oauth2/*`. Each protected surface's Ingress references a small Traefik
middleware chain that calls oauth2-proxy to decide access. Getting the redirect
behavior and the cross-namespace reference right is the non-obvious part.

## Guidance

The design doc (`scimma_crossmatch_service_design.md`, section 9.3 "Operator Surfaces &
Access Control") states the shape: the `forwardAuth` -> `errors` -> `chain` order, that
`/oauth2/auth` answers only 202 or 401, that `errors` is scoped to 401 only so the
not-on-roster 403 is terminal rather than a redirect loop, and that authorization keys
on the CILogon `sub` roster with `--email-domain` unset. What it does not record:

**The `errors` middleware settings.** `service` = a cross-namespace reference to the
oauth2-proxy Service, `query` = `/oauth2/sign_in?rd={url}`, and
`statusRewrites {401: 302}`, which turns the bare 401 into a redirect to sign-in that
carries the original URL as `rd`. The `chain` composes `[errors, forwardauth]` and is
referenced from the Ingress annotation `traefik.ingress.kubernetes.io/router.middlewares`.
Several surfaces can share one `errors`/`forwardAuth` pair under per-surface `chain`
names (in the monitoring chart, Alertmanager and Prometheus reuse Grafana's), so each
surface's gate can be changed independently. Flower and the API instead define their own
pairs in the crossmatch-service chart. Scoping `errors` to 403 as well makes not-allowlisted users loop forever.

**Enable cross-namespace refs.** The `errors.service` reference points at oauth2-proxy
in a different namespace, so Traefik needs
`providers.kubernetesCRD.allowCrossNamespace: true` (a static provider option — it
requires a Traefik restart to take effect). Prefer this over
`allowExternalNameServices`, which permits arbitrary-DNS ExternalName services and is
SSRF-adjacent.

**Constrain redirects.** Set `--whitelist-domain` to both the apex and the
leading-dot form (`crossmatch.scimma.org`, `.crossmatch.scimma.org`). The leading-dot
form matches only subdomains, so without the bare apex Flower's `rd` return URL is
discarded. oauth2-proxy discards an `rd` outside the whitelist and falls
back to `/`, closing the open-redirect hole.

## Why This Matters

- **`{url}` must be the full URL.** The post-login return and whitelist matching depend
  on Traefik substituting `{url}` with scheme+host+path, not a bare path. Verified on
  Traefik v3.6.10; older Traefik versions substituted only the path.
- **One proxy, one client, one roster** fronting all surfaces means access is granted
  and revoked per person in one place, from any network.

## When to Apply

Use this when you have multiple Traefik-fronted surfaces to protect with per-user SSO,
an OIDC provider (CILogon or otherwise), and you want the proxy isolated in its own
namespace. If you have exactly one host and no cross-namespace boundary, a simpler
same-namespace forwardAuth without `allowCrossNamespace` suffices.

## Examples

In-cluster verification (before wiring a browser through it):

```bash
b=http://oauth2-proxy.oauth2-proxy.svc.cluster.local:4180
curl -s -o /dev/null -w '%{http_code}\n' $b/oauth2/auth               # -> 401 (never 403)
curl -s -D - -o /dev/null "$b/oauth2/sign_in?rd=https%3A%2F%2Fgrafana.example.org%2F" \
  | grep -i '^location:'      # -> 302 to https://<idp>/authorize?...&state=<nonce>:https://grafana.example.org/
curl -s -D - -o /dev/null "$b/oauth2/sign_in?rd=https%3A%2F%2Fevil.example.com%2F" \
  | grep -i '^location:'      # -> off-domain rd dropped; state carries ':/' , not the evil host
```

Through Traefik, an unauthenticated (cookieless) request to a protected host returns
`302` to the IdP with the full original URL preserved in `state`. A symptom that
`allowCrossNamespace` is NOT active is Traefik logging
`error while reading error page middleware ... service oauth2-proxy/oauth2-proxy is not
in the parent resource namespace <ns>` and the surface returning 500.

Related:
[cookie-secret byte length](../runtime-errors/oauth2-proxy-cookie-secret-byte-length.md),
[Traefik hostPort rollout deadlock](../integration-issues/traefik-hostport-daemonset-rollout-deadlock.md)
(enabling `allowCrossNamespace` is what triggered it),
[ArgoCD Applications applied manually](../conventions/argocd-apps-applied-manually.md).
