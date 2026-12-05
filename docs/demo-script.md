# Five-minute CTO demo — v1.0

Use fictional seed data and the local Fake AI only. Prepare the environment before the five-minute presentation: follow the README's `.env` setup, leave `ANTHROPIC_API_KEY` and `VITE_AUTH0_DOMAIN` empty, and use a POSIX shell from the repository root. Commands and expected behavior below are a walkthrough, not evidence that a browser demo has been run.

## Preparation / start (0:00–0:40)

```sh
docker compose up -d --build
curl --fail http://localhost:8000/health
docker compose exec api python -m app.cli dev-keys
docker compose exec api python -m app.cli seed-demo
docker compose exec api python -m app.cli dev-token --tenant 6c4297af-a20d-522b-90e5-4209f076fc01 --sub 'demo|insurance_fl|admin' --role admin --minutes 60
```

Run `dev-keys` only for first setup; skip it when keys already exist. The seed preserves existing edits and prints tokens for both fictional tenants. Keep tokens off shared screens and recordings. Do not use `--reset` unless intentionally discarding demo changes. Pre-open <http://localhost:5173> and <http://localhost:8000/docs>. Prepare a separate disposable test database and Python environment as used by backend tests; never use the demo database for pytest.

## Sign in and pipeline (0:40–1:20)

Paste the insurance admin token in the web demo sign-in form. The app validates `GET /api/v1/me`, then opens `/pipeline`. Explain that stages and labels come from `GET /api/v1/pack`. Drag an open deal to another stage. Show the same operation through the card's stage selector, the keyboard alternative. Both use `POST /api/v1/deals/{id}/move` with `{"stage_key":"<pack-stage-key>"}`. A failed move rolls back. Open the card's contact link (`/contacts/:id`).

## Consent and blocked AI (1:20–2:30)

Show contact details, related deals, consent and timeline. In the consent form choose `email`, status `revoked`, source `fictional-demo-walkthrough`, and save. This explicit step makes the demonstration repeatable regardless of seed history. Channels are `email`, `sms`, `call`.

In the AI panel select email and request a follow-up draft. Expect 409 and `No granted consent for channel email`; controls remain usable. Explain that this is a consent gate, not a provider failure. In the consent form grant email consent with the same fictional source and save. Request the follow-up again. With Fake, no paid provider is called.

## Review, accept and timeline (2:30–3:20)

Read the proposed draft and provider/model label. Edit its body if useful, then accept. Generation uses `POST /api/v1/contacts/{id}/ai/followup` with `{"channel":"email"}`. Acceptance uses `POST /api/v1/ai/suggestions/{id}/accept` with `{}` or `{"edited_text":"Reviewed fictional demo draft"}`. The accepted suggestion leaves the proposed list and its note appears in the timeline (`GET /api/v1/contacts/{id}/timeline`). Nothing is sent. Consent is checked again when accepting. Rejection creates no note.

## Spanish and API (3:20–4:00)

Use the language toggle to switch to ES. Show translated navigation, labels and localized dates; return to the pipeline to show stage labels and currency. The preference persists without a reload. Explain that interface language and contact preferred language are separate.

In Swagger choose **Authorize** and privately paste the same token. Execute `GET /api/v1/me`, `GET /api/v1/pack` and `GET /api/v1/pipeline`. Copy a fictional insurance contact ID. Replace authorization with the law tenant token from the seed and call `GET /api/v1/contacts/{id}` using that insurance ID: expect 404. Restore the insurance admin token. This demonstrates API isolation; the next test checks database RLS directly.

## RLS and audit (4:00–5:00)

In a second terminal, with installed backend dependencies and `APP_ENV=test`, `DATABASE_URL` (app role) and `MIGRATION_DATABASE_URL` (owner role) configured for a disposable test database, and `NEXO_ENV_FILE` unset, run from the root:

```sh
cd api
python -m pytest -q tests/test_rls.py::test_rls_hides_other_tenant
```

The fixtures derive a `nexo_test_<worktree-hash>` database, create it if absent and apply migrations; the owner role needs database-creation permission. The test is parametrized over users, companies and contacts: a row written in tenant A is invisible in tenant B even without an explicit query filter. Run this before presenting too; report failures rather than skipping them.

Back in Swagger, execute `GET /api/v1/audit?limit=25&offset=0` with the insurance admin token. Show the deal move, consent changes and AI `ai_accept` event from this walkthrough; entries expose action, entity, entity_id, actor_user_id, diff and timestamp `at`. Audit requires `audit:read`. AI audit metadata excludes generated output text. Close with the current limits: local demo, in-memory rate limiter, open DB transaction during AI calls, no outbound messaging or production deployment demonstrated.
