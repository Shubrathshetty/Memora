from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import Settings
from app.main import create_app

TEST_DATABASE_URL = "postgresql+asyncpg://memora:memora@localhost:5433/memora_test"
TEST_ADMIN_TOKEN = "test-admin-token"


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        database_url=TEST_DATABASE_URL,
        admin_token=TEST_ADMIN_TOKEN,
        session_secret_key="test-session-secret-key",
        cors_allowed_origins="http://localhost:5173",
        max_request_body_bytes=1_048_576,
        rate_limit_general=120,
        rate_limit_embedding=30,
        rate_limit_compaction=5,
    )


@pytest_asyncio.fixture
async def app_instance(test_settings: Settings):
    app = create_app(test_settings)
    async with app.state.database.engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE namespaces RESTART IDENTITY CASCADE"))
    try:
        yield app
    finally:
        async with app.state.database.engine.begin() as conn:
            await conn.execute(text("TRUNCATE TABLE namespaces RESTART IDENTITY CASCADE"))
        await app.state.database.dispose()


@pytest_asyncio.fixture
async def client(app_instance) -> AsyncGenerator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app_instance),
        base_url="http://test",
    ) as ac:
        yield ac


@pytest_asyncio.fixture
async def two_namespaces(client: AsyncClient) -> dict[str, dict[str, str]]:
    admin_headers = {"X-Admin-Token": TEST_ADMIN_TOKEN}

    ns_a_resp = await client.post(
        "/v1/namespaces", json={"name": "ns-alpha"}, headers=admin_headers
    )
    assert ns_a_resp.status_code == 201
    ns_a = ns_a_resp.json()

    key_a_resp = await client.post(
        f"/v1/namespaces/{ns_a['id']}/keys", json={}, headers=admin_headers
    )
    assert key_a_resp.status_code == 201
    key_a = key_a_resp.json()

    ns_b_resp = await client.post("/v1/namespaces", json={"name": "ns-beta"}, headers=admin_headers)
    assert ns_b_resp.status_code == 201
    ns_b = ns_b_resp.json()

    key_b_resp = await client.post(
        f"/v1/namespaces/{ns_b['id']}/keys", json={}, headers=admin_headers
    )
    assert key_b_resp.status_code == 201
    key_b = key_b_resp.json()

    return {
        "a": {
            "namespace_id": ns_a["id"],
            "key_id": key_a["id"],
            "key": key_a["key"],
        },
        "b": {
            "namespace_id": ns_b["id"],
            "key_id": key_b["id"],
            "key": key_b["key"],
        },
    }
