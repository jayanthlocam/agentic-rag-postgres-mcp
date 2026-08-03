"""Document ingestion, deduplication, and ownership API tests."""

from httpx import AsyncClient

from backend.tests.conftest import LoginUser, RegisterUser
from backend.tests.integration.test_auth_and_threads import bearer


async def test_txt_upload_deduplication_and_owner_isolation(
    client: AsyncClient, register_user: RegisterUser, login_user: LoginUser
) -> None:
    await register_user("alice", "alice@example.com")
    await register_user("bob", "bob@example.com")
    alice_token = await login_user("alice@example.com")
    bob_token = await login_user("bob@example.com")
    upload = {"file": ("policy.txt", b"Employees receive twenty days of leave.", "text/plain")}

    created = await client.post(
        "/api/v1/documents/upload", files=upload, headers=bearer(alice_token)
    )
    duplicate = await client.post(
        "/api/v1/documents/upload", files=upload, headers=bearer(alice_token)
    )
    document_id = created.json()["document"]["id"]
    bob_list = await client.get("/api/v1/documents", headers=bearer(bob_token))
    bob_read = await client.get(f"/api/v1/documents/{document_id}", headers=bearer(bob_token))
    bob_delete = await client.delete(f"/api/v1/documents/{document_id}", headers=bearer(bob_token))
    alice_list = await client.get("/api/v1/documents", headers=bearer(alice_token))

    assert created.status_code == 201
    assert created.json()["duplicate"] is False
    assert created.json()["chunks_created"] == 1
    assert created.json()["document"]["status"] == "completed"
    assert duplicate.status_code == 201
    assert duplicate.json()["duplicate"] is True
    assert duplicate.json()["chunks_created"] == 0
    assert duplicate.json()["document"]["id"] == document_id
    assert bob_list.json() == []
    assert bob_read.status_code == 404
    assert bob_delete.status_code == 404
    assert len(alice_list.json()) == 1


async def test_upload_thread_scope_must_be_owned(
    client: AsyncClient, register_user: RegisterUser, login_user: LoginUser
) -> None:
    await register_user("alice", "alice@example.com")
    await register_user("bob", "bob@example.com")
    alice_token = await login_user("alice@example.com")
    bob_token = await login_user("bob@example.com")
    thread = await client.post(
        "/api/v1/threads",
        json={"title": "Alice thread"},
        headers=bearer(alice_token),
    )

    response = await client.post(
        "/api/v1/documents/upload",
        data={"thread_id": thread.json()["id"]},
        files={"file": ("notes.txt", b"private notes", "text/plain")},
        headers=bearer(bob_token),
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "thread_not_found"


async def test_document_validation_errors_are_structured(
    client: AsyncClient, register_user: RegisterUser, login_user: LoginUser
) -> None:
    await register_user("alice", "alice@example.com")
    token = await login_user("alice@example.com")

    response = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("malware.exe", b"data", "application/octet-stream")},
        headers=bearer(token),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_document"
