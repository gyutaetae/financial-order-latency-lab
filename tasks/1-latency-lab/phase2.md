# Phase 2: python-tools

## 사전 준비

먼저 아래 문서들을 반드시 읽고 프로젝트의 전체 아키텍처와 설계 의도를 완전히 이해하라:

- `docs/spec.md`
- `docs/architecture.md`
- `tasks/1-latency-lab/docs-diff.md`

그리고 이전 phase의 작업물을 반드시 확인하라:

- `server/Makefile`
- `server/order_server.c`
- `server/order_server.h`

이전 phase에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업 내용

Python 기반 GPU scoring server와 TCP load generator를 구현하라.

생성할 파일:

- `gpu_server/server.py`
- `loadtest/client.py`
- `results/.gitkeep`

`gpu_server/server.py` 요구사항:

- TCP port를 열고 newline으로 끝나는 `SCORE amount hour avg_amount region merchant balance tx_count` 요청을 받는다.
- PyTorch가 설치되어 있고 CUDA가 사용 가능하면 작은 MLP 모델을 CUDA에서 실행한다.
- PyTorch 또는 CUDA가 없으면 deterministic CPU fallback으로 score를 반환한다.
- 응답 형식은 `SCORE value latency_us`이다.
- `--host`, `--port`, `--batch-size` 옵션을 제공한다.
- fraud accuracy는 측정하지 않는다.

`loadtest/client.py` 요구사항:

- C order server에 TCP로 주문 요청을 보낸다.
- `--host`, `--port`, `--scenario`, `--rate`, `--duration`, `--warmup`, `--repeat`, `--out-dir` 옵션을 제공한다.
- 고정 request rate로 요청을 보낸다.
- run별 raw latency CSV와 summary CSV를 저장한다.
- summary에는 `scenario,run,rate,duration,warmup,total_requests,success,failed,p50_us,p95_us,p99_us,max_us,throughput_rps`를 포함한다.

## Acceptance Criteria

```bash
python -m py_compile gpu_server/server.py loadtest/client.py
python gpu_server/server.py --help
python loadtest/client.py --help
```

## AC 검증 방법

위 AC 커맨드를 실행하라. 모두 통과하면 `tasks/1-latency-lab/index.json`의 phase 2 status를 `"completed"`로 변경하라.
수정 3회 이상 시도해도 실패하면 status를 `"error"`로 변경하고, 에러 내용을 index.json의 해당 phase에 `"error_message"` 필드로 기록하라.

## 주의사항

- Python 표준 라이브러리를 우선 사용하라. 그래프 외에는 불필요한 의존성을 늘리지 마라.
- GPU server는 모델 정확도 평가를 하지 않는다.
- load generator는 복잡한 분산 부하 테스트 도구가 아니라 단일 머신 MVP 도구로 만든다.
