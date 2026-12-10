"""Base collector protocol and fault-tolerant execution helpers."""

from __future__ import annotations

from typing import Protocol, TypeVar

from wcg.errors import CaptureError

T_co = TypeVar("T_co", covariant=True)


class Collector(Protocol[T_co]):
    """Protocol implemented by all workspace state collectors."""

    name: str

    def collect(self) -> T_co:
        """Collect workspace state or raise `CaptureError` on failure."""
        ...


def run_collector[T_co](collector: Collector[T_co], warnings: list[str]) -> T_co | None:
    """Run `collector`, recording a warning and returning `None` if it fails."""
    try:
        return collector.collect()
    except CaptureError as exc:
        warnings.append(str(exc))
        return None
