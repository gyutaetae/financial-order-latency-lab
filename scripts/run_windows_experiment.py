#!/usr/bin/env python3
"""Run Windows-local Financial Order Latency Lab experiments."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional


DEFAULT_SCENARIOS = ("baseline", "cpu-contention", "sync-log", "gpu-scoring", "combined", "mitigated")
GPU_SCENARIOS = {"gpu-scoring", "combined", "mitigated"}


@dataclass(frozen=True)
class RunSpec:
    scenario: str
    rate: float
    run: int


@dataclass
class ManagedProcess:
    name: str
    process: subprocess.Popen[bytes]
    stdout_file: object
    stderr_file: object


def timestamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def parse_csv_values(value: str, cast: type) -> list:
    items = [cast(part.strip()) for part in value.split(",") if part.strip()]
    if not items:
        raise argparse.ArgumentTypeError("value list cannot be empty")
    return items


def format_rate(rate: float) -> str:
    return str(int(rate)) if rate.is_integer() else str(rate).replace(".", "_")


def open_log_files(run_dir: Path, name: str) -> tuple[object, object]:
    return (run_dir / f"{name}.stdout.log").open("wb"), (run_dir / f"{name}.stderr.log").open("wb")


def start_process(name: str, cmd: list[str], run_dir: Path) -> ManagedProcess:
    stdout_file, stderr_file = open_log_files(run_dir, name)
    print(f"starting {name}: {' '.join(cmd)}", flush=True)
    proc = subprocess.Popen(cmd, stdout=stdout_file, stderr=stderr_file)
    return ManagedProcess(name, proc, stdout_file, stderr_file)


def stop_process(managed: Optional[ManagedProcess]) -> None:
    if managed is None:
        return
    if managed.process.poll() is None:
        managed.process.terminate()
        try:
            managed.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            managed.process.kill()
            managed.process.wait(timeout=5)
    managed.stdout_file.close()
    managed.stderr_file.close()


def wait_for_port(host: str, port: int, timeout: float, process: ManagedProcess) -> None:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        if process.process.poll() is not None:
            raise RuntimeError(f"{process.name} exited early with code {process.process.returncode}")
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return
        except OSError as exc:
            last_error = str(exc)
            time.sleep(0.2)
    raise TimeoutError(f"timed out waiting for {process.name}: {last_error}")


def gpu_command(args: argparse.Namespace) -> list[str]:
    return [
        args.python,
        str(args.gpu_server_script),
        "--host",
        args.gpu_host,
        "--port",
        str(args.gpu_port),
        "--batch-size",
        str(args.gpu_batch_size),
    ]


def order_command(args: argparse.Namespace, spec: RunSpec, run_dir: Path) -> list[str]:
    cmd = [
        args.python,
        str(args.order_server_script),
        "--host",
        args.host,
        "--port",
        str(args.order_port),
        "--workers",
        str(args.workers),
        "--scenario",
        spec.scenario,
        "--log-file",
        str(run_dir / f"tx_{spec.scenario}.log"),
        "--gpu-host",
        args.gpu_host,
        "--gpu-port",
        str(args.gpu_port),
    ]
    return cmd


def metrics_command(args: argparse.Namespace, spec: RunSpec, run_dir: Path) -> list[str]:
    return [
        args.python,
        str(args.metrics_script),
        "--output",
        str(run_dir / "system_metrics.csv"),
        "--interval",
        str(args.metrics_interval),
        "--scenario",
        spec.scenario,
        "--run",
        str(spec.run),
        "--rate",
        str(spec.rate),
    ]


def loadtest_command(args: argparse.Namespace, spec: RunSpec, run_dir: Path) -> list[str]:
    return [
        args.python,
        str(args.loadtest_script),
        "--host",
        args.host,
        "--port",
        str(args.order_port),
        "--scenario",
        spec.scenario,
        "--rate",
        str(spec.rate),
        "--duration",
        str(args.duration),
        "--warmup",
        str(args.warmup),
        "--repeat",
        "1",
        "--out-dir",
        str(run_dir),
        "--timeout",
        str(args.client_timeout),
    ]


def run_loadtest(args: argparse.Namespace, spec: RunSpec, run_dir: Path) -> None:
    cmd = loadtest_command(args, spec, run_dir)
    print(f"running loadtest: {' '.join(cmd)}", flush=True)
    with (run_dir / "loadtest.stdout.log").open("wb") as stdout_file:
        with (run_dir / "loadtest.stderr.log").open("wb") as stderr_file:
            subprocess.run(cmd, stdout=stdout_file, stderr=stderr_file, check=True)


def read_single_summary(run_dir: Path, spec: RunSpec) -> dict[str, str]:
    with (run_dir / "summary.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    row = rows[-1]
    row["scenario"] = spec.scenario
    row["run"] = str(spec.run)
    row["rate"] = str(spec.rate)
    row["run_dir"] = str(run_dir.resolve())
    return row


def append_root_summary(root_dir: Path, row: dict[str, str]) -> None:
    path = root_dir / "summary.csv"
    fieldnames = [
        "scenario",
        "run",
        "rate",
        "duration",
        "warmup",
        "total_requests",
        "success",
        "failed",
        "p50_us",
        "p95_us",
        "p99_us",
        "max_us",
        "throughput_rps",
        "run_dir",
    ]
    write_header = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        writer.writerow(row)


def iter_specs(scenarios: Iterable[str], rates: Iterable[float], repeat: int) -> Iterable[RunSpec]:
    for scenario in scenarios:
        for rate in rates:
            for run in range(1, repeat + 1):
                yield RunSpec(scenario, rate, run)


def run_one(args: argparse.Namespace, root_dir: Path, spec: RunSpec) -> None:
    run_dir = root_dir / spec.scenario / f"rate_{format_rate(spec.rate)}" / f"run_{spec.run}"
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n=== scenario={spec.scenario} rate={spec.rate} run={spec.run} ===", flush=True)

    gpu_proc: Optional[ManagedProcess] = None
    order_proc: Optional[ManagedProcess] = None
    metrics_proc: Optional[ManagedProcess] = None
    try:
        if spec.scenario in GPU_SCENARIOS:
            gpu_proc = start_process("gpu_server", gpu_command(args), run_dir)
            wait_for_port(args.gpu_host, args.gpu_port, args.start_timeout, gpu_proc)

        order_proc = start_process("windows_order_server", order_command(args, spec, run_dir), run_dir)
        wait_for_port(args.host, args.order_port, args.start_timeout, order_proc)

        metrics_proc = start_process("windows_metrics", metrics_command(args, spec, run_dir), run_dir)
        run_loadtest(args, spec, run_dir)
        append_root_summary(root_dir, read_single_summary(run_dir, spec))
    finally:
        stop_process(metrics_proc)
        stop_process(order_proc)
        stop_process(gpu_proc)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Windows-local Financial Order Latency Lab experiment")
    parser.add_argument("--scenarios", default=",".join(DEFAULT_SCENARIOS))
    parser.add_argument("--rates", default="50,100")
    parser.add_argument("--duration", type=float, default=8.0)
    parser.add_argument("--warmup", type=float, default=2.0)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--results-dir", type=Path, default=Path("results"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--order-port", type=int, default=9000)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--gpu-host", default="127.0.0.1")
    parser.add_argument("--gpu-port", type=int, default=9100)
    parser.add_argument("--gpu-batch-size", type=int, default=64)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--order-server-script", type=Path, default=Path("server/windows_order_server.py"))
    parser.add_argument("--gpu-server-script", type=Path, default=Path("gpu_server/server.py"))
    parser.add_argument("--loadtest-script", type=Path, default=Path("loadtest/client.py"))
    parser.add_argument("--metrics-script", type=Path, default=Path("scripts/collect_windows_metrics.py"))
    parser.add_argument("--metrics-interval", type=float, default=1.0)
    parser.add_argument("--start-timeout", type=float, default=20.0)
    parser.add_argument("--client-timeout", type=float, default=10.0)
    args = parser.parse_args(argv)

    args.scenario_list = parse_csv_values(args.scenarios, str)
    unknown = sorted(set(args.scenario_list) - set(DEFAULT_SCENARIOS))
    if unknown:
        parser.error(f"unknown scenarios: {', '.join(unknown)}")
    args.rate_list = parse_csv_values(args.rates, float)
    if args.repeat <= 0 or args.duration <= 0 or args.warmup < 0:
        parser.error("repeat/duration/warmup values are invalid")
    if not shutil.which("nvidia-smi"):
        print("warning: nvidia-smi not found; GPU util metrics will be NA", file=sys.stderr)
    return args


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    root_dir = args.results_dir / f"windows-{timestamp()}"
    root_dir.mkdir(parents=True, exist_ok=True)
    print(f"writing Windows experiment outputs under {root_dir}", flush=True)
    for spec in iter_specs(args.scenario_list, args.rate_list, args.repeat):
        run_one(args, root_dir, spec)
    print(f"wrote aggregate summary: {root_dir / 'summary.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
