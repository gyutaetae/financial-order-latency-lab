# Phase 1: c-server

## 사전 준비

먼저 아래 문서들을 반드시 읽고 프로젝트의 전체 아키텍처와 설계 의도를 완전히 이해하라:

- `docs/spec.md`
- `docs/architecture.md`
- `tasks/1-latency-lab/docs-diff.md`

그리고 이전 phase의 작업물을 반드시 확인하라:

- `docs/spec.md`
- `docs/architecture.md`

이전 phase에서 만들어진 문서를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업 내용

C 기반 주문 서버 MVP를 구현하라. 대상 환경은 Linux이며, Windows에서는 소스 확인과 문서 확인만 가능해도 된다.

생성할 파일:

- `server/Makefile`
- `server/order_server.h`
- `server/order_server.c`
- `server/risk_cpu.c`
- `server/tx_log.c`
- `server/gpu_client.c`
- `server/metrics.c`

필수 동작:

- TCP port를 열고 newline으로 끝나는 주문 요청을 받는다.
- 주문 요청 형식은 `ORDER user_id amount balance tx_count region merchant`이다.
- 응답 형식은 성공 시 `OK latency_us risk_score`, 실패 시 `ERR reason`이다.
- fixed worker pool과 blocking socket을 사용한다. event loop, epoll, HTTP는 사용하지 않는다.
- 옵션으로 CPU risk check 반복 횟수를 조절할 수 있어야 한다.
- 옵션으로 transaction log 파일 append와 `fsync`를 켜고 끌 수 있어야 한다.
- 옵션으로 GPU scoring server host/port를 받아 TCP line protocol로 `SCORE ...` 요청을 보낼 수 있어야 한다.
- request 처리 시간은 monotonic clock으로 microsecond 단위 측정한다.
- 서버 시작 시 사용 가능한 옵션을 `--help`로 출력한다.

권장 CLI:

```bash
./server/order_server --port 9000 --workers 4 --scenario baseline
./server/order_server --port 9000 --workers 4 --scenario cpu-contention --cpu-work 50000
./server/order_server --port 9000 --workers 4 --scenario sync-log --log-file results/tx.log --fsync-every 1
./server/order_server --port 9000 --workers 4 --scenario gpu-scoring --gpu-host 127.0.0.1 --gpu-port 9100
```

## Acceptance Criteria

```bash
make -C server
./server/order_server --help
```

## AC 검증 방법

위 AC 커맨드를 Linux 환경에서 실행하라. Windows에서 실행 중이라 Linux용 빌드 도구가 없으면, 파일 생성과 문서 일치 여부를 확인하고 그 제한을 phase output에 기록하라.
모두 통과하면 `tasks/1-latency-lab/index.json`의 phase 1 status를 `"completed"`로 변경하라.
수정 3회 이상 시도해도 실패하면 status를 `"error"`로 변경하고, 에러 내용을 index.json의 해당 phase에 `"error_message"` 필드로 기록하라.

## 주의사항

- HTTP 서버를 구현하지 마라. TCP line protocol만 사용한다.
- DB, JSON parser, 외부 C 라이브러리를 추가하지 마라.
- 실제 금융 로직을 만들지 마라. CPU risk check는 결정론적 계산 부하 시뮬레이션이면 충분하다.
- C 코드는 Linux/POSIX 기준으로 단순하게 작성하라.
