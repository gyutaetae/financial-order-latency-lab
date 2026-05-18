# Financial Order Latency Lab

금융 실시간 시스템 성능 분석 프로젝트입니다. C 기반 주문 처리 서버에서 CPU 계산, 동기식 transaction log, GPU scoring 호출, OS 자원 경합이 `p99 latency`와 throughput에 어떤 영향을 주는지 측정합니다.

이 프로젝트의 중심 지표는 fraud accuracy가 아니라 `p50/p95/p99 latency`, throughput, iowait, GPU util, CPU run queue입니다. 최종 실험 수치는 Linux/B200 서버에서 채워야 하며, 이 저장소의 `results/sample/` 데이터는 README와 그래프 형식 검증용 sample입니다.

## MVP Scope

- C TCP order server
- Python GPU scoring TCP server
- Python fixed-rate load generator
- Linux system metrics collector
- Scenario runner for baseline, CPU contention, sync log, GPU scoring, combined, mitigated
- CSV result files and PNG graph generation

## Out of Scope

- 실제 금융 주문 매칭 엔진
- DB, 인증, UI, Kubernetes, Prometheus/Grafana
- fraud accuracy 개선 또는 ML 모델 품질 평가
- `O_DIRECT` 기반 스토리지 벤치마크

## Architecture

```text
load generator -> C order server -> optional Python GPU scoring server -> CSV/transaction log
```

주문 요청은 newline-delimited TCP line protocol을 사용합니다. 서버는 scenario 옵션에 따라 deterministic CPU risk work, transaction log append + fsync, GPU scoring server 호출을 수행하고, load generator는 request 단위 raw latency CSV와 run 단위 summary CSV를 남깁니다.

## Build

Linux/POSIX 환경에서 C order server를 빌드합니다.

```bash
make -C server
```

GPU scoring server는 PyTorch CUDA가 있으면 GPU를 사용하고, 없으면 CPU fallback으로 동작합니다.

```bash
python gpu_server/server.py --help
```

## Single Run

서버를 직접 실행하고 load generator로 한 scenario를 측정합니다.

```bash
./server/order_server --port 9000 --workers 4 --scenario baseline
python loadtest/client.py --host 127.0.0.1 --port 9000 --scenario baseline --rate 100 --duration 60 --warmup 10 --repeat 3 --out-dir results/manual-baseline
```

GPU scenario를 사용할 때는 GPU scoring server를 먼저 실행합니다.

```bash
python gpu_server/server.py --host 127.0.0.1 --port 9100 --batch-size 1
./server/order_server --port 9000 --workers 4 --scenario gpu-scoring --gpu-host 127.0.0.1 --gpu-port 9100
```

## Experiment

전체 scenario/rate/repeat 실험은 runner가 서버, load test, system metrics collector를 순서대로 관리합니다.

```bash
python scripts/run_experiment.py --rates 50,100,200 --duration 60 --warmup 10 --repeat 3 --results-dir results
```

Linux/B200 서버에서 최종 수치를 만들 때 권장하는 형태입니다.

```bash
python scripts/run_experiment.py \
  --scenarios baseline,cpu-contention,sync-log,gpu-scoring,combined,mitigated \
  --rates 50,100,200 \
  --duration 60 \
  --warmup 10 \
  --repeat 3 \
  --gpu-batch-size 1 \
  --results-dir results
```

## Graphs

샘플 CSV로 그래프 형식을 확인합니다.

```bash
python analysis/plot_results.py results/sample --out-dir results/sample/plots
```

실제 실험 결과 디렉터리에 대해 그래프를 생성합니다.

```bash
python analysis/plot_results.py results/20260518-153000
```

생성되는 PNG:

| Graph | Path |
| --- | --- |
| Scenario latency percentiles | `plots/latency_percentiles_by_scenario.png` |
| Scenario throughput | `plots/throughput_by_scenario.png` |
| iowait vs p99 latency | `plots/iowait_vs_p99_latency.png` |
| CPU run queue vs p99 latency | `plots/run_queue_vs_p99_latency.png` |
| GPU util vs order latency | `plots/gpu_util_vs_order_latency.png` |
| Mitigation before/after p99 | `plots/mitigation_before_after_p99.png` |
| Throughput vs p99 by rate | `plots/throughput_vs_p99_by_rate.png` |

`matplotlib`이 없으면 다음 명령으로 설치합니다.

```bash
python -m pip install matplotlib
```

## Result Table Template

아래 표는 최종 Linux/B200 실험 후 채우는 템플릿입니다. 현재 sample 수치는 실제 성능 주장이 아닙니다.

| Scenario | Rate | p50 latency | p95 latency | p99 latency | Throughput | iowait | CPU run queue | GPU util | Note |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| baseline | 100 rps | TBD | TBD | TBD | TBD | TBD | TBD | TBD | Linux/B200 final run |
| cpu-contention | 100 rps | TBD | TBD | TBD | TBD | TBD | TBD | TBD | CPU risk work enabled |
| sync-log | 100 rps | TBD | TBD | TBD | TBD | TBD | TBD | TBD | fsync transaction log |
| gpu-scoring | 100 rps | TBD | TBD | TBD | TBD | TBD | TBD | TBD | GPU scoring server enabled |
| combined | 100 rps | TBD | TBD | TBD | TBD | TBD | TBD | TBD | CPU + sync log + GPU |
| mitigated | 100 rps | TBD | TBD | TBD | TBD | TBD | TBD | TBD | batching/priority/rate mitigation |

## Repository Map

```text
server/                 C order server modules and Makefile
gpu_server/server.py    Python GPU scoring TCP server
loadtest/client.py      Fixed-rate TCP load generator
scripts/run_experiment.py
scripts/collect_sys_metrics.sh
analysis/plot_results.py
docs/spec.md
docs/architecture.md
results/sample/         Sample CSV data, not real benchmark results
```
