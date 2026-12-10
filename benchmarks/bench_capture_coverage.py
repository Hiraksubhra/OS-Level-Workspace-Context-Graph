"""Capture coverage: captured items vs. ground-truth `manifest.json`."""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import tempfile

from common import load_env_id, record

from wcg.config import WcgConfig
from wcg.engine import WorkspaceEngine
from wcg.models import TerminalState

SCEN = pathlib.Path(__file__).resolve().parent / "scenarios"


class _ManifestTerminalCollector:
    name = "terminal"

    def __init__(self, cwds: list[str]) -> None:
        self._cwds = cwds

    def collect(self) -> list[TerminalState]:
        return [
            TerminalState(pid=2000 + i, cwd=cwd, shell="bash")
            for i, cwd in enumerate(self._cwds)
        ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", required=True, choices=["small", "typical", "heavy"])
    args = ap.parse_args()

    env_id = load_env_id()
    scen_dir = SCEN / args.scenario
    manifest = json.loads((scen_dir / "manifest.json").read_text(encoding="utf-8"))
    subprocess.run(["bash", str(scen_dir / "setup.sh")], check=True)

    with tempfile.TemporaryDirectory(prefix="wcg-cov-bench-") as tmp:
        tmp_path = pathlib.Path(tmp)
        cfg = WcgConfig(
            db_path=tmp_path / "cov.db",
            audit_log_path=tmp_path / "events.jsonl",
        )
        engine = WorkspaceEngine(
            cfg,
            terminal_collector=_ManifestTerminalCollector(list(manifest["terminals"])),
        )
        res = engine.snapshot(args.scenario)
        snap = res.snapshot

        expected_repos = {str(pathlib.Path(p).resolve()) for p in manifest["git_repos"]}
        captured_repos = {str(pathlib.Path(g.repo_root).resolve()) for g in snap.git_repos}
        repo_tp = len(expected_repos & captured_repos)
        repo_fp = len(captured_repos - expected_repos)
        repo_cov = (repo_tp / len(expected_repos)) if expected_repos else 1.0

        expected_containers = set(manifest.get("containers", []))
        captured_containers = {
            c.name for c in snap.containers if c.name in expected_containers
        }
        cont_cov = (
            len(captured_containers) / len(expected_containers)
            if expected_containers
            else 1.0
        )

        record("coverage", args.scenario, 1, "git_coverage", repo_cov, "ratio", env_id)
        record("coverage", args.scenario, 1, "git_false_positives", float(repo_fp), "count", env_id)
        record("coverage", args.scenario, 1, "container_coverage", cont_cov, "ratio", env_id)


if __name__ == "__main__":
    main()
