"""Small authenticated client for the application's Streamable HTTP MCP server."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


@asynccontextmanager
async def authenticated_mcp_session(url: str, access_token: str) -> AsyncIterator[ClientSession]:
    """Connect, authenticate, and initialize an MCP client session."""
    async with httpx.AsyncClient(
        headers={"Authorization": f"Bearer {access_token}"}, timeout=30
    ) as http_client:
        async with streamable_http_client(url, http_client=http_client) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session
