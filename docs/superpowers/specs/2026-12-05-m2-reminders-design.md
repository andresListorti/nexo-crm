# M2 — Background jobs and reminders (design)

Approved by the owner on 2026-12-05. Ships as **v1.2**.

## Why

Nexo is first a portfolio piece read by CTOs, and second the owner's working tool (job search now, freelance clients later). M2 has to show real background work (a queue, a worker, scheduled jobs) done with the same care as the rest (tenant isolation, audit, human in control of AI), and it has to adapt to any business by configuration, not code.

## Goals

- A worker (Redis + arq) that scans every tenant every 5 minutes and keeps an in-app reminder inbox up to date.
- Reminder rules declared per pack in YAML: a date field coming up, or a deal sitting idle in a stage. Overdue and upcoming tasks for every pack.
- A daily AI digest per tenant at 08:00 tenant-local time, read-only.
- Web: "Reminders / Avisos" rail link with an open count, a page grouped Overdue / Today / Next 7 days / Later, Done and Snooze (1, 3, 7 days) per item, the digest on top in the dark AI panel.

## Non-goals

Email, SMS or push delivery (M7, M9). Editing rules from the UI. Per-user reminders and assignment (M4). Recurring tasks.

## Anti-goals

- A worker that bypasses RLS or reads across tenants.
- Duplicate reminders when the scan runs twice or two workers overlap.
- Reminders that stay open after their cause is gone (task done, deal moved).
- AI digest text stored in the audit log, or AI acting on its own.
- A demo that only shows reminders if you wait 5 minutes.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Pack-declared rules, arq worker on Redis, in-app inbox | Two more containers; shows queue + scheduling + config-driven design |
| B | Compute reminders on request, no worker | Simplest, but no background work and no scheduled digest: misses the point of M2 |
| C | Worker with the queue in Postgres | One container fewer; departs from the roadmap and from the stack reviewers recognize |

## Decisions

- Reminders belong to the tenant, not to a user (teams arrive in M4).
- Each tenant has an IANA `timezone` (default `America/New_York`; the private instance uses `America/Argentina/Buenos_Aires`). "Today" always means tenant-local today.
- The worker connects with the non-owner app role. It learns tenant ids through one `SECURITY DEFINER` function that returns ids only, then does all work inside `tenant_session`.
- Idempotency through a unique `(tenant_id, dedupe_key)` and `INSERT … ON CONFLICT DO NOTHING`. A reminder whose cause disappears becomes `resolved`; a `done` reminder is never recreated for the same cause.
- System writes are audited with a null actor. The digest audit entry stores provider, model and prompt version, never text.
- A CLI command `run-reminders` runs the same scan synchronously (demo and tests need no Redis). `seed-demo` runs it at the end.
- Redis is internal to the compose network (no published port).

## Pack rules

| Pack | Rule | Meaning |
|---|---|---|
| all | `task_due` (built in) | open tasks due up to 7 days ahead, and overdue ones |
| insurance_fl | `renewal_soon` | `renewal_date` within 30 days, stages bound and renewal due |
| insurance_fl | `quote_stale` | stage quoted, no activity for 5 days |
| job_search | `follow_up` | stage applied, no activity for 7 days |
| job_search | `interview_soon` | new `interview_date` deal field within 1 day, stages screening and interview |
| law_intake | `consult_stale` | stage consult, no activity for 3 days |

## Left to the builder

Visual details of the inbox within the "Tide chart" identity (`2026-12-05-web-redesign.md`), digest prompt wording, exact arq job options.
