# 0002: PostgreSQL RLS multitenancy

Status: Accepted  
Date: 2026-12-05

## Context

Tenant leakage is an explicit failure condition. Specification sections 4 and 5.3 select PostgreSQL for RLS and JSONB, with full-text search as an available capability.

## Decision

Use shared tables, explicit tenant predicates and forced RLS. api/app/db.py sets app.tenant_id transaction-locally; api/migrations/versions/0001_foundation.py establishes policies and restricted app-role grants, extended by later migrations. Tenant identity comes only from the verified token.

## Consequences

Isolation survives repository mistakes when using the restricted app connection. Every request transaction must set context. Owner connections must stay out of request handling. PostgreSQL-specific policies need real database tests; current contact search is substring-based, not full-text.

## Alternatives considered

MySQL lacks the chosen PostgreSQL RLS mechanism. Repository-only filtering lacks the independent database boundary. Separate tenant databases would add provisioning/migration overhead beyond the selected shared-schema MVP.

Source: [design specification](../superpowers/specs/2026-12-05-nexo-crm-design.md). Implementation details and limits: [architecture](../architecture.md).
