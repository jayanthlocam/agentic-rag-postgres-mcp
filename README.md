# Agentic RAG Knowledge Assistant

A secure document-ingestion and knowledge-assistant platform built with Streamlit,
FastAPI, LangGraph, PostgreSQL, pgvector, and the Model Context Protocol (MCP).

The application provides authenticated, tenant-isolated APIs for uploading documents,
creating vector indexes, tracking knowledge-base health, and answering questions with
source-addressable evidence. The same retrieval operations are available through a
bearer-authenticated Streamable HTTP MCP server.

## Problem statement

Teams often need to question private documents without copying data into a shared global
index, losing the origin of an answer, or giving an agent unrestricted database access.
This project provides a complete reference implementation in which authentication,
retrieval filters, citations, and operational state are enforced by the application and
PostgreSQL rather than left to model instructions.

## Motivation

The goal is a locally runnable RAG system that can be inspected end to end: uploads become
durable vector records, every answer can be traced to stored chunks, failed ingestion is
visible, conversations survive process restarts, and the same safe operations are available
to people through the web interface and to agents through MCP.

## Capabilities

- Account registration, JWT authentication, and current-user lookup
- Owner-scoped conversation threads and document access
- PDF, DOCX, and UTF-8 text extraction
- Unicode normalization and SHA-256 document/chunk deduplication
- Pluggable batch embeddings with deterministic local and OpenAI providers
- PostgreSQL storage with JSONB metadata and 1,536-dimensional pgvector columns
- HNSW cosine-similarity search with owner, thread, metadata, and score filters
- Bounded LangGraph answering with retrieval grading, one configurable retry, and citations
- PostgreSQL-backed LangGraph checkpoints and persisted conversation history
- Server-sent event streaming from the model provider through LangGraph to the dashboard
- Streamlit operations dashboard for metrics, health, document management, and agent chat
- Authenticated MCP tools for document ingestion, listing, lookup, and search
- Alembic migrations, Docker Compose, strict type checking, and automated tests

## Architecture

```text
Browser ──► Streamlit dashboard ──► FastAPI API ─────┐
                                                     ├──► PostgreSQL + pgvector
MCP client ─────────► Streamable HTTP MCP server ────┘
                                │
                                └── JWT verification and owner-scoped services
```

Both public interfaces use the same persistence and retrieval modules. User identity is
derived from a verified access token; request bodies and MCP tool arguments cannot select
another owner.

See [docs/architecture.md](docs/architecture.md) for component and data-flow details.

## Technology stack

| Layer | Technology |
| --- | --- |
| Web interface | Streamlit, HTTPX |
| HTTP API | FastAPI, Pydantic |
| Agent orchestration | LangGraph, LangChain Core |
| Agent interoperability | MCP Python SDK, Streamable HTTP |
| Persistence | PostgreSQL 16, SQLAlchemy 2, Alembic |
| Vector retrieval | pgvector, HNSW cosine index |
| Documents | pypdf, python-docx |
| Authentication | JWT, Argon2 |
| Tooling | uv, Ruff, mypy, pytest, Docker Compose |

## Requirements

- Docker Engine with Docker Compose v2
- `uv` and Python 3.12 or later for local development

## Quick start

1. Create the local configuration:

   ```bash
   cp .env.example .env
   ```

2. Replace `POSTGRES_PASSWORD` and `JWT_SECRET` in `.env`. Use a random JWT secret of at
   least 32 characters.

3. Start the services:

   ```bash
   docker compose up --build -d
   ```

4. Open the dashboard at `http://localhost:8501`.

5. Confirm the API and PostgreSQL are ready:

   ```bash
   curl http://localhost:8000/health/ready
   curl http://localhost:8001/health
   ```

The dashboard provides Overview, Health, Knowledge Base, and AI Agent tabs. The API
documentation is available at `http://localhost:8000/api/v1/docs`. The MCP
endpoint is available at `http://localhost:8001/mcp` and requires an access token issued
by `POST /api/v1/auth/login`.

## Screenshots

The authenticated interface separates operational metrics, service health, document
management, and grounded chat into focused tabs.

![Knowledge-base overview](docs/screenshots/overview.png)

![Streaming agent with source citations](docs/screenshots/agent.png)

## Environment configuration

Copy `.env.example` to `.env`; do not commit the resulting file. The principal settings are:

| Variable | Purpose | Local default |
| --- | --- | --- |
| `APP_ENV` | Runtime safety profile: development, test, or production | `development` |
| `LOG_LEVEL` | Python and server logging level | `INFO` |
| `POSTGRES_*` | Database host, port, user, password, and database | Compose values |
| `JWT_SECRET` | Access-token signing secret; replace before deployment | none suitable for production |
| `EMBEDDING_PROVIDER` | `fake` for offline checks or `openai` | `fake` |
| `LLM_PROVIDER` | `fake` extractive answers or `openai` streaming | `fake` |
| `RETRIEVAL_TOP_K` | Maximum retrieved chunks | `5` |
| `RETRIEVAL_SCORE_THRESHOLD` | Minimum cosine similarity | `0.2` |
| `AGENT_MAX_RETRIEVAL_RETRIES` | Bounded retrieval-query rewrites | `1` |
| `MCP_*` | MCP transport, bind address, path, and OAuth metadata URLs | see `.env.example` |

