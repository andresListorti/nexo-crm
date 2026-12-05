# 0004: Vertical packs as YAML

Status: Accepted  
Date: 2026-12-05

## Context

The same CRM must support insurance, law intake and private job search without code forks (specification sections 1 and 5.2).

## Decision

Store bilingual stage and custom-field definitions in YAML, selected by tenant pack_key. api/app/packs/loader.py loads and caches Pydantic-validated packs and validates custom writes; api/app/packs/models.py defines the supported schema. api/app/packs/insurance_fl.yaml, api/app/packs/law_intake.yaml and api/app/packs/job_search.yaml are public configuration.

## Consequences

One core serves three verticals. Schema changes require configuration review and deployment, not a runtime editor. Loading is lazy, not startup-hook validation. Activity templates described in the spec are not in the current schema. Private records remain separate from public pack definitions.

## Alternatives considered

Industry forks duplicate security and maintenance. Hard-coded stages undermine reuse. A database-driven pack editor adds runtime management scope; YAML keeps configuration within the selected modular monolith (section 4, approach A).

Source: [design specification](../superpowers/specs/2026-12-05-nexo-crm-design.md). Implementation details and limits: [architecture](../architecture.md).
