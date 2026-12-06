# Nexo CRM architecture

This document describes how Nexo CRM is built: a FastAPI modular monolith over PostgreSQL with row-level security, and a React single-page app. Design authority: [specification](superpowers/specs/2026-12-05-nexo-crm-design.md), sections 4–5; decisions are recorded in [`adr/`](adr/). Paths below are relative to the repository root.

## Context

```text
Operator CLI -------> FastAPI modular monolith -------> PostgreSQL 16
                           ^       |                    tenant RLS
                           |       +--> FakeProvider (offline)
Browser / React SPA -------+       +--> Anthropic (optional backend key)
        |            Bearer JWT
        +--> Auth0 (selected production identity provider)
             cached JWKS --> API token verifier
```

The deployment design uses HTTPS between browser and API; local development uses localhost HTTP. There is no email/SMS delivery, billing, cloud deployment or medical compliance claim. A local operator provisions users and tenants; the MVP has no self-signup or tenant switching.

## Modules and boundaries

The implementation lives under `api/app/`. Routers handle HTTP validation, permission dependencies and transaction setup; services implement rules; repositories encapsulate most persistence. This is a practical modular monolith, not a strict prohibition on all direct SQL outside repositories: authentication, AI context assembly and audit also query SQLAlchemy directly.

| Module | Responsibility |
| --- | --- |
| `auth` | RS256 verification, cached Auth0 JWKS, Principal, permission requirements and local role mappings |
| `tenancy` | Tenant and user models; operator provisioning is in `api/app/cli.py` |
| `companies`, `contacts` | Tenant-scoped CRUD, search, soft deletion and custom-field validation |
| `deals` | Pack-based pipeline, amounts, moves and won/lost outcomes |
| `activities` | Notes, calls, emails, tasks, stage-change history and contact timeline |
| `consent` | Append-only capture and current channel status |
| `audit` | Transactional audit entries, credential-key redaction and permission-protected reads |
| `packs` | YAML configuration, Pydantic schema, custom-field validation and pack endpoint |
| `ai` | Context minimization, provider abstraction, suggestions and human decisions |
| `http` | Pagination, body limits, security headers and process-local throttling |
| `seed` | Fictional insurance and law demo data |

`api/app/main.py` assembles routers under `/api/v1`, plus `/health`; FastAPI exposes OpenAPI UI at `/docs`. `api/app/db.py` owns app and operator engines and transaction contexts.

## Request lifecycle and tenant isolation

1. Middleware applies security headers, CORS, throttling and a 1 MiB request-body limit before dispatch. The limiter falls back to connection IP because route authentication has not yet populated the Principal.
2. `api/app/auth/tokens.py` verifies RS256 signature, issuer, audience, expiry, subject, permissions shape and the UUID-valued namespaced tenant claim. Unverified claims only select the verifier.
3. `api/app/auth/deps.py` resolves the token subject against a user in that tenant inside a tenant session. Invalid authentication returns 401; a missing provisioned user or permission returns 403. Principal holds subject, user ID, tenant ID, stored role and token permissions. Permissions are checked from the verified token, not inferred from the stored role on each request.
4. The router opens `tenant_session(principal.tenant_id)`. It executes `set_config('app.tenant_id', ..., true)`, equivalent to transaction-local configuration, before business queries. Normal exit commits; exceptions roll back.
5. Repository predicates scope by tenant and exclude soft-deleted records where applicable. Forced PostgreSQL RLS independently checks transaction tenant context on reads and writes. A foreign-tenant resource is not found (404), rather than revealing its existence.

Migrations enable and force RLS, with `USING` and `WITH CHECK`; the tenants table uses its own ID, other tables use tenant_id. Missing context matches no tenant. The app role is a non-owner without BYPASSRLS; the separate owner connection is reserved for migrations/operator commands. Composite tenant foreign keys protect several resource links; this does not mean every foreign key is composite. Sources: `api/migrations/versions/0001_foundation.py`, `api/migrations/versions/0002_contacts_tenant_company.py`, `api/migrations/versions/0003_crm_core.py`, `api/migrations/versions/0004_ai_suggestions.py`.

## Data model

Models share UUID IDs and created/updated timestamps. Tenants hold pack key and default locale (and do not themselves have tenant_id). Users associate an Auth0 subject, email and role with a tenant. Companies and contacts have JSONB custom fields; contacts optionally link a company and select EN/ES. Deals link a contact, optionally a company/owner, store integer cents and currency, stage, expected close and closed outcome. Companies, contacts and deals use deleted_at for soft deletion.

