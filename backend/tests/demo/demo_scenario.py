"""End-to-end scripted demo scenario — Checkpoint 7.

Exercises the full Memora lifecycle:
1. Namespace + API key creation (admin)
2. Memory storage
3. Cross-session hybrid search (semantic + keyword)
4. Pointer storage and retrieval
5. Compaction (dry-run + run)
6. Hard deletion cascade (source deletion removes summary and invalidates run)
7. Cross-namespace denial
8. Namespace stats verification
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.conftest import TEST_ADMIN_TOKEN


@pytest.mark.asyncio
async def test_full_demo_scenario(client: AsyncClient) -> None:
    admin_headers = {"X-Admin-Token": TEST_ADMIN_TOKEN}

    # 1. Namespace + API key creation
    ns_alpha = (
        await client.post("/v1/namespaces", json={"name": "demo-alpha"}, headers=admin_headers)
    ).json()
    key_alpha = (
        await client.post(f"/v1/namespaces/{ns_alpha['id']}/keys", json={}, headers=admin_headers)
    ).json()
    alpha_headers = {"Authorization": f"Bearer {key_alpha['key']}"}

    ns_beta = (
        await client.post("/v1/namespaces", json={"name": "demo-beta"}, headers=admin_headers)
    ).json()
    key_beta = (
        await client.post(f"/v1/namespaces/{ns_beta['id']}/keys", json={}, headers=admin_headers)
    ).json()
    beta_headers = {"Authorization": f"Bearer {key_beta['key']}"}

    # 2. Memory storage
    m1 = (
        await client.post(
            "/v1/memories",
            json={
                "title": "Database engine choice",
                "content": "We picked PostgreSQL 16 with pgvector for hybrid search.",
                "tags": ["database", "architecture"],
                "category": "decision",
                "importance": 0.9,
            },
            headers=alpha_headers,
        )
    ).json()
    m2 = (
        await client.post(
            "/v1/memories",
            json={
                "title": "Session auth design",
                "content": "Dashboard uses HttpOnly SameSite=Strict HMAC-SHA256 cookies.",
                "tags": ["security", "auth"],
                "category": "decision",
                "importance": 0.85,
            },
            headers=alpha_headers,
        )
    ).json()

    # 3. Cross-session hybrid search (via a fresh session cookie)
    sess_resp = await client.post("/v1/session", json={"api_key": key_alpha["key"]})
    assert sess_resp.status_code == 200

    search_resp = await client.post(
        "/v1/memories/search",
        json={"query": "which SQL database engine did we choose?", "mode": "hybrid", "limit": 5},
        headers=alpha_headers,
    )
    assert search_resp.status_code == 200
    assert search_resp.json()["results"][0]["id"] == m1["id"]

    # 4. Pointer storage and retrieval
    ptr_resp = await client.post(
        "/v1/pointers",
        json={
            "content": "large raw build trace artifact",
            "content_type": "text/plain",
            "ttl_seconds": 600,
        },
        headers=alpha_headers,
    )
    assert ptr_resp.status_code == 201
    ptr_id = ptr_resp.json()["id"]

    ptr_get = await client.get(f"/v1/pointers/{ptr_id}", headers=alpha_headers)
    assert ptr_get.status_code == 200
    assert ptr_get.text == "large raw build trace artifact"

    # 5. Compaction (dry-run + run)
    dry_resp = await client.post("/v1/compaction/dry-run", json={}, headers=alpha_headers)
    assert dry_resp.status_code == 200
    assert dry_resp.json()["eligible_count"] == 2

    run_resp = await client.post("/v1/compaction/run", json={}, headers=alpha_headers)
    assert run_resp.status_code == 200
    summary_id = run_resp.json()["summary_memory"]["id"]

    # Stats reflect 3 memories (2 sources + 1 summary), 1 pointer, 1 completed run
    stats_mid = (await client.get("/v1/stats", headers=alpha_headers)).json()
    assert stats_mid["total_memories"] == 3
    assert stats_mid["summary_memories"] == 1
    assert stats_mid["active_pointers"] == 1
    assert stats_mid["completed_compaction_runs"] == 1

    # 7. Cross-namespace denial before deletion
    assert (await client.get(f"/v1/memories/{m1['id']}", headers=beta_headers)).status_code == 404
    assert (await client.get(f"/v1/pointers/{ptr_id}", headers=beta_headers)).status_code == 404
    beta_search = await client.post(
        "/v1/memories/search",
        json={"query": "PostgreSQL pgvector"},
        headers=beta_headers,
    )
    assert beta_search.json()["results"] == []

    # 6. Hard deletion cascade
    del_resp = await client.delete(f"/v1/memories/{m1['id']}", headers=alpha_headers)
    assert del_resp.status_code == 204
    assert (
        await client.get(f"/v1/memories/{summary_id}", headers=alpha_headers)
    ).status_code == 404
    assert (await client.get(f"/v1/memories/{m2['id']}", headers=alpha_headers)).status_code == 200

    # 8. Final stats verification
    stats_end = (await client.get("/v1/stats", headers=alpha_headers)).json()
    assert stats_end["total_memories"] == 1
    assert stats_end["summary_memories"] == 0
    assert stats_end["invalidated_compaction_runs"] == 1
