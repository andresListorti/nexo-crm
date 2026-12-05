# 0001: Modular monolith

Status: Accepted  
Date: 2026-12-05

## Context

The four-day MVP must demonstrate Python/FastAPI judgment and remain explainable by one owner. Specification section 4 selects approach A.

## Decision

Keep one FastAPI application with feature modules, services and tenant-scoped repositories over PostgreSQL. api/app/main.py assembles modules; api/app/contacts/router.py, api/app/contacts/service.py and api/app/contacts/repo.py illustrate the boundary. Routers open transactions; some supporting modules query SQLAlchemy directly.

## Consequences

One deployment and shared transactions reduce operational overhead. Module discipline remains necessary; independent scaling and deployment are deferred.

## Alternatives considered

Microservices add coordination and operations for a small team. Jinja/HTMX is faster but weaker for the full-stack portfolio goal. Next.js full-stack removes the required Python centerpiece.

Source: [design specification](../superpowers/specs/2026-12-05-nexo-crm-design.md). Implementation details and limits: [architecture](../architecture.md).
