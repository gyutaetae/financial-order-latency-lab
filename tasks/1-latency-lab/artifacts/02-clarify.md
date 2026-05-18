# Clarify Summary: latency-lab

## 1. 구현가능성
- MVP는 구현 가능하며, 범위는 "실험 가능한 최소 주문 latency lab"으로 제한한다.
- 최종 성능 수치는 Linux/B200 서버에서 측정하고, Windows는 하네스 준비와 개발 확인용으로만 사용한다.
- blocker는 B200 서버 접근, Linux perf/sysstat 도구 설치 여부, PyTorch CUDA 실행 여부이며, 구현 자체는 이 의존성이 없어도 진행 가능하게 만든다.

## 2. 기술스택
| 항목 | 선택 |
|------|------|
| 주문 서버 | C11, POSIX socket, pthread |
| 서버 프로토콜 | TCP line protocol |
| GPU scoring server | Python, PyTorch, TCP socket |
| 부하 생성기 | Python 표준 라이브러리 중심 |
| 결과 처리 | CSV |
| 그래프 | Python, matplotlib |
| 빌드 | Makefile |
| DB | 사용 안 함 |
| UI | 사용 안 함 |
| 최종 실행 환경 | Linux/B200 서버 |

## 3. 사용흐름
1. 사용자가 `make`로 C 주문 서버를 빌드한다.
2. 필요 시 `python gpu_server/server.py`로 GPU scoring server를 실행한다.
3. 사용자가 `python loadtest/client.py --scenario baseline --rate 100 --duration 60 --warmup 10 --repeat 3` 형태로 실험을 실행한다.
4. 실험 runner가 scenario별 CSV를 `results/`에 저장한다.
5. 사용자가 `python analysis/plot_results.py results/`를 실행해 PNG 그래프를 생성한다.
6. README에서 실험 설계, 명령어, 결과 테이블, 그래프를 확인한다.

## 4. 화면 설계
- 웹 UI는 만들지 않는다.
- CLI 출력은 현재 scenario, run 번호, request rate, 성공/실패 수, p50/p95/p99, throughput을 보여준다.
- 결과 확인 화면 역할은 README와 PNG 그래프가 담당한다.

## 5. API 설계
| METHOD | PATH | 입력 | 출력 |
|--------|------|------|------|
| TCP line | order server | `ORDER user_id amount balance tx_count region merchant` | `OK latency_us risk_score` 또는 `ERR reason` |
| TCP line | gpu server | `SCORE amount hour avg_amount region merchant balance tx_count` | `SCORE value latency_us` 또는 `ERR reason` |

- 인증은 없다.
- 모든 메시지는 newline으로 끝난다.
- MVP에서는 JSON을 쓰지 않고 공백 구분 line protocol을 사용한다.
- 연결 방식은 구현 단순성을 위해 요청 1건당 연결 1개를 기본으로 한다.

## 6. 데이터 설계
- DB는 사용하지 않는다.
- transaction log는 append-only text file로 저장한다.
- 실험 결과 CSV는 run 단위 summary와 request 단위 raw latency를 분리한다.
- summary CSV 필드는 `scenario,run,rate,duration,warmup,total_requests,success,failed,p50_us,p95_us,p99_us,max_us,throughput_rps,avg_iowait,avg_run_queue,avg_gpu_util`을 기본으로 한다.
- raw latency CSV 필드는 `scenario,run,request_id,start_ts,end_ts,latency_us,status`를 기본으로 한다.

## 7. 코드 아키텍처
```text
server/
  order_server.c
  order_server.h
  risk_cpu.c
  tx_log.c
  gpu_client.c
  metrics.c
  Makefile
gpu_server/
  server.py
loadtest/
  client.py
scripts/
  run_experiment.py
  collect_sys_metrics.sh
analysis/
  plot_results.py
docs/
  spec.md
  architecture.md
results/
  .gitkeep
```

- C 서버는 fixed worker pool, blocking socket, per-request processing으로 구현한다.
- GPU 호출은 C 서버에서 Python GPU TCP server로 선택적으로 요청한다.
- 시나리오 플래그는 주문 서버 실행 옵션 또는 loadtest scenario 옵션으로 제어한다.

## 8. 기술 결정사항 (ADR 요약)
- TCP line protocol 선택: C HTTP 서버/클라이언트 구현과 외부 라이브러리 의존성을 피하기 위해 선택한다.
- C 주문 서버 선택: OS 수업 의미를 살리고 CPU/I/O 경합과 syscall 중심 설명을 명확하게 하기 위해 선택한다.
- Python GPU server 선택: PyTorch/CUDA 연동을 단순화하고 GPU 부하 생성 역할에 집중하기 위해 선택한다.
- CSV/PNG 선택: 포트폴리오 README에 수치와 그래프를 바로 넣기 쉽고, 대시보드 구현 부담을 줄이기 위해 선택한다.
- `O_DIRECT` 제외: MVP에서는 금융 거래 로그 flush와 직접 연결되는 `fsync`/`O_SYNC` 중심으로 간다.

## 9. 구현 계획 논의점
- Phase 0는 `docs/spec.md`, `docs/architecture.md`를 생성해 프로젝트 범위와 실험 설계를 먼저 고정한다.
- Phase 1은 C 주문 서버와 Makefile을 구현한다.
- Phase 2는 Python GPU scoring server와 load generator를 구현한다.
- Phase 3은 실험 runner와 시스템 지표 수집 스크립트를 구현한다.
- Phase 4는 plotting script, README 결과 템플릿, 샘플 실행 검증을 구현한다.
- risky 영역은 Linux 전용 지표 수집, PyTorch CUDA 환경, cgroup/ionice 권한 차이이다.
- 테스트 전략은 작은 smoke test 중심으로 두고, 최종 수치는 Linux/B200 서버에서 별도 실험으로 채운다.
