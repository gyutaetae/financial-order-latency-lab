#!/usr/bin/env python3
"""Windows-friendly TCP order server for local Financial Order Latency Lab runs."""

from __future__ import annotations

import argparse
import math
import os
import socket
import socketserver
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


GPU_SCENARIOS = {"gpu-scoring", "combined", "mitigated"}
LOG_SCENARIOS = {"sync-log", "combined", "mitigated"}


@dataclass(frozen=True)
class Order:
    user_id: str
    amount: float
    balance: float
    tx_count: int
    region: str
    merchant: str


def parse_order(line: str) -> Order:
    parts = line.split()
    if len(parts) != 7 or parts[0] != "ORDER":
        raise ValueError("bad_order")
    try:
        return Order(
            user_id=parts[1],
            amount=float(parts[2]),
            balance=float(parts[3]),
            tx_count=int(parts[4]),
            region=parts[5],
            merchant=parts[6],
        )
    except ValueError as exc:
        raise ValueError("bad_number") from exc


def scenario_cpu_work(scenario: str, explicit: int) -> int:
    if explicit >= 0:
        return explicit
    return {
        "baseline": 300,
        "cpu-contention": 9000,
        "sync-log": 600,
        "gpu-scoring": 600,
        "combined": 9000,
        "mitigated": 2500,
    }.get(scenario, 300)


def risk_cpu(order: Order, iterations: int) -> float:
    value = order.amount * 0.0001 + order.balance * 0.00001 + order.tx_count * 0.0003
    for i in range(iterations):
        value = math.sin(value + i * 0.00017) * math.cos(value * 0.73 + i * 0.00011) + 1.001
    return 1.0 / (1.0 + math.exp(-(value - 1.0)))


def score_gpu(order: Order, host: str, port: int, timeout: float) -> float:
    hour = int(time.localtime().tm_hour)
    avg_amount = max(1.0, order.amount * 0.8)
    line = (
        f"SCORE {order.amount:.2f} {hour} {avg_amount:.2f} "
        f"{order.region} {order.merchant} {order.balance:.2f} {order.tx_count}\n"
    )
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(line.encode("ascii"))
        response = read_line(sock)
    parts = response.split()
    if len(parts) >= 2 and parts[0] == "SCORE":
        return float(parts[1])
    raise RuntimeError(response.replace(",", " "))


def read_line(sock: socket.socket) -> str:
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


class TransactionLogger:
    def __init__(self, path: Optional[Path], fsync_every: int) -> None:
        self.path = path
        self.fsync_every = max(0, fsync_every)
        self.count = 0
        self.lock = threading.Lock()
        self.file = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.file = path.open("a", encoding="utf-8", buffering=1)

    def append(self, order: Order, score: float) -> None:
        if self.file is None:
            return
        with self.lock:
            self.count += 1
            self.file.write(
                f"{time.time():.6f},{order.user_id},{order.amount:.2f},"
                f"{order.balance:.2f},{order.tx_count},{order.region},{order.merchant},{score:.6f}\n"
            )
            if self.fsync_every and self.count % self.fsync_every == 0:
                self.file.flush()
                os.fsync(self.file.fileno())

    def close(self) -> None:
        if self.file is not None:
            self.file.flush()
            self.file.close()


class OrderHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        server: OrderServer = self.server  # type: ignore[assignment]
        with server.worker_slots:
            for raw in self.rfile:
                start = time.perf_counter_ns()
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    order = parse_order(line)
                    score = risk_cpu(order, server.cpu_work)
                    if server.use_gpu:
                        gpu_score = score_gpu(order, server.gpu_host, server.gpu_port, server.gpu_timeout)
                        score = (score + gpu_score) / 2.0
                    server.tx_logger.append(order, score)
                    latency_us = (time.perf_counter_ns() - start) // 1000
                    self.wfile.write(f"OK {latency_us} {score:.6f}\n".encode("ascii"))
                    self.wfile.flush()
                except Exception as exc:
                    self.wfile.write(f"ERR {exc.__class__.__name__}\n".encode("ascii"))
                    self.wfile.flush()


class OrderServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], args: argparse.Namespace) -> None:
        super().__init__(address, OrderHandler)
        self.scenario = args.scenario
        self.cpu_work = scenario_cpu_work(args.scenario, args.cpu_work)
        self.use_gpu = args.scenario in GPU_SCENARIOS or args.gpu
        self.gpu_host = args.gpu_host
        self.gpu_port = args.gpu_port
        self.gpu_timeout = args.gpu_timeout
        self.worker_slots = threading.BoundedSemaphore(args.workers)

        fsync_every = args.fsync_every
        if fsync_every < 0:
            fsync_every = 1 if args.scenario in {"sync-log", "combined"} else 16 if args.scenario == "mitigated" else 0
        log_file = Path(args.log_file) if args.log_file else None
        if log_file is None and args.scenario in LOG_SCENARIOS:
            log_file = Path("results") / "windows_tx.log"
        self.tx_logger = TransactionLogger(log_file, fsync_every)

    def server_close(self) -> None:
        self.tx_logger.close()
        super().server_close()


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Windows TCP order server for local experiments")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--scenario", default="baseline")
    parser.add_argument("--cpu-work", type=int, default=-1, help="override CPU risk iterations")
    parser.add_argument("--log-file", default="")
    parser.add_argument("--fsync-every", type=int, default=-1)
    parser.add_argument("--gpu", action="store_true", help="force GPU scoring call")
    parser.add_argument("--gpu-host", default="127.0.0.1")
    parser.add_argument("--gpu-port", type=int, default=9100)
    parser.add_argument("--gpu-timeout", type=float, default=5.0)
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    with OrderServer((args.host, args.port), args) as server:
        print(
            f"windows_order_server listening on {args.host}:{args.port} "
            f"scenario={args.scenario} workers={args.workers} cpu_work={server.cpu_work} "
            f"gpu={server.use_gpu}",
            file=sys.stderr,
            flush=True,
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
