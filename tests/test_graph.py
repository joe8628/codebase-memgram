from pathlib import Path

import pytest

from memgram.db import open_db
from memgram.core.store import store_memory
from memgram.core.graph import add_edge, get_graph_stats, get_related, invalidate_edge


@pytest.fixture
def conn(tmp_path: Path):
    db = open_db(tmp_path / ".memgram" / "memory.db")
    yield db
    db.close()


def test_add_edge_and_get_related(conn):
    a = store_memory(conn, "memory A")
    b = store_memory(conn, "memory B")
    add_edge(conn, a, b, weight=0.9, edge_type="semantic")

    related = get_related(conn, a, depth=1)
    assert any(r["memory_id"] == b for r in related)


def test_get_related_respects_min_weight(conn):
    a = store_memory(conn, "memory A")
    b = store_memory(conn, "memory B")
    add_edge(conn, a, b, weight=0.2)

    related = get_related(conn, a, depth=1, min_weight=0.5)
    assert not any(r["memory_id"] == b for r in related)


def test_get_related_multi_hop(conn):
    a = store_memory(conn, "memory A")
    b = store_memory(conn, "memory B")
    c = store_memory(conn, "memory C")
    add_edge(conn, a, b, weight=0.9)
    add_edge(conn, b, c, weight=0.8)

    related = get_related(conn, a, depth=2)
    ids = [r["memory_id"] for r in related]
    assert b in ids
    assert c in ids


def test_invalidate_edge_removes_from_traversal(conn):
    a = store_memory(conn, "memory A")
    b = store_memory(conn, "memory B")
    add_edge(conn, a, b, weight=0.9)
    invalidate_edge(conn, a, b)

    related = get_related(conn, a, depth=1)
    assert not any(r["memory_id"] == b for r in related)


def test_add_edge_twice_same_pair_supersedes(conn):
    a = store_memory(conn, "memory A")
    b = store_memory(conn, "memory B")
    add_edge(conn, a, b, weight=0.9, edge_type="semantic")
    add_edge(conn, a, b, weight=0.5, edge_type="semantic")  # would fail with table-level UNIQUE

    related = get_related(conn, a, depth=1)
    weights = [r["edge_weight"] for r in related if r["memory_id"] == b]
    assert weights == [0.5]


def test_graph_stats(conn):
    a = store_memory(conn, "memory A")
    b = store_memory(conn, "memory B")
    add_edge(conn, a, b, weight=0.7)

    stats = get_graph_stats(conn)
    assert stats["total_memories"] == 2
    assert stats["total_edges"] == 1
    assert stats["orphaned_memories"] == 0
