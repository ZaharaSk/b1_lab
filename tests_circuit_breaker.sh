#!/usr/bin/env bash
# Exercise the >25% rejection circuit breaker without overwriting real lab outputs.
set -u
mkdir -p data/raw data/clean data/quarantine
workdir=$(mktemp -d)
cleanup() { rm -rf "$workdir" data/raw/circuit_test.csv; }
trap cleanup EXIT
cat > data/raw/circuit_test.csv <<'CSV'
sensor_id,timestamp,temp_c,humidity,status
BAD,2026-11-27T08:00:00Z,20,50,OK
BAD,2026-11-27T08:01:00Z,20,50,OK
BAD,2026-11-27T08:02:00Z,20,50,OK
BAD,2026-11-27T08:03:00Z,20,50,OK
CSV
python3 src/quality_gate.py \
  --csv data/raw/circuit_test.csv \
  --daemon data/raw/no_such_daemon.csv \
  --clean-output "$workdir/clean.jsonl" \
  --quarantine-output "$workdir/rejected.jsonl" \
  --report-output "$workdir/report.json"
rc=$?
if [ "$rc" -eq 5 ]; then
  echo 'PASS: circuit breaker returned exit code 5; production clean/quarantine files were not changed.'
  exit 0
fi
echo "FAIL: expected exit 5, got $rc"
exit 1
