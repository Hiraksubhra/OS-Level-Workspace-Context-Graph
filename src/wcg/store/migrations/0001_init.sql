-- Initial schema for Workspace Context Graph.

CREATE TABLE IF NOT EXISTS workspaces (
    name TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_name TEXT NOT NULL REFERENCES workspaces(name) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    schema_version INTEGER NOT NULL DEFAULT 1,
    payload_json TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    UNIQUE(workspace_name, version)
);

CREATE INDEX IF NOT EXISTS idx_snapshots_workspace_version
    ON snapshots (workspace_name, version DESC);

CREATE TABLE IF NOT EXISTS nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    node_key TEXT NOT NULL,
    node_type TEXT NOT NULL,
    label TEXT NOT NULL,
    attrs_json TEXT NOT NULL,
    UNIQUE(snapshot_id, node_key)
);

CREATE INDEX IF NOT EXISTS idx_nodes_snapshot
    ON nodes (snapshot_id);

CREATE TABLE IF NOT EXISTS edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    src_key TEXT NOT NULL,
    dst_key TEXT NOT NULL,
    edge_type TEXT NOT NULL,
    attrs_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_edges_snapshot
    ON edges (snapshot_id);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    workspace_name TEXT,
    operation TEXT NOT NULL,
    status TEXT NOT NULL,
    latency_ms REAL NOT NULL,
    stages_json TEXT NOT NULL DEFAULT '{}',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    detail_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_events_workspace_ts
    ON events (workspace_name, ts DESC);
