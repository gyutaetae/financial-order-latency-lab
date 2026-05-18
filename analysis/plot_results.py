#!/usr/bin/env python3
"""Create portfolio PNG charts from Financial Order Latency Lab CSV results."""

from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Iterable, Optional


LATENCY_COLUMNS = ("p50_us", "p95_us", "p99_us")
METRIC_COLUMNS = ("run_queue", "iowait_percent", "gpu_util_percent")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate PNG charts from summary.csv and system_metrics.csv outputs."
    )
    parser.add_argument(
        "results_dir",
        nargs="?",
        type=Path,
        default=Path("results"),
        help="results directory or one timestamped experiment directory",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="directory for PNG files (default: RESULTS_DIR/plots)",
    )
    return parser.parse_args(argv)


def to_float(value: object) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.upper() == "NA":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def format_rate(rate: object) -> str:
    value = to_float(rate)
    if value is None:
        return ""
    return str(int(value)) if value.is_integer() else str(value).replace(".", "_")


def avg(values: Iterable[Optional[float]]) -> Optional[float]:
    numbers = [value for value in values if value is not None]
    return mean(numbers) if numbers else None


def find_summary_paths(results_dir: Path) -> list[Path]:
    direct = results_dir / "summary.csv"
    if direct.exists():
        return [direct]
    return sorted(results_dir.rglob("summary.csv"))


