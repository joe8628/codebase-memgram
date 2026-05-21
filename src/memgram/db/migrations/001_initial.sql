-- Migration 001: initial schema

CREATE TABLE IF NOT EXISTS memories (
    id            INTEGER PRIMARY KEY,
    memory_id     TEXT    NOT NULL,
    version       INTEGER NOT NULL,
    content       TEXT    NOT NULL,
    memory_type   TEXT    NOT NULL DEFAULT 'episodic',  -- episodic | semantic | procedural
    tags          TEXT    NOT NULL DEFAULT '[]',         -- JSON array
    created_at    INTEGER NOT NULL,                      -- unix ms
    superseded_at INTEGER,                               -- NULL = current version
    UNIQUE (memory_id, version)
);

CREATE INDEX IF NOT EXISTS idx_memories_memory_id ON memories (memory_id);
CREATE INDEX IF NOT EXISTS idx_memories_current   ON memories (memory_id) WHERE superseded_at IS NULL;

CREATE VIEW IF NOT EXISTS memories_current AS
    SELECT * FROM memories WHERE superseded_at IS NULL;

-- FTS5 index over content and tags of all memory rows.
-- Kept in sync via triggers below.
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    content,
    tags,
    content='memories',
    content_rowid='id'
);

-- sqlite-vec vector index keyed by memory_id (logical identity).
-- Only the current version's embedding is kept here.
CREATE VIRTUAL TABLE IF NOT EXISTS memories_vec USING vec0(
    memory_id TEXT PRIMARY KEY,
    embedding FLOAT[384]    -- all-MiniLM-L6-v2 output dimension
);

CREATE TABLE IF NOT EXISTS memory_edges (
    id            INTEGER PRIMARY KEY,
    source_id     TEXT    NOT NULL,    -- references memories.memory_id
    target_id     TEXT    NOT NULL,    -- references memories.memory_id
    weight        REAL    NOT NULL,    -- 0.0–1.0
    edge_type     TEXT    NOT NULL,    -- semantic | temporal | causal
    created_at    INTEGER NOT NULL,
    superseded_at INTEGER             -- NULL = active edge
);

CREATE INDEX IF NOT EXISTS idx_edges_source ON memory_edges (source_id) WHERE superseded_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_edges_target ON memory_edges (target_id) WHERE superseded_at IS NULL;
-- Partial unique index: only one active edge per (source, target, type) at a time.
-- Table-level UNIQUE would block the SCD Type 2 supersede+insert pattern.
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_edge
    ON memory_edges (source_id, target_id, edge_type)
    WHERE superseded_at IS NULL;

CREATE VIEW IF NOT EXISTS memory_edges_active AS
    SELECT * FROM memory_edges WHERE superseded_at IS NULL;

-- FTS5 sync triggers
CREATE TRIGGER IF NOT EXISTS memories_fts_insert AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts (rowid, content, tags) VALUES (new.id, new.content, new.tags);
END;

CREATE TRIGGER IF NOT EXISTS memories_fts_delete AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts (memories_fts, rowid, content, tags)
        VALUES ('delete', old.id, old.content, old.tags);
END;

CREATE TRIGGER IF NOT EXISTS memories_fts_update AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts (memories_fts, rowid, content, tags)
        VALUES ('delete', old.id, old.content, old.tags);
    INSERT INTO memories_fts (rowid, content, tags) VALUES (new.id, new.content, new.tags);
END;
