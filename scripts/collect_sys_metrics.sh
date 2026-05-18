#!/usr/bin/env bash
set -u

output="system_metrics.csv"
interval="1"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --output)
      output="$2"
      shift 2
      ;;
    --interval)
      interval="$2"
      shift 2
      ;;
    --help)
      echo "Usage: $0 [--output PATH] [--interval SECONDS]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

mkdir -p "$(dirname "$output")"
echo "timestamp,run_queue,iowait_percent,gpu_util_percent" > "$output"

running=1
trap 'running=0' INT TERM

sample_run_queue() {
  if [ -r /proc/loadavg ]; then
    awk '{ split($4, parts, "/"); print parts[1] }' /proc/loadavg
  else
    printf "NA"
  fi
}

sample_iowait_mpstat() {
  mpstat 1 1 2>/dev/null | awk '
    /^Linux/ { next }
    /%iowait/ {
      for (i = 1; i <= NF; i++) {
        if ($i == "%iowait") {
          idx = i
        }
      }
      next
    }
    idx && /Average:/ && $0 ~ /all/ {
      print $idx
      found = 1
    }
    END {
      if (!found) {
        exit 1
      }
    }'
}

sample_iowait_iostat() {
  iostat -c 1 2 2>/dev/null | awk '
    /%iowait/ {
      for (i = 1; i <= NF; i++) {
        if ($i == "%iowait") {
          idx = i
        }
      }
      next
    }
    idx && $1 ~ /^[0-9.]+$/ {
      value = $idx
      found = 1
    }
    END {
      if (found) {
        print value
      } else {
        exit 1
      }
    }'
}

sample_iowait() {
  if command -v mpstat >/dev/null 2>&1; then
    sample_iowait_mpstat && return
  fi
  if command -v iostat >/dev/null 2>&1; then
    sample_iowait_iostat && return
  fi
  printf "NA"
}

sample_gpu_util() {
  if command -v nvidia-smi >/dev/null 2>&1; then
    nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader,nounits 2>/dev/null | head -n 1
  else
    printf "NA"
  fi
}

while [ "$running" -eq 1 ]; do
  ts="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
  run_queue="$(sample_run_queue)"
  iowait="$(sample_iowait)"
  gpu_util="$(sample_gpu_util)"
  printf "%s,%s,%s,%s\n" "$ts" "${run_queue:-NA}" "${iowait:-NA}" "${gpu_util:-NA}" >> "$output"
  sleep "$interval" || break
done
