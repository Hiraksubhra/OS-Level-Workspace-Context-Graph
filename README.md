# OS-Level Workspace Context Graph (`wcg`)

`wcg` snapshots, hibernates, and restores Linux developer workspaces—capturing active shell working directories, Git branch and dirty state, Docker Compose containers, editor open files, and browser tabs into a versioned SQLite context graph.

## Requirements

- Ubuntu 24.04 LTS (recommended on Xorg for desktop window restoration)
- Python 3.12 (`>=3.12,<3.13`)
- Docker Engine & Compose plugin
- Git

## Installation

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"
```

## Usage

```bash
# Capture the current workspace state
wcg snapshot my-api

# Switch to another saved workspace (pauses outgoing containers, restores target)
wcg switch frontend-app

# Inspect stored workspaces and IPC daemon status
wcg status

# Inspect audit events
wcg logs --limit 20

# Run the background IPC server for the VS Code extension
wcg daemon
```

### Example Output

```text
$ wcg snapshot typical
Saved snapshot 'typical' v1 (terminals=3, git=2, containers=3) in 48.2 ms

$ wcg switch typical
Switched to 'typical' v1 (5 actions) in 612.4 ms
Where You Left Off:
  - Code changes in 1 file(s): main.py (+1/-0 lines).
  - Recent commands: pytest -q -> git status.
  - Workspace 'typical' v1: branch 'feat/bench', 3 terminal(s), 3/3 container(s) active.
```

## Running Tests

```bash
ruff check .
mypy src
pytest -v -m "not docker"   # fast unit & non-Docker integration tests
pytest -v                   # full suite including Docker cgroup freeze tests
```

## Running Benchmarks

See [benchmarks/README.md](benchmarks/README.md) for scenario setup, measurement rules, and report table/figure generation (`python benchmarks/analyze.py`).
