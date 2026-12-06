# AGENTS.md — how to work on Nexo CRM

This file is the handoff for any coding agent (Codex, Claude, or another orchestrator) that continues this project without the previous conversation. Read it fully before touching code. If something here contradicts the code, the code wins: fix this file in the same change.

## 1. What this is

Nexo CRM is a bilingual (EN/ES) multi-tenant CRM for small professional-services firms, with vertical "packs" (Florida insurance agency demo, legal intake, job search). It is two things at once:

1. **A public portfolio piece** for AI-native full-stack roles. Reviewers will read the code, the commits and the docs. Quality bar: secure, tested, honest, no filler ("slop"). Python + FastAPI + Auth0 are the headline skills.
2. **The owner's private tool** for tracking job applications (pack `job_search`, separate local instance, see `docs/private-instance.md`). That data is never committed, never printed, never sent anywhere.

The owner communicates in Spanish (Rioplatense). Write code, commits and code docs in English; talk to the owner in Spanish, plainly, explaining from zero when introducing anything new.

Key documents, in reading order:
- `docs/superpowers/specs/2026-12-05-nexo-crm-design.md` — product spec, roadmap M2–M12 (§6.1), security checklist (§5.5).
- `docs/architecture.md` and `docs/adr/` — how it is built and why.
- `docs/superpowers/plans/*.md` — one implementation plan per version; the newest shows the expected plan format.
- `docs/superpowers/specs/2026-12-05-web-redesign.md` — current UI direction ("Tide chart").

## 2. Stack and layout

| Area | Tech | Where |
|---|---|---|
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic | `api/app/<module>/` (router, service, repo, schemas per module) |
| DB | PostgreSQL 16, Row Level Security with `FORCE`, non-owner app role | migrations in `api/migrations/versions/`, `tenant_session` in `api/app/db.py` |
| Auth | Auth0 RS256 JWT, or local dev tokens (issuer `nexo-dev`, audience `nexo-api`) | `api/app/auth/` |
| AI | Provider interface: `FakeProvider` (default, tests) and Anthropic | `api/app/ai/` |
| Web | Vite, React 19, TypeScript, TanStack Query, react-router, i18next, @dnd-kit | `web/src/` |
| Ops | Docker Compose (db, api, web/nginx), GitHub Actions CI, gitleaks, pip-audit, npm audit | `docker-compose.yml`, `.github/workflows/ci.yml` |

Ports: API 8000, web 5173 (nginx on 8080 inside), Postgres 5432. Private instance: 5433 / 8001 / 5174.

## 3. Commands

```sh
# Full verification (ruff, pytest, web lint, web tests, web build). Must be green before any commit.
python scripts/verify_worktree.py

# Backend only
cd api && .venv/Scripts/python -m pytest -q        # Windows venv path; .venv/bin/python on POSIX
cd api && .venv/Scripts/python -m ruff check .

# Web only
cd web && npm run typecheck && npm run lint && npm test && npm run build

# Local stack + demo data
docker compose up -d --build
docker compose exec api python -m app.cli seed-demo          # prints demo tokens: never paste them in chat or logs
docker compose exec api python -m app.cli dev-token --tenant <uuid> --sub <sub> --role admin

# Secret scan over full history
gitleaks git --no-banner .
```

The verification script expects the main checkout's `api/.venv` and `web/node_modules`; worktrees get a junction to them. **Sandboxed agents cannot `pip install` or `npm install`**: the orchestrator installs any new dependency in the main checkout first, commits the lockfile, then launches the task.

## 4. Non-negotiable rules

