import json
from pathlib import Path

import pytest

from memgram.db import open_db
from memgram.core.store import (
    get_memory,
    get_memory_history,
    invalidate_memory,
    store_memory,
    update_memory,
)


@pytest.fixture
def conn(tmp_path: Path):
    db = open_db(tmp_path / ".memgram" / "memory.db")
    yield db
    db.close()


def test_store_returns_memory_id(conn):
    mid = store_memory(conn, "first memory")
    assert isinstance(mid, str) and len(mid) == 36  # UUID


def test_get_memory_returns_current(conn):
    mid = store_memory(conn, "hello world", tags=["test"])
    mem = get_memory(conn, mid)
    assert mem is not None
    assert mem["content"] == "hello world"
    assert mem["version"] == 1
    assert json.loads(mem["tags"]) == ["test"]


def test_update_increments_version(conn):
    mid = store_memory(conn, "original")
    update_memory(conn, mid, "updated")
    mem = get_memory(conn, mid)
    assert mem["content"] == "updated"
    assert mem["version"] == 2


def test_update_supersedes_old_version(conn):
    mid = store_memory(conn, "original")
    update_memory(conn, mid, "updated")
    history = get_memory_history(conn, mid)
    assert len(history) == 2
    assert history[0]["superseded_at"] is not None
    assert history[1]["superseded_at"] is None


def test_invalidate_removes_from_current(conn):
    mid = store_memory(conn, "to be invalidated")
    invalidate_memory(conn, mid)
    assert get_memory(conn, mid) is None


def test_history_preserved_after_invalidation(conn):
    mid = store_memory(conn, "ephemeral")
    invalidate_memory(conn, mid)
    history = get_memory_history(conn, mid)
    assert len(history) == 1
    assert history[0]["superseded_at"] is not None
