# OS-Level Workspace Context Graph: Project Structure, Setup and Test Plan

Working reference for building the tool on Ubuntu inside a VirtualBox VM, and for producing the measurements the report needs.

> **Read this first.** This is a *proposed* layout built from the five project objectives and the stack the team has chosen (Python 3.12, psutil, SQLite, Unix domain sockets, Docker SDK, pytest, ruff). If your repository already has a structure, **map this file onto it** instead of renaming things. Keep the *purposes* and the *test and benchmark suite*, which matter most for the report. The package name `wcg` and the command name `wcg` are placeholders. The commands are `snapshot`, `switch` and `status`; add whatever else your CLI has.
>
> Every file is tagged **M** (must exist before Chapter 3 can honestly be written), **S** (should exist), or **O** (optional / later). These match the completeness levels in the Chapter 3 template.

---

## 1. Project tree

```
workspace-context-graph/
├── README.md
├── LICENSE
├── pyproject.toml
├── .gitignore
├── .github/workflows/ci.yml
├── scripts/
│   ├── setup_ubuntu.sh
│   └── dev.sh
├── src/wcg/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── config.py
│   ├── models.py
│   ├── errors.py
│   ├── capture/
│   │   ├── __init__.py
│   │   ├── base.py
│   │   ├── terminal.py
│   │   ├── git_state.py
│   │   ├── containers.py
│   │   ├── editor.py
│   │   └── browser.py
│   ├── restore/
│   │   ├── __init__.py
│   │   ├── planner.py
│   │   ├── terminal.py
│   │   ├── containers.py
│   │   ├── editor.py
│   │   └── browser.py
│   ├── hibernate/
│   │   ├── __init__.py
│   │   └── freezer.py
│   ├── store/
│   │   ├── __init__.py
│   │   ├── db.py
│   │   ├── repository.py
│   │   └── migrations/
│   │       └── 0001_init.sql
│   ├── ipc/
│   │   ├── __init__.py
│   │   ├── protocol.py
│   │   ├── server.py
│   │   └── client.py
│   ├── summary/
│   │   ├── __init__.py
│   │   └── where_left_off.py
│   ├── audit/
│   │   ├── __init__.py
│   │   ├── events.py
│   │   └── sinks.py
│   └── util/
│       ├── __init__.py
│       ├── proc.py
│       ├── paths.py
│       └── timing.py
├── extensions/
│   ├── vscode/
│   │   ├── package.json
│   │   └── src/extension.ts
│   └── browser/
│       ├── manifest.json
│       └── background.js
├── tests/
│   ├── conftest.py
│   ├── fixtures/
│   │   ├── make_sample_repo.py
│   │   └── compose/
│   │       └── web_db_cache.yml
│   ├── unit/
│   │   ├── test_models.py
│   │   ├── test_proc_readers.py
│   │   ├── test_git_state.py
│   │   ├── test_store.py
│   │   ├── test_ipc_protocol.py
│   │   ├── test_planner.py
│   │   ├── test_summary.py
│   │   ├── test_audit.py
│   │   └── test_cli.py
│   └── integration/
│       ├── test_snapshot_switch_cycle.py
│       ├── test_ipc_roundtrip.py
│       ├── test_container_freeze.py
│       └── test_partial_restore.py
├── benchmarks/
│   ├── README.md
│   ├── common.py
│   ├── analyze.py
│   ├── scenarios/
│   │   ├── small/{manifest.json, setup.sh, docker-compose.yml}
│   │   ├── typical/{manifest.json, setup.sh, docker-compose.yml}
│   │   └── heavy/{manifest.json, setup.sh, docker-compose.yml}
│   ├── exp_env_report.sh
│   ├── bench_startup.sh
│   ├── bench_snapshot.py
│   ├── bench_restore.py
│   ├── bench_hibernate.py
│   ├── bench_store.py
│   ├── bench_capture_coverage.py
│   ├── bench_logging_overhead.py
│   ├── exp_port_collision.sh
│   ├── exp_proc_permissions.sh
│   ├── exp_partial_restore.py
│   ├── manual_baseline/
│   │   ├── stopwatch_protocol.md
│   │   └── stopwatch_template.csv
│   ├── summary_eval/
│   │   ├── cases/*.json
│   │   └── rubric.md
│   └── results/
│       ├── raw/          (JSONL and hyperfine output, committed as evidence)
│       ├── env.json
│       ├── tables/       (generated Markdown/CSV for the report)
│       └── figures/      (generated PNGs for the report)
└── docs/
    ├── architecture.md
    ├── decision-log.md
    ├── experiments.md
    └── report/           (chapter drafts)
```

