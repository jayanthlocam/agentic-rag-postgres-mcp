# Operational checks

Run the API smoke check against a live backend:

```bash
uv run python -m scripts.api_smoke
```

Override `BACKEND_URL` when the API is not available at `http://localhost:8000`.

Run the authenticated MCP connectivity check:

```bash
MCP_ACCESS_TOKEN="<token>" uv run python -m scripts.mcp_smoke
```

Optional variables:

- `MCP_SERVER_URL`: defaults to `http://localhost:8001/mcp`
- `MCP_SMOKE_QUERY`: executes `search_documents` when set

The scripts never print passwords, access tokens, or authorization headers.
