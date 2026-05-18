#!/usr/bin/env python3
"""Fixed-rate TCP load generator for the C order server."""

from __future__ import annotations

import argparse
import csv
import math
import socket
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


REGIONS = ("KR", "US", "JP", "SG", "EU")
MERCHANTS = ("broker", "exchange", "wallet", "card", "settlement")


@dataclass(frozen=True)
class RequestPlan:
    request_id: int
    scheduled_at: float
    record: bool
    line: str


@dataclass(frozen=True)
class RequestResult:
    request_id: int
    scheduled_at: float
    sent_at: float
    record: bool
    success: bool
    latency_us: int
    server_latency_us: str
    risk_score: str
    error: str


def build_order(request_id: int, scenario: str) -> str:
    user_id = f"user{request_id % 10000:04d}"
    amount = 25.0 + float((request_id * 37) % 20000) / 10.0
    balance = 1000.0 + float((request_id * 97) % 100000) / 10.0
    tx_count = 1 + (request_id * 13) % 5000
    region = REGIONS[request_id % len(REGIONS)]
    merchant = MERCHANTS[(request_id + len(scenario)) % len(MERCHANTS)]
    return f"ORDER {user_id} {amount:.2f} {balance:.2f} {tx_count} {region} {merchant}\n"


def send_order(host: str, port: int, plan: RequestPlan, timeout: float) -> RequestResult:
    now = time.monotonic()
    if plan.scheduled_at > now:
        time.sleep(plan.scheduled_at - now)

    sent_at = time.time()
    start = time.monotonic_ns()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(plan.line.encode("ascii"))
            response = read_line(sock, timeout)
        latency_us = (time.monotonic_ns() - start) // 1000
        parts = response.split()
        if len(parts) >= 3 and parts[0] == "OK":
            return RequestResult(
                request_id=plan.request_id,
                scheduled_at=plan.scheduled_at,
                sent_at=sent_at,
                record=plan.record,
                success=True,
                latency_us=int(latency_us),
                server_latency_us=parts[1],
                risk_score=parts[2],
                error="",
            )
        return failed_result(plan, sent_at, latency_us, response.replace(",", " "))
    except OSError as exc:
        latency_us = (time.monotonic_ns() - start) // 1000
        return failed_result(plan, sent_at, latency_us, exc.__class__.__name__)


def read_line(sock: socket.socket, timeout: float) -> str:
    sock.settimeout(timeout)
    chunks: list[bytes] = []
    while True:
        data = sock.recv(1)
        if not data:
            break
        if data == b"\n":
            break
        if data != b"\r":
            chunks.append(data)
    return b"".join(chunks).decode("utf-8", errors="replace").strip()


def failed_result(plan: RequestPlan, sent_at: float, latency_us: int, error: str) -> RequestResult:
    return RequestResult(
        request_id=plan.request_id,
        scheduled_at=plan.scheduled_at,
        sent_at=sent_at,
        record=plan.record,
        success=False,
        latency_us=int(latency_us),
        server_latency_us="",
        risk_score="",
        error=error,
    )


def percentile(values: list[int], pct: float) -> int:
    if not values:
        return 0
    sorted_values = sorted(values)
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (len(sorted_values) - 1) * pct
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return sorted_values[low]
    blended = sorted_values[low] + (sorted_values[high] - sorted_values[low]) * (rank - low)
    return int(round(blended))


def build_plans(rate: float, duration: float, warmup: float, scenario: str) -> list[RequestPlan]:
    total_seconds = duration + warmup
    total_requests = int(math.ceil(total_seconds * rate))
    start = time.monotonic() + 0.2
    plans = []
    for request_id in range(total_requests):
        offset = request_id / rate
        plans.append(
            RequestPlan(
                request_id=request_id,
                scheduled_at=start + offset,
                record=offset >= warmup,
                line=build_order(request_id, scenario),
            )
        )
    return plans


