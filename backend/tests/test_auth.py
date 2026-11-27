from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from app.services.auth import generate_api_key, hash_api_key
from tests.conftest import TEST_ADMIN_TOKEN


def test_key_generation_and_hashing() -> None:
    raw_key, key_hash, key_prefix = generate_api_key()
    assert raw_key.startswith("memora_")
    assert len(key_prefix) <= 10
    assert raw_key.startswith(key_prefix)
    assert len(key_hash) == 64
    assert key_hash == hash_api_key(raw_key)

    raw_key_2, key_hash_2, _ = generate_api_key()
    assert raw_key != raw_key_2
    assert key_hash != key_hash_2


@pytest.mark.asyncio
async def test_namespace_creation_requires_admin_token(client: AsyncClient) -> None:
    resp_missing = await client.post("/v1/namespaces", json={"name": "agent-1"})
    assert resp_missing.status_code == 401
    assert resp_missing.json()["error"]["code"] == "unauthorized"

    resp_wrong = await client.post(
        "/v1/namespaces",
        json={"name": "agent-1"},
        headers={"X-Admin-Token": "wrong-token"},
    )
    assert resp_wrong.status_code == 401

    resp_ok = await client.post(
        "/v1/namespaces",
        json={"name": "agent-1"},
        headers={"X-Admin-Token": TEST_ADMIN_TOKEN},
    )
    assert resp_ok.status_code == 201
    assert resp_ok.json()["name"] == "agent-1"

    resp_dup = await client.post(
        "/v1/namespaces",
        json={"name": "agent-1"},
        headers={"X-Admin-Token": TEST_ADMIN_TOKEN},
    )
    assert resp_dup.status_code == 409
    assert resp_dup.json()["error"]["code"] == "conflict"


@pytest.mark.asyncio
async def test_auth_rejects_missing_invalid_revoked_and_expired_keys(
    client: AsyncClient,
) -> None:
    admin_headers = {"X-Admin-Token": TEST_ADMIN_TOKEN}
    ns_resp = await client.post("/v1/namespaces", json={"name": "ns-auth"}, headers=admin_headers)
    ns = ns_resp.json()

    # Missing credentials -> 401
    assert (await client.get("/v1/keys")).status_code == 401

    # Invalid scheme -> 401
    assert (await client.get("/v1/keys", headers={"Authorization": "Basic abc"})).status_code == 401

    # Invalid key -> 401
    assert (
        await client.get("/v1/keys", headers={"Authorization": "Bearer memora_does_not_exist"})
    ).status_code == 401

    # Valid key -> 200
    valid_key_data = (
        await client.post(f"/v1/namespaces/{ns['id']}/keys", json={}, headers=admin_headers)
    ).json()
    valid_headers = {"Authorization": f"Bearer {valid_key_data['key']}"}
    list_resp = await client.get("/v1/keys", headers=valid_headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1
    assert "key_hash" not in list_resp.json()[0]

    # Expired key -> 401
    expired_at = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    expired_key_data = (
        await client.post(
            f"/v1/namespaces/{ns['id']}/keys",
            json={"expires_at": expired_at},
            headers=admin_headers,
        )
    ).json()
    assert (
        await client.get("/v1/keys", headers={"Authorization": f"Bearer {expired_key_data['key']}"})
    ).status_code == 401

    # Revoke valid key via own namespace -> 200, then subsequent use -> 401
    revoke_resp = await client.post(
        f"/v1/keys/{valid_key_data['id']}/revoke",
        headers=valid_headers,
    )
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["is_revoked"] is True
    assert (await client.get("/v1/keys", headers=valid_headers)).status_code == 401


@pytest.mark.asyncio
async def test_admin_can_revoke_any_key(
    client: AsyncClient,
    two_namespaces: dict[str, dict[str, str]],
) -> None:
    key_a_id = two_namespaces["a"]["key_id"]
    key_a = two_namespaces["a"]["key"]

    resp = await client.post(
        f"/v1/keys/{key_a_id}/revoke",
        headers={"X-Admin-Token": TEST_ADMIN_TOKEN},
    )
    assert resp.status_code == 200
    assert resp.json()["is_revoked"] is True

    revoked_check = await client.get("/v1/keys", headers={"Authorization": f"Bearer {key_a}"})
    assert revoked_check.status_code == 401


@pytest.mark.asyncio
async def test_session_cookie_and_csrf_protection(
    client: AsyncClient,
    two_namespaces: dict[str, dict[str, str]],
) -> None:
    key_a = two_namespaces["a"]["key"]

    # Invalid key rejected
    bad_session = await client.post("/v1/session", json={"api_key": "memora_invalid"})
    assert bad_session.status_code == 401

    # Valid key returns session cookie
    session_resp = await client.post("/v1/session", json={"api_key": key_a})
    assert session_resp.status_code == 200
    set_cookie = session_resp.headers.get("set-cookie", "")
    assert "memora_session=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "samesite=strict" in set_cookie.lower()

    # Cookie authenticates GET requests
    get_resp = await client.get("/v1/keys")
    assert get_resp.status_code == 200

    # Mutating request via cookie without X-Requested-With -> 403
    csrf_missing = await client.delete("/v1/session")
    assert csrf_missing.status_code == 403
    assert csrf_missing.json()["error"]["code"] == "forbidden"

    # Mutating request via cookie WITH X-Requested-With -> 200
    csrf_ok = await client.delete(
        "/v1/session",
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert csrf_ok.status_code == 200
    assert csrf_ok.json() == {"status": "ok"}
