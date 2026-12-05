# Nexo CRM — Design

Date: 2026-12-05 · Status: draft, awaiting owner approval

## 1. Intent and why

Nexo is a bilingual (English/Spanish) CRM for small US professional-services businesses, demoed as a
Florida insurance agency. It exists for three reasons, in priority order:

1. **Portfolio piece for "AI-Native Full-Stack Engineer" roles.** A CTO who prioritizes Python,
   FastAPI and Auth0 must be able to open the public GitHub repo and see production-grade backend
   judgment: clean architecture, real security, tests, CI, honest docs.
2. **Reusable model.** One core, adapted per industry through configuration ("vertical packs"),
   not forks.
3. **Owner's private use.** The owner runs a private local instance with a job-search pack
   (companies, recruiters, applications moving through a hiring pipeline). That data never
   touches the public repo.

## 2. Goals, non-goals, anti-goals

**Goals (MVP, 4 days)**
- FastAPI backend with Auth0 login, role-based permissions and strict tenant isolation.
- Core CRM: companies, contacts, deals in a configurable pipeline, activities (notes, calls,
  tasks), audit log.
- Vertical packs as config: `insurance_fl` (demo), `law_intake`, `job_search`.
- Contact-consent tracking for calls/SMS/email (TCPA / Florida FTSA aware; not legal advice).
- AI assist, human-in-the-loop: contact summary, follow-up draft in the contact's language, lead
  score with explanation. Works without an API key through a deterministic fake provider.
- Small React UI: pipeline board, contact page with timeline and AI panel, EN/ES toggle.
- `docker compose up` runs everything; CI green; demo data seeded.
- **Every day ends demoable** (git tag per day). Nothing is left half-built on main.

**Non-goals (MVP)**: email/calendar sync, real SMS/calls, billing, marketplace, mobile app,
cloud deploy, multi-language beyond EN/ES, HIPAA (medical pack is documented as future work only).

**Anti-goals (failure even if it "works")**
- AI-generated boilerplate nobody can explain ("slop"): every module must be explainable by the
  owner in an interview.
- Any path where one tenant can read another tenant's data.
- Secrets or real personal data committed.
- Claims the code doesn't back (e.g., "HIPAA compliant", "production deployed").
- A half-finished UI on main.

## 3. Constraints

- 4 days: Sat 2026-12-05 → Tue 2026-12-08.
- Claude budget is low (~20% weekly left until Monday): Codex implements most code; Claude plans
  and reviews.
- Stack fixed by the target role: Python 3.13, FastAPI, Auth0. Same tooling as the owner's
  `lead-qualifier-agent` (PyJWT, SQLAlchemy 2, Alembic, ruff, pytest) so patterns are reused.
- Public repo, MIT license, demo data only, README in EN + `README.es.md`.

## 4. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | FastAPI modular monolith + PostgreSQL + small React/TypeScript SPA | Shows full-stack and keeps the CTO's focus (Python) as the centerpiece. Frontend is the schedule risk, so it is kept to 3 screens and built last. |
| B | FastAPI + server-rendered Jinja/HTMX | Faster, all Python, but reads weaker for a "full-stack" role and Auth0 SPA flows are less standard. |
| C | Next.js full-stack (TypeScript) | Drops Python/FastAPI — contradicts the target role. Rejected. |
| — | Microservices | Wrong for a small team; a modular monolith with clear boundaries is the defensible call. Rejected. |

Database: **PostgreSQL over MySQL** (used in lead-qualifier) for Row-Level Security, JSONB custom
fields and full-text search. Choice made by Claude; owner delegated the "how".

## 5. Architecture

```
web/ (React+TS, Vite, Auth0 SPA SDK)  ──HTTPS/JWT──▶  api/ (FastAPI)
                                                       ├─ routers   (HTTP, validation, auth deps)
                                                       ├─ services  (business rules, audit, AI)
                                                       ├─ repos     (SQLAlchemy, always tenant-scoped)
                                                       └─ packs/    (YAML vertical configs)
                                                     PostgreSQL 16 (RLS enabled)
```

Modules: `auth`, `tenancy`, `companies`, `contacts`, `deals` (+pipeline), `activities`,
`consent`, `audit`, `packs`, `ai`. Routers never touch the DB directly. API under `/api/v1`,
OpenAPI at `/docs`.

### 5.1 Data model (all tables have `id UUID`, `tenant_id`, `created_at`, `updated_at`)

