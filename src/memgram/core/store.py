import json
import sqlite3
import time
import uuid
from typing import Any

from ..embeddings.local import embed


def _now_ms() -> int:
    return int(time.time() * 1000)


def store_memory(
    conn: sqlite3.Connection,
    content: str,
    memory_type: str = "episodic",
    tags: list[str] | None = None,
) -> str:
    """Write a new memory. Returns the stable memory_id."""
    memory_id = str(uuid.uuid4())
    tags_json = json.dumps(tags or [])
    embedding = embed(content)

    with conn:
        conn.execute(
            """
            INSERT INTO memories (memory_id, version, content, memory_type, tags, created_at)
            VALUES (?, 1, ?, ?, ?, ?)
            """,
            (memory_id, content, memory_type, tags_json, _now_ms()),
        )
        conn.execute(
            "INSERT INTO memories_vec (memory_id, embedding) VALUES (?, ?)",
            (memory_id, json.dumps(embedding)),
        )

    return memory_id


def update_memory(
    conn: sqlite3.Connection,
    memory_id: str,
    content: str,
    memory_type: str | None = None,
    tags: list[str] | None = None,
) -> None:
    """Supersede the current version and write a new one."""
    current = get_memory(conn, memory_id)
    if current is None:
        raise ValueError(f"No current memory found for memory_id={memory_id!r}")

    now = _now_ms()
    new_version = current["version"] + 1
    new_type = memory_type if memory_type is not None else current["memory_type"]
    new_tags = json.dumps(tags) if tags is not None else current["tags"]
    embedding = embed(content)

    with conn:
        conn.execute(
            "UPDATE memories SET superseded_at = ? WHERE memory_id = ? AND superseded_at IS NULL",
            (now, memory_id),
        )
        conn.execute(
            """
            INSERT INTO memories (memory_id, version, content, memory_type, tags, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (memory_id, new_version, content, new_type, new_tags, now),
        )
        conn.execute(
            "UPDATE memories_vec SET embedding = ? WHERE memory_id = ?",
            (json.dumps(embedding), memory_id),
        )


def invalidate_memory(conn: sqlite3.Connection, memory_id: str) -> None:
    """Mark the current version as superseded without creating a new version."""
    with conn:
        conn.execute(
            "UPDATE memories SET superseded_at = ? WHERE memory_id = ? AND superseded_at IS NULL",
            (_now_ms(), memory_id),
        )
        conn.execute("DELETE FROM memories_vec WHERE memory_id = ?", (memory_id,))


def get_memory(conn: sqlite3.Connection, memory_id: str) -> dict[str, Any] | None:
    """Return the current (live) version of a memory, or None if not found/invalidated."""
    row = conn.execute(
        "SELECT * FROM memories_current WHERE memory_id = ?",
        (memory_id,),
    ).fetchone()
    return dict(row) if row else None


def get_memory_history(conn: sqlite3.Connection, memory_id: str) -> list[dict[str, Any]]:
    """Return all versions of a memory, oldest first."""
    rows = conn.execute(
        "SELECT * FROM memories WHERE memory_id = ? ORDER BY version ASC",
        (memory_id,),
    ).fetchall()
    return [dict(r) for r in rows]