---

## 2. File-by-file reference

### 2.1 Root and tooling

| File | Purpose | Tag |
|---|---|---|
| `README.md` | What the tool is, install steps, the three commands with example output, how to run tests and benchmarks. First thing a supervisor opens. | M |
| `LICENSE` | Licence for the code. Agree one as a team. | S |
| `pyproject.toml` | Single source of truth for Python version, pinned dependencies, the `wcg` console script, ruff, pytest and mypy settings. Chapter 3's version table comes from here. | M |
| `.gitignore` | Ignore `.venv/`, `__pycache__/`, `*.db`, local socket files. Do **not** ignore `benchmarks/results/raw/`: it is your evidence. | M |
| `.github/workflows/ci.yml` | Runs ruff and the unit tests on every push. Integration tests that need Docker are skipped in CI. | O |
| `scripts/setup_ubuntu.sh` | Installs system packages, Docker Engine and the Python environment on a fresh Ubuntu VM. Makes the setup reproducible for all five members. | S |
| `scripts/dev.sh` | Small wrapper: `dev.sh setup`, `lint`, `test`, `bench`, `analyze`. Saves everyone remembering long commands. | S |

### 2.2 Core package `src/wcg/`

| File | Purpose | Objective | Tag |
|---|---|---|---|
| `__init__.py` | Package marker and `__version__`. | all | M |
| `__main__.py` | Lets `python -m wcg` run the CLI. | 1 | S |
| `cli.py` | Defines `snapshot`, `switch`, `status` (and any log-inspection command), parses arguments, prints results and warnings, sets exit codes. | 1, 5 | M |
| `config.py` | Locations of the database, socket and log files (XDG directories), timeouts, and the scenario/workspace name defaults. | all | M |
| `models.py` | Dataclasses for the workspace graph: `WorkspaceSnapshot` with `TerminalState`, `GitState`, `ContainerState`, `EditorState`, `BrowserState`, plus JSON (de)serialization. Everything else depends on this. | 2 | M |
| `errors.py` | Exception types (`CaptureError`, `RestoreError`, `PartialRestoreWarning`) so failures are classified, not swallowed. | 5 | S |

### 2.3 Capture (`capture/`)

Each collector implements one small interface from `base.py`, so a failing collector can be skipped and logged without losing the whole snapshot.

| File | Purpose | Tag |
|---|---|---|
| `base.py` | `Collector` protocol: `name`, `collect() -> state`, and a rule that failures raise `CaptureError`. | M |
| `terminal.py` | Finds shell processes and reads their working directory, command line and child processes from `/proc` and psutil. Handles processes that vanish mid-read and other users' processes (permission denied). | M |
| `git_state.py` | For each working directory in a git repo: current branch (or detached HEAD), staged/unstaged/untracked file lists, stash count. Uses the `git` CLI via subprocess. | M |
| `containers.py` | Lists Docker Compose projects and container states (running, paused, exited) and published ports through the Docker SDK. | M |
| `editor.py` | Receives open files, unsaved-buffer metadata and cursor positions from the VS Code extension over a Unix socket. | S |
| `browser.py` | Gets tab groups (URLs and titles) from a browser, through the DevTools port, an extension, or session files. Pick one approach and document why. | O |

### 2.4 Restore and hibernation

| File | Purpose | Tag |
|---|---|---|
| `restore/planner.py` | Compares a stored snapshot with current reality and builds an ordered restore plan. Detects conflicts before acting (for example a port already in use). Central to Objective 3. | M |
| `restore/terminal.py` | Opens terminals at the stored working directories. | S |
| `restore/containers.py` | Starts or unpauses the right containers for the target workspace. | M |
| `restore/editor.py` | Asks the VS Code extension to reopen files and cursor positions. | O |
| `restore/browser.py` | Reopens the stored tab groups. | O |
| `hibernate/freezer.py` | Pauses and unpauses containers through the Docker SDK (cgroup freezer), and checks published-port conflicts before unpausing. | M |

