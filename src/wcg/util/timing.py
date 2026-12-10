"""Per-stage monotonic timers shared by the audit log and the benchmarks."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager


class StageTimer:
    """Accumulates elapsed wall-clock milliseconds per named execution stage."""

    def __init__(self) -> None:
        self.stages: dict[str, float] = {}

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        """Measure elapsed milliseconds inside a `with timer.stage(...):` block."""
        start = time.perf_counter_ns()
        try:
            yield
        finally:
            elapsed_ms = (time.perf_counter_ns() - start) / 1e6
            self.stages[name] = self.stages.get(name, 0.0) + elapsed_ms

    @property
    def total_ms(self) -> float:
        """Total elapsed milliseconds across all recorded stages."""
        return sum(self.stages.values())
