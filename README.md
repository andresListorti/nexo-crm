# Nexo CRM

[Español](README.es.md)

**Released: v1.1. v1.2 implementation under verification.**

English/Spanish CRM for professional services, with configurable insurance, legal intake and job-search packs. The source includes a React SPA, FastAPI API and PostgreSQL 16 with tenant isolation.

## Features

- Pipeline board with drag-and-drop and a stage selector; localized labels and currency.
- Searchable, paginated contacts, contact details, deals, consent history and activity timeline.
- AI summaries, lead scores and follow-up drafts with human acceptance/rejection. Acceptance saves a note; nothing is sent.
- Auth0 or local dev JWT authentication, role permissions, forced PostgreSQL RLS and tenant-scoped audit log.
- Fictional bilingual seed data and job-search CSV import.
- In-app reminders from pack rules and due tasks, with a tenant-local daily AI digest.

Use fictional data only. Never commit credentials, personal data or client documents. This is not a production deployment or a claim of legal compliance.

## Local web demo

Requires Docker Engine and Compose v2. Commands below use a POSIX shell (for example Git Bash), from the repository root.

```sh
cp .env.example .env
```

Replace every `change-me` value in `.env`. Choose distinct random hexadecimal passwords for `NEXO_POSTGRES_PASSWORD`, `NEXO_OWNER_PASSWORD`, `NEXO_APP_PASSWORD`; match the latter two in `MIGRATION_DATABASE_URL` and `DATABASE_URL`. Keep `APP_ENV=dev`, `ANTHROPIC_API_KEY=` and `VITE_AUTH0_DOMAIN=` for a local demo with the deterministic Fake AI and no paid API calls. Keep `CORS_ORIGINS=["http://localhost:5173"]` and `VITE_API_URL=http://localhost:8000`.

```sh
docker compose up -d --build
curl --fail http://localhost:8000/health
docker compose exec api python -m app.cli dev-keys
docker compose exec api python -m app.cli seed-demo
docker compose exec api python -m app.cli dev-token --tenant 6c4297af-a20d-522b-90e5-4209f076fc01 --sub 'demo|insurance_fl|admin' --role admin --minutes 60
```

Generate keys only on first setup; existing keys cause `dev-keys` to refuse overwriting. The seed creates two fictional tenants and prints admin tokens. The last command explicitly issues a fresh 60-minute token for the seeded insurance admin. Treat printed tokens as credentials; do not capture or share them.

Open <http://localhost:5173>, paste that token into the demo sign-in form and submit. `/api/v1/me` validates it. Open Pipeline, then Contacts and a contact detail. `/` redirects to `/pipeline`; contact detail is `/contacts/:id`. Swagger is at <http://localhost:8000/docs>: choose **Authorize** and paste the token.

The demo token stays in `sessionStorage["nexo.devToken"]`; sign-out clears it. Only language is stored in `localStorage["nexo.lang"]`. Expired or invalid tokens require signing in again. Compose exposes PostgreSQL on 5432, API on 8000 and web on 5173 (container port 8080). Database and dev keys persist in named volumes. Password changes in `.env` do not rotate existing database roles. The API entrypoint applies migrations before starting.

Running `seed-demo` again preserves edits and prints fresh tokens. `seed-demo --reset` deletes and recreates only the two reserved demo tenants, including their edits, consents and audit history; use only when intentionally resetting the demo.

## Background reminders (v1.2 implementation)

Compose includes `redis` and `worker`. The arq worker scans at startup and every
five minutes, using the application DB role and tenant RLS. Redis publishes no
ports; each private instance has its own queue. Start the API (which applies
migrations) before operating the worker. The seed creates overdue/today tasks
and idle deals, then scans immediately with Fake. The digest appears after
08:00 in the tenant's timezone. Open **Reminders** in the navigation rail.

To scan synchronously without Redis:

```sh
docker compose exec api python -m app.cli run-reminders
docker compose exec api python -m app.cli run-reminders --tenant 6c4297af-a20d-522b-90e5-4209f076fc01
```

Output contains tenant UUIDs and created/resolved/digest counts only. For a free
local demo, keep `ANTHROPIC_API_KEY` empty for both API and worker. These reminders
stay in the application; no email, SMS or push is sent.

