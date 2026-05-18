# Initial Plan: latency-lab

## 요구사항 (무엇을 만들 것인가)
- C로 최소 기능의 주문 처리 서버를 만들어 주문 요청별 latency를 측정한다.
- CPU 리스크 검증, 동기 거래 로그 flush, GPU 리스크 스코어링 호출이 p99 latency에 미치는 영향을 실험한다.
- 각 시나리오를 고정 request rate로 3회 이상 반복하고 평균값과 최악값을 CSV/그래프로 정리한다.
- 핵심 결과로 p99 latency, throughput, iowait, GPU utilization, CPU run queue를 보여준다.
- README는 금융 실시간 시스템 성능 분석 프로젝트로 작성하고 구체적인 측정 수치를 중심에 둔다.

## 구현 디테일 (어떻게 만들 것인가)
- 주문 서버는 Linux에서 동작하는 C 기반 TCP line protocol 서버로 만든다.
- GPU 추론은 C 서버 내부에 직접 붙이지 않고 Python/PyTorch GPU inference server를 별도 프로세스로 실행한 뒤 C 서버가 HTTP로 호출한다.
- 부하 생성기는 Python으로 구현하고 고정 request rate, duration, warmup, repeat 옵션을 제공한다.
- 시스템 지표 수집은 Linux CLI 도구와 스크립트로 수집하고 결과를 CSV로 저장한다.
- 그래프는 Python 분석 스크립트로 PNG 파일을 생성해 README에 포함한다.

## 제약 조건 (무엇을 안 할 것인가)
- 실제 주문 매칭 엔진, 계좌 DB, 인증, 권한, UI 대시보드는 구현하지 않는다.
- fraud accuracy, AUC, 모델 성능 비교는 핵심 범위에서 제외한다.
- Kubernetes, Prometheus/Grafana, 복잡한 마이크로서비스 구조는 사용하지 않는다.
- `O_DIRECT`는 MVP 메인 실험에서 제외하고 시간이 남을 때 부록 실험으로만 고려한다.
- Windows/WSL 결과는 개발 확인용으로만 사용하고 최종 성능 수치는 B200이 있는 Linux 서버에서 측정한다.

## 완료 기준 (이번 라운드의 끝)
- `make` 또는 동등한 빌드 명령으로 C 주문 서버가 빌드된다.
- `python gpu_server/app.py`로 GPU inference server가 실행된다.
- `python loadtest/client.py --rate 100 --duration 60 --warmup 10 --repeat 3 --scenario baseline` 형태의 명령으로 반복 실험이 실행된다.
- baseline, cpu-contention, sync-log, gpu-scoring, combined, mitigated 시나리오 결과 CSV가 생성된다.
- `python analysis/plot_results.py results/` 실행 시 p50/p95/p99 latency, throughput, iowait, CPU run queue, GPU util, mitigation 비교 그래프가 생성된다.
- README에 실험 설계, 실행 명령어, 결과 테이블, 핵심 그래프, 구체적인 p99 latency 수치가 포함된다.
- evaluate: skip
