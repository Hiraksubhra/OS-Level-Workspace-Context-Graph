"""Turn raw JSONL benchmark results into Markdown tables and PNG figures."""

from __future__ import annotations

import collections
import json
import pathlib
import statistics

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RAW = pathlib.Path(__file__).parent / "results" / "raw"
OUT_TABLES = pathlib.Path(__file__).parent / "results" / "tables"
OUT_FIGURES = pathlib.Path(__file__).parent / "results" / "figures"


def percentile(values: list[float], p: float) -> float:
    """Compute linear-interpolated `p`-th percentile."""
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def _plot_restore_latency(
    groups: dict[tuple[str, str, str, str], list[float]],
) -> None:
    scenarios = ["small", "typical", "heavy"]
    medians: list[float] = []
    p95_errs: list[float] = []
    present: list[str] = []

    for scen in scenarios:
        vals = groups.get(("restore", scen, "switch_total", "ms"))
        if not vals:
            continue
        med = statistics.median(vals)
        p95 = percentile(vals, 95)
        present.append(scen)
        medians.append(med)
        p95_errs.append(max(0.0, p95 - med))

    if not present:
        return

    OUT_FIGURES.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(present, medians, yerr=[[0.0] * len(medians), p95_errs], capsize=6)
    ax.axhline(3000.0, linestyle="--", color="red", label="3000 ms target")
    ax.set_ylabel("Latency (ms)")
    ax.set_title("Workspace Switch Latency (Median with p95 upper whisker)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "restore_latency.png", dpi=150)
    plt.close(fig)


def _plot_restore_stages(
    groups: dict[tuple[str, str, str, str], list[float]],
) -> None:
    scenarios = ["small", "typical", "heavy"]
    stage_names = sorted(
        {
            metric.removeprefix("stage_")
            for (exp, _scen, metric, _unit) in groups
            if exp == "restore" and metric.startswith("stage_")
        }
    )
    present = [
        s
        for s in scenarios
        if any(("restore", s, f"stage_{st}", "ms") in groups for st in stage_names)
    ]
    if not present or not stage_names:
        return

    OUT_FIGURES.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(7, 4))
    bottoms = [0.0] * len(present)
    for st in stage_names:
        vals = [
            statistics.median(groups.get(("restore", s, f"stage_{st}", "ms"), [0.0]))
            for s in present
        ]
        ax.bar(present, vals, bottom=bottoms, label=st)
        bottoms = [b + v for b, v in zip(bottoms, vals, strict=True)]

    ax.set_ylabel("Median Stage Latency (ms)")
    ax.set_title("Restore Stage Breakdown by Scenario")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT_FIGURES / "restore_stages.png", dpi=150)
    plt.close(fig)


def main() -> None:
    """Aggregate all JSONL files into summary.md and PNG figures."""
    groups: dict[tuple[str, str, str, str], list[float]] = collections.defaultdict(list)
    if RAW.is_dir():
        for path in sorted(RAW.glob("*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                key = (row["experiment"], row["scenario"], row["metric"], row["unit"])
                groups[key].append(float(row["value"]))

    OUT_TABLES.mkdir(parents=True, exist_ok=True)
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

    table_md = "\n".join(lines) + "\n"
    (OUT_TABLES / "summary.md").write_text(table_md, encoding="utf-8")
    _plot_restore_latency(groups)
    _plot_restore_stages(groups)
    print(table_md)


if __name__ == "__main__":
    main()
