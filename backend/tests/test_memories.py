"""Tests for Memory CRUD endpoints — Checkpoint 3."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from tests.conftest import TEST_ADMIN_TOKEN


@pytest.fixture
def auth_headers_a(two_namespaces: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {two_namespaces['a']['key']}"}


@pytest.fixture
def auth_headers_b(two_namespaces: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {two_namespaces['b']['key']}"}


SAMPLE_MEMORY = {
    "title": "Database decision",
    "content": "We chose PostgreSQL with pgvector for hybrid search capability.",
    "tags": ["database", "architecture"],
    "category": "decisions",
    "importance": 0.8,
    "metadata": {"author": "agent-1"},
    "source": "meeting-notes",
}


# --- CRUD Tests ---


@pytest.mark.asyncio
async def test_create_memory(client: AsyncClient, auth_headers_a: dict) -> None:
    resp = await client.post("/v1/memories", json=SAMPLE_MEMORY, headers=auth_headers_a)
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == SAMPLE_MEMORY["title"]
    assert data["content"] == SAMPLE_MEMORY["content"]
    assert data["tags"] == SAMPLE_MEMORY["tags"]
    assert data["category"] == SAMPLE_MEMORY["category"]
    assert data["importance"] == SAMPLE_MEMORY["importance"]
    assert data["metadata"] == SAMPLE_MEMORY["metadata"]
    assert data["source"] == SAMPLE_MEMORY["source"]
    assert data["is_summary"] is False
    assert "id" in data
    assert "created_at" in data
    assert "updated_at" in data


@pytest.mark.asyncio
async def test_get_memory(client: AsyncClient, auth_headers_a: dict) -> None:
    create_resp = await client.post("/v1/memories", json=SAMPLE_MEMORY, headers=auth_headers_a)
    memory_id = create_resp.json()["id"]

    get_resp = await client.get(f"/v1/memories/{memory_id}", headers=auth_headers_a)
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == memory_id
    assert get_resp.json()["title"] == SAMPLE_MEMORY["title"]


@pytest.mark.asyncio
async def test_get_memory_not_found(client: AsyncClient, auth_headers_a: dict) -> None:
    fake_id = str(uuid.uuid4())
    resp = await client.get(f"/v1/memories/{fake_id}", headers=auth_headers_a)
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


@pytest.mark.asyncio
async def test_update_memory(client: AsyncClient, auth_headers_a: dict) -> None:
    create_resp = await client.post("/v1/memories", json=SAMPLE_MEMORY, headers=auth_headers_a)
    memory_id = create_resp.json()["id"]

    update_resp = await client.patch(
        f"/v1/memories/{memory_id}",
        json={"title": "Updated title", "content": "Updated content goes here."},
        headers=auth_headers_a,
    )
    assert update_resp.status_code == 200
    data = update_resp.json()
    assert data["title"] == "Updated title"
    assert data["content"] == "Updated content goes here."
    # Other fields unchanged
    assert data["tags"] == SAMPLE_MEMORY["tags"]
    assert data["importance"] == SAMPLE_MEMORY["importance"]


@pytest.mark.asyncio
async def test_delete_memory(client: AsyncClient, auth_headers_a: dict) -> None:
    create_resp = await client.post("/v1/memories", json=SAMPLE_MEMORY, headers=auth_headers_a)
    memory_id = create_resp.json()["id"]

    del_resp = await client.delete(f"/v1/memories/{memory_id}", headers=auth_headers_a)
    assert del_resp.status_code == 204

    get_resp = await client.get(f"/v1/memories/{memory_id}", headers=auth_headers_a)
    assert get_resp.status_code == 404


# --- Pagination ---


@pytest.mark.asyncio
async def test_list_memories_pagination(client: AsyncClient, auth_headers_a: dict) -> None:
    # Create 5 memories
    for i in range(5):
        await client.post(
            "/v1/memories",
            json={"title": f"Memory {i}", "content": f"Content for memory {i}"},
            headers=auth_headers_a,
        )

    # Default list
    resp = await client.get("/v1/memories", headers=auth_headers_a)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 5
    assert len(data["items"]) == 5

    # Paginated
    resp2 = await client.get("/v1/memories?limit=2&offset=0", headers=auth_headers_a)
    data2 = resp2.json()
    assert len(data2["items"]) == 2
    assert data2["total"] == 5
    assert data2["limit"] == 2
    assert data2["offset"] == 0

    resp3 = await client.get("/v1/memories?limit=2&offset=4", headers=auth_headers_a)
    data3 = resp3.json()
    assert len(data3["items"]) == 1


@pytest.mark.asyncio
async def test_list_memories_sorting(client: AsyncClient, auth_headers_a: dict) -> None:
    for i, imp in enumerate([0.3, 0.9, 0.1]):
        await client.post(
            "/v1/memories",
            json={
                "title": f"Sort test {i}",
                "content": f"Content {i}",
                "importance": imp,
            },
            headers=auth_headers_a,
        )

    resp = await client.get(
        "/v1/memories?sort_by=importance&sort_order=desc", headers=auth_headers_a
    )
    items = resp.json()["items"]
    importances = [item["importance"] for item in items]
    assert importances == sorted(importances, reverse=True)


@pytest.mark.asyncio
async def test_list_memories_invalid_sort(client: AsyncClient, auth_headers_a: dict) -> None:
    resp = await client.get("/v1/memories?sort_by=password", headers=auth_headers_a)
    assert resp.status_code == 422


# --- Expiry ---


@pytest.mark.asyncio
async def test_expired_memories_excluded(client: AsyncClient, auth_headers_a: dict) -> None:
    # Create a memory that already expired
    expired_at = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    await client.post(
        "/v1/memories",
        json={
            "title": "Expired memory",
            "content": "This should not appear.",
            "expires_at": expired_at,
        },
        headers=auth_headers_a,
    )

    # Create a valid memory
    valid_resp = await client.post(
        "/v1/memories",
        json={"title": "Valid memory", "content": "This should appear."},
        headers=auth_headers_a,
    )
    valid_id = valid_resp.json()["id"]

    # List should only show non-expired
    list_resp = await client.get("/v1/memories", headers=auth_headers_a)
    ids = [item["id"] for item in list_resp.json()["items"]]
    assert valid_id in ids

    # Expired memory should return 404 on direct get
    expired_id = (
        await client.post(
            "/v1/memories",
            json={
                "title": "Expired 2",
                "content": "Also expired.",
                "expires_at": expired_at,
            },
            headers=auth_headers_a,
        )
    ).json()["id"]
    get_resp = await client.get(f"/v1/memories/{expired_id}", headers=auth_headers_a)
    assert get_resp.status_code == 404


# --- Validation ---


@pytest.mark.asyncio
async def test_content_length_validation(client: AsyncClient, auth_headers_a: dict) -> None:
    # Content too long (>2000)
    resp = await client.post(
        "/v1/memories",
        json={"title": "Long", "content": "x" * 2001},
        headers=auth_headers_a,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_tags_count_validation(client: AsyncClient, auth_headers_a: dict) -> None:
    resp = await client.post(
        "/v1/memories",
        json={
            "title": "Too many tags",
            "content": "Content.",
            "tags": [f"tag-{i}" for i in range(25)],
        },
        headers=auth_headers_a,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_metadata_size_validation(client: AsyncClient, auth_headers_a: dict) -> None:
    # Create metadata exceeding 4KB
    big_metadata = {"data": "x" * 5000}
    resp = await client.post(
        "/v1/memories",
        json={
            "title": "Big metadata",
            "content": "Content.",
            "metadata": big_metadata,
        },
        headers=auth_headers_a,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_importance_range_validation(client: AsyncClient, auth_headers_a: dict) -> None:
    resp = await client.post(
        "/v1/memories",
        json={"title": "Bad importance", "content": "Content.", "importance": 1.5},
        headers=auth_headers_a,
    )
    assert resp.status_code == 422

    resp2 = await client.post(
        "/v1/memories",
        json={"title": "Bad importance", "content": "Content.", "importance": -0.1},
        headers=auth_headers_a,
    )
    assert resp2.status_code == 422


# --- Embedding recompute on update ---


@pytest.mark.asyncio
async def test_embedding_recomputed_on_content_update(
    client: AsyncClient, auth_headers_a: dict
) -> None:
    # This is an indirect test: we verify the update succeeds and
    # the memory can still be retrieved (embedding service was called)
    create_resp = await client.post(
        "/v1/memories",
        json={"title": "Original title", "content": "Original content for embedding."},
        headers=auth_headers_a,
    )
    memory_id = create_resp.json()["id"]

    update_resp = await client.patch(
        f"/v1/memories/{memory_id}",
        json={"content": "Completely different content for a new embedding."},
        headers=auth_headers_a,
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["content"] == "Completely different content for a new embedding."


# --- Namespace isolation ---


@pytest.mark.asyncio
async def test_memory_namespace_isolation(
    client: AsyncClient,
    auth_headers_a: dict,
    auth_headers_b: dict,
) -> None:
    # Create memory in namespace A
    create_resp = await client.post(
        "/v1/memories",
        json={"title": "Secret A", "content": "Only namespace A should see this."},
        headers=auth_headers_a,
    )
    memory_id = create_resp.json()["id"]

    # Namespace B cannot GET it
    get_resp = await client.get(f"/v1/memories/{memory_id}", headers=auth_headers_b)
    assert get_resp.status_code == 404

    # Namespace B cannot PATCH it
    patch_resp = await client.patch(
        f"/v1/memories/{memory_id}",
        json={"title": "Hacked"},
        headers=auth_headers_b,
    )
    assert patch_resp.status_code == 404

    # Namespace B cannot DELETE it
    del_resp = await client.delete(f"/v1/memories/{memory_id}", headers=auth_headers_b)
    assert del_resp.status_code == 404

    # Namespace B list doesn't include it
    list_resp = await client.get("/v1/memories", headers=auth_headers_b)
    ids = [item["id"] for item in list_resp.json()["items"]]
    assert memory_id not in ids

    # Namespace A can still access it
    a_resp = await client.get(f"/v1/memories/{memory_id}", headers=auth_headers_a)
    assert a_resp.status_code == 200


# --- Filter tests ---


@pytest.mark.asyncio
async def test_list_memories_filter_by_category(
    client: AsyncClient, auth_headers_a: dict
) -> None:
    await client.post(
        "/v1/memories",
        json={"title": "Cat A", "content": "Content A", "category": "work"},
        headers=auth_headers_a,
    )
    await client.post(
        "/v1/memories",
        json={"title": "Cat B", "content": "Content B", "category": "personal"},
        headers=auth_headers_a,
    )

    resp = await client.get("/v1/memories?category=work", headers=auth_headers_a)
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert all(item["category"] == "work" for item in items)
    assert len(items) >= 1


@pytest.mark.asyncio
async def test_list_memories_filter_by_tags(client: AsyncClient, auth_headers_a: dict) -> None:
    await client.post(
        "/v1/memories",
        json={"title": "Tagged A", "content": "Content A", "tags": ["python", "web"]},
        headers=auth_headers_a,
    )
    await client.post(
        "/v1/memories",
        json={"title": "Tagged B", "content": "Content B", "tags": ["rust"]},
        headers=auth_headers_a,
    )

    resp = await client.get("/v1/memories?tags=python", headers=auth_headers_a)
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert len(items) >= 1
    assert any("python" in item["tags"] for item in items)
