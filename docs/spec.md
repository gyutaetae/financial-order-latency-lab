# Financial Order Latency Lab Specification

## Project

Financial Order Latency Lab

## Goal

C 주문 서버에서 CPU/I/O/GPU 자원 경합이 p99 latency에 미치는 영향을 측정한다.

## MVP Scope

- C TCP 주문 서버
- Python GPU TCP server
- Python load generator
- CSV 결과
- PNG 그래프
- README

## Out of Scope

- 실제 매칭 엔진
- DB
- 인증
- UI
- fraud accuracy
- Kubernetes
- Prometheus/Grafana
- O_DIRECT

## Scenarios

| Scenario | Purpose |
| --- | --- |
| baseline | 기본 주문 처리 latency 기준선을 측정한다. |
| cpu-contention | CPU risk check 반복 계산이 tail latency에 주는 영향을 측정한다. |
| sync-log | transaction log append와 fsync가 p99 latency에 주는 영향을 측정한다. |
| gpu-scoring | Python GPU scoring server 호출이 주문 처리 latency에 주는 영향을 측정한다. |
| combined | CPU/I/O/GPU 경합이 함께 있을 때 tail latency가 어떻게 악화되는지 측정한다. |
| mitigated | log batching, 낮은 priority, worker/rate 조정 같은 완화 설정의 효과를 측정한다. |

## Metrics

- p50 latency
- p95 latency
- p99 latency
- max latency
- throughput
- iowait
- CPU run queue
- GPU utilization

## Experiment Rules

- duration: 60s
- warmup: 10s
- repeat: 3회
- 기본 request rate: 50, 100, 200 rps
- 최종 성능 수치는 Linux/B200 서버에서 측정한다.
- Windows/WSL 결과는 개발 확인용으로만 사용한다.
- 결과는 request 단위 raw latency CSV와 run 단위 summary CSV로 분리한다.

## Protocol Summary

Order server request:

```text
ORDER user_id amount balance tx_count region merchant
```

Order server response:

```text
OK latency_us risk_score
ERR reason
```

GPU scoring request:

```text
SCORE amount hour avg_amount region merchant balance tx_count
```

GPU scoring response:

```text
SCORE value latency_us
ERR reason
```
