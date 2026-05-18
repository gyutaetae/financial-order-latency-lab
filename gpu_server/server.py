#!/usr/bin/env python3
"""TCP GPU scoring server for Financial Order Latency Lab."""

from __future__ import annotations

import argparse
import hashlib
import math
import socketserver
import sys
import time
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ScoreRequest:
    amount: float
    hour: int
    avg_amount: float
    region: str
    merchant: str
    balance: float
    tx_count: int


class Scorer:
    def __init__(self, batch_size: int) -> None:
        self.batch_size = max(1, batch_size)
        self.torch = None
        self.model = None
        self.device = None
        self._try_init_cuda_model()

    def _try_init_cuda_model(self) -> None:
        try:
            import torch  # type: ignore
        except Exception:
            return

        if not torch.cuda.is_available():
            return

        torch.manual_seed(42)
        self.device = torch.device("cuda")
        self.model = torch.nn.Sequential(
            torch.nn.Linear(7, 16),
            torch.nn.ReLU(),
            torch.nn.Linear(16, 8),
            torch.nn.ReLU(),
            torch.nn.Linear(8, 1),
            torch.nn.Sigmoid(),
        ).to(self.device)
        self.model.eval()
        self.torch = torch

    @property
    def backend(self) -> str:
        return "cuda" if self.model is not None else "cpu-fallback"

    def score(self, req: ScoreRequest) -> float:
        features = self._features(req)
        if self.model is not None and self.torch is not None and self.device is not None:
            return self._cuda_score(features)
        return self._cpu_score(features, req.region, req.merchant)

    def _features(self, req: ScoreRequest) -> list[float]:
        region_hash = stable_bucket(req.region, 16) / 15.0
        merchant_hash = stable_bucket(req.merchant, 32) / 31.0
        return [
            min(req.amount / 10000.0, 10.0),
            req.hour / 23.0 if req.hour > 0 else 0.0,
            min(req.avg_amount / 10000.0, 10.0),
            region_hash,
            merchant_hash,
            min(req.balance / 100000.0, 10.0),
            min(req.tx_count / 10000.0, 10.0),
        ]

    def _cuda_score(self, features: list[float]) -> float:
        assert self.torch is not None
        with self.torch.no_grad():
            row = self.torch.tensor(features, dtype=self.torch.float32, device=self.device)
            batch = row.repeat(self.batch_size, 1)
            value = self.model(batch).mean().item()
            self.torch.cuda.synchronize()
            return float(value)

    @staticmethod
    def _cpu_score(features: list[float], region: str, merchant: str) -> float:
        weighted = (
            features[0] * 1.7
            + features[1] * 0.4
            + features[2] * 1.2
            + features[3] * 0.8
            + features[4] * 0.9
            - features[5] * 0.5
            + features[6] * 0.3
        )
        salt = stable_bucket(f"{region}:{merchant}", 1000) / 1000.0
        return 1.0 / (1.0 + math.exp(-(weighted + salt - 2.0)))


class ScoreHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        scorer: Scorer = self.server.scorer  # type: ignore[attr-defined]
        for raw in self.rfile:
            start = time.monotonic_ns()
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                req = parse_score_request(line)
                score = scorer.score(req)
                latency_us = (time.monotonic_ns() - start) // 1000
                self.wfile.write(f"SCORE {score:.6f} {latency_us}\n".encode("ascii"))
                self.wfile.flush()
            except ValueError as exc:
                self.wfile.write(f"ERR {exc}\n".encode("ascii", errors="replace"))
                self.wfile.flush()


class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], handler_cls: type[ScoreHandler], scorer: Scorer) -> None:
        super().__init__(server_address, handler_cls)
        self.scorer = scorer


def stable_bucket(value: str, modulo: int) -> int:
    digest = hashlib.sha256(value.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % modulo


def parse_score_request(line: str) -> ScoreRequest:
    parts = line.split()
    if len(parts) != 8 or parts[0] != "SCORE":
        raise ValueError("bad_request")
    try:
        return ScoreRequest(
            amount=float(parts[1]),
            hour=int(parts[2]),
            avg_amount=float(parts[3]),
            region=parts[4],
            merchant=parts[5],
            balance=float(parts[6]),
            tx_count=int(parts[7]),
        )
    except ValueError as exc:
        raise ValueError("bad_number") from exc


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="TCP GPU scoring server")
    parser.add_argument("--host", default="127.0.0.1", help="listen host")
    parser.add_argument("--port", type=int, default=9100, help="listen port")
    parser.add_argument("--batch-size", type=int, default=1, help="CUDA inference batch size")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    scorer = Scorer(args.batch_size)
    with ThreadedTCPServer((args.host, args.port), ScoreHandler, scorer) as server:
        print(
            f"gpu scoring server listening on {args.host}:{args.port} "
            f"backend={scorer.backend} batch_size={scorer.batch_size}",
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