- `tenants` (name, pack_key, default_locale)
- `users` (auth0_sub, email, role) — linked to one tenant in MVP
- `companies` (name, website, custom JSONB)
- `contacts` (company_id?, first/last name, email, phone, preferred_language `en|es`, custom JSONB)
- `deals` (contact_id, company_id?, title, amount_cents, currency, stage_key, owner_user_id,
  expected_close, custom JSONB, `closed_at`, `outcome won|lost|null`)
- `activities` (contact_id?, deal_id?, type `note|call|email|task|stage_change`, body, due_at,
  done_at, author_user_id)
- `consents` (contact_id, channel `call|sms|email`, status `granted|revoked`, source, captured_at,
  captured_by) — append-only history
- `ai_suggestions` (kind, target, input_hash, output, model, prompt_version, status
  `proposed|accepted|rejected`, decided_by)
- `audit_log` (actor, action, entity, entity_id, diff JSONB, at) — append-only

Soft delete via `deleted_at` on companies/contacts/deals. Money in integer cents.

### 5.2 Vertical packs

YAML in `api/app/packs/<key>.yaml`, validated by Pydantic at startup:
pipeline stages (key, EN/ES labels, order, won/lost flags), custom field schema per entity
(type, required, EN/ES labels), activity templates. Custom fields are validated against the pack
on write. Packs: `insurance_fl` (New → Contacted → Quoted → Bound → Renewal due; policy type,
carrier, renewal date), `law_intake` (Inquiry → Consult → Retained / Declined; practice area),
`job_search` (Saved → Applied → Screening → Interview → Offer / Rejected; role, source, salary
range). The job-search pack is public; the owner's real data is not.

### 5.3 Auth and tenancy

- Auth0, RS256, verify `iss`, `aud`, `exp`, signature via cached JWKS. Permissions from the
  `permissions` claim (Auth0 RBAC): `admin`, `agent`, `viewer` map to scopes like
  `contacts:read`, `deals:write`, `ai:use`, `audit:read`.
- Tenant comes from a namespaced custom claim set by an Auth0 Action, never from the request
  body or URL.
- Defense in depth: (1) every repository query filters by tenant; (2) PostgreSQL RLS policies on
  every tenant table using `current_setting('app.tenant_id')`, set with `SET LOCAL` per
  transaction; the app connects as a non-owner role and tables use `FORCE ROW LEVEL SECURITY`.
- Test/dev mode: a local RSA key pair signs tokens for tests and the offline demo. Enabled only
  when `APP_ENV in {dev,test}`; the app refuses to start with it in `prod`.
- Cross-tenant access returns **404**, not 403 (doesn't leak existence).
- Provisioning (MVP): tenant and role are assigned only by an operator. In Auth0, the user's
  `app_metadata.tenant_id` is set by the admin and an Auth0 Action copies it into the custom claim;
  roles use Auth0 RBAC. Locally, a CLI command (`python -m app.cli add-user`) creates the tenant
  and the `users` row. A token whose `sub` has no `users` row in that tenant gets 403. No
  self-signup, no in-app tenant switching in MVP.

### 5.3.1 Consent rules (MVP)

- Consent is recorded, shown on the contact page and audited.
- Drafting an outbound message (AI follow-up) for a channel requires current `granted` consent
  for that channel; otherwise the API returns 409 with a clear reason.
- Logging a past activity (a call that already happened) is never blocked; if consent for that
  channel is missing, the activity is saved with a `consent_warning` flag shown in the UI.

### 5.4 AI assist

- `AIProvider` interface; `AnthropicProvider` (model from env, default a Claude Haiku-class model
  for cost) and `FakeProvider` (deterministic, used in tests and when no key is set).
- Features: `summarize_contact`, `draft_followup(language)`, `score_lead` (0–100 + reasons,
  structured output validated by Pydantic).
- Rules: only needed fields are sent (no consent records, no internal IDs); outputs stored as
  `ai_suggestions` with status `proposed`; a human accepts/edits before anything becomes an
  activity; every call audited; per-tenant rate limit.
- Small eval set (`tests/evals/`) with golden cases checking structure, language and no invented
  facts, runnable against the real provider manually and the fake in CI.

### 5.4.1 Bring your own keys

Every installation uses its own credentials; the repo ships none. `ANTHROPIC_API_KEY` and the
Auth0 domain/audience/client ID come from each installer's `.env` (git-ignored; only
`.env.example` with placeholders is committed). With no AI key the app runs on `FakeProvider`,
so a cloned repo works offline and never spends anyone's tokens. The AI key lives only in the
backend and is never sent to the browser or logged. The SPA is an Auth0 public client
(Authorization Code + PKCE), so no client secret exists in the frontend. Optional
`AI_MAX_CALLS_PER_DAY` caps spend per installation.