def read_summary_rows(results_dir: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for summary_path in find_summary_paths(results_dir):
        with summary_path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if not row.get("scenario"):
                    continue
                normalized: dict[str, object] = {
                    "scenario": row.get("scenario", ""),
                    "run": row.get("run", ""),
                    "rate": row.get("rate", ""),
                    "batch_size": row.get("batch_size", row.get("gpu_batch_size", "")),
                    "summary_path": summary_path,
                }
                for column in (*LATENCY_COLUMNS, "throughput_rps"):
                    normalized[column] = to_float(row.get(column))

                run_dir = row.get("run_dir", "")
                if run_dir:
                    run_dir_path = Path(run_dir)
                    if not run_dir_path.is_absolute():
                        direct = run_dir_path.resolve()
                        nested = (summary_path.parent / run_dir_path).resolve()
                        run_dir_path = direct if direct.exists() else nested
                else:
                    run_dir_path = summary_path.parent.resolve()
                normalized["run_dir_path"] = run_dir_path
                rows.append(normalized)
    return rows


def summarize_metrics_file(path: Path) -> dict[str, Optional[float]]:
    values: dict[str, list[Optional[float]]] = {column: [] for column in METRIC_COLUMNS}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            for column in METRIC_COLUMNS:
                values[column].append(to_float(row.get(column)))
    return {column: avg(column_values) for column, column_values in values.items()}


def metrics_key(row: dict[str, str]) -> Optional[tuple[str, str, str]]:
    scenario = row.get("scenario", "").strip()
    run = row.get("run", "").strip()
    rate = format_rate(row.get("rate", ""))
    if scenario and run and rate:
        return (scenario, run, rate)
    return None


def load_root_metrics(path: Path) -> dict[tuple[str, str, str], dict[str, Optional[float]]]:
    grouped: dict[tuple[str, str, str], dict[str, list[Optional[float]]]] = {}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = metrics_key(row)
            if key is None:
                continue
            grouped.setdefault(key, {column: [] for column in METRIC_COLUMNS})
            for column in METRIC_COLUMNS:
                grouped[key][column].append(to_float(row.get(column)))
    return {
        key: {column: avg(values) for column, values in column_values.items()}
        for key, column_values in grouped.items()
    }


def infer_key_from_path(metrics_path: Path) -> Optional[tuple[str, str, str]]:
    parts = metrics_path.parts
    if len(parts) < 4:
        return None
    run = parts[-2]
    rate = parts[-3]
    scenario = parts[-4]
    if run.startswith("run_") and rate.startswith("rate_"):
        return (scenario, run.removeprefix("run_"), rate.removeprefix("rate_"))
    return None


def attach_metrics(results_dir: Path, rows: list[dict[str, object]]) -> None:
    by_dir: dict[Path, dict[str, Optional[float]]] = {}
    by_key: dict[tuple[str, str, str], dict[str, Optional[float]]] = {}

    for metrics_path in sorted(results_dir.rglob("system_metrics.csv")):
        if metrics_path.parent == results_dir:
            by_key.update(load_root_metrics(metrics_path))
        summary = summarize_metrics_file(metrics_path)
        by_dir[metrics_path.parent.resolve()] = summary
        inferred = infer_key_from_path(metrics_path)
        if inferred is not None:
            by_key[inferred] = summary

    for row in rows:
        run_dir = row.get("run_dir_path")
        scenario = str(row.get("scenario", ""))
        run = str(row.get("run", ""))
        rate = format_rate(row.get("rate", ""))
        metrics = by_key.get((scenario, run, rate))
        if metrics is None and isinstance(run_dir, Path):
            metrics = by_dir.get(run_dir.resolve())
        for column in METRIC_COLUMNS:
            row[column] = metrics.get(column) if metrics else None


def group_mean(rows: list[dict[str, object]], key_column: str, value_column: str) -> dict[str, float]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        key = str(row.get(key_column, "")).strip()
        value = row.get(value_column)
        if key and isinstance(value, (int, float)):
            grouped[key].append(float(value))
    return {key: mean(values) for key, values in grouped.items() if values}


def scenario_order(rows: list[dict[str, object]]) -> list[str]:
    preferred = ["baseline", "cpu-contention", "sync-log", "gpu-scoring", "combined", "mitigated"]
    present = {str(row.get("scenario", "")) for row in rows}
    ordered = [scenario for scenario in preferred if scenario in present]
    ordered.extend(sorted(present - set(ordered)))
    return ordered


def save_latency_by_scenario(plt, rows: list[dict[str, object]], out_dir: Path) -> None:
    scenarios = scenario_order(rows)
    x_positions = list(range(len(scenarios)))
    width = 0.25
    offsets = (-width, 0, width)
    fig, ax = plt.subplots(figsize=(10, 5))
    for column, label, offset in zip(LATENCY_COLUMNS, ("p50", "p95", "p99"), offsets):
        values_by_scenario = group_mean(rows, "scenario", column)
        values = [values_by_scenario.get(scenario, 0.0) / 1000.0 for scenario in scenarios]
        ax.bar([x + offset for x in x_positions], values, width=width, label=label)
    ax.set_title("Latency percentiles by scenario")
    ax.set_ylabel("Latency (ms)")
    ax.set_xticks(x_positions)
    ax.set_xticklabels(scenarios, rotation=25, ha="right")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "latency_percentiles_by_scenario.png", dpi=160)
    plt.close(fig)


def save_throughput_by_scenario(plt, rows: list[dict[str, object]], out_dir: Path) -> None:
    scenarios = scenario_order(rows)
    values_by_scenario = group_mean(rows, "scenario", "throughput_rps")
    fig, ax = plt.subplots(figsize=(9, 4.8))
    ax.bar(scenarios, [values_by_scenario.get(scenario, 0.0) for scenario in scenarios], color="#247BA0")
    ax.set_title("Throughput by scenario")
    ax.set_ylabel("Throughput (orders/sec)")
    ax.tick_params(axis="x", rotation=25)
    fig.tight_layout()
    fig.savefig(out_dir / "throughput_by_scenario.png", dpi=160)
    plt.close(fig)


