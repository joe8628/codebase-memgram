"""MCP server — Wing 2 of memgram.

Start with:
    memgram-mcp --db /path/to/project/.memgram/memory.db
"""

import argparse
import json
from pathlib import Path

import mcp.types as types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from ..core.graph import add_edge, get_graph_stats, get_related, invalidate_edge
from ..core.search import hybrid_search
from ..core.store import get_memory_history, invalidate_memory, store_memory, update_memory
from ..db import open_db

app = Server("memgram")
_conn = None


def _get_conn():
    if _conn is None:
        raise RuntimeError("Database not initialized. Pass --db to the server.")
    return _conn


# ── Tool definitions ──────────────────────────────────────────────────────────

@app.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="store_memory",
            description="Save a new memory to the project store.",
            inputSchema={
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "Memory content to store"},
                    "memory_type": {
                        "type": "string",
                        "enum": ["episodic", "semantic", "procedural"],
                        "default": "episodic",
                    },
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "default": [],
                    },
                },
                "required": ["content"],
            },
        ),
        types.Tool(
            name="retrieve_memories",
            description="Hybrid semantic + keyword search over stored memories.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer", "default": 10, "minimum": 1, "maximum": 50},
                },
                "required": ["query"],
            },
        ),
        types.Tool(
            name="get_related",
            description="Traverse the memory graph and return connected memories.",
            inputSchema={
                "type": "object",
                "properties": {
                    "memory_id": {"type": "string"},
                    "depth": {"type": "integer", "default": 2, "minimum": 1, "maximum": 5},
                    "min_weight": {"type": "number", "default": 0.0, "minimum": 0.0, "maximum": 1.0},
                },
                "required": ["memory_id"],
            },
        ),
        types.Tool(
            name="add_edge",
            description="Create a weighted edge between two memories in the graph.",
            inputSchema={
                "type": "object",
                "properties": {
                    "source_id": {"type": "string"},
                    "target_id": {"type": "string"},
                    "weight": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                    "edge_type": {
                        "type": "string",
                        "enum": ["semantic", "temporal", "causal"],
                        "default": "semantic",
                    },
                },
                "required": ["source_id", "target_id", "weight"],
            },
        ),
        types.Tool(
            name="invalidate_memory",
            description="Mark a memory as no longer current. History is preserved.",
            inputSchema={
                "type": "object",
                "properties": {
                    "memory_id": {"type": "string"},
                },
                "required": ["memory_id"],
            },
        ),
        types.Tool(
            name="diff_memory",
            description="Return the full version history of a memory.",
            inputSchema={
                "type": "object",
                "properties": {
                    "memory_id": {"type": "string"},
                },
                "required": ["memory_id"],
            },
        ),
        types.Tool(
            name="update_memory",
            description="Update the content of an existing memory, superseding the current version.",
            inputSchema={
                "type": "object",
                "properties": {
                    "memory_id": {"type": "string"},
                    "content": {"type": "string", "description": "New memory content"},
                    "memory_type": {
                        "type": "string",
                        "enum": ["episodic", "semantic", "procedural"],
                    },
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": ["memory_id", "content"],
            },
        ),
        types.Tool(
            name="invalidate_edge",
            description="Remove an active edge between two memories. History is preserved.",
            inputSchema={
                "type": "object",
                "properties": {
                    "source_id": {"type": "string"},
                    "target_id": {"type": "string"},
                    "edge_type": {
                        "type": "string",
                        "enum": ["semantic", "temporal", "causal"],
                        "default": "semantic",
                    },
                },
                "required": ["source_id", "target_id"],
            },
        ),
        types.Tool(
            name="analyze_graph",
            description="Return graph statistics: total memories, edges, orphans, most connected nodes.",
            inputSchema={
                "type": "object",
                "properties": {},
            },
        ),
    ]


# ── Tool handlers ─────────────────────────────────────────────────────────────

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    conn = _get_conn()

    if name == "store_memory":
        memory_id = store_memory(
            conn,
            content=arguments["content"],
            memory_type=arguments.get("memory_type", "episodic"),
            tags=arguments.get("tags", []),
        )
        return [types.TextContent(type="text", text=json.dumps({"memory_id": memory_id}))]

    if name == "retrieve_memories":
        results = hybrid_search(conn, query=arguments["query"], limit=arguments.get("limit", 10))
        return [types.TextContent(type="text", text=json.dumps(results))]

    if name == "get_related":
        results = get_related(
            conn,
            memory_id=arguments["memory_id"],
            depth=arguments.get("depth", 2),
            min_weight=arguments.get("min_weight", 0.0),
        )
        return [types.TextContent(type="text", text=json.dumps(results))]

    if name == "add_edge":
        add_edge(
            conn,
            source_id=arguments["source_id"],
            target_id=arguments["target_id"],
            weight=arguments["weight"],
            edge_type=arguments.get("edge_type", "semantic"),
        )
        return [types.TextContent(type="text", text=json.dumps({"ok": True}))]

    if name == "update_memory":
        update_memory(
            conn,
            memory_id=arguments["memory_id"],
            content=arguments["content"],
            memory_type=arguments.get("memory_type"),
            tags=arguments.get("tags"),
        )
        return [types.TextContent(type="text", text=json.dumps({"ok": True}))]

    if name == "invalidate_memory":
        invalidate_memory(conn, memory_id=arguments["memory_id"])
        return [types.TextContent(type="text", text=json.dumps({"ok": True}))]

    if name == "invalidate_edge":
        invalidate_edge(
            conn,
            source_id=arguments["source_id"],
            target_id=arguments["target_id"],
            edge_type=arguments.get("edge_type", "semantic"),
        )
        return [types.TextContent(type="text", text=json.dumps({"ok": True}))]

    if name == "diff_memory":
        history = get_memory_history(conn, memory_id=arguments["memory_id"])
        return [types.TextContent(type="text", text=json.dumps(history))]

    if name == "analyze_graph":
        stats = get_graph_stats(conn)
        return [types.TextContent(type="text", text=json.dumps(stats))]

    raise ValueError(f"Unknown tool: {name!r}")


# ── Entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    global _conn

    parser = argparse.ArgumentParser(description="memgram MCP server")
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(".memgram/memory.db"),
        help="Path to the project SQLite database (default: .memgram/memory.db)",
    )
    args = parser.parse_args()

    _conn = open_db(args.db)

    async def _serve() -> None:
        async with stdio_server() as (read_stream, write_stream):
            await app.run(read_stream, write_stream, app.create_initialization_options())

    import asyncio
    asyncio.run(_serve())


if __name__ == "__main__":
    main()
