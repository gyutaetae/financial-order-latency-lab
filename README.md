# Financial Order Latency Lab

금융 실시간 주문 처리 서버에서 CPU 계산, 동기식 거래 로그 flush, GPU risk scoring이 `p99 latency`에 어떤 영향을 주는지 측정한 운영체제 성능 분석 프로젝트입니다.

이 프로젝트는 fraud model의 정확도를 높이는 AI 프로젝트가 아닙니다. 중심 질문은 하나입니다.

> 주문 처리 서버의 tail latency를 악화시키는 자원 경합은 무엇이고, 완화 전략은 p99 latency를 얼마나 회복시키는가?

## Why This Project

### 운영체제 과목 관점

- CPU-bound 작업이 많아질 때 요청 처리 latency가 증가하는지 측정합니다.
- 거래 로그를 동기식으로 flush할 때 disk pressure와 p99 latency가 어떻게 변하는지 봅니다.
- GPU inference 호출이 주문 처리 critical path에 들어올 때 tail latency가 얼마나 증가하는지 확인합니다.
- 같은 request rate에서 3회 반복 측정해 평균값과 최악값을 비교합니다.

### 금융 포트폴리오 관점

- 금융 주문 서버는 평균 latency보다 `p99 latency`가 중요합니다.
- 주문 검증, risk scoring, 거래 로그 기록은 실제 금융 백엔드에서 자주 등장하는 흐름입니다.
- 단순 CRUD가 아니라 성능 측정, 병목 분석, 실험 설계, 결과 해석을 보여줍니다.

## Architecture

```text
loadtest/client.py
        |
        v
server/windows_order_server.py
   | CPU risk check
   | optional transaction log + fsync
   | optional GPU risk scoring call
        |
        v
gpu_server/server.py  -> PyTorch CUDA on local NVIDIA GPU

scripts/collect_windows_metrics.py -> CPU/disk/GPU metrics
analysis/plot_results.py           -> PNG graphs
```

Linux용 C 서버도 포함되어 있지만, 이번 결과는 Windows 11 로컬 PC에서 재현 가능한 Python 서버로 측정했습니다.

## Environment

| Item | Value |
| --- | --- |
| OS | Windows 11 |
| GPU | NVIDIA GeForce GTX 1060 6GB |
| Driver / CUDA runtime | NVIDIA driver 560.94 / CUDA 12.6 |
| Python | 3.13.12 |
| PyTorch | 2.12.0+cu126 |
| GPU backend | CUDA enabled |

Windows에는 Linux의 `iowait`와 `run queue`가 같은 의미로 존재하지 않습니다. 그래서 이 README의 `disk pressure`와 `CPU pressure`는 Windows proxy metric입니다. 운영체제 과목 관점에서는 이 제한을 명확히 밝히고, 개념 설명은 CPU scheduling, blocking I/O, tail latency 중심으로 해석합니다.

## Scenarios

| Scenario | What it does |
| --- | --- |
| `baseline` | 최소 주문 처리만 수행 |
| `cpu-contention` | 주문마다 CPU risk check 반복 계산 증가 |
| `sync-log` | 주문마다 transaction log append + fsync |
| `gpu-scoring` | 주문마다 PyTorch CUDA scoring server 호출 |
| `combined` | CPU 계산 + sync log + GPU scoring 동시 적용 |
| `mitigated` | CPU work 축소 + log batching + GPU scoring 유지 |

## Run

Install dependencies:

```powershell
python -m pip install matplotlib psutil
python -m pip install --force-reinstall torch --index-url https://download.pytorch.org/whl/cu126
```

Check CUDA:

```powershell
python - <<'PY'
import torch
print(torch.__version__)
print(torch.cuda.is_available())
print(torch.cuda.get_device_name(0))
PY
```

Run the Windows experiment:

```powershell
python scripts\run_windows_experiment.py `
  --scenarios baseline,cpu-contention,sync-log,gpu-scoring,combined,mitigated `
  --rates 50,100 `
  --duration 6 `
  --warmup 2 `
  --repeat 3 `
  --gpu-batch-size 64 `
  --results-dir results
