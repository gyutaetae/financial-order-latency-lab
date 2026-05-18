# 운영체제 프로젝트 소개: Financial Order Latency Lab

이번 운영체제 프로젝트에서는 금융 주문 처리 서버의 `p99 latency`가 CPU/I/O/GPU 자원 경합에 따라 어떻게 변하는지 측정했습니다.

## 주제 선정 이유

금융 시스템에서는 평균 응답시간보다 tail latency가 중요합니다. 대부분의 주문은 빠르게 처리되더라도 p99 구간의 일부 주문이 늦어지면 실시간 거래 시스템에서는 문제가 될 수 있습니다.

그래서 단순한 웹 서비스 구현이 아니라, 운영체제 수업에서 배운 CPU scheduling, blocking I/O, 파일 flush, 자원 경합 개념을 금융 주문 처리 흐름에 연결했습니다.

## 구현한 것

- TCP 기반 주문 서버
- 고정 request rate 부하 생성기
- PyTorch CUDA 기반 GPU risk scoring server
- CPU risk check 시뮬레이션
- transaction log flush 시뮬레이션
- Windows CPU/disk/GPU metric collector
- p50/p95/p99 latency와 throughput 그래프 생성

## 실험 시나리오

| Scenario | 설명 |
| --- | --- |
| baseline | 기본 주문 처리 |
| cpu-contention | CPU 계산 부하 추가 |
| sync-log | 거래 로그 fsync 추가 |
| gpu-scoring | GPU risk scoring 호출 추가 |
| combined | CPU + log + GPU 동시 적용 |
| mitigated | 일부 완화 전략 적용 |

## 결과 요약

100 rps 기준 평균 p99 latency는 다음과 같았습니다.

| Scenario | Avg p99 |
| --- | ---: |
| baseline | 25.60 ms |
| cpu-contention | 29.59 ms |
| sync-log | 27.78 ms |
| gpu-scoring | 45.11 ms |
| combined | 48.36 ms |
| mitigated | 46.70 ms |

결과적으로 GPU scoring을 주문 처리 critical path에 넣었을 때 p99 latency가 크게 증가했고, CPU/I/O/GPU를 모두 적용한 combined scenario에서 가장 높은 tail latency가 나타났습니다.

## 운영체제 과목에서 강조할 점

이 프로젝트는 AI 모델 정확도보다 시스템 성능 분석에 초점을 맞췄습니다.

- CPU-bound 작업이 요청 처리 thread를 오래 점유하면 tail latency가 증가합니다.
- 동기식 로그 flush는 파일 시스템 I/O를 요청 경로에 포함시켜 latency를 증가시킬 수 있습니다.
- GPU를 사용하더라도 외부 inference 결과를 기다리는 구조라면 주문 서버의 p99 latency가 증가할 수 있습니다.
- 같은 조건을 3회 반복하고 평균값과 최악값을 함께 비교했습니다.

## 한계

이번 실험은 Windows 로컬 PC에서 수행했습니다. Linux의 `iowait`, `run queue`, `cgroup`, `ionice`를 직접 측정하지 못했기 때문에 Windows proxy metric을 사용했습니다. 추후 Linux 서버에서 같은 실험을 반복하면 더 정확한 운영체제 지표를 얻을 수 있습니다.

## 결론

이 프로젝트를 통해 실시간 금융 시스템에서는 기능 구현뿐 아니라 CPU, I/O, GPU 자원 경합이 p99 latency에 미치는 영향을 함께 고려해야 한다는 점을 확인했습니다.
