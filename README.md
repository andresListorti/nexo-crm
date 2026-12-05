# Nexo CRM

[Español rioplatense](README.es.md)

**Status: v0.1 - foundation**

Nexo is an English/Spanish CRM for small US professional-services businesses,
demonstrated as a Florida insurance agency. It is a portfolio project for AI-native
full-stack engineering, a reusable core adapted through configurable vertical
packs, and the basis for the owner's separate private job-search instance. Real
private data never belongs in this repository.

The foundation targets Python 3.13, FastAPI, PostgreSQL 16, SQLAlchemy, Alembic,
Auth0/dev JWTs, and companies/contacts CRUD under `/api/v1`. Swagger is the v0.1
demo interface. This branch prepares container delivery and CI; migrations, CLI,
authentication, CRUD and HTTP hardening are being integrated separately. The
commands below describe the integrated foundation, not a completed release.
Docker startup, the end-to-end demo and hosted CI have not been verified here.

## Demo data only

Use invented companies, contacts and identities. Do not commit credentials,
client documents, personal data or the owner's private job-search records. This
is not a production deployment or a claim of regulatory compliance.

## Quick start (after foundation integration)

Prerequisites: Docker Engine with Compose v2. Run these commands from the repo
root in a POSIX shell (for example, Git Bash).

```sh
cp .env.example .env
```

Edit `.env`: replace every `change-me` value with your own local configuration.
Use distinct random hexadecimal passwords for `NEXO_POSTGRES_PASSWORD`,
`NEXO_OWNER_PASSWORD` and `NEXO_APP_PASSWORD`; match the latter two in the
corresponding database URLs. Keep `APP_ENV=dev` for the offline demo; Auth0
credentials are required for production authentication. No AI key is needed for
this foundation. Compose overrides the database URL hosts to `db` inside the API
container; local Python commands use the `localhost` URLs in `.env`.

```sh
docker compose up -d --build
curl --fail http://localhost:8000/health
# Expected after integration: {"status":"ok"}

docker compose exec api python -m app.cli dev-keys
docker compose exec api python -m app.cli create-tenant --name "Demo Insurance" --pack insurance_fl --locale en
# Copy the printed tenant UUID into TENANT_ID:
TENANT_ID='<printed-tenant-uuid>'
docker compose exec api python -m app.cli add-user --tenant "$TENANT_ID" --sub demo-admin --email admin@example.com --role admin
docker compose exec api python -m app.cli dev-token --tenant "$TENANT_ID" --sub demo-admin --role admin --minutes 60
```

Open <http://localhost:8000/docs>, choose **Authorize** and paste the printed
JWT. Create and list a company, then a contact linked to that company. These
operator commands provision the demo explicitly; no automatic seed is promised.
The API waits for PostgreSQL health, runs `alembic upgrade head` with
`MIGRATION_DATABASE_URL`, then starts Uvicorn on port 8000 with the app-role
`DATABASE_URL`. The container runs as a non-root OS user.

The database volume survives container recreation. Local dev keys created inside
the API container do not survive its recreation; regenerate them and issue a new
token afterward. PostgreSQL initialization runs only on an empty database volume;
changing `.env` passwords does not rotate existing database roles.

## Bilingual demo seed (v0.2)

After configuring the local database, applying migrations and generating dev
keys with `dev-keys` as above, load the fictional demo:

```sh
docker compose exec api python -m app.cli seed-demo
# Optional: replace only these two demo tenants and all their records:
docker compose exec api python -m app.cli seed-demo --reset
```

For local Python, run `python -m app.cli seed-demo` from `api/` instead.
The command requires the owner database URL and refuses `APP_ENV=prod`, including
with `--reset`. Keep the printed admin tokens private; they expire in 60 minutes.
Run it again to print fresh tokens. Without `--reset`, existing demo data stays
unchanged, including any edits made during your walkthrough.

