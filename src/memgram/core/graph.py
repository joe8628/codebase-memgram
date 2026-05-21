import sqlite3
import time
from typing import Any


def _now_ms() -> int:
    return int(time.time() * 1000)


def add_edge(
    conn: sqlite3.Connection,
    source_id: str,
    target_id: str,
    weight: float,
    edge_type: str = "semantic",
) -> None:
    """Insert or replace an active edge between two memories."""
    now = _now_ms()
    with conn:
        # Supersede any existing active edge for this pair+type
        conn.execute(
            """
            UPDATE memory_edges SET superseded_at = ?
            WHERE source_id = ? AND target_id = ? AND edge_type = ? AND superseded_at IS NULL
            """,
            (now, source_id, target_id, edge_type),
        )
        conn.execute(
            """
            INSERT INTO memory_edges (source_id, target_id, weight, edge_type, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (source_id, target_id, weight, edge_type, now),
        )


def invalidate_edge(
    conn: sqlite3.Connection,
    source_id: str,
    target_id: str,
    edge_type: str = "semantic",
) -> None:
    with conn:
        conn.execute(
            """
            UPDATE memory_edges SET superseded_at = ?
            WHERE source_id = ? AND target_id = ? AND edge_type = ? AND superseded_at IS NULL
            """,
            (_now_ms(), source_id, target_id, edge_type),
        )


def get_related(
    conn: sqlite3.Connection,
    memory_id: str,
    depth: int = 2,
    min_weight: float = 0.0,
) -> list[dict[str, Any]]:
    """Return memories connected within `depth` hops, filtered by min_weight.

    Uses a recursive CTE — no graph DB required.
    """
    rows = conn.execute(
        """
        WITH RECURSIVE connected(id, depth, via_edge_type, edge_weight) AS (
            SELECT target_id, 1, edge_type, weight
            FROM memory_edges_active
            WHERE source_id = ? AND weight >= ?

            UNION ALL

            SELECT e.target_id, c.depth + 1, e.edge_type, e.weight
            FROM memory_edges_active e
            JOIN connected c ON e.source_id = c.id
            WHERE c.depth < ? AND e.weight >= ? AND e.target_id != ?
        )
        SELECT DISTINCT m.*, c.depth, c.via_edge_type, c.edge_weight
        FROM connected c
        JOIN memories_current m ON m.memory_id = c.id
        ORDER BY c.depth ASC, c.edge_weight DESC
        """,
        (memory_id, min_weight, depth, min_weight, memory_id),
    ).fetchall()
    return [dict(r) for r in rows]


def get_graph_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return summary statistics about the current memory graph."""
    total_memories = conn.execute(
        "SELECT COUNT(*) FROM memories_current"
    ).fetchone()[0]

    total_edges = conn.execute(
        "SELECT COUNT(*) FROM memory_edges_active"
    ).fetchone()[0]

    orphaned = conn.execute(
        """
        SELECT COUNT(*) FROM memories_current m
        WHERE NOT EXISTS (
            SELECT 1 FROM memory_edges_active e
            WHERE e.source_id = m.memory_id OR e.target_id = m.memory_id
        )
        """
    ).fetchone()[0]

    edge_types = conn.execute(
        "SELECT edge_type, COUNT(*) as count FROM memory_edges_active GROUP BY edge_type"
    ).fetchall()

    most_connected = conn.execute(
        """
        SELECT memory_id, COUNT(*) as degree
        FROM (
            SELECT source_id AS memory_id FROM memory_edges_active
            UNION ALL
            SELECT target_id FROM memory_edges_active
        )
        GROUP BY memory_id
        ORDER BY degree DESC
        LIMIT 5
        """
    ).fetchall()

    return {
        "total_memories": total_memories,
        "total_edges": total_edges,
        "orphaned_memories": orphaned,
        "edge_types": {r["edge_type"]: r["count"] for r in edge_types},
        "most_connected": [dict(r) for r in most_connected],
    }
