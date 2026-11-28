"""Tests for Hybrid Search — Checkpoint 4."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from app.config import Settings
from app.main import create_app
from app.services.search_service import _score_with_importance_boost


@pytest.fixture
def auth_headers_a(two_namespaces: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {two_namespaces['a']['key']}"}


@pytest.fixture
def auth_headers_b(two_namespaces: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {two_namespaces['b']['key']}"}


@pytest.mark.asyncio
async def test_startup_loads_embedding_model(test_settings: Settings) -> None:
    app = create_app(test_settings)
    async with app.router.lifespan_context(app):
        assert app.state.embedding_loaded is True


@pytest.mark.asyncio
async def test_keyword_semantic_and_hybrid_search(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    m1 = (
        await client.post(
            "/v1/memories",
            json={
                "title": "PostgreSQL Database Engine",
                "content": "We selected PostgreSQL 16 with pgvector for persistent storage.",
                "tags": ["database", "postgres"],
                "category": "architecture",
                "importance": 0.9,
            },
            headers=auth_headers_a,
        )
    ).json()

    await client.post(
        "/v1/memories",
        json={
            "title": "Frontend Styling",
            "content": "Use CSS variables and clean typography for the dashboard.",
            "tags": ["frontend", "css"],
            "category": "ui",
            "importance": 0.5,
        },
        headers=auth_headers_a,
    )

    # Keyword mode: exact word match
    kw_resp = await client.post(
        "/v1/memories/search",
        json={"query": "pgvector", "mode": "keyword", "limit": 5},
        headers=auth_headers_a,
    )
    assert kw_resp.status_code == 200
    kw_results = kw_resp.json()["results"]
    assert len(kw_results) >= 1
    assert kw_results[0]["id"] == m1["id"]
    assert kw_results[0]["keyword_rank"] == 1
    assert kw_results[0]["semantic_rank"] is None

    # Semantic mode: paraphrased query with no shared keywords ("SQL data store choice")
    sem_resp = await client.post(
        "/v1/memories/search",
        json={"query": "which SQL data store did we choose?", "mode": "semantic", "limit": 5},
        headers=auth_headers_a,
    )
    assert sem_resp.status_code == 200
    sem_results = sem_resp.json()["results"]
    assert len(sem_results) >= 1
    assert sem_results[0]["id"] == m1["id"]
    assert sem_results[0]["semantic_rank"] == 1
    assert sem_results[0]["keyword_rank"] is None

    # Hybrid mode: combines both ranks via RRF
    hyb_resp = await client.post(
        "/v1/memories/search",
        json={"query": "PostgreSQL database choice", "mode": "hybrid", "limit": 5},
        headers=auth_headers_a,
    )
    assert hyb_resp.status_code == 200
    hyb_results = hyb_resp.json()["results"]
    assert len(hyb_results) >= 1
    assert hyb_results[0]["id"] == m1["id"]
    assert hyb_results[0]["relevance_score"] > 0


def test_importance_boost_capped_at_10_percent() -> None:
    base = 1.0 / 61.0
    assert _score_with_importance_boost(base, 0.0) == pytest.approx(base)
    max_boosted = _score_with_importance_boost(base, 1.0)
    assert max_boosted == pytest.approx(base * 1.10)
    assert (max_boosted - base) / base <= 0.1000001


@pytest.mark.asyncio
async def test_search_filters_tags_category_min_importance(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    m_match = (
        await client.post(
            "/v1/memories",
            json={
                "title": "Redis cache policy",
                "content": "Configure Redis eviction policy to allkeys-lru for session cache.",
                "tags": ["cache", "redis"],
                "category": "infra",
                "importance": 0.9,
            },
            headers=auth_headers_a,
        )
    ).json()

    await client.post(
        "/v1/memories",
        json={
            "title": "Redis low importance note",
            "content": "Minor Redis note for local dev.",
            "tags": ["cache"],
            "category": "notes",
            "importance": 0.2,
        },
        headers=auth_headers_a,
    )

    resp = await client.post(
        "/v1/memories/search",
        json={
            "query": "Redis cache",
            "tags": ["redis"],
            "category": "infra",
            "min_importance": 0.8,
        },
        headers=auth_headers_a,
    )
    assert resp.status_code == 200
    ids = [r["id"] for r in resp.json()["results"]]
    assert ids == [m_match["id"]]


@pytest.mark.asyncio
async def test_search_excludes_expired_memories(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    expired_at = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    expired = (
        await client.post(
            "/v1/memories",
            json={
                "title": "Expired Kubernetes secret",
                "content": "Old Kubernetes token that already expired.",
                "expires_at": expired_at,
            },
            headers=auth_headers_a,
        )
    ).json()

    active = (
        await client.post(
            "/v1/memories",
            json={
                "title": "Active Kubernetes config",
                "content": "Current Kubernetes deployment configuration.",
            },
            headers=auth_headers_a,
        )
    ).json()

    for mode in ("keyword", "semantic", "hybrid"):
        resp = await client.post(
            "/v1/memories/search",
            json={"query": "Kubernetes", "mode": mode},
            headers=auth_headers_a,
        )
        assert resp.status_code == 200
        ids = {r["id"] for r in resp.json()["results"]}
        assert expired["id"] not in ids
        assert active["id"] in ids


@pytest.mark.asyncio
async def test_search_limit_validation(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    resp_too_high = await client.post(
        "/v1/memories/search",
        json={"query": "test", "limit": 21},
        headers=auth_headers_a,
    )
    assert resp_too_high.status_code == 422

    resp_zero = await client.post(
        "/v1/memories/search",
        json={"query": "test", "limit": 0},
        headers=auth_headers_a,
    )
    assert resp_zero.status_code == 422

    resp_max = await client.post(
        "/v1/memories/search",
        json={"query": "test", "limit": 20},
        headers=auth_headers_a,
    )
    assert resp_max.status_code == 200


@pytest.mark.asyncio
async def test_search_empty_namespace(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    resp = await client.post(
        "/v1/memories/search",
        json={"query": "anything at all"},
        headers=auth_headers_a,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["results"] == []
    assert data["total"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"query": "'; DROP TABLE memories; --"},
        {"query": "' OR '1'='1"},
        {"query": "test", "category": "' OR 1=1 --"},
        {"query": "test", "tags": ["a'); DELETE FROM memories; --"]},
    ],
)
async def test_search_sql_injection_safe(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
    payload: dict,
) -> None:
    await client.post(
        "/v1/memories",
        json={"title": "Safe memory", "content": "This row must survive SQL injection."},
        headers=auth_headers_a,
    )

    resp = await client.post("/v1/memories/search", json=payload, headers=auth_headers_a)
    assert resp.status_code == 200

    # Verify table and data remain intact
    list_resp = await client.get("/v1/memories", headers=auth_headers_a)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["keyword", "semantic", "hybrid"])
async def test_search_namespace_isolation_both_retrievers(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
    auth_headers_b: dict[str, str],
    mode: str,
) -> None:
    secret = (
        await client.post(
            "/v1/memories",
            json={
                "title": "Classified launch code",
                "content": "Orion project launch key is alpha-nine-seven.",
            },
            headers=auth_headers_a,
        )
    ).json()

    # Namespace B must not see Namespace A's memory in any search mode
    resp_b = await client.post(
        "/v1/memories/search",
        json={"query": "Orion launch key", "mode": mode},
        headers=auth_headers_b,
    )
    assert resp_b.status_code == 200
    assert resp_b.json()["results"] == []

    # Namespace A sees it
    resp_a = await client.post(
        "/v1/memories/search",
        json={"query": "Orion launch key", "mode": mode},
        headers=auth_headers_a,
    )
    assert resp_a.status_code == 200
    ids_a = [r["id"] for r in resp_a.json()["results"]]
    assert secret["id"] in ids_a
