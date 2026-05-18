# Phase 4: plots-readme

## 사전 준비

먼저 아래 문서들을 반드시 읽고 프로젝트의 전체 아키텍처와 설계 의도를 완전히 이해하라:

- `docs/spec.md`
- `docs/architecture.md`
- `tasks/1-latency-lab/docs-diff.md`

그리고 이전 phase의 작업물을 반드시 확인하라:

- `loadtest/client.py`
- `scripts/run_experiment.py`
- `scripts/collect_sys_metrics.sh`

이전 phase에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업 내용

결과 그래프 생성기와 포트폴리오용 README를 작성하라.

생성 또는 수정할 파일:

- `analysis/plot_results.py`
- `README.md`
- 필요 시 `results/sample/` 아래 작은 샘플 CSV

`analysis/plot_results.py` 요구사항:

- `results/` 또는 특정 result directory를 입력받는다.
- summary CSV와 system metrics CSV를 읽는다.
- 다음 PNG 그래프를 생성한다.
  - scenario별 p50/p95/p99 latency
  - scenario별 throughput
  - iowait vs p99 latency
  - CPU run queue vs p99 latency
  - GPU util vs order latency
  - mitigation 전/후 p99 latency
  - rate 또는 batch size별 throughput vs p99 latency
- matplotlib이 없으면 설치 안내를 출력하고 종료한다.

README 요구사항:

- 프로젝트를 "금융 실시간 시스템 성능 분석 프로젝트"로 설명한다.
- fraud accuracy가 아니라 p99 latency, throughput, iowait, GPU util, CPU run queue가 중심임을 명시한다.
- MVP 범위와 제외 범위를 명확히 쓴다.
- 빌드/실행/실험/그래프 생성 명령어를 포함한다.
- 최종 실험 수치는 Linux/B200 서버에서 채워야 하며, 샘플 수치는 sample임을 명확히 표시한다.
- 결과 표 템플릿과 그래프 위치를 포함한다.

## Acceptance Criteria

```bash
python -m py_compile analysis/plot_results.py
python analysis/plot_results.py --help
Select-String -Path README.md -Pattern "p99 latency"
Select-String -Path README.md -Pattern "금융 실시간 시스템 성능 분석"
```

## AC 검증 방법

위 AC 커맨드를 실행하라. 모두 통과하면 `tasks/1-latency-lab/index.json`의 phase 4 status를 `"completed"`로 변경하라.
수정 3회 이상 시도해도 실패하면 status를 `"error"`로 변경하고, 에러 내용을 index.json의 해당 phase에 `"error_message"` 필드로 기록하라.

## 주의사항

- README에 실제 측정하지 않은 수치를 실제 결과처럼 쓰지 마라.
- 샘플 CSV/그래프를 만들 경우 반드시 sample 또는 placeholder라고 표시하라.
- 웹 대시보드나 프론트엔드를 만들지 마라.
