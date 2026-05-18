# Phase 0: docs-update

## 사전 준비

먼저 아래 문서들을 반드시 읽고 프로젝트의 전체 아키텍처와 설계 의도를 완전히 이해하라:

- `tasks/1-latency-lab/artifacts/01-initial-plan.md`
- `tasks/1-latency-lab/artifacts/02-clarify.md`
- `tasks/1-latency-lab/artifacts/03-context.md`

이번 phase는 구현 전 문서 고정 작업이다. 아직 이전 phase 산출물은 없다.

## 작업 내용

`docs/` 디렉토리를 만들고 다음 문서를 생성하라.

- `docs/spec.md`
- `docs/architecture.md`

`docs/spec.md`에는 다음을 포함하라.

- 프로젝트명: Financial Order Latency Lab
- 한 줄 목표: C 주문 서버에서 CPU/I/O/GPU 자원 경합이 p99 latency에 미치는 영향을 측정한다.
- MVP 범위: C TCP 주문 서버, Python GPU TCP server, Python load generator, CSV 결과, PNG 그래프, README.
- 제외 범위: 실제 매칭 엔진, DB, 인증, UI, fraud accuracy, Kubernetes, Prometheus/Grafana, O_DIRECT.
- 시나리오: baseline, cpu-contention, sync-log, gpu-scoring, combined, mitigated.
- 핵심 지표: p50, p95, p99, max latency, throughput, iowait, CPU run queue, GPU utilization.
- 실험 원칙: duration 60s, warmup 10s, repeat 3회, rate 50/100/200 rps 기본.

`docs/architecture.md`에는 다음을 포함하라.

- 전체 흐름: load generator -> C order server -> optional Python GPU scoring server -> CSV/transaction log.
- TCP line protocol 개요.
- 디렉토리 구조.
- C 서버 주요 모듈 역할.
- Python 도구 역할.
- Linux/B200 서버에서 최종 측정한다는 환경 가정.

README는 아직 대규모로 수정하지 말고, docs가 이 프로젝트의 기준 문서임을 짧게 연결하는 정도만 허용한다.

## Acceptance Criteria

```bash
Test-Path docs/spec.md
Test-Path docs/architecture.md
Select-String -Path docs/spec.md -Pattern "p99 latency"
Select-String -Path docs/architecture.md -Pattern "TCP line protocol"
```

## AC 검증 방법

위 AC 커맨드를 PowerShell에서 실행하라. 모두 통과하면 `tasks/1-latency-lab/index.json`의 phase 0 status를 `"completed"`로 변경하라.
수정 3회 이상 시도해도 실패하면 status를 `"error"`로 변경하고, 에러 내용을 index.json의 해당 phase에 `"error_message"` 필드로 기록하라.

## 주의사항

- 구현 코드는 만들지 마라. 이 phase는 문서만 생성한다.
- `docs-diff.md`는 만들지 마라. runner가 phase 0 완료 후 자동 생성한다.
- 프로젝트를 과하게 포장하지 말고, 학부 OS MVP로 가능한 범위만 문서화하라.
