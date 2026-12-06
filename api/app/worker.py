"""arq scheduling adapter; all tenant data access stays in the scan engine."""

import asyncio
from dataclasses import asdict
from datetime import UTC, datetime
from typing import ClassVar
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings

from app.ai.providers import get_provider
from app.config import get_settings
from app.reminders.engine import scan_tenant, tenant_ids


async def scan_tick(ctx) -> int:
    now = datetime.now(UTC)
    bucket = int(now.timestamp() // 60) // get_settings().reminder_scan_minutes
    tenants = await asyncio.to_thread(tenant_ids)
    for tenant in tenants:
        await ctx["redis"].enqueue_job(
            "scan_one", str(tenant), _job_id=f"scan:{tenant}:{bucket}"
        )
    return len(tenants)


async def scan_one(ctx, tenant_id: str) -> dict:
    result = await asyncio.to_thread(
        scan_tenant, UUID(tenant_id), datetime.now(UTC), ctx["provider"]
    )
    return asdict(result)


async def startup(ctx) -> None:
    ctx["provider"] = get_provider(get_settings())


class WorkerSettings:
    functions: ClassVar = [scan_one]
    cron_jobs: ClassVar = [cron(
        scan_tick,
        minute=set(range(0, 60, get_settings().reminder_scan_minutes)),
        run_at_startup=True,
    )]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    on_startup = startup
    max_jobs = 4
    job_timeout = 120
