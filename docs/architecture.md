# Architecture

## Service boundaries

The system runs as three Docker services:

| Service | Responsibility |
| --- | --- |
| `backend` | FastAPI authentication, threads, uploads, document metadata, and retrieval |
| `mcp` | Bearer-authenticated Streamable HTTP tools backed by the same domain services |
| `postgres` | Application records, JSONB metadata, and pgvector embeddings |

The API and MCP processes are stateless. Persistent state is stored in PostgreSQL and
managed through Alembic migrations.

## Ingestion flow

```text
authenticated upload
  → extension, MIME, signature, and size validation
  → PDF, DOCX, or UTF-8 text extraction
  → Unicode NFKC and whitespace normalization
  → owner-scoped document hash lookup
  → page-aware chunking and chunk deduplication
  → batched embedding generation
  → transactional document, job, chunk, and vector writes
```

Duplicate hashes are evaluated within an owner boundary. Uploading content that another
user already stored does not reveal that user's document identifier or metadata.

## Retrieval flow

The query is embedded with the configured provider. PostgreSQL applies owner and optional
thread/metadata filters before ordering chunks by cosine distance. The query is bounded by
the configured result count, similarity threshold, excerpt length, and total context size.

The HNSW index uses `vector_cosine_ops`; vectors are not loaded into application memory for
ranking.

## Authentication and authorization

The HTTP API issues short-lived JWT access tokens after password authentication. MCP uses
the same tokens through the SDK token-verifier interface. Each MCP call also verifies that
the subject still maps to an active database user.

Ownership is enforced inside repository and retrieval queries. Neither API payloads nor MCP
tool schemas accept an owner identifier.

## Data model

- `users`: authenticated accounts
- `conversation_threads`: owner-scoped conversation containers
- `messages`: role-based thread history
- `documents`: upload metadata and normalized content hashes
- `document_chunks`: source text, hashes, metadata, and embeddings
- `ingestion_jobs`: observable ingestion outcomes

Foreign keys use cascading deletion so removing a user, thread, or document removes its
dependent private records.
