import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("actor", "target"),
    [
        ("a", "b"),
        ("b", "a"),
    ],
)
async def test_cross_namespace_key_isolation(
    client: AsyncClient,
    two_namespaces: dict[str, dict[str, str]],
    actor: str,
    target: str,
) -> None:
    actor_headers = {"Authorization": f"Bearer {two_namespaces[actor]['key']}"}
    target_headers = {"Authorization": f"Bearer {two_namespaces[target]['key']}"}

    # Actor listing keys only sees its own namespace
    list_resp = await client.get("/v1/keys", headers=actor_headers)
    assert list_resp.status_code == 200
    listed_ids = {k["id"] for k in list_resp.json()}
    assert two_namespaces[actor]["key_id"] in listed_ids
    assert two_namespaces[target]["key_id"] not in listed_ids

    # Actor cannot revoke target's key
    revoke_resp = await client.post(
        f"/v1/keys/{two_namespaces[target]['key_id']}/revoke",
        headers=actor_headers,
    )
    assert revoke_resp.status_code == 404

    # Target's key remains valid
    target_check = await client.get("/v1/keys", headers=target_headers)
    assert target_check.status_code == 200