### 2.5 Store, IPC, summary, audit, utilities

| File | Purpose | Tag |
|---|---|---|
| `store/db.py` | Opens SQLite, enables WAL mode, applies migrations in order, exposes a connection helper. | M |
| `store/migrations/0001_init.sql` | Initial schema: `workspaces`, `snapshots` (versioned), nodes and edges for the graph, `events`. | M |
| `store/repository.py` | Save snapshot (new version), load latest or specific version, list workspaces, prune old versions. | M |
| `ipc/protocol.py` | Message format (length-prefixed JSON), request and response types, size limit, error codes. | M |
| `ipc/server.py` | Unix domain socket server inside the background component. Creates the socket with owner-only permissions (0600). | M |
| `ipc/client.py` | Used by the CLI and the editor/browser extensions to talk to the server. | M |
| `summary/where_left_off.py` | Builds the 3-bullet "Where You Left Off" summary from uncommitted git diff and recent shell history. Redacts likely secrets. | S |
| `audit/events.py` | Event types and schema for store, restore and hibernation, with latency and warning fields. | S |
| `audit/sinks.py` | Writes each event to SQLite and to a JSONL file. | S |
| `util/proc.py` | Safe `/proc` readers that handle races and permission errors in one place. | M |
| `util/paths.py` | XDG directory resolution. | S |
| `util/timing.py` | `StageTimer`: per-stage monotonic timers used by the audit log and the benchmarks. This is what gives you stage-level latency in the report. | M |

### 2.6 Extensions (editor and browser)

| File | Purpose | Tag |
|---|---|---|
| `extensions/vscode/package.json`, `src/extension.ts` | A small VS Code extension that sends open files and cursor positions over the Unix socket and can reopen them on restore. Needed because buffers are not readable from outside the editor. | S |
| `extensions/browser/manifest.json`, `background.js` | Optional browser extension for tabs, if you choose the extension route over the DevTools port. | O |

### 2.7 Tests and benchmarks

Described in sections 6 and 7 below.

---

## 3. Suggested ownership (adjust to your existing module split)

| Member | Directories |
|---|---|
| 1 | `cli.py`, `config.py`, `audit/`, `scripts/`, `docs/`, CI |
| 2 | `capture/terminal.py`, `capture/git_state.py`, `util/proc.py`, `summary/` |
| 3 | `capture/containers.py`, `restore/containers.py`, `hibernate/`, port experiments |
| 4 | `store/`, `models.py`, `ipc/`, `restore/planner.py` |
| 5 | `benchmarks/`, `tests/integration/`, `extensions/`, analysis and figures |

Whatever the split, each member needs one testable module with its own tests, because the report requires each person's individual contribution.

---

## 4. Setting up the VirtualBox VM

### 4.1 On the host

1. Enable hardware virtualization (Intel VT-x or AMD-V) in the BIOS/UEFI.
2. On Windows, features such as Hyper-V and "Virtual Machine Platform" can slow VirtualBox. If performance is poor, turn them off for the benchmark sessions, and note the setting in your report.
3. Install VirtualBox and the matching Extension Pack from virtualbox.org. Download the **Ubuntu 24.04 LTS Desktop** ISO from ubuntu.com. Ubuntu 24.04 ships Python 3.12, which matches your strict 3.12 requirement. Use the **Desktop** edition, since you capture editor and browser state.

### 4.2 Create the VM