## Auth0 web mode

Configure your own Auth0 Single Page Application with Allowed Callback URLs, Allowed Logout URLs and Allowed Web Origins all set to `http://localhost:5173`. The SPA uses Authorization Code + PKCE and in-memory tokens, without a frontend client secret.

Set public build variables `VITE_AUTH0_DOMAIN`, `VITE_AUTH0_CLIENT_ID`, `VITE_AUTH0_AUDIENCE`, and `VITE_API_URL` in `.env`. Match the domain and API audience with backend `AUTH0_DOMAIN` and `AUTH0_AUDIENCE`. Rebuild with `docker compose up -d --build` after changes: Vite variables are compiled into the assets. Never put secrets in `VITE_*`.

Provision a tenant and matching user using `create-tenant --name "Demo Insurance" --pack insurance_fl --locale en`, then `add-user --tenant <tenant-uuid> --sub <auth0-subject> --email <fictional-email> --role admin`, each prefixed by `docker compose exec api python -m app.cli`. Configure the access token's `https://nexo-crm.dev/tenant_id` claim and `permissions` for that tenant/user. A signed token without a matching user returns 403. There is no public signup or tenant switch. `APP_ENV=prod` disables dev commands and requires valid backend Auth0 settings; this alone is not a production deployment procedure.

## AI and security

Follow-ups require current granted consent for `email`, `sms` or `call`; otherwise generation returns 409. Consent is checked again at acceptance. Suggestions remain proposed until reviewed; acceptance creates a timeline note, rejection creates no activity. Without a backend key, AI uses Fake; tests always use Fake. A real provider requires separate spending authorization. `AI_MODEL` and `AI_MAX_CALLS_PER_DAY` configure the backend model and tenant daily generation cap (UTC); limits return 429, provider failures 502. Do not put sensitive content in custom fields or activity bodies, which enter AI context.

JWT tenant identity drives transaction-local `app.tenant_id` and forced RLS under a non-owner application DB role. Cross-tenant resources return 404. Audit access requires `audit:read`; AI generation requires `ai:use`, and accept/reject also requires `contacts:write`. HTTP controls include CORS, request limits, security headers and an in-memory per-process rate limiter. Known debt includes open DB transactions during AI calls and provider construction per request.

## Documentation and verification

- [Architecture](docs/architecture.md) and [ADRs](docs/adr/).
- [Separate instance setup](docs/private-instance.md).
- [Five-minute demo](docs/demo-script.md) / [Guion en español](docs/demo-script.es.md).

With the configured local development environment and a disposable test database, run from the root:

```sh
python scripts/verify_worktree.py
```

The helper expects the main checkout's `api/.venv`, local `.env` and installed web dependencies. It runs Ruff, pytest, web lint, tests and build. Do not point tests at real data. For web checks separately:

```sh
cd web
npm run typecheck
npm run lint
npm test
npm run build
```

The build includes TypeScript checking. Backend tests include `api/tests/test_rls.py`; see the demo for a focused isolation test.

## What's next

M2 reminders are implemented locally; release integration and demo verification
are pending. M3–M12 remain roadmap targets:

| Milestone | Planned outcome |
|---|---|
| M3 | CSV import/mapping, deduplication/merge, export, deletion requests |
| M4 | Invitations, user management, Auth0 Organizations, ownership/assignment |
| M5 | Conversion, win rate, forecast and activity dashboards, saved views |
| M6 | Lead forms, API keys, webhooks, lead-qualifier integration |
| M7 | Gmail/Outlook timeline sync, consent-aware sending, templates, meetings |
| M8 | pgvector search, next actions, permission-scoped MCP, expanded evals |
| M9 | Twilio SMS/WhatsApp, consent enforcement, STOP opt-out |
| M10 | Cloud deployment, read-only public demo, backups, observability, runbook |
| M11 | Load/accessibility/security reviews, controls docs, medical-pack HIPAA readiness assessment |
| M12 | Private job-search interview notes, follow-up cadences, application analytics |

MIT licensed; see [LICENSE](LICENSE).
