# 금융 주문 서버의 p99 latency는 어떤 자원 경합에서 무너질까?

## 프로젝트 개요

운영체제 수업 프로젝트로 `Financial Order Latency Lab`을 만들었다. 목표는 금융 주문 처리 서버에서 CPU 계산, 거래 로그 flush, GPU risk scoring이 동시에 들어왔을 때 평균 latency가 아니라 `p99 latency`가 어떻게 변하는지 측정하는 것이다.

금융 시스템에서는 평균 응답시간보다 tail latency가 중요하다. 대부분의 요청이 빠르게 처리되더라도 일부 주문이 늦게 응답하면 사용자 경험, 주문 타이밍, 장애 대응 관점에서 문제가 된다.

## 실험 구조

주문 요청은 TCP line protocol로 보냈다.

```text
ORDER user_id amount balance tx_count region merchant
```

주문 서버는 scenario에 따라 다음 작업을 수행한다.

- CPU risk check: 주문마다 반복 계산 수행
- sync log: 거래 로그 append 후 fsync
- GPU scoring: PyTorch CUDA server에 risk score 요청
- combined: CPU + sync log + GPU call 동시 적용
- mitigated: CPU work 축소, log batching 적용

부하 생성기는 고정 request rate로 요청을 보내고, 각 scenario/rate 조합을 3회 반복했다.

## 실험 환경

| 항목 | 값 |
| --- | --- |
| OS | Windows 11 |
| GPU | NVIDIA GeForce GTX 1060 6GB |
| Python | 3.13.12 |
| PyTorch | 2.12.0+cu126 |
| GPU backend | CUDA |

원래 설계는 Linux에서 `iowait`, `run queue`, `cgroup`, `ionice`까지 측정하는 것이었지만, 이번에는 로컬 Windows 환경에서 재현 가능한 실험으로 범위를 줄였다. Windows에는 Linux의 `iowait/run queue`가 같은 의미로 존재하지 않기 때문에, CPU/disk pressure proxy metric을 사용했다.

## 주요 결과

100 rps 기준 평균 p99는 다음과 같았다.

| Scenario | Avg p99 | Worst p99 |
| --- | ---: | ---: |
| baseline | 25.60 ms | 26.11 ms |
| cpu-contention | 29.59 ms | 29.96 ms |
| sync-log | 27.78 ms | 27.84 ms |
| gpu-scoring | 45.11 ms | 46.12 ms |
| combined | 48.36 ms | 49.02 ms |
| mitigated | 46.70 ms | 49.71 ms |

가장 큰 변화는 GPU scoring을 주문 처리 critical path에 넣었을 때 나타났다. baseline p99는 25.60ms였고, gpu-scoring p99는 45.11ms였다. GPU 자체가 느리다기보다, 주문 서버가 외부 scoring 서버와 통신하고 inference 결과를 기다리는 시간이 tail latency에 반영된 것이다.

combined scenario는 p99 48.36ms로 가장 높았다. CPU 계산, log flush, GPU call이 각각 조금씩만 추가되어도, p99에서는 누적 효과가 크게 보였다.

mitigated scenario에서는 log batching과 CPU work 축소를 적용했다. disk pressure는 줄었지만 p99는 46.70ms로 제한적으로만 개선됐다. 이 결과는 이번 로컬 실험에서는 disk보다 GPU scoring call과 request-per-connection 구조가 더 큰 병목이었음을 보여준다.

## 운영체제 관점 해석

이 프로젝트에서 중요한 운영체제 개념은 세 가지다.

첫째, CPU-bound 작업은 요청 처리 thread가 CPU를 오래 점유하게 만든다. 부하가 커질수록 대기 시간이 늘고, 평균보다 p95/p99에서 먼저 악화가 보인다.

둘째, 동기식 로그 flush는 파일 시스템과 디스크 I/O를 요청 경로에 끌어들인다. 금융 시스템에서는 거래 로그 내구성이 중요하지만, 매 요청마다 flush하면 tail latency가 증가할 수 있다.

셋째, GPU inference는 계산을 GPU로 넘기더라도 주문 서버 입장에서는 외부 작업 완료를 기다리는 blocking dependency가 된다. GPU utilization이 아주 높지 않아도 p99가 올라갈 수 있다.

## 금융 포트폴리오 관점 해석

이 프로젝트의 장점은 금융 도메인을 단순히 이름만 붙인 것이 아니라, 주문 처리, risk scoring, transaction log, p99 latency라는 실제 백엔드 관심사를 실험으로 연결했다는 점이다.

면접에서 이 프로젝트를 설명한다면 이렇게 말할 수 있다.

> 실시간 금융 주문 처리에서는 평균 latency보다 p99가 중요하다고 보고, CPU risk check, 동기식 거래 로그, GPU risk scoring이 주문 응답 p99에 미치는 영향을 시나리오별로 측정했습니다. 단순 기능 구현보다 운영체제 자원 경합과 tail latency를 수치로 분석하는 데 초점을 뒀습니다.

## 한계와 확장

이번 결과는 Windows 로컬 GTX 1060 환경에서 측정한 것이다. Linux의 정확한 `iowait`, `run queue`, `cgroup`, `ionice` 효과를 측정하려면 Linux 서버에서 재실험해야 한다.

다음 확장 방향은 명확하다.

- Linux에서 `mpstat`, `iostat`, `pidstat`로 system metric 재측정
- C 주문 서버로 동일 실험 재수행
- log batching 크기별 p99 비교
- GPU batch size별 throughput/p99 trade-off 비교

이번 MVP의 핵심은 완벽한 운영 환경 구현이 아니라, 금융 실시간 시스템에서 p99 latency가 왜 중요한지 운영체제 실험으로 설명할 수 있게 만든 것이다.