| Setting | Recommended value | Why |
|---|---|---|
| Name / Type / Version | `wcg-ubuntu`, Linux, Ubuntu (64-bit) | |
| Base memory | 8192 MB (minimum 6144) | Docker containers plus an IDE and a browser |
| Processors | 4 (no more than half of the host's cores) | Stable timings |
| Disk | 60 GB, VDI, dynamically allocated | Docker images are large |
| Video memory | 128 MB | Smooth desktop |
| System → Chipset | ICH9, Enable I/O APIC | |
| System → Acceleration | Paravirtualization: KVM | |
| Network | NAT (add port forwarding for SSH if wanted) | |

### 4.3 Install and first boot

1. Install Ubuntu with a normal user account (not root). Choose "Minimal installation" if disk space is tight.
2. Install Guest Additions for clipboard and resolution:
   ```bash
   sudo apt update
   sudo apt install -y build-essential dkms linux-headers-$(uname -r)
   # VirtualBox menu: Devices → Insert Guest Additions CD image, then run the installer from the mounted disc
   ```
3. Choose **"Ubuntu on Xorg"** from the gear icon at the login screen for your reference runs. Ubuntu 24.04 defaults to Wayland, and window-related behaviour differs. Test both if you can and record which was used (`echo $XDG_SESSION_TYPE`).
4. Keep the repository **inside the VM's own disk**, not in a VirtualBox shared folder. Shared folders are slower and change file permissions and behaviour. Sync through GitHub instead.
5. **Take a VirtualBox snapshot** now, named `clean-ubuntu`. Take another named `env-ready` after section 5.

### 4.4 Make timing runs trustworthy

- Fix the vCPU and RAM numbers and use the same VM for every measurement used in the report.
- Plug the laptop in, use a high-performance power mode, and close other heavy applications during benchmark runs.
- Treat VM numbers as relative to that VM, and state the host machine and VM settings in the report's limitations.

---

## 5. Setting up Ubuntu for development

### 5.1 System packages

```bash
sudo apt update
sudo apt install -y git curl build-essential python3.12 python3.12-venv python3-pip \
    sqlite3 jq hyperfine stress-ng
python3.12 --version
```

If `hyperfine` is not found in the repositories, download the `.deb` from the hyperfine GitHub releases page.

### 5.2 Docker Engine and Compose (official apt repository)

```bash
sudo apt install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"
# log out and back in, then:
docker run --rm hello-world
```

Membership of the `docker` group is effectively root-equivalent. That is an important point for the "rootless" discussion in the report. If you want to evaluate genuinely rootless operation, also try Docker's rootless mode and compare the results.

Pre-pull the images your benchmark scenarios use so network time is never part of a measurement:

```bash
docker pull nginx:alpine && docker pull redis:alpine && docker pull postgres:16-alpine
```

### 5.3 Editor and browser (for the adapters)

```bash
sudo snap install code --classic
```

Install Chrome or Chromium if you take the DevTools-port route for browser tabs. Check the current browser documentation for flags and profile requirements, which have changed in recent versions.

### 5.4 Project environment

```bash
git clone <your-repo-url> workspace-context-graph
cd workspace-context-graph
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"
ruff check .
pytest -m "not docker"
```

### 5.5 Minimal `pyproject.toml`

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "wcg"
version = "0.1.0"
description = "Snapshot, switch and hibernate developer workspaces on Linux"
requires-python = ">=3.12,<3.13"
dependencies = ["psutil>=5.9", "docker>=7.0"]

[project.optional-dependencies]
dev = ["pytest>=8", "pytest-cov", "pytest-benchmark", "ruff", "mypy", "matplotlib"]

[project.scripts]
wcg = "wcg.cli:main"

[tool.setuptools.packages.find]
where = ["src"]

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM"]

[tool.pytest.ini_options]
testpaths = ["tests"]
markers = [
    "docker: needs a running Docker daemon",
    "slow: long-running test",
]

[tool.mypy]
strict = true
python_version = "3.12"
```

Pin exact versions in your lock or requirements file once everything works. Chapter 3's software table should list the versions that were actually used.

---

## 6. Automated tests: what each file proves

Run quick tests with `pytest -m "not docker"` and everything with `pytest`.

### 6.1 Unit tests (`tests/unit/`)

| File | What it proves |
|---|---|
| `test_models.py` | A snapshot survives a JSON round trip unchanged. |
| `test_proc_readers.py` | Reads the cwd and command line of a spawned subprocess; copes with a PID that disappears and with permission denied. |
| `test_git_state.py` | Branch, dirty files, detached HEAD, and "not a repo" are all reported correctly (uses a temporary repository). |
| `test_store.py` | Schema creation, new version on each save, retrieving the latest and an older version, migrations are idempotent, behaviour with two writers. |
| `test_ipc_protocol.py` | Message framing, malformed input rejected, oversize message rejected. |
| `test_planner.py` | Restore plan order, and port-conflict detection before any container is touched. |
| `test_summary.py` | Always at most three bullets for known diffs and histories; sensible output for an empty diff; secrets redacted. |
| `test_audit.py` | Every operation writes exactly one event with a valid schema, to both SQLite and JSONL. |
| `test_cli.py` | Exit codes and help text for `snapshot`, `switch`, `status`. |

### 6.2 Integration tests (`tests/integration/`)

| File | What it proves |
|---|---|
| `test_snapshot_switch_cycle.py` | Build workspace A (terminal cwd, branch, uncommitted file), snapshot, switch to B, switch back, and check the state matches. The core end-to-end claim. |
| `test_ipc_roundtrip.py` | Server and client talk over a temporary socket; the socket file has mode 0600. |
| `test_container_freeze.py` (`@pytest.mark.docker`) | A container goes running → paused → running; its state is reported correctly at each step. |
| `test_partial_restore.py` | With a deleted directory, a missing branch or a vanished container, the tool restores what it can, emits a warning event and returns a distinct exit code. |

Supporting files: `conftest.py` (temporary directories, temporary socket, temporary database), `fixtures/make_sample_repo.py` (builds a repo with known commits and uncommitted changes), `fixtures/compose/web_db_cache.yml` (three small containers).

---

## 7. Benchmarks and experiments: the evidence for the report

The tests prove the tool works. The suite in `benchmarks/` produces the **numbers**. Every script appends one JSON line per measurement to `benchmarks/results/raw/<experiment>.jsonl`, and `analyze.py` turns those into the tables and figures for Chapters 3 and 4.

### 7.1 Scenarios

Each scenario folder has a `manifest.json` (the ground truth of what exists in the workspace), a `setup.sh` that builds it, and a `docker-compose.yml`.

| Scenario | Terminals | Git repos | Containers | Purpose |
|---|---|---|---|---|
| `small` | 1 | 1 | 0 | Lower bound, mostly fixed overhead |
| `typical` | 3 | 2 | 3 (web, db, cache) | The headline number |
| `heavy` | 6 | 4 | 8 | Scaling behaviour and failure modes |

Use lightweight images (`nginx:alpine`, `redis:alpine`, `postgres:16-alpine`) and pre-pull them.

### 7.2 Metrics catalogue

| Objective | Metric | Script | Output | Goes in report |
|---|---|---|---|---|
| 1 | Manual teardown and setup time (the "15 to 20 minutes" claim) | `manual_baseline/stopwatch_protocol.md` + `stopwatch_template.csv` | CSV | Ch. 1; Ch. 4 Table 1 |
| 1, 3 | End-to-end `switch` time, per scenario, cold and warm | `bench_restore.py` | `restore.jsonl` | Ch. 4 Tables 1 and 2 |
| 3 | Stage-level restore breakdown (plan, unpause, terminals, editor, browser) | `bench_restore.py` via `StageTimer` | `restore.jsonl` | Ch. 4 discussion, stacked bar figure |
| 3 | Container pause and unpause time vs. number of containers | `bench_hibernate.py` | `hibernate.jsonl` | Ch. 4 |
| 3 | Port-conflict behaviour of paused containers | `exp_port_collision.sh` | text | Ch. 3 Table 3.4 |
| 3 | Python start-up and import cost | `bench_startup.sh` | hyperfine JSON, import-time log | Ch. 3 Table 3.4 |
| 3 | SQLite write and read time; growth with number of versions; two concurrent writers | `bench_store.py` | `store.jsonl` | Ch. 3 and 4 |
| 2 | Snapshot time and snapshot size per scenario | `bench_snapshot.py` | `snapshot.jsonl` | Ch. 4 |
| 2 | Capture coverage: items captured ÷ items present in `manifest.json`, per state type, plus false positives | `bench_capture_coverage.py` | `coverage.jsonl` | Ch. 4 Table 3 |
| 2 | `/proc` permission limits | `exp_proc_permissions.sh` | text | Ch. 3 Table 3.4 |
| 4 | Summary speed and quality (blind 1 to 5 ratings by team members on fixed cases) | `summary_eval/` | CSV | Ch. 4 |
| 5 | Event completeness (one event per operation) and logging overhead (latency with logging on vs. off) | `test_audit.py`, `bench_logging_overhead.py` | `logging.jsonl` | Ch. 4 |
| 1, 5 | Failure injection: partial restore cases, warning raised, exit code | `exp_partial_restore.py` | `partial.jsonl` | Ch. 4 Table 4 |
| all | Machine and software versions | `exp_env_report.sh` | `env.json` | Ch. 3 Tables 3.5 and 3.6 |

### 7.3 Method rules

- **Runs:** at least 30 per scenario and condition (more is better). Report **n, median, p95, min, max, mean and standard deviation**. Do not report a single best run.
- **Cold vs. warm:** a cold run drops the page cache first, with `sync; echo 3 | sudo tee /proc/sys/vm/drop_caches`. A warm run does a few unmeasured warm-up runs. State which one each table shows.
- **Same conditions:** same VM, same settings, no other heavy applications. Record `env.json` with every session.
- **Clean state:** reset each scenario before each run (stop and remove containers, recreate working directories). Take a VirtualBox snapshot before a full benchmark session.
- **Pass criterion:** the objective says restoration in under 3 seconds. Decide in advance as a team whether that means the median or the p95 for the `typical` scenario, and write the choice in the report. Report the result honestly, including a miss.
- **Keep raw data:** commit `results/raw/`. If a supervisor asks "where did this number come from?", the answer is a file in the repository.

### 7.4 Shared helper: `benchmarks/common.py`

```python
"""Append one JSON line per measurement so every number in the report is traceable."""
from __future__ import annotations

import json
import pathlib
import time

RESULTS = pathlib.Path(__file__).parent / "results" / "raw"


def record(
    experiment: str,
    scenario: str,
    run: int,
    metric: str,
    value: float,
    unit: str,
    env_id: str,
    **extra: object,
) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    row = {
        "experiment": experiment,
        "scenario": scenario,
        "run": run,
        "metric": metric,
        "value": value,
        "unit": unit,
        "env_id": env_id,
        "ts": time.time(),
        **extra,
    }
    with (RESULTS / f"{experiment}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
```

### 7.5 Stage timer: `src/wcg/util/timing.py`

```python
"""Per-stage monotonic timers shared by the audit log and the benchmarks."""
from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager


class StageTimer:
    def __init__(self) -> None:
        self.stages: dict[str, float] = {}

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        start = time.perf_counter_ns()
        try:
            yield
        finally:
            elapsed_ms = (time.perf_counter_ns() - start) / 1e6
            self.stages[name] = self.stages.get(name, 0.0) + elapsed_ms

    @property
    def total_ms(self) -> float:
        return sum(self.stages.values())
```

### 7.6 Analysis: `benchmarks/analyze.py`

```python
"""Turn raw JSONL results into Markdown tables for the report."""
from __future__ import annotations

import collections
import json
import pathlib
import statistics

RAW = pathlib.Path(__file__).parent / "results" / "raw"
OUT = pathlib.Path(__file__).parent / "results" / "tables"


def percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def main() -> None:
    groups: dict[tuple[str, str, str, str], list[float]] = collections.defaultdict(list)
    for path in RAW.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            key = (row["experiment"], row["scenario"], row["metric"], row["unit"])
            groups[key].append(float(row["value"]))

    OUT.mkdir(parents=True, exist_ok=True)
    lines = [
        "| Experiment | Scenario | Metric | Unit | n | Median | p95 | Min | Max | Mean | Stdev |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for (exp, scen, metric, unit), vals in sorted(groups.items()):
        sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
        lines.append(
            f"| {exp} | {scen} | {metric} | {unit} | {len(vals)} | "
            f"{statistics.median(vals):.1f} | {percentile(vals, 95):.1f} | "
            f"{min(vals):.1f} | {max(vals):.1f} | {statistics.mean(vals):.1f} | {sd:.1f} |"
        )
    (OUT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
```

Extend it with matplotlib to write figures (bar chart of median with p95 whiskers per scenario; stacked bar of restore stages) into `results/figures/`.

### 7.7 Restore benchmark skeleton: `benchmarks/bench_restore.py`

Adapt the command names and scenario helpers to your real CLI.

```python
"""Restore latency. Usage: python benchmarks/bench_restore.py --scenario typical --runs 30 [--cold]"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import time

from common import record

ENV_FILE = pathlib.Path(__file__).parent / "results" / "env.json"
SCEN = pathlib.Path(__file__).parent / "scenarios"


def sh(*cmd: str) -> None:
    subprocess.run(cmd, check=True)


def drop_caches() -> None:
    sh("sync")
    subprocess.run(["sudo", "tee", "/proc/sys/vm/drop_caches"], input=b"3", check=True,
                   stdout=subprocess.DEVNULL)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True, choices=["small", "typical", "heavy"])
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--cold", action="store_true")
    args = ap.parse_args()

    env_id = json.loads(ENV_FILE.read_text())["kernel"]  # or a session id of your choosing
    scen_dir = SCEN / args.scenario

    for run in range(1, args.runs + 1):
        sh("bash", str(scen_dir / "setup.sh"))      # build the workspace
        sh("wcg", "snapshot", args.scenario)         # TODO: match your CLI
        # TODO: tear the workspace down / switch to an empty one, as your design requires
        if args.cold:
            drop_caches()
        t0 = time.perf_counter_ns()
        sh("wcg", "switch", args.scenario)           # TODO: match your CLI
        ms = (time.perf_counter_ns() - t0) / 1e6
        record("restore", args.scenario, run, "switch_total", ms, "ms", env_id,
               cold=args.cold)
        # TODO: also read the per-stage timings from the audit log and record each


if __name__ == "__main__":
    main()
```

### 7.8 Environment report: `benchmarks/exp_env_report.sh`

```bash
#!/usr/bin/env bash
# Writes the machine and software versions used for a measurement session.
set -euo pipefail
out="${1:-benchmarks/results/env.json}"
mkdir -p "$(dirname "$out")"
python3 - "$out" <<'PY'
import json, os, platform, subprocess, sys

def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=False).stdout.strip()
    except FileNotFoundError:
        return "not installed"

env = {
    "kernel": platform.release(),
    "distro": run(["lsb_release", "-ds"]),
    "python": platform.python_version(),
    "cpu": run(["bash", "-c", "lscpu | sed -n 's/^Model name: *//p'"]),
    "vcpus": os.cpu_count(),
    "ram": run(["bash", "-c", "free -h | awk '/Mem:/ {print $2}'"]),
    "cgroup_fs": run(["stat", "-fc", "%T", "/sys/fs/cgroup"]),
    "session_type": os.environ.get("XDG_SESSION_TYPE", "unknown"),
    "docker": run(["docker", "version", "--format", "{{.Server.Version}}"]),
    "compose": run(["docker", "compose", "version", "--short"]),
    "sqlite": run(["python3", "-c", "import sqlite3; print(sqlite3.sqlite_version)"]),
    "git": run(["git", "--version"]),
    "hypervisor": run(["systemd-detect-virt"]),
}
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    fh.write(json.dumps(env, indent=2))
print(json.dumps(env, indent=2))
PY
```

### 7.9 Start-up cost: `benchmarks/bench_startup.sh`

```bash
#!/usr/bin/env bash
# How much of the 3-second budget is spent before the tool does anything?
set -euo pipefail
mkdir -p benchmarks/results/raw
hyperfine --warmup 3 --runs 50 \
  --export-json benchmarks/results/raw/startup_hyperfine.json \
  'python3.12 -c pass' \
  'python3.12 -c "import psutil, docker, sqlite3"' \
  'wcg --help'
python3.12 -X importtime -c "import wcg.cli" 2> benchmarks/results/raw/importtime.txt
```

### 7.10 Port experiment: `benchmarks/exp_port_collision.sh`

The result depends on Docker's `userland-proxy` setting, so record the daemon configuration alongside it.

```bash
#!/usr/bin/env bash
# Does a paused container keep its published port?
set -euo pipefail
PORT=18080
docker rm -f wcg-port-test >/dev/null 2>&1 || true
docker run -d --name wcg-port-test -p "${PORT}:80" nginx:alpine >/dev/null
sleep 1
echo "== before pause: listeners on ${PORT}"
ss -ltn "sport = :${PORT}"
docker pause wcg-port-test >/dev/null
echo "== after pause: listeners on ${PORT}"
ss -ltn "sport = :${PORT}"
echo "== try to bind another listener on ${PORT}"
if python3 -c "import socket; s = socket.socket(); s.bind(('0.0.0.0', ${PORT}))" 2>/dev/null; then
  echo "RESULT: port was FREE while the container was paused"
else
  echo "RESULT: port STILL HELD while the container was paused (bind failed)"
fi
echo "== does the paused container answer?"
curl -s -m 2 -o /dev/null -w "HTTP %{http_code}\n" "http://localhost:${PORT}" \
  || echo "no response within 2 s (frozen process)"
docker unpause wcg-port-test >/dev/null
docker rm -f wcg-port-test >/dev/null
```

### 7.11 `/proc` permission experiment: `benchmarks/exp_proc_permissions.sh`

```bash
#!/usr/bin/env bash
# Can an unprivileged user read the working directory of another user's process?
set -euo pipefail
sudo -u nobody sleep 60 &
sleep 1
PID=$(pgrep -u nobody -n sleep)
echo "own process cwd:";            readlink "/proc/$$/cwd"
echo "other user's process cwd:";   readlink "/proc/${PID}/cwd" || echo "denied (expected)"
sudo kill "$PID" || true
wait 2>/dev/null || true
```

### 7.12 Manual baseline (tests the "15 to 20 minutes" claim)

`benchmarks/manual_baseline/stopwatch_protocol.md` should define:

- **The task:** from the `typical` scenario, switch from workspace A to workspace B by hand.
- **"Ready to work" means all of:** terminals open in the right directories, the right git branch checked out, the right containers running, the right files open in the editor, and the right browser tabs open.
- **Who and how often:** each team member does it at least three times, starting a stopwatch when they begin teardown and stopping when "ready to work" is true.
- **Template columns** for `stopwatch_template.csv`: `participant, run, scenario, start, end, seconds, steps_forgotten, notes`.

Report the mean, median and range, and say how many people and runs. This is what makes the "15 to 20 minutes" claim yours instead of borrowed.

### 7.13 Summary quality (Objective 4)

`summary_eval/cases/*.json` holds fixed test inputs: a git diff, a shell history excerpt and the points a developer would need to remember. `rubric.md` defines three 1 to 5 scores (accuracy, usefulness, brevity). Have at least three team members rate the output blind, then report mean scores and where raters disagreed. This is a small study, so describe it as one.

---

## 8. Build order (tied to what the report needs)

| Step | Work | Unlocks |
|---|---|---|
| 0 | VM, repository, `pyproject.toml`, ruff and pytest running, `env.json` recorded | Setup and requirements tables (Ch. 3.3) |
| 1 | `models.py`, `store/`, CLI stubs for the three commands | Ch. 3.1 real `--help` output |
| 2 | `capture/terminal.py`, `capture/git_state.py`, `util/proc.py`, IPC round trip | Ch. 3 "must exist" items |
| 3 | `hibernate/freezer.py`, `capture/containers.py`, port experiment | Ch. 3 weakness evidence |
| 4 | `restore/planner.py` and the restore pipeline, `util/timing.py` | First restore numbers |
| 5 | `summary/`, `audit/`, failure injection | Objectives 4 and 5 |
| 6 | Editor and browser adapters | Fuller coverage |
| 7 | Full benchmark session, `analyze.py`, figures, **results freeze** | Ch. 4 results |

After step 3, Chapter 3 can be written honestly. After step 7, Chapter 4's results and Chapter 5 can be.

---

## 9. Common VM problems

| Problem | Fix |
|---|---|
| Screen will not resize, no clipboard | Reinstall Guest Additions after a kernel update |
| Docker permission denied | You must log out and back in after `usermod -aG docker` |
| Very slow VM | Check virtualization is on in the BIOS; turn off Hyper-V features on Windows; reduce vCPUs to match real cores |
| Docker cannot pull images | Check the VM network mode (NAT should work) and DNS |
| Timings vary wildly between runs | Close other applications, raise the run count, discard no runs but report p95 and stdev, and note the noise in the report |
| Different results between teammates' VMs | Compare `env.json` files; only compare numbers taken on the same VM configuration |
