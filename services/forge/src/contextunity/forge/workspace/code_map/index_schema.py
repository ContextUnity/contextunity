from __future__ import annotations

SCHEMA_VERSION = "1"

SCHEMA = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE files (
    path TEXT PRIMARY KEY, digest TEXT NOT NULL, language TEXT NOT NULL,
    is_test INTEGER NOT NULL, generated INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL DEFAULT 0, ctime_ns INTEGER NOT NULL DEFAULT 0,
    size INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE file_extractions (
    path TEXT PRIMARY KEY,
    source_digest TEXT NOT NULL,
    language TEXT NOT NULL,
    extraction_version TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    tool_version TEXT NOT NULL,
    payload_format TEXT NOT NULL,
    payload_version TEXT NOT NULL,
    payload BLOB NOT NULL,
    payload_digest TEXT NOT NULL,
    payload_bytes INTEGER NOT NULL CHECK (payload_bytes >= 0),
    canonical_digest TEXT NOT NULL,
    canonical_bytes INTEGER NOT NULL CHECK (canonical_bytes >= 0)
);
CREATE TABLE nodes (
    node_id INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL, name TEXT NOT NULL, qualname TEXT NOT NULL,
    path TEXT NOT NULL, line INTEGER NOT NULL, end_line INTEGER NOT NULL,
    is_test INTEGER NOT NULL,
    language TEXT NOT NULL, generated INTEGER NOT NULL, details TEXT NOT NULL
);
CREATE TABLE edges (
    id INTEGER PRIMARY KEY,
    src_node_id INTEGER NOT NULL REFERENCES nodes(node_id),
    dst_node_id INTEGER NOT NULL REFERENCES nodes(node_id),
    kind TEXT NOT NULL, path TEXT NOT NULL, line INTEGER NOT NULL, evidence TEXT NOT NULL,
    confidence TEXT NOT NULL, occurrence_count INTEGER NOT NULL CHECK (occurrence_count > 0),
    UNIQUE(src_node_id, dst_node_id, kind)
);
CREATE TABLE errors (path TEXT NOT NULL, line INTEGER NOT NULL, message TEXT NOT NULL);
CREATE TABLE resolution_coverage (
    path TEXT NOT NULL, line INTEGER NOT NULL, expression TEXT NOT NULL,
    status TEXT NOT NULL, evidence TEXT NOT NULL,
    UNIQUE(path, line, expression)
);
CREATE VIRTUAL TABLE node_search USING fts5(
    search_text,
    content = '', detail = 'none', columnsize = 0,
    tokenize = 'unicode61 separators ''._-/'''
);
CREATE INDEX nodes_name ON nodes(name);
CREATE INDEX nodes_qualname ON nodes(qualname);
CREATE INDEX nodes_kind ON nodes(kind);
CREATE INDEX edges_kind ON edges(kind);
CREATE INDEX edges_src_node_id ON edges(src_node_id);
CREATE INDEX edges_dst_node_id ON edges(dst_node_id);
CREATE VIEW edge_relations AS
SELECT edges.id, src.id AS src, dst.id AS dst, edges.kind, edges.path,
       edges.line, edges.evidence, edges.confidence, edges.occurrence_count
FROM edges
JOIN nodes AS src ON src.node_id = edges.src_node_id
JOIN nodes AS dst ON dst.node_id = edges.dst_node_id;
"""
