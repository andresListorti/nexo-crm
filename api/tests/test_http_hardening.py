import asyncio

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

BODY_LIMIT = 1_048_576


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+psycopg://unused",
        migration_database_url="postgresql+psycopg://unused",
        cors_origins=["http://localhost:5173"],
        rate_limit_per_minute=3,
    )


@pytest.fixture
def app(settings):
    app = create_app(settings)

    @app.get("/api/v1/test")
    def api_route():
        return {"ok": True}

    @app.post("/api/v1/body")
    async def body_route(request: Request):
        app.state.body_route_called = True
        return {"size": len(await request.body())}

    app.state.body_route_called = False
    return app


@pytest.mark.parametrize(
    "path", ["/health", "/api/v1/test", "/api/v1/missing", "/apiary", "/api"]
)
def test_security_headers(app, path):
    response = TestClient(app).get(path)
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    if path.startswith("/api/"):
        assert response.headers["cache-control"] == "no-store"
    else:
        assert "cache-control" not in response.headers


def test_oversized_content_length_rejected_before_route(app):
    response = TestClient(app).post(
        "/api/v1/body",
        content=b"small",
        headers={"Content-Length": str(BODY_LIMIT + 1)},
    )
    assert response.status_code == 413
    assert app.state.body_route_called is False
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("size", [0, BODY_LIMIT])
def test_body_at_or_below_limit_is_delivered_intact(app, size):
    response = TestClient(app).post("/api/v1/body", content=b"x" * size)
    assert response.status_code == 200
    assert response.json() == {"size": size}


def test_chunked_body_over_limit(app):
    def chunks():
        yield b"x" * (BODY_LIMIT // 2)
        yield b"y" * (BODY_LIMIT // 2)
        yield b"z"

    response = TestClient(app).post("/api/v1/body", content=chunks())
    assert response.request.headers["transfer-encoding"] == "chunked"
    assert "content-length" not in response.request.headers
    assert response.status_code == 413
    assert app.state.body_route_called is False


def test_actual_body_size_checked_even_with_small_content_length(app):
    response = TestClient(app).post(
        "/api/v1/body", content=b"x" * (BODY_LIMIT + 1), headers={"Content-Length": "1"}
    )
    assert response.status_code == 413
    assert app.state.body_route_called is False


def test_body_limit_applies_to_routes_that_do_not_consume_body(app):
    @app.post("/api/v1/ignore-body")
    def ignore_body():
        app.state.body_route_called = True
        return {"ok": True}

    response = TestClient(app).post(
        "/api/v1/ignore-body", content=iter([b"x" * (BODY_LIMIT + 1)])
    )
    assert response.status_code == 413
    assert app.state.body_route_called is False


def test_multiple_asgi_body_frames_over_limit(app):
    # TestClient coalesces generators; send real ASGI frames as well.
    async def run():
        frames = iter(
            [
                {"type": "http.request", "body": b"x" * BODY_LIMIT, "more_body": True},
                {"type": "http.request", "body": b"x", "more_body": False},
            ]
        )
        sent = []

        async def receive():
            return next(frames)

        async def send(message):
            sent.append(message)

        await app(
            {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "POST",
                "scheme": "http",
                "path": "/api/v1/body",
                "raw_path": b"/api/v1/body",
                "query_string": b"",
                "headers": [(b"transfer-encoding", b"chunked")],
                "client": ("192.0.2.1", 1234),
                "server": ("test", 80),
            },
            receive,
            send,
        )
        return sent

    sent = asyncio.run(run())
    assert sent[0]["status"] == 413
    assert app.state.body_route_called is False


def test_rate_limit_sliding_window_and_retry_after(settings):
    now = [10.0]
    app = create_app(settings, rate_limit_clock=lambda: now[0])
    client = TestClient(app, client=("192.0.2.1", 1000))
    assert client.get("/health").status_code == 200
    now[0] = 20.0
    assert client.get("/health").status_code == 200
    now[0] = 30.0
    assert client.get("/health").status_code == 200
    now[0] = 69.5
    blocked = client.get("/health")
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"] == "1"
    assert blocked.headers["x-frame-options"] == "DENY"
    # A different IP has a separate budget; forwarded headers cannot spoof it.
    other = TestClient(app, client=("192.0.2.2", 1000))
    assert other.get("/health").status_code == 200
    assert client.get("/health", headers={"X-Forwarded-For": "192.0.2.3"}).status_code == 429
    now[0] = 70.0
    assert client.get("/health").status_code == 200
    assert client.get("/health").status_code == 429
    now[0] = 80.0
    assert client.get("/health").status_code == 200


def test_rate_limit_uses_prepopulated_principal_instead_of_ip(settings):
    settings.rate_limit_per_minute = 1
    app = create_app(settings, rate_limit_clock=lambda: 0.0)

    @app.middleware("http")
    async def synthetic_identity(request, call_next):
        # Test-only stand-in for a trusted upstream authentication middleware.
        request.state.principal_sub = request.headers["X-Test-Subject"]
        return await call_next(request)

    first = TestClient(app, client=("192.0.2.1", 1000))
    second = TestClient(app, client=("192.0.2.2", 1000))
    assert first.get("/health", headers={"X-Test-Subject": "alice"}).status_code == 200
    assert second.get("/health", headers={"X-Test-Subject": "alice"}).status_code == 429
    assert first.get("/health", headers={"X-Test-Subject": "bob"}).status_code == 200


def test_rate_limit_api_rejection_has_security_and_cors_headers(app):
    client = TestClient(app)
    for _ in range(3):
        assert client.get("/api/v1/test").status_code == 200
    response = client.get("/api/v1/test", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_middleware_passes_lifespan_events_through(app):
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


@pytest.mark.parametrize("origin", ["http://evil.example", "http://localhost:5173.evil.example"])
def test_cors_rejects_unlisted_origin(app, origin):
    response = TestClient(app).options(
        "/api/v1/test",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in response.headers
    assert response.status_code == 400


def test_cors_allows_configured_origin_and_authorized_post(app):
    client = TestClient(app)
    response = client.options(
        "/api/v1/body",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["x-frame-options"] == "DENY"
    response = client.post(
        "/api/v1/body", content=b"ok", headers={"Origin": "http://localhost:5173"}
    )
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_headers_on_rejections(app):
    response = TestClient(app).post(
        "/api/v1/body",
        content=b"x" * (BODY_LIMIT + 1),
        headers={"Origin": "http://localhost:5173"},
    )
    assert response.status_code == 413
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_empty_cors_allowlist_rejects_default_origin(settings):
    settings.cors_origins = []
    response = TestClient(create_app(settings)).options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
