"""Tests for GET /v1/stats — Checkpoint 7."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_stats_endpoint_accuracy_and_isolation(
    client: AsyncClient,
    two_namespaces: dict[str, dict[str, str]],
) -> None:
    headers_a = {"Authorization": f"Bearer {two_namespaces['a']['key']}"}
    headers_b = {"Authorization": f"Bearer {two_namespaces['b']['key']}"}

    # Initially: 0 memories, 0 pointers, 1 active key, 0 compaction runs
    init_a = await client.get("/v1/stats", headers=headers_a)
    assert init_a.status_code == 200
    assert init_a.json() == {
        "namespace_id": two_namespaces["a"]["namespace_id"],
        "total_memories": 0,
        "summary_memories": 0,
        "active_pointers": 0,
        "active_api_keys": 1,
        "completed_compaction_runs": 0,
        "invalidated_compaction_runs": 0,
    }

    # Create 2 active memories and 1 expired memory in namespace A
    m1 = (
        await client.post(
            "/v1/memories",
            json={"title": "Mem 1", "content": "First active memory"},
            headers=headers_a,
        )
    ).json()
    await client.post(
        "/v1/memories",
        json={"title": "Mem 2", "content": "Second active memory"},
        headers=headers_a,
    )
    past = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    await client.post(
        "/v1/memories",
        json={"title": "Expired", "content": "Already expired", "expires_at": past},
        headers=headers_a,
    )

    # Create 1 active pointer in namespace A
    await client.post(
        "/v1/pointers",
        json={"content": "pointer payload", "ttl_seconds": 300},
        headers=headers_a,
    )

    # Compact namespace A -> 1 summary memory + 1 completed compaction run
    comp_resp = await client.post("/v1/compaction/run", json={}, headers=headers_a)
    assert comp_resp.status_code == 200

    stats_a = (await client.get("/v1/stats", headers=headers_a)).json()
    assert stats_a["total_memories"] == 3  # 2 sources + 1 summary
    assert stats_a["summary_memories"] == 1
    assert stats_a["active_pointers"] == 1
    assert stats_a["active_api_keys"] == 1
    assert stats_a["completed_compaction_runs"] == 1
    assert stats_a["invalidated_compaction_runs"] == 0

    # Namespace B remains isolated at zeroes
    stats_b = (await client.get("/v1/stats", headers=headers_b)).json()
    assert stats_b["total_memories"] == 0
    assert stats_b["summary_memories"] == 0
    assert stats_b["active_pointers"] == 0
    assert stats_b["completed_compaction_runs"] == 0

    # Delete source memory -> summary deleted, compaction run invalidated
    del_resp = await client.delete(f"/v1/memories/{m1['id']}", headers=headers_a)
    assert del_resp.status_code == 204

    stats_after_del = (await client.get("/v1/stats", headers=headers_a)).json()
    assert stats_after_del["total_memories"] == 1
    assert stats_after_del["summary_memories"] == 0
    assert stats_after_del["completed_compaction_runs"] == 0
    assert stats_after_del["invalidated_compaction_runs"] == 1