def save_metric_scatter(
    plt,
    rows: list[dict[str, object]],
    out_dir: Path,
    metric_column: str,
    filename: str,
    xlabel: str,
) -> None:
    points = [
        (float(row[metric_column]), float(row["p99_us"]) / 1000.0, str(row["scenario"]))
        for row in rows
        if isinstance(row.get(metric_column), (int, float)) and isinstance(row.get("p99_us"), (int, float))
    ]
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    for scenario in scenario_order(rows):
        xs = [x for x, _, label in points if label == scenario]
        ys = [y for _, y, label in points if label == scenario]
        if xs:
            ax.scatter(xs, ys, label=scenario, s=42)
    ax.set_title(f"{xlabel} vs p99 latency")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("p99 latency (ms)")
    if points:
        ax.legend(fontsize=8)
    else:
        ax.text(0.5, 0.5, "No system metrics found", transform=ax.transAxes, ha="center")
    fig.tight_layout()
    fig.savefig(out_dir / filename, dpi=160)
    plt.close(fig)


def save_mitigation_chart(plt, rows: list[dict[str, object]], out_dir: Path) -> None:
    values_by_scenario = group_mean(rows, "scenario", "p99_us")
    before = values_by_scenario.get("combined")
    after = values_by_scenario.get("mitigated")
    labels = ["combined", "mitigated"]
    values = [before or 0.0, after or 0.0]
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    ax.bar(labels, [value / 1000.0 for value in values], color=["#C44536", "#3A7D44"])
    ax.set_title("Mitigation impact on p99 latency")
    ax.set_ylabel("p99 latency (ms)")
    if before is None or after is None:
        ax.text(0.5, 0.9, "Needs combined and mitigated rows", transform=ax.transAxes, ha="center")
    fig.tight_layout()
    fig.savefig(out_dir / "mitigation_before_after_p99.png", dpi=160)
    plt.close(fig)


def save_rate_tradeoff(plt, rows: list[dict[str, object]], out_dir: Path) -> None:
    grouped: dict[str, list[tuple[float, float, float]]] = defaultdict(list)
    for row in rows:
        rate = to_float(row.get("rate"))
        throughput = row.get("throughput_rps")
        p99 = row.get("p99_us")
        if rate is None or not isinstance(throughput, (int, float)) or not isinstance(p99, (int, float)):
            continue
        grouped[str(row.get("scenario", ""))].append((rate, float(throughput), float(p99) / 1000.0))

    fig, ax = plt.subplots(figsize=(8, 5))
    for scenario in scenario_order(rows):
        points = sorted(grouped.get(scenario, []))
        if not points:
            continue
        xs = [point[1] for point in points]
        ys = [point[2] for point in points]
        ax.plot(xs, ys, marker="o", label=scenario)
    ax.set_title("Throughput vs p99 latency by rate")
    ax.set_xlabel("Throughput (orders/sec)")
    ax.set_ylabel("p99 latency (ms)")
    if grouped:
        ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out_dir / "throughput_vs_p99_by_rate.png", dpi=160)
    plt.close(fig)


def generate_plots(plt, rows: list[dict[str, object]], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    save_latency_by_scenario(plt, rows, out_dir)
    save_throughput_by_scenario(plt, rows, out_dir)
    save_metric_scatter(plt, rows, out_dir, "iowait_percent", "iowait_vs_p99_latency.png", "iowait (%)")
    save_metric_scatter(plt, rows, out_dir, "run_queue", "run_queue_vs_p99_latency.png", "CPU run queue")
    save_metric_scatter(plt, rows, out_dir, "gpu_util_percent", "gpu_util_vs_order_latency.png", "GPU util (%)")
    save_mitigation_chart(plt, rows, out_dir)
    save_rate_tradeoff(plt, rows, out_dir)
    return sorted(out_dir.glob("*.png"))


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    results_dir = args.results_dir
    out_dir = args.out_dir or results_dir / "plots"

    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib is required. Install it with: python -m pip install matplotlib", file=sys.stderr)
        return 2

    rows = read_summary_rows(results_dir)
    if not rows:
        print(f"no summary.csv files found under {results_dir}", file=sys.stderr)
        return 1
    attach_metrics(results_dir, rows)
    written = generate_plots(plt, rows, out_dir)
    for path in written:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
