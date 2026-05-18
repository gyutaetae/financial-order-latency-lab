#!/usr/bin/env python3
"""Collect Windows-local CPU, disk, and NVIDIA GPU metrics as CSV."""

from __future__ import annotations

import argparse
import csv
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


def gpu_util_percent() -> str:
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        )
        return result.stdout.splitlines()[0].strip()
    except Exception:
        return "NA"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Collect Windows metrics for Financial Order Latency Lab")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--scenario", default="")
    parser.add_argument("--run", default="")
    parser.add_argument("--rate", default="")
    args = parser.parse_args(argv)

    try:
        import psutil  # type: ignore
    except ImportError:
        print("psutil is required. Install it with: python -m pip install psutil")
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)
    cpu_count = os.cpu_count() or 1
    prev_disk = psutil.disk_io_counters()
    prev_time = time.monotonic()
    psutil.cpu_percent(interval=None)

    with args.output.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "timestamp",
                "scenario",
                "run",
                "rate",
                "run_queue",
                "iowait_percent",
                "gpu_util_percent",
            ],
        )
        writer.writeheader()
        while True:
            time.sleep(args.interval)
            now = time.monotonic()
            cpu_percent = psutil.cpu_percent(interval=None)
            disk = psutil.disk_io_counters()
            elapsed = max(0.001, now - prev_time)

            disk_busy = "NA"
            if disk is not None and prev_disk is not None and hasattr(disk, "busy_time"):
                busy_delta_ms = max(0, getattr(disk, "busy_time") - getattr(prev_disk, "busy_time"))
                disk_busy = f"{min(100.0, busy_delta_ms / (elapsed * 1000.0) * 100.0):.2f}"
            elif disk is not None and prev_disk is not None:
                write_delta = max(0, disk.write_bytes - prev_disk.write_bytes)
                write_mib_s = write_delta / elapsed / (1024.0 * 1024.0)
                disk_busy = f"{min(100.0, write_mib_s * 10.0):.2f}"

            writer.writerow(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "scenario": args.scenario,
                    "run": args.run,
                    "rate": args.rate,
                    "run_queue": f"{cpu_percent / 100.0 * cpu_count:.2f}",
                    "iowait_percent": disk_busy,
                    "gpu_util_percent": gpu_util_percent(),
                }
            )
            f.flush()
            prev_disk = disk
            prev_time = now


if __name__ == "__main__":
    raise SystemExit(main())
