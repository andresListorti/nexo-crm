# 0006: Small React SPA

Status: Accepted  
Date: 2026-12-05

## Context

Specification section 4 selects approach A to show full-stack work while keeping Python central. Section 5.6 limits the UI to pipeline, contacts list and contact detail, with EN/ES and AI review.

## Decision

Select Vite, React and TypeScript with the Auth0 React SDK and an offline dev-token path. web/package.json records the installed stack. The v1.0 plan assigns TanStack Query for server state and i18next for language; web/src/App.tsx is still a scaffold at this snapshot. This ADR accepts the design, not completion of those screens.

## Consequences

The API remains independently testable and the browser contains no AI key or Auth0 client secret. SPA auth, accessible stage movement, bilingual labels and safe error handling require explicit frontend tests. Building the frontend last contains schedule risk; local build success is not browser acceptance evidence.

## Alternatives considered

Jinja/HTMX would be faster and Python-only but weaker for the portfolio full-stack goal and standard SPA flows. Next.js full-stack abandons the required Python/FastAPI center. A larger frontend is unnecessary for the three-screen MVP.

Source: [design specification](../superpowers/specs/2026-12-05-nexo-crm-design.md). Implementation details and limits: [architecture](../architecture.md).
