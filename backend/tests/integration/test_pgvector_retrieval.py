"""Real PostgreSQL/pgvector ingestion and tenant-isolation acceptance test."""

import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from backend.app.core.config import Settings
from backend.app.main import create_app
from backend.tests.conftest import TEST_PASSWORD
from backend.tests.integration.test_auth_and_threads import bearer


@pytest_asyncio.fixture
async def postgres_client() -> AsyncIterator[AsyncClient]:
    """Use migrated PostgreSQL when CI or a developer explicitly provides its URL."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url or not database_url.startswith("postgresql"):
        pytest.skip("DATABASE_URL does not point to PostgreSQL")
    settings = Settings(
        app_env="test",
        database_url_override=SecretStr(database_url),
        jwt_secret=SecretStr("postgres-test-secret-with-at-least-32-characters"),
        embedding_provider="fake",
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://postgres-test"
        ) as client:
            yield client


async def _register_and_login(client: AsyncClient, label: str) -> str:
    unique = uuid4().hex
    email = f"{label}-{unique}@example.com"
    registered = await client.post(
        "/api/v1/auth/register",
        json={"username": f"{label}-{unique[:12]}", "email": email, "password": TEST_PASSWORD},
    )
    assert registered.status_code == 201
    logged_in = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD}
    )
    assert logged_in.status_code == 200
    return str(logged_in.json()["access_token"])


async def test_pgvector_search_returns_sources_without_crossing_owners(
    postgres_client: AsyncClient,
) -> None:
    alice_token = await _register_and_login(postgres_client, "pg-alice")
    bob_token = await _register_and_login(postgres_client, "pg-bob")
    content = (
        "The employee leave policy provides twenty annual leave days each calendar year.\n"
        "Unused leave may carry forward up to five days with manager approval."
    )
    thread = await postgres_client.post(
        "/api/v1/threads",
        json={"title": "Leave policy"},
        headers=bearer(alice_token),
    )
    thread_id = thread.json()["id"]
    uploaded = await postgres_client.post(
        "/api/v1/documents/upload",
        files={"file": ("policy.txt", content.encode(), "text/plain")},
        headers=bearer(alice_token),
    )
    alice_search = await postgres_client.post(
        "/api/v1/retrieval/search",
        json={"query": content, "top_k": 5},
        headers=bearer(alice_token),
    )
    bob_search = await postgres_client.post(
        "/api/v1/retrieval/search",
        json={"query": content, "top_k": 5},
        headers=bearer(bob_token),
    )
    answer = await postgres_client.post(
        f"/api/v1/chat/{thread_id}",
        json={"question": "How many annual leave days does the employee leave policy provide?"},
        headers=bearer(alice_token),
    )
    metrics = await postgres_client.get("/api/v1/metrics/overview", headers=bearer(alice_token))

    assert thread.status_code == 201
    assert uploaded.status_code == 201
    assert alice_search.status_code == 200
    assert alice_search.json()["results"][0]["document_name"] == "policy.txt"
    assert alice_search.json()["results"][0]["score"] == pytest.approx(1.0)
    assert bob_search.status_code == 200
    assert bob_search.json()["results"] == []
    assert answer.status_code == 200
    assert answer.json()["grounded"] is True
    assert answer.json()["sources"][0]["document_name"] == "policy.txt"
    assert "twenty annual leave days" in answer.json()["answer"]
    assert metrics.json()["knowledge_base"]["indexed_chunks"] >= 1
