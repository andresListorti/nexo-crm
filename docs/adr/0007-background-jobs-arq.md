# ADR 0007: Background reminders with arq and Redis

## Context

M2 needs scheduled tenant-scoped reminders and a daily read-only AI digest.
Rules belong to vertical packs; scheduling must reuse the same engine as the
operator CLI and preserve forced PostgreSQL RLS and system audit entries.

## Decision

Use arq with an internal Redis 7 queue. Cron runs at startup and every five
minutes, enqueuing one `scan_one` job per tenant with a tenant/time-bucket job ID.
The worker runs synchronous scans via `asyncio.to_thread`, with at most four
concurrent jobs and a 120-second job timeout. Startup constructs one AI provider.

The worker uses only the non-owner `DATABASE_URL`. `nexo_tenant_ids()` returns IDs
only; `tenant_session` sets transaction-local tenant identity for each scan.
Compose explicitly blanks `MIGRATION_DATABASE_URL`, `NEXO_OWNER_PASSWORD` and
`NEXO_POSTGRES_PASSWORD` inherited from its env file, so the worker receives no
privileged database credentials and cannot run owner operations.
API startup remains responsible for migrations.

Redis has no published port or persistence: `--save "" --appendonly no`.
The public and private Compose projects each own an isolated network and Redis
container; Redis needs no volume. PostgreSQL stores the durable reminders.
Unique reminder keys and conflict-safe inserts protect against overlapping scans;
queue job IDs reduce duplicate enqueues within a scheduling bucket.

`run-reminders [--tenant UUID]` runs the same engine without Redis, printing only
tenant UUIDs and counts. Demo seeding runs a scan with the deterministic fake
provider after committing its fictional data. Digests are generated from 08:00
tenant-local time and audited with provider/model/prompt metadata only.

## Alternatives

- **B: Compute on request.** Fewer services, but no scheduled digest or background
  work, which are explicit M2 goals.
- **C: PostgreSQL-backed queue.** One fewer container, but departs from the
  roadmap's Redis/arq stack and requires different queue/locking infrastructure.

## Consequences

Two additional containers must run for automatic scans. Redis loss can discard
queued work; the next cron tick reconstructs it from PostgreSQL. Existing inbox
reads and the synchronous CLI remain available while Redis is down. Start the
API and apply migrations before operating the worker; a failed scan can be
retried or regenerated on the next tick. A timed-out thread may keep running;
database idempotency remains necessary even with queue deduplication.

The provider is shared for the worker lifetime. Real AI calls require the
operator's own key and separate spending authorization; the default demo and
tests use Fake. Digests are read-only and perform no outbound delivery.
