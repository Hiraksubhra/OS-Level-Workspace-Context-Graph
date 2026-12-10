"""Container cgroup pause and unpause latency vs. container count."""

from __future__ import annotations

import argparse
import contextlib
import time

import docker
from common import load_env_id, record

from wcg.hibernate.freezer import ContainerFreezer


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--counts", type=int, nargs="+", default=[1, 3, 8])
    args = ap.parse_args()

    env_id = load_env_id()
    client = docker.from_env()
    freezer = ContainerFreezer()

    for count in args.counts:
        names = [f"wcg-hib-bench-{count}-{i}" for i in range(count)]
        containers = []
        try:
            for name in names:
                with contextlib.suppress(Exception):
                    client.containers.get(name).remove(force=True)
                containers.append(
                    client.containers.run("nginx:alpine", name=name, detach=True)
                )

            # Warm-up
            freezer.pause(names)
            freezer.unpause(names, check_ports=False)

            scen = f"{count}_containers"
            for run in range(1, args.runs + 1):
                t0 = time.perf_counter_ns()
                freezer.pause(names)
                pause_ms = (time.perf_counter_ns() - t0) / 1e6

                t1 = time.perf_counter_ns()
                freezer.unpause(names, check_ports=False)
                unpause_ms = (time.perf_counter_ns() - t1) / 1e6

                record("hibernate", scen, run, "pause", pause_ms, "ms", env_id)
                record("hibernate", scen, run, "unpause", unpause_ms, "ms", env_id)
        finally:
            for c in containers:
                with contextlib.suppress(Exception):
                    c.unpause()
                with contextlib.suppress(Exception):
                    c.remove(force=True)

    client.close()


if __name__ == "__main__":
    main()
