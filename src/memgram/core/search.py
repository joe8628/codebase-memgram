import json
import sqlite3
from typing import Any

from ..embeddings.local import embed

# RRF smoothing constant — standard value from the original paper
_RRF_K = 60


def _fts_search(conn: sqlite3.Connection, query: str, limit: int) -> list[tuple[str, float]]:
    """BM25 keyword search via FTS5. Returns [(memory_id, rank)] sorted best-first."""
    rows = conn.execute(
        """
        SELECT m.memory_id, fts.rank AS bm25_rank
        FROM memories_fts fts
        JOIN memories m ON m.id = fts.rowid
        WHERE memories_fts MATCH ? AND m.superseded_at IS NULL
        ORDER BY fts.rank
        LIMIT ?
        """,
        (query, limit),
    ).fetchall()
    # FTS5 rank is negative — lower (more negative) = better match
    return [(r["memory_id"], r["bm25_rank"]) for r in rows]


def _vec_search(
    conn: sqlite3.Connection, embedding: list[float], limit: int
) -> list[tuple[str, float]]:
    """KNN cosine search via sqlite-vec. Returns [(memory_id, distance)] sorted best-first."""
    rows = conn.execute(
        """
        SELECT memory_id, distance
        FROM memories_vec
        WHERE embedding MATCH ?
        ORDER BY distance
        LIMIT ?
        """,
        (json.dumps(embedding), limit),
    ).fetchall()
    return [(r["memory_id"], r["distance"]) for r in rows]


def _rrf(
    *ranked_lists: list[tuple[str, float]],
    k: int = _RRF_K,
) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion across any number of ranked lists.

    Returns [(memory_id, rrf_score)] sorted by score descending.
    """
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, (memory_id, _) in enumerate(ranked, start=1):
            scores[memory_id] = scores.get(memory_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)


def hybrid_search(
    conn: sqlite3.Connection,
    query: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Hybrid retrieval: FTS5 BM25 + cosine similarity fused via RRF.

    Returns up to `limit` current memories sorted by relevance.
    """
    embedding = embed(query)
    candidate_limit = limit * 3  # over-fetch before fusion

    fts_results = _fts_search(conn, query, candidate_limit)
    vec_results = _vec_search(conn, embedding, candidate_limit)

    fused = _rrf(fts_results, vec_results)[:limit]
    if not fused:
        return []

    memory_ids = [mid for mid, _ in fused]
    score_map = {mid: score for mid, score in fused}

    placeholders = ",".join("?" * len(memory_ids))
    rows = conn.execute(
        f"SELECT * FROM memories_current WHERE memory_id IN ({placeholders})",
        memory_ids,
    ).fetchall()

    results = [dict(r) | {"rrf_score": score_map[r["memory_id"]]} for r in rows]
    results.sort(key=lambda r: r["rrf_score"], reverse=True)
    return results