Security (the owner's words: "que la seguridad esté estrictamente manejada, aún en el MVP"):
- Never commit or print `.env`, `PRIVATE/`, `.dev-keys/`, `*.private.*`, tokens, API keys, seed output with tokens. Note: any file named `*.private.*` is git-ignored (that is why the private compose file is `docker-compose.private-instance.yml`).
- Every installer uses their own Auth0 tenant and their own AI key. No shared credentials in code, docs or examples.
- Every table is tenant-scoped and covered by RLS; cross-tenant access returns 404. New tables need an RLS policy and a test in `api/tests/test_rls.py`.
- Every write is audited (`api/app/audit/`). AI audit entries never store generated text.
- Consent is enforced server-side before any outbound-style action (AI follow-up generation and acceptance).
- AI never writes on its own: suggestions stay `proposed` until a human accepts or rejects.
- Use fictional data only in seeds, tests, docs and screenshots.
- Run `gitleaks` before publishing. Pushing to GitHub requires the owner's explicit OK each time.

Quality:
- TDD: write the failing test first. Backend changes keep `pytest` green; web changes keep `vitest` green.
- One Alembic migration per version, created in the first stage of that version.
- Keep i18n complete in both `web/src/i18n/en.json` and `es.json`. After any agent edits JSON, check accents survived: `grep -n '[a-z]?[a-z]' web/src/i18n/es.json` must return nothing (a past agent replaced `ó` with `?`).
- No hedging filler in docs ("this does not prove…"). State what is true and what is not done yet, once.
- Before calling UI work done, use it in a real browser (Chrome) in EN and ES and say what was not tested.

## 5. How work is organized

For each version or milestone:

1. **Spec / design** — if the scope is new, write or update a spec in `docs/superpowers/specs/` and get the owner's approval.
2. **Plan** — write `docs/superpowers/plans/YYYY-MM-DD-<version>-<topic>.md` with: Goal, Architecture, Global Constraints, Review Focus, then tasks grouped in stages. Each task lists the exact files it owns, interfaces it consumes/produces, the tests to write, and its commit message. Tasks in the same stage must not touch the same files (shared i18n JSON is allowed, each task only under its own key namespace).
3. **Implement** — one agent per task, each in its own git worktree/branch. Stage N+1 starts only after stage N is merged and verified.
4. **Review** — the orchestrator reads every diff (security, tenant isolation, consent, error handling, i18n, no stray files such as logs or `RESULTADO.md`), fixes small issues directly, and runs the full verification.
5. **Integrate** — merge task branches into an integration branch (`vXX-int`), run `python scripts/verify_worktree.py`, fast-forward `main`. The owner has authorized integrating into local `main` after review + green tests (tell them each time). Pushing still needs their OK.
6. **Demo check** — `docker compose up -d --build`, walk the feature in the browser, fix findings, tag the version locally (`git tag -a vX.Y`), ask the owner before pushing.

Model choice when delegating: strong coding model for features and anything touching auth, RLS, consent or AI; a fast model for docs, config and small mechanical changes.

### Using the owner's agent harness (optional)
The owner runs a local multi-agent harness ("Arnés") that launches agents in parallel worktrees by stage and shows them live on a local dashboard. If you have it, use it with `repo` = this checkout, one task per agent, `reparar: false` (no automatic repair runs), and its verification hook (`arnes.json` → `python scripts/verify_worktree.py`). Known behavior: if an agent hits its usage limit mid-task, the harness still commits whatever exists — always review those commits; and its automatic stage integration can abort on conflicts, in which case integrate by hand as in step 5.

## 6. Current state (update this section whenever a version lands)

- Released: v0.1 foundation, v0.2 CRM core, v0.3 AI assist, **v1.0** web app + private instance + docs (tag `v1.0`, pushed). 464 backend tests, 41 web tests at v1.0.
- **v1.1** UI redesign "Tide chart" per `docs/superpowers/specs/2026-12-05-web-redesign.md`: tokens, rail shell, sign-in hero, View Transitions, scroll-driven header/edges/timeline, pipeline tide gauges with DragOverlay, contact two-column page and dark AI panel. Images live in `web/src/assets/`; fonts are `@fontsource-variable/big-shoulders-display` and `@fontsource-variable/hanken-grotesk`. 53 web tests. Browser-checked in Chrome at desktop width in ES and EN; the 360px layout was not checked in a real browser yet.
- Known debt: the DB transaction stays open during AI provider calls; the AI provider is built per request; the rate limiter is in-memory per process. Board drag-and-drop was verified in Chrome with a mouse drag (both directions, persists after reload) and through the select path.
- v1.1 was also checked at 360px in Chrome (tag `v1.1`, pushed).
- **v1.2 = roadmap M2 (background jobs and reminders), released** (tag `v1.2`). Spec `docs/superpowers/specs/2026-12-05-m2-reminders-design.md`, plan `docs/superpowers/plans/2026-12-05-v1.2-m2-reminders.md`. 549 backend + 65 web tests. Checked in Chrome in ES and EN at desktop width (done, snooze, counter) and in headless Chrome at 360px in ES and EN (layout only).
  - Not tested: the digest with the real Anthropic provider, the private instance with redis and worker, a real phone, Done/Snooze at 360px.
  - Known limits: the digest is written in the tenant's default locale, so it does not follow the UI language toggle, and it is a daily snapshot that does not change when reminders are marked done.
- The owner paused after v1.2 until Monday 2026-12-07 (Claude weekly quota nearly used). Next milestone is roadmap M3 per the design spec §6.1; it needs a plan first.

### How to resume (written 2026-12-05, end of session)

1. `git status`: work from `main`. Last published commit is `3ace6fe` (tag `v1.2`, CI green); anything newer is local and needs the owner's OK to push.
2. Start Docker Desktop, then `docker compose up -d --build` and `python scripts/verify_worktree.py`.
3. M3 (design spec §6.1: CSV import with mapping, duplicate detection and merge, export, deletion requests): no design or plan exists yet. Write the spec, get the owner's approval, then the plan (§5 steps 1-2).
4. Local leftovers, delete only with the owner's OK: branch `v12-int` (already merged), old `arnes/*` branches and their worktrees under the harness data folder. Never `git push --all`: the local branch `arnes/eq-20261205-203800-80i6-3-codex` holds commit `b198119` with throwaway test private keys. Scan what you publish with `gitleaks git --no-banner --log-opts="main <tag>" .`.
5. Open follow-ups: digest with the real AI provider and the private instance with redis/worker are untested; decide whether the digest should follow the user's language.

## 7. Pitfalls already paid for

- The `*.private.*` ignore rule silently hides any file with that pattern.
- Windows: pytest temp dirs inside sandboxed agents may fail with `WinError 5`; run the full verification from the orchestrator if an agent cannot.
- CSP in `web/nginx.conf` is strict (`default-src 'self'`, no `style-src` override, so inline styles are blocked): no inline `style` attributes in rendered HTML; CSSOM (`element.style.setProperty`) and CSS files are fine. Fonts and images must be bundled (same origin).
- Vite `VITE_*` variables are compiled into the bundle: never put secrets there; rebuild the web image after changing them.
- Scroll-driven animations (`animation-timeline: scroll()`) must only animate transform, opacity or paint properties. Animating font-size or padding on a `scroll(root)` timeline changes page height and freezes rendering.
- `seed-demo --reset` wipes the demo tenants, including edits and audit history.
- After a Windows reboot, Docker Desktop does not start by itself: start it and wait for `nexo-crm-db-1` to be `healthy` before running tests, or every DB test errors with `OperationalError`.
- Agents sometimes commit pytest temp folders (`.t3-correction-pytest/`, `.pytest-*`); check every agent commit's file list before merging.
- The harness dashboard can report "not responding" while still launching a team: check its team list before relaunching, or you get duplicate teams burning quota.
- The API image installs the package into site-packages without data files; `PYTHONPATH=/srv/nexo` in `api/Dockerfile` makes every entry point (including `arq`) import the source tree with the pack YAMLs. Check `docker compose logs worker` after changing packaging.
