# Session Handover — memgram

**Date:** 2026-05-20
**Status:** Project scaffolded, all 14 tests passing.

---

## What was built

`memgram` is a per-project, local-first AI agent memory layer exposed as an MCP server. Agents call MCP tools to store and retrieve memories; data lives in a SQLite file inside each project repo.

---

## Architecture decisions made

### Stack
| Layer | Choice | Reason |
|---|---|---|
| Storage | SQLite | Local-first, zero-infra, single file per project |
| Full-text search | FTS5 (built-in) | BM25 ranking, no extra dependency |
| Vector search | `sqlite-vec` (loaded via `sqlite_vec.load(conn)`) | Mature enough for per-project scale; exact KNN |
| Graph | SQLite edge tables + recursive CTEs | KuzuDB was archived Oct 2025; simulated graph sufficient at this scale |
| Retrieval | FTS5 + vector fused with RRF (k=60) | 91.4% accuracy on LongMemEval benchmark |
| Embeddings | `sentence-transformers` — `all-MiniLM-L6-v2`, dim=384, lazy-loaded | Fully offline, no API key, first-class Python support |
| MCP server language | Python | Official Anthropic MCP SDK, `sentence-transformers` has no Rust equivalent |

### Two-wing design
- **Wing 1 (data):** `.memgram/memory.db` lives inside each project repo — gitignored by default. No central registry, no project_id. The file path is the project identity.
- **Wing 2 (commands):** `memgram-mcp` binary installed once globally. Started per-project via `.claude/settings.json` with `--db .memgram/memory.db`.

### Versioning scheme
Append-only, SCD Type 2 pattern:
- `memory_id` (UUID) is the stable logical identity across all versions.
- `version` (integer) increments on each update.
- `superseded_at` (unix ms) is `NULL` on the current version; stamped on update or invalidation.
- Deletes never happen — full history is always queryable.
- Same pattern applies to `memory_edges`.

### KuzuDB was rejected
KuzuDB was the original graph DB candidate but was archived in October 2025 (acquired by Apple). LadybugDB (community fork) and DuckPGQ are too immature. Graph is simulated in SQLite with `WITH RECURSIVE` CTEs instead.

---

## Project structure

```
src/memgram/
├── db/
│   ├── connection.py          # opens DB, loads sqlite-vec, runs migrations
│   └── migrations/
│       └── 001_initial.sql    # full schema
├── core/
│   ├── store.py               # store / update / invalidate / history
│   ├── search.py              # hybrid FTS5 + vec + RRF retrieval
│   └── graph.py               # add_edge / invalidate_edge / get_related / stats
├── embeddings/
│   └── local.py               # sentence-transformers wrapper, lazy model load
└── mcp/
    └── server.py              # 7 MCP tools, stdio transport, argparse --db flag
tests/
├── test_store.py
├── test_search.py
└── test_graph.py
pyproject.toml                 # entry point: memgram-mcp = memgram.mcp.server:main
.gitignore                     # .memgram/ excluded
```

---

## MCP tools exposed

| Tool | Description |
|---|---|
| `store_memory` | Write a new memory, embed it, index in FTS5 + vec0 |
| `retrieve_memories` | Hybrid search: BM25 + cosine similarity, fused via RRF |
| `get_related` | Graph traversal up to N hops, filtered by min edge weight |
| `add_edge` | Create weighted edge between two memories (semantic/temporal/causal) |
| `invalidate_memory` | Supersede current version without deletion |
| `diff_memory` | Return full version history of a logical memory |
| `analyze_graph` | Stats: total memories, edges, orphans, most-connected nodes |

---

## Known issues / next steps

- **`sqlite_vec` import:** Pyright reports an unresolved import on `connection.py:7` — this is a false positive. The package resolves correctly at runtime. Fix: add a `pyrightconfig.json` with `venvPath` pointing at `.venv`.
- **`memories_vec` on update:** `update_memory` uses `UPDATE ... SET embedding = ?` which assumes the `memory_id` already exists in `memories_vec`. This holds as long as `store_memory` always ran first, but could silently no-op if called on an invalidated memory. Consider adding a guard or upsert.
- **FTS5 content table sync:** The FTS5 virtual table uses `content='memories'` with triggers. If rows are bulk-inserted outside the ORM (e.g., direct SQL in tests or migrations), the triggers still fire correctly. But `memories_fts` rebuild would be needed after any migration that alters existing rows.
- **No auto-edge creation:** Currently agents must call `add_edge` explicitly. A natural next step is auto-linking on `store_memory` — compute cosine similarity against recent memories and create edges above a threshold (e.g., 0.75).
- **MCP server not yet tested end-to-end** with a live Claude Code session. The stdio transport and tool schema have not been validated against the MCP protocol layer.
- **No `update_memory` MCP tool exposed** — the tool exists in `core/store.py` but was not wired into the MCP server. Add it if agents need to correct existing memories rather than invalidate + re-store.

---

## How to run

```bash
# install
python -m venv .venv
.venv/bin/pip install -e .

# run tests
.venv/bin/pip install pytest
.venv/bin/pytest tests/ -v

# wire to a project (add to .claude/settings.json in any repo)
{
  "mcpServers": {
    "memgram": {
      "command": "memgram-mcp",
      "args": ["--db", ".memgram/memory.db"]
    }
  }
}
```
