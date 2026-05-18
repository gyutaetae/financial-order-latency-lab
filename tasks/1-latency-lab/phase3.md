# Phase 3: experiment-runner

## 사전 준비

먼저 아래 문서들을 반드시 읽고 프로젝트의 전체 아키텍처와 설계 의도를 완전히 이해하라:

- `docs/spec.md`
- `docs/architecture.md`
- `tasks/1-latency-lab/docs-diff.md`

그리고 이전 phase의 작업물을 반드시 확인하라:

- `server/order_server.c`
- `gpu_server/server.py`
- `loadtest/client.py`

이전 phase에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업 내용

반복 실험 실행과 Linux 시스템 지표 수집을 위한 최소 스크립트를 구현하라.

생성할 파일:

- `scripts/run_experiment.py`
- `scripts/collect_sys_metrics.sh`

`scripts/run_experiment.py` 요구사항:

- scenario 목록을 순차 실행할 수 있어야 한다.
- 기본 scenario는 `baseline`, `cpu-contention`, `sync-log`, `gpu-scoring`, `combined`, `mitigated`이다.
- 기본 rate는 `50,100,200`, duration은 `60`, warmup은 `10`, repeat는 `3`이다.
- 각 scenario/run/rate 조합별로 order server와 필요 시 gpu server를 실행하고 loadtest를 호출한다.
- MVP에서는 완전 자동 cgroup 설정이 실패해도 된다. 대신 명령어와 실패 이유를 명확히 출력한다.
- 결과 파일은 `results/<timestamp>/` 아래에 저장한다.

`scripts/collect_sys_metrics.sh` 요구사항:

- Linux에서 CPU run queue, iowait, GPU utilization을 주기적으로 CSV로 저장한다.
- 사용 가능한 도구가 없으면 해당 컬럼을 비워두거나 `NA`로 기록한다.
- 가능한 도구: `/proc/loadavg`, `mpstat`, `iostat`, `nvidia-smi`.
- 출력 CSV에는 timestamp, run_queue, iowait_percent, gpu_util_percent를 포함한다.

## Acceptance Criteria

```bash
python -m py_compile scripts/run_experiment.py
bash -n scripts/collect_sys_metrics.sh
python scripts/run_experiment.py --help
```

## AC 검증 방법

위 AC 커맨드를 실행하라. Windows에서 `bash`가 없으면 Python compile과 `--help`를 우선 검증하고 bash 검증 제한을 phase output에 기록하라.
모두 통과하면 `tasks/1-latency-lab/index.json`의 phase 3 status를 `"completed"`로 변경하라.
수정 3회 이상 시도해도 실패하면 status를 `"error"`로 변경하고, 에러 내용을 index.json의 해당 phase에 `"error_message"` 필드로 기록하라.

## 주의사항

- Docker, Kubernetes, Prometheus, Grafana를 추가하지 마라.
- 시스템 지표 수집은 Linux CLI 기반으로 단순하게 유지하라.
- 권한이 필요한 cgroup/ionice 작업은 실패해도 실험 전체가 죽지 않도록 안내 메시지를 출력하라.