Activities target a contact and/or deal, carry author, type, body, task dates and consent_warning. Consents record channel, granted/revoked status, source, capture time and actor; channels are **call, sms, email** in the implemented API (not the plan's frontend `phone` spelling). Current status derives from history, with unknown when absent. Audit entries store actor, action, entity, diff and event time. The app role has SELECT/INSERT only on consent and audit tables, enforcing append-only history for that role.

AI suggestions store contact, kind, input hash, structured output, provider/model/prompt version, proposed/accepted/rejected status, creator, decision actor/time and optional resulting activity ID.

## AI workflow

`api/app/ai/providers/__init__.py` defines the synchronous AIProvider protocol: summarize, score_lead and draft_followup. Test mode or no key selects deterministic FakeProvider; otherwise AnthropicProvider uses backend settings, timeout and Pydantic structured parsing. Provider errors are sanitized to 502. No key is required for an offline demo.

`api/app/ai/context.py` assembles names, company name, contact custom fields, deal briefs with translated stage labels and at most 20 recent activities. Dedicated email/phone fields, consent records and internal IDs are omitted. Custom values and activity bodies are still free text: this is field minimization, not a guarantee that submitted text contains no PII or identifiers.

Generation requires ai:use. Follow-up generation checks current granted consent, otherwise returns 409; acceptance checks it again. AI_MAX_CALLS_PER_DAY is enforced per tenant since UTC midnight by counting persisted suggestions under a transaction advisory lock. It counts successful saved generations, not failed provider attempts or token spend, so it is not a hard billing ceiling.

A successful result is saved as proposed. Accept/reject additionally requires contacts:write, locks the suggestion, and only permits a proposed decision. Accept creates a **note** activity (with optional edited text); reject creates none. Nothing is sent externally. Dedicated AI audit diffs contain kind/provider/model/prompt version/status, not output text. Accepted content is nevertheless stored in the note, and the ordinary activity audit includes its sanitized body; do not describe the entire audit log as output-free. Sources: `api/app/ai/service.py`, `api/app/ai/repo.py`, `api/app/activities/service.py`, `api/app/audit/service.py`.

## Security controls and limits

Implemented controls include negative JWT verification, permission checks, repository isolation plus forced RLS, constrained Pydantic inputs, bounded bodies, CORS origin allowlist, X-Content-Type-Options, X-Frame-Options, Referrer-Policy and API Cache-Control: no-store. Local dev tokens are rejected in prod; settings require nonempty, non-placeholder Auth0 domain/audience in prod. This is narrower than the specification's general goal of validating every production secret.

Audit sanitization redacts recognized credential keys and bounds large values; it is not a general PII scrubber. Never log tokens, credentials or private contact content. `.github/workflows/ci.yml` runs backend lint/tests and pip-audit, the web lint/tests/build and `npm audit`, and gitleaks. The web keeps Auth0 tokens in memory and the demo dev token only in sessionStorage, and renders AI output and notes as plain text. There is no claim of production deployment or legal compliance.

## Testing and verification

Run `python scripts/verify_worktree.py` from the repository root. It executes backend ruff and pytest, then web lint, Vitest and build (which includes TypeScript checking). It reuses existing installed dependencies and local test database configuration; it does not install packages.

`api/tests/test_auth.py` covers JWT/permissions; `api/tests/test_rls.py` checks isolation below repositories. Resource suites cover cross-tenant access and business rules. `api/tests/test_http_hardening.py` covers HTTP defenses; `api/tests/test_ai_api.py`, `api/tests/test_ai_context.py` and `api/tests/test_ai_providers.py` exercise AI workflow and minimization. `api/tests/evals/test_evals.py` runs deterministic fake-provider checks over `api/tests/evals/cases.yaml`; `api/scripts/run_evals.py` supports explicit manual provider evaluation. Fake evals do not prove a live model never invents facts. The existing frontend smoke test is `web/src/App.test.tsx`; auth, board and consent interaction tests belong to subsequent web implementation tasks.

## Background jobs

```text
worker <--- Redis <--- arq cron (startup and every 5 minutes)
   |
   +----> PostgreSQL as nexo_app
             nexo_tenant_ids() -> tenant_session(tenant_id) -> scan engine
```

`api/app/worker.py` enqueues one job per tenant, deduplicated by tenant and
five-minute epoch bucket. It runs the synchronous engine in a thread, with four
jobs at most and a 120-second timeout. Startup builds the AI provider once.
`nexo_tenant_ids()` exposes IDs only; tenant data stays behind forced RLS.
The worker never opens an owner connection; Compose blanks the migration URL
and owner/bootstrap passwords inherited from the env file. The API applies
migrations before worker operation.

Redis is internal to each Compose project, without published ports or persistent
storage. Queue loss is recovered by a later tick; PostgreSQL holds reminders and
their unique deduplication keys. Redis is optional for the API and for
`python -m app.cli run-reminders [--tenant UUID]`, which prints tenant IDs and
created/resolved/digest counts without names or reminder bodies.

Pack rules and due tasks create in-app reminders; stale causes resolve them.
Each tenant's IANA timezone determines today and the daily digest gate at 08:00.
System writes have a null audit actor; digest audits contain provider, model and
prompt version, never generated text. Demo seeding scans immediately with Fake;
before 08:00 local time, the digest waits for a later scan. See
[ADR 0007](adr/0007-background-jobs-arq.md).

## Known debt and selected decisions

AI generation holds a database transaction and tenant advisory lock during the external call, tying connection use and tenant concurrency to provider latency. Provider construction occurs per request (`api/app/ai/deps.py`), without a shared client lifecycle. HTTP throttling is in-memory and per process, resets on restart and is not a distributed quota; Redis-backed limiting is future work. These choices fit the MVP, not a scaled deployment.

PostgreSQL was selected partly for future full-text search, but current contact search uses case-insensitive substring matching (`api/app/contacts/repo.py`). Packs are lazily loaded and cached by `api/app/packs/loader.py`, rather than explicitly validated in a startup hook; activity templates from the design are not implemented in the Pack schema.

Decision records: [modular monolith](adr/0001-modular-monolith.md), [RLS](adr/0002-postgres-rls-multitenancy.md), [authentication](adr/0003-auth0-with-dev-tokens.md), [packs](adr/0004-vertical-packs-as-yaml.md), [AI review](adr/0005-ai-human-in-the-loop.md), [SPA](adr/0006-react-spa.md).