def run_once(args: argparse.Namespace, run_number: int) -> tuple[Path, dict[str, object]]:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_path = out_dir / f"raw_{args.scenario}_rate{format_rate(args.rate)}_run{run_number}.csv"

    plans = build_plans(args.rate, args.duration, args.warmup, args.scenario)
    max_workers = max(1, min(256, int(args.rate) + 8))
    results: list[RequestResult] = []

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(send_order, args.host, args.port, plan, args.timeout) for plan in plans]
        for future in as_completed(futures):
            results.append(future.result())

    results.sort(key=lambda item: item.request_id)
    recorded = [item for item in results if item.record]
    successes = [item for item in recorded if item.success]
    success_latencies = [item.latency_us for item in successes]

    with raw_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "scenario",
                "run",
                "request_id",
                "sent_at",
                "success",
                "latency_us",
                "server_latency_us",
                "risk_score",
                "error",
            ],
        )
        writer.writeheader()
        for item in recorded:
            writer.writerow(
                {
                    "scenario": args.scenario,
                    "run": run_number,
                    "request_id": item.request_id,
                    "sent_at": f"{item.sent_at:.6f}",
                    "success": int(item.success),
                    "latency_us": item.latency_us,
                    "server_latency_us": item.server_latency_us,
                    "risk_score": item.risk_score,
                    "error": item.error,
                }
            )

    success_count = len(successes)
    failed_count = len(recorded) - success_count
    summary = {
        "scenario": args.scenario,
        "run": run_number,
        "rate": args.rate,
        "duration": args.duration,
        "warmup": args.warmup,
        "total_requests": len(recorded),
        "success": success_count,
        "failed": failed_count,
        "p50_us": percentile(success_latencies, 0.50),
        "p95_us": percentile(success_latencies, 0.95),
        "p99_us": percentile(success_latencies, 0.99),
        "max_us": max(success_latencies) if success_latencies else 0,
        "throughput_rps": success_count / args.duration if args.duration > 0 else 0.0,
    }
    return raw_path, summary


def append_summary(out_dir: Path, rows: list[dict[str, object]]) -> Path:
    summary_path = out_dir / "summary.csv"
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
    ]
    write_header = not summary_path.exists()
    with summary_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return summary_path


def format_rate(rate: float) -> str:
    return str(int(rate)) if rate.is_integer() else str(rate).replace(".", "_")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fixed-rate TCP order load generator")
    parser.add_argument("--host", default="127.0.0.1", help="order server host")
    parser.add_argument("--port", type=int, default=9000, help="order server port")
    parser.add_argument("--scenario", default="baseline", help="scenario label for output CSV")
    parser.add_argument("--rate", type=float, default=50.0, help="fixed request rate in requests/sec")
    parser.add_argument("--duration", type=float, default=60.0, help="measured duration in seconds")
    parser.add_argument("--warmup", type=float, default=10.0, help="warmup duration in seconds")
    parser.add_argument("--repeat", type=int, default=1, help="number of repeated runs")
    parser.add_argument("--out-dir", default="results", help="output directory")
    parser.add_argument("--timeout", type=float, default=5.0, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.rate <= 0:
        parser.error("--rate must be positive")
    if args.duration <= 0:
        parser.error("--duration must be positive")
    if args.warmup < 0:
        parser.error("--warmup cannot be negative")
    if args.repeat <= 0:
        parser.error("--repeat must be positive")
    return args


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    summaries: list[dict[str, object]] = []
    for run_number in range(1, args.repeat + 1):
        raw_path, summary = run_once(args, run_number)
        summaries.append(summary)
        print(f"wrote {raw_path}")
    summary_path = append_summary(Path(args.out_dir), summaries)
    print(f"wrote {summary_path}")
    if summaries:
        p99_values = [int(row["p99_us"]) for row in summaries]
        print(
            f"scenario={args.scenario} runs={len(summaries)} "
            f"p99_us_median={statistics.median(p99_values):.0f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
