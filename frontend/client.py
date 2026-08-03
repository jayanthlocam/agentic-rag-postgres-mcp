"""Small typed client for the dashboard's FastAPI boundary."""

import time
from pathlib import Path
from typing import Any

import httpx


class APIError(RuntimeError):
    """Safe API error suitable for display in the dashboard."""


class APIClient:
    """Call the backend without exposing authorization details to the UI."""

    def __init__(self, base_url: str, token: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token

    @property
    def headers(self) -> dict[str, str]:
        """Build authorization headers only when a session is authenticated."""
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = httpx.request(
                method,
                f"{self.base_url}{path}",
                headers=self.headers,
                timeout=60,
                **kwargs,
            )
        except httpx.RequestError as exc:
            raise APIError("The backend is not reachable.") from exc
        if response.is_error:
            try:
                message = response.json().get("error", {}).get("message", "Request failed")
            except ValueError:
                message = "Request failed"
            raise APIError(str(message))
        return response

    def register(self, username: str, email: str, password: str) -> None:
        """Create an account."""
        self._request(
            "POST",
            "/api/v1/auth/register",
            json={"username": username, "email": email, "password": password},
        )

    def login(self, email: str, password: str) -> str:
        """Exchange credentials for an access token."""
        response = self._request(
            "POST", "/api/v1/auth/login", json={"email": email, "password": password}
        )
        return str(response.json()["access_token"])

    def current_user(self) -> dict[str, Any]:
        """Return the current account."""
        return dict(self._request("GET", "/api/v1/users/me").json())

    def metrics(self) -> dict[str, Any]:
        """Return owner-scoped PostgreSQL and activity metrics."""
        return dict(self._request("GET", "/api/v1/metrics/overview").json())

    def health(self, path: str) -> tuple[bool, float]:
        """Probe one public health endpoint and report elapsed milliseconds."""
        started = time.perf_counter()
        try:
            self._request("GET", path)
        except APIError:
            return False, (time.perf_counter() - started) * 1000
        return True, (time.perf_counter() - started) * 1000

    def threads(self) -> list[dict[str, Any]]:
        """List conversation threads."""
        return list(self._request("GET", "/api/v1/threads").json())

    def create_thread(self, title: str) -> dict[str, Any]:
        """Create a conversation thread."""
        return dict(self._request("POST", "/api/v1/threads", json={"title": title}).json())

    def documents(self) -> list[dict[str, Any]]:
        """List indexed documents."""
        return list(self._request("GET", "/api/v1/documents").json())

    def upload(self, file_name: str, data: bytes, mime_type: str, thread_id: str) -> dict[str, Any]:
        """Upload and synchronously index a document."""
        form = {"thread_id": thread_id} if thread_id else {}
        response = self._request(
            "POST",
            "/api/v1/documents/upload",
            files={"file": (Path(file_name).name, data, mime_type)},
            data=form,
        )
        return dict(response.json())

    def delete_document(self, document_id: str) -> None:
        """Delete one owned document and its chunks."""
        self._request("DELETE", f"/api/v1/documents/{document_id}")

    def history(self, thread_id: str) -> list[dict[str, Any]]:
        """Load persisted chat history."""
        return list(self._request("GET", f"/api/v1/chat/{thread_id}/history").json())

    def chat(self, thread_id: str, question: str) -> dict[str, Any]:
        """Submit one grounded agent question."""
        response = self._request("POST", f"/api/v1/chat/{thread_id}", json={"question": question})
        return dict(response.json())
