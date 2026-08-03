"""Factory and entrypoint for the authenticated Streamable HTTP MCP server."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

import anyio
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.session import ServerSession
from pydantic import AnyHttpUrl

from backend.app.core.config import Settings, get_settings
from backend.app.db.session import Database
from backend.app.mcp.auth import ApplicationTokenVerifier, authenticated_subject
from backend.app.mcp.tools import (
    answer_from_documents_tool,
    get_document_tool,
    ingest_document_tool,
    list_documents_tool,
    search_documents_tool,
)


@dataclass(slots=True)
class MCPApplicationContext:
    """Infrastructure owned by one running MCP server."""

    settings: Settings
    database: Database


MCPContext = Context[ServerSession, MCPApplicationContext]


def create_mcp_server(settings_override: Settings | None = None) -> FastMCP[MCPApplicationContext]:
    """Create the MCP server without starting a transport during import."""
    settings = settings_override or get_settings()

    @asynccontextmanager
    async def lifespan(
        _server: FastMCP[MCPApplicationContext],
    ) -> AsyncIterator[MCPApplicationContext]:
        database = Database(settings.database_url)
        try:
            yield MCPApplicationContext(settings=settings, database=database)
        finally:
            with anyio.CancelScope(shield=True):
                await database.close()

    server = FastMCP[MCPApplicationContext](
        name="Agentic RAG Knowledge Assistant",
        instructions="Authenticated tools for owner-scoped document ingestion and retrieval.",
        token_verifier=ApplicationTokenVerifier(settings),
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(settings.mcp_issuer_url),
            resource_server_url=AnyHttpUrl(settings.mcp_resource_server_url),
            required_scopes=["user"],
        ),
        host=settings.mcp_host,
        port=settings.mcp_port,
        streamable_http_path=settings.mcp_path,
        stateless_http=True,
        json_response=True,
        lifespan=lifespan,
    )

    @server.tool(name="list_documents", structured_output=True)
    async def list_documents(ctx: MCPContext) -> dict[str, object]:
        """List documents belonging to the authenticated user."""
        application = ctx.request_context.lifespan_context
        async with application.database.sessions() as session:
            return await list_documents_tool(session, authenticated_subject())

    @server.tool(name="get_document", structured_output=True)
    async def get_document(document_id: UUID, ctx: MCPContext) -> dict[str, object]:
        """Get metadata for one document owned by the authenticated user."""
        application = ctx.request_context.lifespan_context
        async with application.database.sessions() as session:
            return await get_document_tool(session, authenticated_subject(), document_id)

    @server.tool(name="search_documents", structured_output=True)
    async def search_documents(
        query: str,
        ctx: MCPContext,
        top_k: int | None = None,
        thread_id: UUID | None = None,
    ) -> dict[str, object]:
        """Search indexed documents with owner-filtered pgvector cosine similarity."""
        application = ctx.request_context.lifespan_context
        async with application.database.sessions() as session:
            return await search_documents_tool(
                session,
                application.settings,
                authenticated_subject(),
                query,
                top_k,
                thread_id,
            )

    @server.tool(name="ingest_document", structured_output=True)
    async def ingest_document(
        filename: str,
        mime_type: str,
        content_base64: str,
        ctx: MCPContext,
        thread_id: UUID | None = None,
    ) -> dict[str, object]:
        """Securely ingest base64 document content; filesystem paths are never accepted."""
        application = ctx.request_context.lifespan_context
        async with application.database.sessions() as session:
            return await ingest_document_tool(
                session,
                application.settings,
                authenticated_subject(),
                filename=filename,
                mime_type=mime_type,
                content_base64=content_base64,
                thread_id=thread_id,
            )

    @server.tool(name="answer_from_documents", structured_output=True)
    async def answer_from_documents(
        query: str,
        thread_id: UUID,
        ctx: MCPContext,
    ) -> dict[str, object]:
        """Answer from authorized knowledge-base evidence and return validated citations."""
        application = ctx.request_context.lifespan_context
        async with application.database.sessions() as session:
            return await answer_from_documents_tool(
                session,
                application.settings,
                authenticated_subject(),
                query,
                thread_id,
            )

    return server


def main() -> None:
    """Start the configured MCP transport only when explicitly invoked."""
    settings = get_settings()
    server = create_mcp_server(settings)
    server.run(transport=settings.mcp_transport)


if __name__ == "__main__":
    main()
