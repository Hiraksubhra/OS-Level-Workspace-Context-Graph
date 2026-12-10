#!/usr/bin/env bash
# Writes the machine and software versions used for a measurement session.
set -euo pipefail
out="${1:-benchmarks/results/env.json}"
mkdir -p "$(dirname "$out")"
python3 - "$out" <<'PY'
import json
import os
import platform
import subprocess
import sys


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
