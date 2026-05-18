#!/usr/bin/env python3
"""Scenario runner for Financial Order Latency Lab experiments."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional


DEFAULT_SCENARIOS = (
    "baseline",
    "cpu-contention",
    "sync-log",
    "gpu-scoring",
    "combined",
    "mitigated",
)
GPU_SCENARIOS = {"gpu-scoring", "combined"}
LOG_SCENARIOS = {"sync-log", "combined", "mitigated"}


@dataclass(frozen=True)
class RunSpec:
    scenario: str
    rate: float
    repeat: int


@dataclass
class ManagedProcess:
    name: str
    process: subprocess.Popen[bytes]
    stdout_file: object
    stderr_file: object


def timestamp() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def parse_csv_values(value: str, cast: type) -> list:
    items = []
    for part in value.split(","):
        stripped = part.strip()
        if stripped:
            items.append(cast(stripped))
    if not items:
        raise argparse.ArgumentTypeError("value list cannot be empty")
    return items


def format_rate(rate: float) -> str:
    return str(int(rate)) if rate.is_integer() else str(rate).replace(".", "_")


def build_order_server(args: argparse.Namespace) -> None:
    if args.no_build:
        return
    make = shutil.which("make")
    if not make:
        print("make not found; skipping build. Pass --no-build to hide this message.", file=sys.stderr)
        return
    print("building C order server: make -C server", flush=True)
    subprocess.run([make, "-C", str(args.server_dir)], check=True)


def order_server_binary(args: argparse.Namespace) -> Path:
    if args.order_server_bin:
        return Path(args.order_server_bin)
    suffix = ".exe" if os.name == "nt" else ""
    return args.server_dir / f"order_server{suffix}"


def scenario_log_file(run_dir: Path, scenario: str) -> Path:
    return run_dir / f"tx_{scenario}.log"


def build_order_command(args: argparse.Namespace, spec: RunSpec, run_dir: Path) -> list[str]:
    binary = order_server_binary(args)
    cmd = [
        str(binary),
        "--port",
        str(args.order_port),
        "--workers",
        str(args.workers),
        "--scenario",
        spec.scenario,
    ]
    if spec.scenario in LOG_SCENARIOS:
        cmd.extend(["--log-file", str(scenario_log_file(run_dir, spec.scenario))])
    if spec.scenario in GPU_SCENARIOS:
        cmd.extend(["--gpu-host", args.gpu_host, "--gpu-port", str(args.gpu_port)])
    return maybe_wrap_priority(args, cmd, spec.scenario)


def maybe_wrap_priority(args: argparse.Namespace, cmd: list[str], scenario: str) -> list[str]:
    if scenario != "mitigated":
        return cmd

    print("mitigated scenario: attempting low-priority wrapper when Linux tools are available", flush=True)
    print("suggested cgroup command: systemd-run --scope -p CPUWeight=50 -p IOWeight=50 <order-server>", flush=True)

    wrapped = cmd
    ionice = shutil.which("ionice")
    nice = shutil.which("nice")
    if ionice and args.use_ionice:
        wrapped = [ionice, "-c", "2", "-n", "7", *wrapped]
    else:
        print("ionice unavailable or disabled; continuing without IO priority changes", flush=True)
    if nice and args.use_nice:
        wrapped = [nice, "-n", str(args.nice_value), *wrapped]
    else:
        print("nice unavailable or disabled; continuing without CPU priority changes", flush=True)
    return wrapped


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


def metrics_command(args: argparse.Namespace, run_dir: Path) -> Optional[list[str]]:
    if args.no_metrics:
        return None
    bash = shutil.which("bash")
    if not bash:
        print("bash not found; skipping system metrics collection", file=sys.stderr)
        return None
    return [
        bash,
        str(args.metrics_script),
        "--output",
        str(run_dir / "system_metrics.csv"),
        "--interval",
        str(args.metrics_interval),
    ]


def open_log_files(run_dir: Path, name: str) -> tuple[object, object]:
    stdout_file = (run_dir / f"{name}.stdout.log").open("wb")
    stderr_file = (run_dir / f"{name}.stderr.log").open("wb")
    return stdout_file, stderr_file


def start_process(name: str, cmd: list[str], run_dir: Path) -> ManagedProcess:
    stdout_file, stderr_file = open_log_files(run_dir, name)
    print(f"starting {name}: {' '.join(cmd)}", flush=True)
    proc = subprocess.Popen(cmd, stdout=stdout_file, stderr=stderr_file)
    return ManagedProcess(name=name, process=proc, stdout_file=stdout_file, stderr_file=stderr_file)


def stop_process(managed: Optional[ManagedProcess]) -> None:
    if managed is None:
        return
    proc = managed.process
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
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
    raise TimeoutError(f"timed out waiting for {process.name} on {host}:{port}: {last_error}")


def run_loadtest(args: argparse.Namespace, spec: RunSpec, run_dir: Path) -> None:
    cmd = loadtest_command(args, spec, run_dir)
    print(f"running loadtest: {' '.join(cmd)}", flush=True)
    with (run_dir / "loadtest.stdout.log").open("wb") as stdout_file:
        with (run_dir / "loadtest.stderr.log").open("wb") as stderr_file:
            subprocess.run(cmd, stdout=stdout_file, stderr=stderr_file, check=True)


def read_single_summary(run_dir: Path, spec: RunSpec) -> dict[str, str]:
    summary_path = run_dir / "summary.csv"
    with summary_path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise RuntimeError(f"summary.csv had no rows: {summary_path}")
    row = rows[-1]
    row["scenario"] = spec.scenario
    row["run"] = str(spec.repeat)
    row["rate"] = str(spec.rate)
    row["run_dir"] = str(run_dir)
    return row


def append_root_summary(root_dir: Path, row: dict[str, str]) -> None:
    summary_path = root_dir / "summary.csv"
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
    write_header = not summary_path.exists()
    with summary_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        writer.writerow(row)


def iter_run_specs(scenarios: Iterable[str], rates: Iterable[float], repeat: int) -> Iterable[RunSpec]:
    for scenario in scenarios:
        for rate in rates:
            for run_number in range(1, repeat + 1):
                yield RunSpec(scenario=scenario, rate=rate, repeat=run_number)


def run_one(args: argparse.Namespace, root_dir: Path, spec: RunSpec) -> None:
    run_dir = root_dir / spec.scenario / f"rate_{format_rate(spec.rate)}" / f"run_{spec.repeat}"
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n=== scenario={spec.scenario} rate={spec.rate} run={spec.repeat} ===", flush=True)

    gpu_proc: Optional[ManagedProcess] = None
    order_proc: Optional[ManagedProcess] = None
    metrics_proc: Optional[ManagedProcess] = None
    try:
        if spec.scenario in GPU_SCENARIOS:
            gpu_proc = start_process("gpu_server", gpu_command(args), run_dir)
            wait_for_port(args.gpu_host, args.gpu_port, args.start_timeout, gpu_proc)

        order_proc = start_process("order_server", build_order_command(args, spec, run_dir), run_dir)
        wait_for_port(args.host, args.order_port, args.start_timeout, order_proc)

        metrics = metrics_command(args, run_dir)
        if metrics:
            metrics_proc = start_process("system_metrics", metrics, run_dir)

        run_loadtest(args, spec, run_dir)
        append_root_summary(root_dir, read_single_summary(run_dir, spec))
    finally:
        stop_process(metrics_proc)
        stop_process(order_proc)
        stop_process(gpu_proc)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run repeated Financial Order Latency Lab scenarios")
    parser.add_argument("--scenarios", default=",".join(DEFAULT_SCENARIOS), help="comma-separated scenario list")
    parser.add_argument("--rates", default="50,100,200", help="comma-separated request rates")
    parser.add_argument("--duration", type=float, default=60.0, help="measured duration per run in seconds")
    parser.add_argument("--warmup", type=float, default=10.0, help="warmup duration per run in seconds")
    parser.add_argument("--repeat", type=int, default=3, help="repeat count per scenario/rate")
    parser.add_argument("--results-dir", type=Path, default=Path("results"), help="base results directory")
    parser.add_argument("--host", default="127.0.0.1", help="order server connect host")
    parser.add_argument("--order-port", type=int, default=9000, help="order server TCP port")
    parser.add_argument("--workers", type=int, default=4, help="order server worker count")
    parser.add_argument("--gpu-host", default="127.0.0.1", help="GPU scoring server host")
    parser.add_argument("--gpu-port", type=int, default=9100, help="GPU scoring server port")
    parser.add_argument("--gpu-batch-size", type=int, default=1, help="GPU scoring batch size")
    parser.add_argument("--python", default=sys.executable, help="Python executable for helper scripts")
    parser.add_argument("--server-dir", type=Path, default=Path("server"), help="C server source directory")
    parser.add_argument("--order-server-bin", default="", help="path to prebuilt order_server binary")
    parser.add_argument("--gpu-server-script", type=Path, default=Path("gpu_server/server.py"))
    parser.add_argument("--loadtest-script", type=Path, default=Path("loadtest/client.py"))
    parser.add_argument("--metrics-script", type=Path, default=Path("scripts/collect_sys_metrics.sh"))
    parser.add_argument("--metrics-interval", type=float, default=1.0, help="system metrics sample interval")
    parser.add_argument("--no-metrics", action="store_true", help="disable system metrics collector")
    parser.add_argument("--no-build", action="store_true", help="do not run make -C server before experiments")
    parser.add_argument("--start-timeout", type=float, default=10.0, help="server startup timeout in seconds")
    parser.add_argument("--client-timeout", type=float, default=5.0, help="loadtest socket timeout")
    parser.add_argument("--use-nice", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--nice-value", type=int, default=5)
    parser.add_argument("--use-ionice", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)

    args.scenario_list = parse_csv_values(args.scenarios, str)
    unknown = sorted(set(args.scenario_list) - set(DEFAULT_SCENARIOS))
    if unknown:
        parser.error(f"unknown scenarios: {', '.join(unknown)}")
    args.rate_list = parse_csv_values(args.rates, float)
    if any(rate <= 0 for rate in args.rate_list):
        parser.error("--rates must contain only positive values")
    if args.duration <= 0:
        parser.error("--duration must be positive")
    if args.warmup < 0:
        parser.error("--warmup cannot be negative")
    if args.repeat <= 0:
        parser.error("--repeat must be positive")
    if args.workers <= 0:
        parser.error("--workers must be positive")
    return args


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    build_order_server(args)

    binary = order_server_binary(args)
    if not binary.exists():
        print(f"order server binary not found: {binary}", file=sys.stderr)
        print("build it with: make -C server", file=sys.stderr)
        return 2

    root_dir = args.results_dir / timestamp()
    root_dir.mkdir(parents=True, exist_ok=True)
    print(f"writing experiment outputs under {root_dir}", flush=True)

    for spec in iter_run_specs(args.scenario_list, args.rate_list, args.repeat):
        run_one(args, root_dir, spec)

    print(f"wrote aggregate summary: {root_dir / 'summary.csv'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
