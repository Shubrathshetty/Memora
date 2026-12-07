"""Tests for Memory Pointers — Checkpoint 6."""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text, update

from app.config import Settings
from app.main import create_app
from app.models.pointer import MemoryPointer
from tests.conftest import TEST_ADMIN_TOKEN, TEST_DATABASE_URL


@pytest.fixture
def auth_headers_a(two_namespaces: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {two_namespaces['a']['key']}"}


@pytest.fixture
def auth_headers_b(two_namespaces: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {two_namespaces['b']['key']}"}


@pytest.mark.asyncio
async def test_create_get_list_and_hard_delete_pointer(
    app_instance,
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    payload = {"content": "hello pointer world", "content_type": "text/plain", "ttl_seconds": 120}
    create_resp = await client.post("/v1/pointers", json=payload, headers=auth_headers_a)
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["id"].startswith("ptr_")
    assert len(created["id"]) <= 30
    assert created["content_type"] == "text/plain"
    assert created["content_size"] == len(b"hello pointer world")

    # Get returns raw content + content-type
    get_resp = await client.get(f"/v1/pointers/{created['id']}", headers=auth_headers_a)
    assert get_resp.status_code == 200
    assert get_resp.text == "hello pointer world"
    assert get_resp.headers["content-type"].startswith("text/plain")

    # List returns metadata
    list_resp = await client.get("/v1/pointers", headers=auth_headers_a)
    assert list_resp.status_code == 200
    assert [p["id"] for p in list_resp.json()] == [created["id"]]

    # Hard delete removes row completely
    del_resp = await client.delete(f"/v1/pointers/{created['id']}", headers=auth_headers_a)
    assert del_resp.status_code == 204

    async with app_instance.state.database.session_factory() as session:
        count = (
            await session.execute(
                select(func.count())
                .select_from(MemoryPointer)
                .where(MemoryPointer.id == created["id"])
            )
        ).scalar()
    assert count == 0

    get_after_del = await client.get(f"/v1/pointers/{created['id']}", headers=auth_headers_a)
    assert get_after_del.status_code == 404


@pytest.mark.asyncio
async def test_create_binary_base64_pointer(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    raw_bytes = b"\x00\x01\x02\xff\xfeMemoraBinary"
    encoded = base64.b64encode(raw_bytes).decode("ascii")
    resp = await client.post(
        "/v1/pointers",
        json={
            "content": encoded,
            "content_type": "application/octet-stream",
            "is_base64": True,
        },
        headers=auth_headers_a,
    )
    assert resp.status_code == 201
    ptr_id = resp.json()["id"]
    assert resp.json()["content_size"] == len(raw_bytes)

    get_resp = await client.get(f"/v1/pointers/{ptr_id}", headers=auth_headers_a)
    assert get_resp.status_code == 200
    assert get_resp.content == raw_bytes


@pytest.mark.asyncio
async def test_expired_pointer_returns_404_and_lazy_cleanup(
    app_instance,
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    create_resp = await client.post(
        "/v1/pointers",
        json={"content": "ephemeral secret", "ttl_seconds": 60},
        headers=auth_headers_a,
    )
    assert create_resp.status_code == 201
    ptr_id = create_resp.json()["id"]

    # Force expires_at into the past
    past = datetime.now(UTC) - timedelta(minutes=5)
    async with app_instance.state.database.session_factory() as session:
        await session.execute(
            update(MemoryPointer).where(MemoryPointer.id == ptr_id).values(expires_at=past)
        )
        await session.commit()

    # Excluded from list
    list_resp = await client.get("/v1/pointers", headers=auth_headers_a)
    assert list_resp.status_code == 200
    assert list_resp.json() == []

    # GET returns 404 AND lazily deletes the expired row from DB
    get_resp = await client.get(f"/v1/pointers/{ptr_id}", headers=auth_headers_a)
    assert get_resp.status_code == 404

    async with app_instance.state.database.session_factory() as session:
        remaining = (
            await session.execute(
                select(func.count()).select_from(MemoryPointer).where(MemoryPointer.id == ptr_id)
            )
        ).scalar()
    assert remaining == 0


@pytest.mark.asyncio
async def test_pointer_size_limit_rejection(test_settings: Settings) -> None:
    small_limit_settings = test_settings.model_copy(update={"max_pointer_bytes": 64})
    app = create_app(small_limit_settings)
    async with app.state.database.engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE namespaces RESTART IDENTITY CASCADE"))

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as ac:
            admin_headers = {"X-Admin-Token": TEST_ADMIN_TOKEN}
            ns = (
                await ac.post("/v1/namespaces", json={"name": "ns-size"}, headers=admin_headers)
            ).json()
            key = (
                await ac.post(f"/v1/namespaces/{ns['id']}/keys", json={}, headers=admin_headers)
            ).json()["key"]
            headers = {"Authorization": f"Bearer {key}"}

            ok_resp = await ac.post(
                "/v1/pointers",
                json={"content": "a" * 64},
                headers=headers,
            )
            assert ok_resp.status_code == 201

            too_big_resp = await ac.post(
                "/v1/pointers",
                json={"content": "a" * 65},
                headers=headers,
            )
            assert too_big_resp.status_code == 413
            assert too_big_resp.json()["error"]["code"] == "payload_too_large"
    finally:
        async with app.state.database.engine.begin() as conn:
            await conn.execute(text("TRUNCATE TABLE namespaces RESTART IDENTITY CASCADE"))
        await app.state.database.dispose()


@pytest.mark.asyncio
async def test_pointer_cross_namespace_denial(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
    auth_headers_b: dict[str, str],
) -> None:
    created = (
        await client.post(
            "/v1/pointers",
            json={"content": "tenant A confidential payload"},
            headers=auth_headers_a,
        )
    ).json()
    ptr_id = created["id"]

    # Namespace B cannot GET, list, or DELETE
    assert (await client.get(f"/v1/pointers/{ptr_id}", headers=auth_headers_b)).status_code == 404
    assert (
        await client.delete(f"/v1/pointers/{ptr_id}", headers=auth_headers_b)
    ).status_code == 404
    assert (await client.get("/v1/pointers", headers=auth_headers_b)).json() == []

    # Namespace A still has it
    assert (await client.get(f"/v1/pointers/{ptr_id}", headers=auth_headers_a)).status_code == 200


@pytest.mark.asyncio
async def test_cli_purge_expired_pointers(
    app_instance,
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    expired = (
        await client.post(
            "/v1/pointers",
            json={"content": "expired via cli", "ttl_seconds": 60},
            headers=auth_headers_a,
        )
    ).json()
    active = (
        await client.post(
            "/v1/pointers",
            json={"content": "still active", "ttl_seconds": 3600},
            headers=auth_headers_a,
        )
    ).json()

    past = datetime.now(UTC) - timedelta(minutes=10)
    async with app_instance.state.database.session_factory() as session:
        await session.execute(
            update(MemoryPointer).where(MemoryPointer.id == expired["id"]).values(expires_at=past)
        )
        await session.commit()

    backend_dir = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env["MEMORA_DATABASE_URL"] = TEST_DATABASE_URL
    proc = subprocess.run(
        [sys.executable, "scripts/purge_expired_pointers.py"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Purged 1 expired pointer(s)." in proc.stdout

    async with app_instance.state.database.session_factory() as session:
        ids = set((await session.execute(select(MemoryPointer.id))).scalars().all())
    assert expired["id"] not in ids
    assert active["id"] in ids
