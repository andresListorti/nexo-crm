import asyncio
import threading
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import yaml

from app.config import get_settings


def test_worker_schedule():
    from app.worker import WorkerSettings, scan_one, scan_tick

    assert WorkerSettings.functions == [scan_one]
    job, = WorkerSettings.cron_jobs
    assert job.coroutine is scan_tick
    assert job.minute == set(range(0, 60, 5))
    assert job.run_at_startup
    assert WorkerSettings.max_jobs == 4
    assert WorkerSettings.job_timeout == 120


def test_scan_tick_deterministic_ids(monkeypatch):
    from app import worker

    tenants = [uuid4(), uuid4()]
    now = datetime(2026, 12, 5, 15, 12, tzinfo=UTC)
    monkeypatch.setattr(worker, "tenant_ids", lambda: tenants)
    monkeypatch.setattr(worker, "datetime", type("Clock", (), {"now": lambda zone: now}))
    enqueue = AsyncMock(side_effect=[object(), None])
    ctx = {"redis": type("Queue", (), {"enqueue_job": enqueue})()}
    assert asyncio.run(worker.scan_tick(ctx)) == 2
    bucket = int(now.timestamp() // 60) // 5
    assert enqueue.call_count == 2
    for call, tenant in zip(enqueue.call_args_list, tenants, strict=True):
        assert call.args == ("scan_one", str(tenant))
        assert call.kwargs == {"_job_id": f"scan:{tenant}:{bucket}"}


def test_scan_one_runs_engine_in_thread(monkeypatch):
    from app import worker
    from app.reminders.engine import ScanResult

    tenant = uuid4()
    provider = object()
    caller = threading.get_ident()

    def scan(tid, now, ai):
        assert tid == tenant
        assert ai is provider
        assert now.tzinfo is UTC
        assert threading.get_ident() != caller
        return ScanResult(created=3, resolved=1, digest=True)

    monkeypatch.setattr(worker, "scan_tenant", scan)
    assert asyncio.run(worker.scan_one({"provider": provider}, str(tenant))) == {
        "created": 3, "resolved": 1, "digest": True,
    }


def test_startup_builds_provider(monkeypatch):
    from app import worker

    provider = object()
    monkeypatch.setattr(worker, "get_provider", lambda settings: provider)
    ctx = {}
    asyncio.run(worker.WorkerSettings.on_startup(ctx))
    assert ctx["provider"] is provider


def test_redis_url_hidden_in_settings_repr():
    assert "redis_url" in type(get_settings()).model_fields
    settings = get_settings().model_copy(update={"redis_url": "redis://example.invalid:6379/0"})
    assert "redis_url" not in repr(settings)
    assert "example.invalid" not in repr(settings)


@pytest.mark.parametrize("filename", ["docker-compose.yml", "docker-compose.private-instance.yml"])
def test_compose_worker_has_only_app_credentials_and_internal_redis(filename):
    services = yaml.safe_load((Path(__file__).parents[2] / filename).read_text())["services"]
    redis = services["redis"]
    assert redis["image"] == "redis:7-alpine"
    assert not redis.get("ports")
    assert redis["command"] == ["redis-server", "--save", "", "--appendonly", "no"]
    assert redis["healthcheck"]["test"] == ["CMD", "redis-cli", "ping"]
    worker = services["worker"]
    assert worker["command"] == ["arq", "app.worker.WorkerSettings"]
    assert worker["environment"]["DATABASE_URL"].startswith("postgresql+psycopg://nexo_app:")
    assert worker["environment"]["MIGRATION_DATABASE_URL"] == ""
    assert worker["environment"]["NEXO_OWNER_PASSWORD"] == ""
    assert worker["environment"]["NEXO_POSTGRES_PASSWORD"] == ""
    assert "nexo_owner:" not in str(worker)
    assert worker["environment"]["REDIS_URL"] == "redis://redis:6379/0"
    assert worker["depends_on"] == {
        "db": {"condition": "service_healthy"},
        "redis": {"condition": "service_healthy"},
    }
