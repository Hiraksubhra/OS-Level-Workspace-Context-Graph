-- Persist optional per-workspace capture scope filters.

ALTER TABLE workspaces ADD COLUMN scope_json TEXT NOT NULL DEFAULT '{}';