### 5.5 Security checklist (each item has a test or CI step)

BOLA/IDOR tests for every resource · RLS test bypassing the repo layer · JWT negative tests
(wrong aud/iss, expired, bad signature) · permission tests per role · rate limiting · input size
limits · CORS allowlist · security headers · no secrets in repo (`.env.example` only), enforced
by a gitleaks pre-commit hook and a gitleaks CI job from the first commit · settings refuse to
start in `prod` with placeholder or missing secrets ·
`pip-audit` + `npm audit` in CI · structured logs without PII.

### 5.6 Frontend (built last)

Vite + React + TypeScript, Auth0 React SDK, i18n EN/ES. Screens: pipeline board (drag a deal to a
stage), contact page (details, consent, timeline, AI panel with accept/reject), contacts list
with search. Offline demo mode uses the dev token.

### 5.7 Ops

`docker compose up` → db, api (runs migrations + seed), web. GitHub Actions: ruff, pytest against
a Postgres service, pip-audit, web build. Seed: one insurance tenant (Miami, ~30 contacts, mixed
EN/ES, deals in every stage), one law tenant (to prove isolation and packs).

## 6. Delivery plan (each day ends tagged and demoable)

| Day | Tag | Demoable result |
|---|---|---|
| Sat 12/05 | `v0.1` | Repo, compose, Postgres, migrations, Auth0 + dev tokens, tenants/companies/contacts CRUD with RLS + BOLA tests, CI green. Demo via Swagger. |
| Sun 12/06 | `v0.2` | Packs, deals + pipeline, activities, consent, audit log, seed data. |
| Mon 12/07 | `v0.3` | AI assist (fake + Claude), suggestions workflow, evals. Start web. |
| Tue 12/08 | `v1.0` | Web UI 3 screens EN/ES, READMEs EN/ES, architecture doc + ADRs, demo script. Owner's private instance with `job_search`. |

If a day slips, the cut order is: law pack → eval set → contacts list screen → drag-and-drop
(fallback: stage dropdown). Backend quality is never the thing cut.

### 6.1 Full product roadmap (after MVP)

The MVP is milestone 1 of a complete product. Each later milestone is shipped whole (tests, docs,
demo) before the next starts; order may change, scope may not silently shrink.

| # | Milestone | Outcome |
|---|---|---|
| M2 | Background jobs & reminders | Worker (Redis + arq), renewal and follow-up reminders, task due notifications, scheduled AI digests. |
| M3 | Import / export & data hygiene | CSV import with column mapping, duplicate detection and merge, full export, data-deletion requests. |
| M4 | Teams | Invitations, user management UI, Auth0 Organizations, record ownership, assignment rules. |
| M5 | Reporting | Dashboards: conversion by stage, win rate, pipeline forecast, activity per user; saved views. |
| M6 | Lead capture & integrations | Embeddable web form, API keys, outbound webhooks, `lead-qualifier-agent` integration. |
| M7 | Email & calendar | Gmail/Outlook OAuth sync into the timeline, send with consent check, templates, meetings. |
| M8 | AI v2 | Natural-language search (pgvector), next-best-action, MCP server exposing the CRM to AI agents (permission-scoped), expanded evals. |
| M9 | SMS / WhatsApp | Twilio messaging with consent enforcement and STOP opt-out handling. |
| M10 | Deploy & operations | Cloud deploy with a read-only public demo tenant, backups, observability (OpenTelemetry, error tracking), runbook. |
| M11 | Hardening | Load tests, accessibility audit, security review, controls documentation, medical-pack HIPAA readiness assessment. |
| M12 | Job-search power features | Interview prep notes, follow-up cadences, application analytics for the owner's private instance. |

"Owner's private instance" means: a separate, ready-to-run local setup (its own `.env`, database
volume and tenant on the `job_search` pack) plus a CSV import command. The owner loads real data
himself; it is never committed, and `PRIVATE/` and `*.private.*` are git-ignored.

## 7. Working model

Claude (Opus): plan, task specs, review of each diff. Codex: implements tasks with tests first.
Claude verifies in a real browser before calling a milestone done.

## 8. Left to the builder

Exact library choices within the stack (e.g., JWKS caching approach, rate-limit implementation,
i18n library), file layout inside modules, seed content, UI styling (clean, light theme default).
