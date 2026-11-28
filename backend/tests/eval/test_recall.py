"""Retrieval evaluation: Recall@5 for keyword-only, semantic-only, and hybrid search."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.config import Settings
from app.main import create_app
from tests.conftest import TEST_ADMIN_TOKEN

EVAL_DIR = Path(__file__).parent


def _load_json(filename: str) -> list[dict]:
    return json.loads((EVAL_DIR / filename).read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_recall_at_5_report(test_settings: Settings) -> None:
    eval_settings = test_settings.model_copy(update={"rate_limit_embedding": 500})
    app = create_app(eval_settings)
    async with app.state.database.engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE namespaces RESTART IDENTITY CASCADE"))

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            admin_headers = {"X-Admin-Token": TEST_ADMIN_TOKEN}
            ns_resp = await client.post(
                "/v1/namespaces",
                json={"name": f"eval-{uuid.uuid4().hex[:8]}"},
                headers=admin_headers,
            )
            assert ns_resp.status_code == 201
            ns_id = ns_resp.json()["id"]

            key_resp = await client.post(
                f"/v1/namespaces/{ns_id}/keys",
                json={},
                headers=admin_headers,
            )
            assert key_resp.status_code == 201
            headers = {"Authorization": f"Bearer {key_resp.json()['key']}"}

            memories = _load_json("memories.json")
            queries = _load_json("queries.json")

            assert len(memories) >= 30
            assert len(queries) >= 20

            key_to_id: dict[str, str] = {}
            for mem in memories:
                resp = await client.post(
                    "/v1/memories",
                    json={
                        "title": mem["title"],
                        "content": mem["content"],
                        "tags": mem["tags"],
                        "category": mem["category"],
                        "importance": mem["importance"],
                    },
                    headers=headers,
                )
                assert resp.status_code == 201
                key_to_id[mem["key"]] = resp.json()["id"]

            recalls: dict[str, list[float]] = {"keyword": [], "semantic": [], "hybrid": []}

            for mode in ("keyword", "semantic", "hybrid"):
                for q in queries:
                    resp = await client.post(
                        "/v1/memories/search",
                        json={"query": q["query"], "limit": 5, "mode": mode},
                        headers=headers,
                    )
                    assert resp.status_code == 200
                    returned_ids = {item["id"] for item in resp.json()["results"]}
                    expected_ids = {key_to_id[k] for k in q["expected_keys"]}
                    hit = len(returned_ids & expected_ids) / len(expected_ids)
                    recalls[mode].append(hit)

            avg_keyword = sum(recalls["keyword"]) / len(recalls["keyword"])
            avg_semantic = sum(recalls["semantic"]) / len(recalls["semantic"])
            avg_hybrid = sum(recalls["hybrid"]) / len(recalls["hybrid"])

            print(
                f"\n[Recall@5 Report] memories={len(memories)} queries={len(queries)} | "
                f"keyword={avg_keyword:.3f} | semantic={avg_semantic:.3f} | hybrid={avg_hybrid:.3f}"
            )

            assert avg_hybrid >= 0.80
            assert avg_hybrid >= avg_keyword
            assert avg_hybrid >= avg_semantic
    finally:
        async with app.state.database.engine.begin() as conn:
            await conn.execute(text("TRUNCATE TABLE namespaces RESTART IDENTITY CASCADE"))
        await app.state.database.dispose()
