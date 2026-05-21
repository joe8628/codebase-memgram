from pathlib import Path

import pytest

from memgram.db import open_db
from memgram.core.store import store_memory
from memgram.core.search import hybrid_search


@pytest.fixture
def conn(tmp_path: Path):
    db = open_db(tmp_path / ".memgram" / "memory.db")
    yield db
    db.close()


def test_hybrid_search_returns_results(conn):
    store_memory(conn, "the project uses Python and SQLite")
    store_memory(conn, "the agent stores episodic memories after each turn")
    store_memory(conn, "graph edges connect semantically related memories")

    results = hybrid_search(conn, "Python database", limit=5)
    assert len(results) > 0
    assert "rrf_score" in results[0]


def test_hybrid_search_empty_db(conn):
    results = hybrid_search(conn, "anything")
    assert results == []


def test_invalidated_memories_excluded(conn):
    from memgram.core.store import invalidate_memory
    mid = store_memory(conn, "this will be invalidated")
    invalidate_memory(conn, mid)

    results = hybrid_search(conn, "invalidated")
    memory_ids = [r["memory_id"] for r in results]
    assert mid not in memory_ids
