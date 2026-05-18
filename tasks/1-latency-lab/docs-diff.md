# docs-diff: latency-lab

Baseline: `8433a78`

## `docs/architecture.md`

```diff
diff --git a/docs/architecture.md b/docs/architecture.md
new file mode 100644
index 0000000..7b86855
--- /dev/null
+++ b/docs/architecture.md
@@ -0,0 +1,91 @@
+# Financial Order Latency Lab Architecture
+
+## Overall Flow
+
+```text
+load generator -> C order server -> optional Python GPU scoring server -> CSV/transaction log
+```
+
+The load generator sends newline-delimited order requests to the C order server at a fixed request rate. The order server measures per-request latency with a monotonic clock, optionally performs deterministic CPU work, optionally appends a transaction log with fsync, and optionally calls the Python GPU scoring server over TCP. Experiment outputs are stored as CSV files and later converted into PNG graphs.
+
+## TCP Line Protocol
+
+All messages are plain text lines terminated by `\n`. The MVP intentionally avoids HTTP, JSON, external C libraries, and database protocols so the experiment stays focused on OS-level latency behavior.
+
+Order request:
+
+```text
+ORDER user_id amount balance tx_count region merchant
+```
+
+Order response:
+
+```text
+OK latency_us risk_score
+ERR reason
+```
+
+GPU scoring request:
+
+```text
+SCORE amount hour avg_amount region merchant balance tx_count
+```
+
+GPU scoring response:
+
+```text
+SCORE value latency_us
+ERR reason
+```
+
+## Directory Structure
+
+```text
+server/
+  Makefile
+  order_server.h
+  order_server.c
+  risk_cpu.c
+  tx_log.c
+  gpu_client.c
+  metrics.c
+gpu_server/
+  server.py
+loadtest/
+  client.py
+scripts/
+  run_experiment.py
+  collect_sys_metrics.sh
+analysis/
+  plot_results.py
+docs/
+  spec.md
+  architecture.md
+results/
+  .gitkeep
+```
+
+## C Server Modules
+
+- `order_server.c`: TCP listener, fixed worker pool, request parsing, scenario option handling, response writing.
+- `order_server.h`: shared structs, config, function declarations, protocol constants.
+- `risk_cpu.c`: deterministic CPU-bound risk check workload controlled by `--cpu-work`.
+- `tx_log.c`: append-only transaction log writer with configurable fsync frequency.
+- `gpu_client.c`: optional TCP client for the Python GPU scoring server.
+- `metrics.c`: monotonic-clock latency measurement and percentile helper logic used by the server where needed.
+- `Makefile`: Linux/POSIX build entrypoint for the C server.
+
+## Python Tools
+
+- `gpu_server/server.py`: TCP scoring server. Uses PyTorch CUDA when available and deterministic CPU fallback otherwise.
+- `loadtest/client.py`: fixed-rate TCP load generator that writes raw latency CSV and summary CSV.
+- `scripts/run_experiment.py`: scenario/rate/repeat orchestration for baseline, contention, logging, GPU, combined, and mitigated runs.
+- `scripts/collect_sys_metrics.sh`: Linux system metrics sampler for run queue, iowait, and GPU utilization.
+- `analysis/plot_results.py`: reads result CSV files and creates PNG graphs for README and portfolio presentation.
+
+## Runtime Assumptions
+
+- Development can happen on Windows, but final measurements are intended for a Linux server with B200 GPU access.
+- Linux/POSIX socket and pthread behavior are the reference environment for the C order server.
+- GPU scoring is a latency workload generator, not a fraud accuracy benchmark.
+- System metrics depend on available Linux tools such as `/proc/loadavg`, `mpstat`, `iostat`, and `nvidia-smi`; missing tools should degrade gracefully.
```

## `docs/spec.md`

```diff
None```
