"""Tests for Memory Compaction & Deletion Cascade — Checkpoint 5."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.middleware.error_handler import ApiError
from app.models.compaction import CompactionRun, CompactionSource
from app.models.memory import Memory
from app.services.compaction_service import run_compaction
from app.services.summarizer import DeterministicSummarizer, SummarizerResult


@pytest.fixture
def auth_headers_a(two_namespaces: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {two_namespaces['a']['key']}"}


@pytest.fixture
def auth_headers_b(two_namespaces: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {two_namespaces['b']['key']}"}


async def _seed_memories(
    client: AsyncClient, headers: dict[str, str], count: int = 3
) -> list[dict]:
    created = []
    for i in range(count):
        resp = await client.post(
            "/v1/memories",
            json={
                "title": f"Architecture Note {i}",
                "content": f"Detailed architectural decision number {i} for the backend service.",
                "tags": ["arch", f"tag-{i}"],
                "category": "architecture" if i < 2 else "operations",
                "importance": 0.4 + 0.1 * i,
            },
            headers=headers,
        )
        assert resp.status_code == 201
        created.append(resp.json())
    return created


def test_deterministic_summarizer_contract() -> None:
    m1 = Memory(
        id=uuid.uuid4(),
        namespace_id=uuid.uuid4(),
        title="DB Choice",
        content="Chose PostgreSQL with pgvector.",
        tags=["db", "postgres"],
        category="architecture",
        importance=0.8,
    )
    m2 = Memory(
        id=uuid.uuid4(),
        namespace_id=m1.namespace_id,
        title="Auth Format",
        content="API keys use memora_ prefix and SHA-256.",
        tags=["auth", "db"],
        category="security",
        importance=0.9,
    )
    summarizer = DeterministicSummarizer()
    res = summarizer.summarize([m1, m2])
    assert isinstance(res, SummarizerResult)
    assert res.metadata["generated_by"] == "deterministic-fallback"
    assert res.metadata["source_count"] == 2
    assert len(res.content) <= 2000
    assert len(res.title) <= 255
    assert res.importance == 0.9
    assert set(res.tags) == {"db", "postgres", "auth"}


@pytest.mark.asyncio
async def test_dry_run_returns_eligible_without_writing(
    app_instance,
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    seeded = await _seed_memories(client, auth_headers_a, count=3)

    dry_resp = await client.post("/v1/compaction/dry-run", json={}, headers=auth_headers_a)
    assert dry_resp.status_code == 200
    data = dry_resp.json()
    assert data["eligible_count"] == 3
    assert data["already_compacted"] is False
    assert data["group_hash"] is not None
    assert {m["id"] for m in data["eligible_memories"]} == {m["id"] for m in seeded}

    # Verify nothing was written
    async with app_instance.state.database.session_factory() as session:
        runs_count = (
            await session.execute(select(func.count()).select_from(CompactionRun))
        ).scalar()
        sources_count = (
            await session.execute(select(func.count()).select_from(CompactionSource))
        ).scalar()
        mem_count = (await session.execute(select(func.count()).select_from(Memory))).scalar()
    assert runs_count == 0
    assert sources_count == 0
    assert mem_count == 3


@pytest.mark.asyncio
async def test_compaction_run_idempotency_and_no_summary_of_summary(
    app_instance,
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    seeded = await _seed_memories(client, auth_headers_a, count=3)

    # First run
    run_resp = await client.post("/v1/compaction/run", json={}, headers=auth_headers_a)
    assert run_resp.status_code == 200
    run_data = run_resp.json()
    assert run_data["idempotent_hit"] is False
    assert run_data["run"]["status"] == "completed"
    assert run_data["run"]["source_count"] == 3
    summary = run_data["summary_memory"]
    assert summary["is_summary"] is True
    assert summary["metadata"]["generated_by"] == "deterministic-fallback"

    # Dry-run now reports already_compacted=True and excludes the summary memory itself
    dry_resp = await client.post("/v1/compaction/dry-run", json={}, headers=auth_headers_a)
    assert dry_resp.status_code == 200
    assert dry_resp.json()["already_compacted"] is True
    assert dry_resp.json()["eligible_count"] == 3
    assert summary["id"] not in {m["id"] for m in dry_resp.json()["eligible_memories"]}

    # Second run is idempotent
    run_resp_2 = await client.post("/v1/compaction/run", json={}, headers=auth_headers_a)
    assert run_resp_2.status_code == 200
    run_data_2 = run_resp_2.json()
    assert run_data_2["idempotent_hit"] is True
    assert run_data_2["summary_memory"]["id"] == summary["id"]
    assert run_data_2["run"]["id"] == run_data["run"]["id"]

    # Audit endpoint shows 1 run
    audit_resp = await client.get("/v1/compaction/runs", headers=auth_headers_a)
    assert audit_resp.status_code == 200
    assert len(audit_resp.json()) == 1

    # Verify DB state: 4 memories (3 sources + 1 summary), 3 compaction_sources
    async with app_instance.state.database.session_factory() as session:
        mem_count = (await session.execute(select(func.count()).select_from(Memory))).scalar()
        src_count = (
            await session.execute(select(func.count()).select_from(CompactionSource))
        ).scalar()
    assert mem_count == len(seeded) + 1
    assert src_count == 3


@pytest.mark.asyncio
async def test_compaction_concurrency_advisory_lock(
    app_instance,
    client: AsyncClient,
    two_namespaces: dict[str, dict[str, str]],
    auth_headers_a: dict[str, str],
) -> None:
    await _seed_memories(client, auth_headers_a, count=3)
    ns_id = uuid.UUID(two_namespaces["a"]["namespace_id"])

    async def _run_once():
        async with app_instance.state.database.session_factory() as session:
            return await run_compaction(session, ns_id)

    res1, res2 = await asyncio.gather(_run_once(), _run_once())
    runs = [res1, res2]
    idempotent_flags = sorted(r[2] for r in runs)
    assert idempotent_flags == [False, True]
    assert res1[1].id == res2[1].id


@pytest.mark.asyncio
async def test_compaction_failure_rollback_leaves_sources_untouched(
    app_instance,
    client: AsyncClient,
    two_namespaces: dict[str, dict[str, str]],
    auth_headers_a: dict[str, str],
) -> None:
    seeded = await _seed_memories(client, auth_headers_a, count=3)
    ns_id = uuid.UUID(two_namespaces["a"]["namespace_id"])

    class FailingSummarizer:
        def summarize(self, memories):
            raise RuntimeError("Simulated summarizer failure")

    async with app_instance.state.database.session_factory() as session:
        with pytest.raises(ApiError) as exc_info:
            await run_compaction(session, ns_id, summarizer=FailingSummarizer())
        assert exc_info.value.status_code == 500

    # Sources untouched, no summary memory, failed audit record persisted
    async with app_instance.state.database.session_factory() as session:
        mems = (await session.execute(select(Memory).where(Memory.namespace_id == ns_id))).scalars()
        mem_list = list(mems)
        assert len(mem_list) == len(seeded)
        assert all(not m.is_summary for m in mem_list)

        runs = (
            (
                await session.execute(
                    select(CompactionRun).where(CompactionRun.namespace_id == ns_id)
                )
            )
            .scalars()
            .all()
        )
        assert len(runs) == 1
        assert runs[0].status == "failed"
        assert "Simulated summarizer failure" in (runs[0].error or "")


@pytest.mark.asyncio
async def test_delete_source_memory_cascades_to_summary_and_invalidates_run(
    app_instance,
    client: AsyncClient,
    auth_headers_a: dict[str, str],
) -> None:
    seeded = await _seed_memories(client, auth_headers_a, count=3)

    run_resp = await client.post("/v1/compaction/run", json={}, headers=auth_headers_a)
    assert run_resp.status_code == 200
    summary_id = run_resp.json()["summary_memory"]["id"]

    # Delete one source memory
    del_resp = await client.delete(f"/v1/memories/{seeded[0]['id']}", headers=auth_headers_a)
    assert del_resp.status_code == 204

    # Summary memory is hard-deleted
    get_summary = await client.get(f"/v1/memories/{summary_id}", headers=auth_headers_a)
    assert get_summary.status_code == 404

    # CompactionRun is invalidated and compaction_sources for that summary are removed
    audit_resp = await client.get("/v1/compaction/runs", headers=auth_headers_a)
    assert audit_resp.status_code == 200
    assert audit_resp.json()[0]["status"] == "invalidated"

    async with app_instance.state.database.session_factory() as session:
        src_count = (
            await session.execute(select(func.count()).select_from(CompactionSource))
        ).scalar()
    assert src_count == 0


@pytest.mark.asyncio
async def test_compaction_namespace_isolation(
    client: AsyncClient,
    auth_headers_a: dict[str, str],
    auth_headers_b: dict[str, str],
) -> None:
    await _seed_memories(client, auth_headers_a, count=3)
    await client.post("/v1/compaction/run", json={}, headers=auth_headers_a)

    # Namespace B has 0 eligible memories and 0 audit runs
    dry_b = await client.post("/v1/compaction/dry-run", json={}, headers=auth_headers_b)
    assert dry_b.status_code == 200
    assert dry_b.json()["eligible_count"] == 0

    run_b = await client.post("/v1/compaction/run", json={}, headers=auth_headers_b)
    assert run_b.status_code == 400

    audit_b = await client.get("/v1/compaction/runs", headers=auth_headers_b)
    assert audit_b.status_code == 200
    assert audit_b.json() == []