- **Sunshine Coast Insurance (Demo)**: Miami, `insurance_fl`, 30 contacts (15
  prefer Spanish), 10 fictional households, 20 deals spanning every pack stage,
  realistic carrier names and renewal dates, mixed consent history and 40
  activities, including open and completed tasks.
- **Ríos & Partners Law (Demo)**: `law_intake`, 8 contacts (4 prefer Spanish),
  4 deals spanning every stage, consent history and 8 activities.

Each tenant has one admin and one agent. People and households are invented and
marked as demo; emails and company websites use `example.com`. Carrier names
provide context only and imply no affiliation. Reset deletes only the reserved
demo tenants' data, including walkthrough edits and audit/consent history.

Open <http://localhost:8000/docs>, choose **Authorize** and paste one admin token.
Use `GET /api/v1/pack`, `GET /api/v1/contacts`, `GET /api/v1/deals` and
`GET /api/v1/pipeline` to explore that tenant; move a deal using
`POST /api/v1/deals/{id}/move` with a stage key from its pack. Inspect consent at
`GET /api/v1/contacts/{id}/consents`. After Task 8 is integrated, inspect
`GET /api/v1/contacts/{id}/timeline` and `GET /api/v1/tasks`, and log a call for
a contact whose current call consent is revoked to see `consent_warning: true`.
Authorize with the other token to explore the law pack. This section is a local
walkthrough guide; it does not assert Docker or browser verification.

## AI assist

AI assist provides contact summaries, follow-up drafts and lead scores (0-100
with reasons). Generation stores a suggestion as `proposed`; human review and
explicit acceptance are required before saving it as a contact note activity.
Nothing is sent to the contact. Rejecting a suggestion creates no activity.

All AI endpoints require `ai:use`; accepting or rejecting also requires
`contacts:write`. Follow-up drafts require current `granted` consent for the
requested channel (`email`, `sms` or `call`), otherwise the API returns 409.
Consent is checked again on acceptance; revoked consent returns 409. Accepting
or rejecting a suggestion already decided also returns 409.

Without a key, the deterministic Fake provider runs offline. `APP_ENV=test`
always uses Fake, even with a key. To enable Claude outside tests, configure
your own git-ignored `.env` (the key below is a placeholder, not a credential):

```dotenv
ANTHROPIC_API_KEY=<your-own-anthropic-api-key>
AI_MODEL=claude-haiku-5-5
AI_MAX_CALLS_PER_DAY=200
```

Enabling Claude requires your own spending authorization and uses your tokens.
The daily cap counts stored generations per tenant from midnight UTC; reaching
it returns 429 (`AI daily limit reached`). Provider failures return 502
(`AI provider unavailable`). Keep the key backend-only and never commit it.

Provider context contains first/last name, preferred language, company name,
pack key, custom fields, deals (title, localized stage, amount, currency and
outcome), and the latest 20 activities (type, body and timestamp). UUIDs, email,
phone and consent records are excluded. Custom fields and activity bodies are
included: use invented demo data and avoid sensitive content there too.

Using a local demo token and contact UUID, generate a summary, review its
`output`, then copy its suggestion `id` to accept it. Values below are
placeholders; run in a POSIX shell:

```sh
TOKEN='<your-demo-jwt>'
CONTACT_ID='<your-demo-contact-uuid>'
curl --fail -X POST "http://localhost:8000/api/v1/contacts/$CONTACT_ID/ai/summary" \
  -H "Authorization: Bearer $TOKEN"
# Review the response before accepting:
SUGGESTION_ID='<returned-suggestion-uuid>'
curl --fail -X POST "http://localhost:8000/api/v1/ai/suggestions/$SUGGESTION_ID/accept" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"edited_text": null}'
```

