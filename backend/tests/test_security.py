import pytest
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import Settings
from app.main import create_app
from tests.conftest import TEST_ADMIN_TOKEN, TEST_DATABASE_URL

PUBLIC_ROUTES = {
    ("GET", "/health"),
    ("POST", "/v1/session"),
}


@pytest.mark.asyncio
async def test_route_auth_enumeration(app_instance) -> None:
    """Every non-public route must declare an authentication dependency."""
    auth_dep_names = {"require_auth", "require_admin", "require_admin_or_auth"}

    for route in app_instance.routes:
        if not isinstance(route, APIRoute):
            continue
        if route.path in {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}:
            continue

        for method in route.methods:
            if (method, route.path) in PUBLIC_ROUTES:
                continue

            dep_names = {
                getattr(dep.call, "__name__", "") for dep in route.dependant.dependencies
            }
            assert dep_names & auth_dep_names, (
                f"Route {method} {route.path} is missing an auth dependency"
            )


@pytest.mark.asyncio
async def test_cors_rejects_disallowed_origins(client: AsyncClient) -> None:
    allowed = await client.options(
        "/v1/keys",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    disallowed = await client.options(
        "/v1/keys",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in disallowed.headers


@pytest.mark.asyncio
async def test_request_size_limit_enforced() -> None:
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        admin_token=TEST_ADMIN_TOKEN,
        max_request_body_bytes=64,
    )
    app = create_app(settings)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            oversized = {"name": "a" * 200}
            resp = await ac.post(
                "/v1/namespaces",
                json=oversized,
                headers={"X-Admin-Token": TEST_ADMIN_TOKEN},
            )
            assert resp.status_code == 413
            assert resp.json()["error"]["code"] == "payload_too_large"
    finally:
        await app.state.database.dispose()


@pytest.mark.asyncio
async def test_rate_limiting_returns_429() -> None:
    settings = Settings(
        database_url=TEST_DATABASE_URL,
        admin_token=TEST_ADMIN_TOKEN,
        rate_limit_general=2,
    )
    app = create_app(settings)
    async with app.state.database.engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE namespaces RESTART IDENTITY CASCADE"))
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r1 = await ac.get("/v1/keys")
            r2 = await ac.get("/v1/keys")
            r3 = await ac.get("/v1/keys")
            assert r1.status_code == 401
            assert r2.status_code == 401
            assert r3.status_code == 429
            assert r3.json()["error"]["code"] == "rate_limit_exceeded"
            assert "retry-after" in r3.headers
    finally:
        await app.state.database.dispose()
