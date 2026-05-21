# memgram

Per-project AI agent memory layer exposed as an MCP server. Agents store and retrieve memories via MCP tools; data lives in a SQLite file inside each project repo — no central registry, no cloud, no API keys.

## Architecture

```
src/memgram/
├── db/
│   ├── connection.py          # opens DB, loads sqlite-vec, runs migrations
│   └── migrations/
│       └── 001_initial.sql    # full schema
├── core/
│   ├── store.py               # store / update / invalidate / history
│   ├── search.py              # hybrid FTS5 + vector + RRF retrieval
│   └── graph.py               # add_edge / invalidate_edge / get_related / stats
├── embeddings/
│   └── local.py               # sentence-transformers wrapper, lazy model load
└── mcp/
    └── server.py              # 9 MCP tools, stdio transport, --db flag
```

### Two-wing design

**Wing 1 — data:** `.memgram/memory.db` lives inside each project repo and is gitignored by default. The file path is the project identity — no project IDs, no registration step.

**Wing 2 — commands:** the `memgram-mcp` binary is installed once globally and started per-project via `.claude/settings.json` with `--db .memgram/memory.db`.

### Storage stack

| Layer | Technology | Reason |
|---|---|---|
| Storage | SQLite | Local-first, zero infrastructure, single file per project |
| Full-text search | FTS5 (built-in) | BM25 ranking, no extra dependency |
| Vector search | `sqlite-vec` | Exact KNN, mature enough at per-project scale |
| Graph | SQLite edge tables + recursive CTEs | No external graph DB required |
| Retrieval | FTS5 + vector fused with RRF (k=60) | Hybrid search with ~91% accuracy on LongMemEval |
| Embeddings | `all-MiniLM-L6-v2` via `sentence-transformers` | Fully offline, dim=384, lazy-loaded on first use |

### Versioning (SCD Type 2)

Memories and edges are append-only — nothing is ever deleted.

- `memory_id` (UUID) is the stable logical identity across all versions.
- `version` increments on each update.
- `superseded_at` is `NULL` on the current version and stamped when a new version is written or the memory is invalidated.
- Full history is always queryable via `diff_memory`.

## MCP tools

| Tool | Description |
|---|---|
| `store_memory` | Write a new memory, embed it, index in FTS5 + vector store |
| `retrieve_memories` | Hybrid BM25 + cosine search, fused via RRF |
| `update_memory` | Supersede the current version with new content |
| `invalidate_memory` | Mark a memory as no longer current (history preserved) |
| `diff_memory` | Return the full version history of a memory |
| `add_edge` | Create a weighted edge between two memories |
| `invalidate_edge` | Remove an active edge (history preserved) |
| `get_related` | Graph traversal up to N hops, filtered by min edge weight |
| `analyze_graph` | Stats: total memories, edges, orphans, most-connected nodes |

## Installation

### Prerequisites

- Python 3.11+

### Install

```bash
git clone https://github.com/your-org/memgram
cd memgram
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

The `memgram-mcp` binary is now available in your virtual environment.

For a global install so the binary is available across all projects:

```bash
pip install --user .
# or with pipx
pipx install .
```

## Wiring to a project

Add the following to `.claude/settings.json` in any project repo:

```json
{
  "mcpServers": {
    "memgram": {
      "command": "memgram-mcp",
      "args": ["--db", ".memgram/memory.db"]
    }
  }
}
```

The database file is created automatically on first use. Add `.memgram/` to your `.gitignore` to keep memories local:

```
.memgram/
```

## Running tests

```bash
source .venv/bin/activate
pip install pytest
pytest tests/ -v
```

## Usage examples

Once wired to a Claude Code session, agents can call the MCP tools directly. Examples using the Python API (for scripts or tests):

```python
from memgram import open_db, store_memory, hybrid_search, add_edge, get_related
from pathlib import Path

conn = open_db(Path(".memgram/memory.db"))

# Store memories
a = store_memory(conn, "the project uses Python and SQLite", tags=["stack"])
b = store_memory(conn, "all queries go through a connection pool", tags=["db"])

# Link them
add_edge(conn, a, b, weight=0.85, edge_type="semantic")

# Hybrid search
results = hybrid_search(conn, "database connection", limit=5)
for r in results:
    print(r["content"], r["rrf_score"])

# Graph traversal
related = get_related(conn, a, depth=2, min_weight=0.5)
```