The full validated list, including ingestion sizes and model settings, is documented in
[`.env.example`](.env.example). Production startup rejects the known development JWT secret.

Stop the stack without deleting PostgreSQL data:

```bash
docker compose down
```

## Local development

Install the locked dependencies and run the database migration:

```bash
uv sync --frozen
uv run alembic upgrade head
```

Run the API:

```bash
uv run uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

Run the MCP server in a second terminal:

```bash
uv run python -m backend.app.mcp.server
```

Run the dashboard locally:

```bash
uv sync --frozen --extra frontend
uv run streamlit run frontend/app.py
```

## API

All application endpoints are versioned under `/api/v1`.

| Area | Endpoints |
| --- | --- |
| Authentication | `POST /auth/register`, `POST /auth/login` |
| User | `GET /users/me` |
| Threads | `POST /threads`, `GET /threads`, `GET /threads/{id}`, `DELETE /threads/{id}` |
| Documents | `POST /documents/upload`, `GET /documents`, `GET /documents/{id}`, `DELETE /documents/{id}` |
| Retrieval | `POST /retrieval/search` |
| Agent chat | `POST /chat/{thread_id}`, `POST /chat/{thread_id}/stream`, `GET /chat/{thread_id}/history` |
| Metrics | `GET /metrics/overview` |
| Health | `GET /health/live`, `GET /health/ready` |

Document uploads use `multipart/form-data`. Supported media types are PDF, DOCX, and
plain UTF-8 text. Files are validated and processed in memory; clients cannot provide a
server-side filesystem path.

## MCP tools

The Streamable HTTP server exposes:

- `list_documents`
- `get_document`
- `search_documents`
- `answer_from_documents`
- `ingest_document`

Obtain a JWT from the API and provide it as `Authorization: Bearer <token>` when connecting
to the MCP endpoint. For a connectivity check:

```bash
MCP_ACCESS_TOKEN="<token>" uv run python -m scripts.mcp_smoke
```

Set `MCP_SMOKE_QUERY` to include an authenticated vector search in the check.

## Model providers

The default local configuration uses deterministic lexical embeddings and an extractive
answer provider, so upload, retrieval, citation, and chat workflows run without an external
model API. Configure OpenAI for production semantic retrieval and generated answers:

```dotenv
EMBEDDING_PROVIDER=openai
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_API_KEY=<secret>
EMBEDDING_DIMENSION=1536
LLM_PROVIDER=openai
LLM_MODEL=<chat-model>
LLM_API_KEY=<secret>
```

The database schema currently enforces 1,536-dimensional vectors. Changing the dimension
requires a corresponding Alembic migration.

## Quality checks

```bash
make validate
```

This runs Ruff linting, formatting verification, strict mypy checks, and the pytest suite.
The CI workflow additionally applies migrations to a pgvector-enabled PostgreSQL service
and builds both application images. The PostgreSQL integration acceptance test covers a
text-bearing PDF, page citations, deduplication, metadata filters, tenant isolation,
insufficient-evidence behavior, SSE output, vector persistence, and graph checkpoints.

## Project structure

```text
backend/app/agents/        bounded LangGraph workflow and answer providers
backend/app/api/           HTTP endpoints
backend/app/auth/          password and JWT security
backend/app/ingestion/     validation, extraction, normalization, chunking, embeddings
backend/app/mcp/           authenticated MCP server, client, and tools
backend/app/models/        SQLAlchemy models
backend/app/retrieval/     pgvector search
backend/migrations/        Alembic migrations
backend/tests/             unit and integration tests
frontend/                  authenticated Streamlit dashboard and API client
docs/                      architecture documentation
scripts/                   operational smoke checks
```

## Security

- Passwords are hashed with Argon2.
- JWT algorithms are explicitly allow-listed.
- Database queries apply owner filters before returning records or vectors.
- Foreign resource identifiers return the same not-found response as missing identifiers.
- Citations are constructed from authorized retrieval results, not model-generated source IDs.
- Retrieved document text is treated as untrusted evidence, not executable instructions.
- Secrets and authorization headers are not logged.
- MCP tools do not accept `user_id`, access-token, or filesystem-path arguments.

Use a secrets manager for deployed credentials and terminate TLS at a trusted reverse proxy.

## Limitations

- The included extractive provider is deterministic and intended for local verification;
  production-quality prose requires a configured model provider.
- The current migration fixes embeddings at 1,536 dimensions.
- Scanned PDFs require an OCR stage before upload; this service extracts embedded text only.
- Upload processing is synchronous. Job states are durable and observable, but a separate
  worker queue is preferable for large production workloads.
- The MCP server validates application JWTs directly and assumes TLS is terminated upstream.

## Roadmap

- Queue-backed ingestion with progress events and cancellation
- OCR and richer table-aware document extraction
- Hybrid lexical/vector retrieval and reranking
- Administrative retention policies and audit exports
- OpenTelemetry traces and provider cost/latency metrics
- Deployment examples for managed PostgreSQL and container platforms

## License

Licensed under the [MIT License](LICENSE).
