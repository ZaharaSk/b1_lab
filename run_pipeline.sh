#!/usr/bin/env bash
# Reproducible end-to-end execution. Run from the repository root in Linux.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$ROOT"
mkdir -p bin data/raw data/clean data/quarantine logs

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo 'ERROR: run this script inside the initialized b1_lab Git repository.' >&2
  exit 1
fi

commit_phase() {
  message=$1
  shift
  git add "$@"
  if git diff --cached --quiet; then
    echo "No staged changes for: $message (existing phase commit retained)."
  else
    git commit -m "$message"
  fi
}

cleanup_api() {
  if [[ -n "${api_pid:-}" ]]; then
    kill "$api_pid" 2>/dev/null || true
    wait "$api_pid" 2>/dev/null || true
  fi
}
trap cleanup_api EXIT INT TERM

printf '\n=== PHASE 1: SYSTEM FORENSICS & C CONTAINMENT ===\n'
bash run_phase1.sh
commit_phase 'Phase 1: system forensics and C containment' \
  arch.md run_phase1.sh src/sensor_daemon.c bin/sensor_daemon \
  data/raw/raw_telemetry.csv data/raw/api_events.json data/raw/daemon_burst.csv \
  logs/daemon.out logs/daemon.err logs/forensics_report.txt

printf '\n=== PHASE 2: RESILIENT HTTP INGESTION ===\n'
python3 src/mock_chaos_api.py --port 8088 >logs/mock_api.out 2>&1 &
api_pid=$!
ready=0
for _ in $(seq 1 50); do
  if ! kill -0 "$api_pid" 2>/dev/null; then
    echo 'ERROR: mock API server exited before becoming ready.' >&2
    cat logs/mock_api.out >&2
    exit 1
  fi
  if python3 - <<'PY' >/dev/null 2>&1
import socket
s=socket.create_connection(('127.0.0.1',8088),timeout=.2)
s.close()
PY
  then ready=1; break; fi
  sleep 0.1
done
if [[ "$ready" -ne 1 ]]; then
  echo 'ERROR: mock API server did not become ready on port 8088.' >&2
  exit 1
fi
python3 src/api_harvester.py
bash tests_http_auth.sh
commit_phase 'Phase 2: resilient HTTP ingestion' \
  src/api_harvester.py src/mock_chaos_api.py tests_http_auth.sh \
  data/raw/harvested_api.json data/raw/harvested_api.spool.jsonl \
  logs/harvester.log logs/mock_api.out
cleanup_api
api_pid=''

printf '\n=== PHASE 3: QUALITY GATE & QUARANTINE ===\n'
python3 src/quality_gate.py --include-api
bash tests_circuit_breaker.sh
commit_phase 'Phase 3: quality gate and quarantine' \
  src/quality_gate.py tests_circuit_breaker.sh data/clean data/quarantine

printf '\n=== PHASE 4: SQLITE STORAGE & ANALYTICS ===\n'
# Rebuild the generated database from this run's validated batch so repeated
# pipeline executions do not accumulate fresh randomized daemon samples.
rm -f data/telemetry.db data/telemetry.db-wal data/telemetry.db-shm
# Run twice. The second execution must not add another telemetry reading.
python3 src/db_loader.py
before=$(python3 - <<'PY'
import sqlite3
c=sqlite3.connect('data/telemetry.db')
print(c.execute('SELECT COUNT(*) FROM telemetry_readings').fetchone()[0])
PY
)
python3 src/db_loader.py
after=$(python3 - <<'PY'
import sqlite3
c=sqlite3.connect('data/telemetry.db')
print(c.execute('SELECT COUNT(*) FROM telemetry_readings').fetchone()[0])
PY
)
if [[ "$before" != "$after" ]]; then
  echo "ERROR: idempotency failed: readings changed from $before to $after on second load." >&2
  exit 1
fi
python3 src/sql_runner.py >logs/analytics_output.txt
python3 - <<'PY'
import sqlite3, sys
con=sqlite3.connect('data/telemetry.db')
con.execute('PRAGMA foreign_keys=ON')
devices=con.execute('SELECT COUNT(*) FROM devices').fetchone()[0]
readings=con.execute('SELECT COUNT(*) FROM telemetry_readings').fetchone()[0]
violations=con.execute('PRAGMA foreign_key_check').fetchall()
duplicates=con.execute('SELECT COUNT(*)-COUNT(DISTINCT record_hash) FROM telemetry_readings').fetchone()[0]
print(f'FINAL AUDIT: devices={devices}; readings={readings}; FK violations={len(violations)}; duplicate hashes={duplicates}')
if violations or duplicates or readings != 767 or devices != 16:
    print('ERROR: expected 16 devices and 767 readings for the supplied lab dataset.', file=sys.stderr)
    sys.exit(1)
con.close()
PY
commit_phase 'Phase 4: normalized SQLite storage and analytics' \
  src/db_loader.py src/sql_runner.py sql data/telemetry.db \
  logs/analytics_output.txt run_pipeline.sh README.md GUIDE.md .gitignore

printf '\n=== FINAL AUDIT SUMMARY ===\n'
git log --oneline -5
printf '\nGit working tree:\n'
git status --short
printf '\nPipeline completed successfully. See logs/forensics_report.txt for the actual Phase 1 exit code.\n'
