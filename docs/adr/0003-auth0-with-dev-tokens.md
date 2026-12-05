# 0003: Auth0 with local dev tokens

Status: Accepted  
Date: 2026-12-05

## Context

Auth0 is fixed by the target role; the public demo and CI must also work without hosted credentials. Specification sections 5.3 and 5.4.1 require an offline path.

## Decision

Verify RS256 Auth0 tokens using cached JWKS, issuer, audience, expiry and a namespaced tenant claim. api/app/auth/tokens.py also permits locally signed nexo-dev tokens only in dev/test. api/app/auth/deps.py requires a provisioned tenant user and checks verified token permissions. Production settings require Auth0 identifiers.

## Consequences

Offline demos remain reproducible, while production rejects the local issuer. Operators provision membership; no self-signup or tenant switching exists. Local signing keys must remain private. Stored role and token permissions are separate inputs.

## Alternatives considered

Auth0-only would prevent offline demos. Dev tokens in production would weaken the identity boundary. Replacing Auth0 with custom production authentication contradicts the fixed stack; the Jinja/HTMX alternative in section 4 also has less standard SPA auth flows.

Source: [design specification](../superpowers/specs/2026-12-05-nexo-crm-design.md). Implementation details and limits: [architecture](../architecture.md).