Acceptance returns the saved note's `activity_id`; `edited_text` optionally
replaces the generated text (maximum 4000 characters). Other endpoints are
`POST /api/v1/contacts/{id}/ai/score`,
`POST /api/v1/contacts/{id}/ai/followup` (body
`{"channel":"email","language":null}`; null uses the contact's language),
`GET /api/v1/contacts/{id}/ai/suggestions?status=proposed`, and
`POST /api/v1/ai/suggestions/{id}/reject`.

Run evals from `api/` using the configured Python environment:

```sh
cd api
python scripts/run_evals.py --provider fake
# Optional, only with your own key and spending authorization; spends your tokens:
python scripts/run_evals.py --provider anthropic
```

## Security model

The foundation's target controls (integration and tests are still in progress):

- Auth0 JWTs use RS256 with signature, issuer, audience and expiry validation and
  cached JWKS. Permissions come from `permissions`; roles are `admin`, `agent`,
  and `viewer`. Tenant identity comes only from
  `https://nexo-crm.dev/tenant_id`, never from a request body or URL.
- Operators provision tenants and users. A valid JWT needs a matching `users`
  row in its tenant (otherwise 403); missing/invalid authentication returns 401,
  and cross-tenant access returns 404. No public signup or tenant switching.
- Repositories filter by tenant, and PostgreSQL enforces forced Row-Level
  Security using a transaction-local `app.tenant_id`. The app role is a
  non-owner without superuser or RLS-bypass privileges; the owner URL is for
  migrations/operator commands. Local RSA dev tokens are limited to dev/test;
  production configuration rejects missing or placeholder Auth0 settings.
- HTTP defenses include size limits, a CORS allowlist, security headers and
  per-process in-memory rate limiting. Redis-backed limiting is planned for M2.
  BOLA/RLS, negative JWT and permission tests accompany the foundation work.
- Each installation brings its own credentials in a git-ignored `.env`; only
  placeholder configuration is committed. Gitleaks scans history in CI, and
  `pip-audit` checks backend dependencies. Secrets and PII must not be logged.

AI assist uses the backend-only configuration described above. The planned SPA
uses Auth0 Authorization Code + PKCE without a frontend client secret.

## Verification

With Python 3.13 and a locally configured PostgreSQL instance (or the Compose
`db` service), the backend commands are:

```sh
cd api
python -m pip install -e ".[dev]"
ruff check .
# Export DATABASE_URL and MIGRATION_DATABASE_URL for nexo_test using the
# app and owner roles respectively; keep APP_ENV=test.
env -u NEXO_ENV_FILE pytest -q
pip-audit
```

Do not point tests at private or production data. CI initializes both databases
and roles with the same SQL as `docker/init-db.sh`, using throwaway credentials.
No separate typechecker is configured. Static delivery checks can be run from
the repository root with `python -m unittest discover -s tests -v` (requires
PyYAML). They parse YAML and check configuration contracts; they do not run
containers or prove that the complete application starts.

## Roadmap

The v0.3 AI scope is marked done below; other rows remain design
targets. Backend quality stays in scope
if scheduling slips; cuts are ordered: law pack, eval set, contacts-list screen,
then drag-and-drop (use a stage dropdown).

| Target day (2026) | Version | Planned outcome |
|---|---|---|
| Dec 5 | v0.1 | Foundation: Compose, migrations, Auth0/dev tokens, tenants/companies/contacts, RLS/BOLA tests, CI, Swagger demo |
| Dec 6 | v0.2 | Packs, deals/pipeline, activities, consent, audit log, seed data |
| Dec 7 | v0.3 | **Done (AI scope):** AI assist (Fake + optional Claude), suggestions workflow, evals; web remains planned |
| Dec 8 | v1.0 | Three-screen EN/ES web UI, architecture/ADRs, demo script, private job-search instance |

| Milestone | Planned outcome |
|---|---|
| M2 | Redis/arq background jobs, renewal/follow-up reminders, due tasks, AI digests |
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

Each later milestone must include tests, docs and a demo before the next begins.
The private instance will have its own `.env`, volume, tenant and CSV import;
the owner loads real data separately. See the [design](docs/superpowers/specs/2026-12-05-nexo-crm-design.md)
and [foundation plan](docs/superpowers/plans/2026-12-05-v0.1-foundation.md).

MIT licensed; see [LICENSE](LICENSE).
