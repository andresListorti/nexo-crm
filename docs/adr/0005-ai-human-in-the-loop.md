# 0005: Human review of AI suggestions

Status: Accepted  
Date: 2026-12-05

## Context

Specification sections 5.3.1 and 5.4 call for summaries, explainable scores and drafts, without autonomous outbound communication. The demo must incur no required AI cost.

## Decision

Use AIProvider with deterministic FakeProvider by default without a key, and optional AnthropicProvider. api/app/ai/service.py saves proposed suggestions, gates follow-ups on consent and requires an explicit accept/reject decision. Accept creates a note, never sends a message. Dedicated AI audit records omit output text.

## Consequences

Humans can edit before saving. Consent is rechecked at acceptance. Context is minimized but free text can contain PII. Accepted notes enter normal activity auditing, including sanitized bodies. The daily tenant cap counts saved suggestions, not every billable attempt; transactions stay open during generation.

## Alternatives considered

Autonomous sending contradicts the human-review requirement. Direct provider calls scattered through routers would weaken the shared boundary. Real-provider-only demos require credentials and cost. This provider boundary fits section 4 approach A without creating an AI microservice.

Source: [design specification](../superpowers/specs/2026-12-05-nexo-crm-design.md). Implementation details and limits: [architecture](../architecture.md).