```

Generate graphs:

```powershell
python analysis\plot_results.py results\windows-20260518-164129 --out-dir results\windows-20260518-164129\plots
```

## Results

실험은 각 scenario/rate 조합을 3회 반복했습니다. 아래 표는 `100 rps` 기준 평균값입니다.

| Scenario | Avg p50 | Avg p95 | Avg p99 | Worst p99 | Throughput | CPU pressure | Disk pressure | GPU util |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline | 9.55 ms | 23.53 ms | 25.60 ms | 26.11 ms | 100.0 rps | 4.81 | 23.12 | 3.4% |
| cpu-contention | 17.52 ms | 27.43 ms | 29.59 ms | 29.96 ms | 100.0 rps | 1.83 | 21.72 | 2.9% |
| sync-log | 16.87 ms | 26.29 ms | 27.78 ms | 27.84 ms | 100.0 rps | 0.82 | 10.70 | 2.5% |
| gpu-scoring | 27.59 ms | 43.14 ms | 45.11 ms | 46.12 ms | 100.0 rps | 1.86 | 5.14 | 2.9% |
| combined | 33.23 ms | 46.61 ms | 48.36 ms | 49.02 ms | 99.9 rps | 1.42 | 10.95 | 2.3% |
| mitigated | 30.86 ms | 43.66 ms | 46.70 ms | 49.71 ms | 100.0 rps | 1.20 | 1.49 | 2.3% |

### Key Takeaways

1. `gpu-scoring`이 baseline 대비 p99를 `25.60 ms -> 45.11 ms`로 증가시켰습니다. GPU 연산 자체보다 주문 처리 critical path에 외부 scoring 호출이 추가된 영향이 큽니다.
2. `combined`는 p99 `48.36 ms`로 가장 높은 평균 tail latency를 보였습니다. CPU 계산, log flush, GPU call이 같은 요청 경로에 들어가면 tail이 누적됩니다.
3. `mitigated`는 disk pressure를 `10.95 -> 1.49`로 낮췄지만 p99 개선은 제한적이었습니다. 이 실험에서는 disk보다 GPU call과 Python request-per-connection overhead가 더 큰 병목이었습니다.
4. Windows 로컬 실험에서는 Linux `iowait/run queue`를 직접 측정하지 못하므로 proxy metric으로 해석해야 합니다. 최종 OS 실험으로 확장한다면 Linux에서 `mpstat`, `iostat`, `pidstat`, `cgroup`을 사용해 재측정하는 것이 더 정확합니다.

## Graphs

### Scenario Latency

![Latency percentiles by scenario](results/windows-20260518-164129/plots/latency_percentiles_by_scenario.png)

### Throughput

![Throughput by scenario](results/windows-20260518-164129/plots/throughput_by_scenario.png)

### CPU Pressure vs p99

![CPU pressure vs p99 latency](results/windows-20260518-164129/plots/run_queue_vs_p99_latency.png)

### Disk Pressure vs p99

![Disk pressure vs p99 latency](results/windows-20260518-164129/plots/iowait_vs_p99_latency.png)

### GPU Util vs p99

![GPU util vs order latency](results/windows-20260518-164129/plots/gpu_util_vs_order_latency.png)

### Mitigation

![Mitigation before after p99](results/windows-20260518-164129/plots/mitigation_before_after_p99.png)

### Throughput vs p99

![Throughput vs p99 by rate](results/windows-20260518-164129/plots/throughput_vs_p99_by_rate.png)

## Repository Map

```text
server/windows_order_server.py      Windows-local order server used for this result
server/*.c                          Linux/POSIX C order server MVP
gpu_server/server.py                PyTorch CUDA scoring TCP server
loadtest/client.py                  Fixed-rate TCP load generator
scripts/run_windows_experiment.py   Windows experiment runner
scripts/collect_windows_metrics.py  Windows CPU/disk/GPU metric collector
analysis/plot_results.py            CSV -> PNG graph generator
docs/blog-post.md                   Blog-style write-up
docs/cafe-post.md                   Short class/cafe post
results/windows-20260518-164129/    Actual Windows measurement output
```

## Limitations

- Windows metric names are not identical to Linux OS metrics. `CPU pressure` and `disk pressure` are proxy values.
- The Windows server uses Python for easy local reproduction. The repository also includes a Linux C server for the original OS-oriented design.
- GTX 1060 is much smaller than the originally planned B200 environment, so the result should be interpreted as local reproduction, not production-scale performance.
- The model is intentionally simple. Model accuracy is out of scope because the project is about system latency.
