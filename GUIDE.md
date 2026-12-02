# Step-by-step student guide — Comprehensive Integration Lab

This guide follows the assignment's four phases. Run commands from the `b1_lab` project root in Linux.

## Before starting

```bash
cd ~/b1_lab
python3 --version
gcc --version
git --version
```

The assignment uses Linux `/proc` and `ulimit`; macOS Terminal is not a substitute. Use the school's Linux machine or a Linux VM. The `sqlite3` command-line program is useful, but the loader itself uses Python's built-in `sqlite3` module.

## Phase 1 — System forensics and C containment

### 1. Understand the architecture

Read `arch.md`. It shows both sources, the untrusted-data boundary, quality gate, quarantine path, database and failure domains.

### 2. Compile the C program

```bash
gcc -Wall -Wextra -O2 src/sensor_daemon.c -o bin/sensor_daemon
```

- `-Wall -Wextra`: enable common and additional compiler warnings.
- `-O2`: enable optimization.
- `-o`: choose the output binary path.

### 3. Run under the memory limit and collect evidence

```bash
bash run_phase1.sh
```

The script starts the process in the background with `ulimit -v 16384` (16,384 KiB), redirects standard output and error separately, samples `/proc/PID/status` and `/proc/PID/fd`, and records peak RSS/virtual memory plus the exact process exit code in `logs/forensics_report.txt`.

Useful manual commands while the daemon is running:

```bash
ps -p PID -o pid,stat,comm
cat /proc/PID/status
ls -l /proc/PID/fd
```

Replace `PID` with the printed process ID. The second command shows `VmRSS` and `VmSize`; the final command lists open descriptors.

**Important finding:** the provided C source leaks one 512 KiB allocation every ten iterations. With 200 iterations, this implementation completed with exit code 0 in the tested Linux environment; peak virtual memory was approximately 13.3 MB. The source explicitly returns 137 if `malloc()` returns NULL, but that failure did not occur under the requested 16 MB limit in the recorded run. Peak VmSize was 13,324 KiB and the actual exit code was 0. Do not write that exit 137 occurred when the evidence says 0. Preserve the supplied C source and raise this discrepancy with the instructor if exit 137 is mandatory.

### 4. Commit Phase 1

```bash
git add arch.md run_phase1.sh src/sensor_daemon.c data/raw logs/forensics_report.txt bin/sensor_daemon
git commit -m "Phase 1: system forensics and C containment"
```

The pipeline performs phase commits automatically. The command above is for understanding the required Git operation.

## Phase 2 — Resilient HTTP ingestion

### 1. Start the mock server

In terminal window 1:

```bash
cd ~/b1_lab
python3 src/mock_chaos_api.py --port 8088
```

Leave it running. It serves the supplied JSON data and deliberately simulates authentication failure, rate limiting, service unavailability and malformed JSON.

### 2. Run the harvester

In terminal window 2:

```bash
cd ~/b1_lab
python3 src/api_harvester.py
```

Expected successful result: 100 events in `data/raw/harvested_api.json`.

Inspect the output and logs:

```bash
python3 -m json.tool data/raw/harvested_api.json | head -40
cat logs/harvester.log
wc -l data/raw/harvested_api.spool.jsonl
```

Important logic:
- `Authorization: Bearer b1-token` satisfies the API's authentication requirement.
- HTTP 429 waits for the exact `Retry-After` value.
- HTTP 503 uses exponential backoff plus jitter, with at most four retries.
- A JSON decoding failure logs the response details and byte offset, then retries that page with `strict=1`.
- An authentication failure returns 3; exhausted 503 retries return 4.

Verify the authentication exit code while the mock server is running:

```bash
bash tests_http_auth.sh
```

Expected result: `PASS: invalid Bearer token returned exit code 3.`

Stop the server with `Ctrl+C` in terminal 1.

### 3. Commit Phase 2

```bash
git add src/api_harvester.py src/mock_chaos_api.py data/raw/harvested_api* logs/harvester.log
git commit -m "Phase 2: resilient HTTP ingestion"
```

## Phase 3 — Quality gate and quarantine

Run:

```bash
python3 src/quality_gate.py --include-api
```

The script reads the original comma-separated CSV, the headerless semicolon-separated daemon output, and the harvested API JSON. It uses strict UTF-8 decoding, trims strings, normalizes decimal commas, flattens nested API readings, checks device IDs, timestamps, finite numeric ranges and status enums, and fingerprints accepted records with SHA-256.

Inspect the results:

```bash
cat data/clean/quality_report.json
wc -l data/clean/clean_records.jsonl
wc -l data/quarantine/rejected.jsonl
head -2 data/quarantine/rejected.jsonl
```

Expected counts for the supplied data in the tested run:
- Original CSV: 500 read, 482 accepted, 18 quarantined.
- Daemon CSV: 200 read, 194 accepted, 6 quarantined.
- API JSON: 100 read, 91 accepted, 9 quarantined.
- Total clean records: 767; total quarantined: 33.

Test the circuit breaker:

```bash
bash tests_circuit_breaker.sh
```

The test writes its temporary clean/quarantine/report outputs to a temporary directory, so it does not overwrite your real lab results.

This creates a temporary input with invalid device IDs. The rejection rate is 100%, so the program must exit with code 5. The test removes its temporary input afterwards.

Commit:

```bash
git add src/quality_gate.py data/clean data/quarantine tests_circuit_breaker.sh
git commit -m "Phase 3: quality gate and quarantine"
```

## Phase 4 — SQLite and analytics

### 1. Create the database and schema

The loader applies `sql/schema.sql` itself. You can also inspect the schema with:

```bash
cat sql/schema.sql
```

It defines `devices`, `telemetry_readings`, `ingestion_runs`, the requested CHECK/FOREIGN KEY/UNIQUE constraints, WAL mode and composite index.

### 2. Load twice to prove idempotency

```bash
python3 src/db_loader.py
python3 src/db_loader.py
```

Expected first load: 767 newly inserted rows (if starting from a fresh database). Expected second load: 0 newly inserted rows. `INSERT OR IGNORE` on the unique SHA-256 hash prevents duplicate insertion. Each batch uses `BEGIN IMMEDIATE` and commits only after all records succeed; errors trigger rollback.

### 3. Run the four SQL analyses

```bash
python3 src/sql_runner.py
```

The queries return:
1. Per-device total readings, WARN/ERR counts and failure percentage.
2. Consecutive temperature jumps greater than 4°C using `LAG()`.
3. Minimum, average and maximum temperature in 15-minute UTC buckets by device type.
4. An ingestion audit comparing cumulative inserted rows with persisted readings.

The assignment's specified `telemetry_readings` schema does not contain a `source_file` column. Therefore exact per-file attribution of persisted readings cannot be reconstructed from that schema alone. The audit uses cumulative insert counts across runs and the global persisted count, which can be reconciled without inventing source attribution.

### 4. Verify database integrity

```bash
python3 - <<'PY'
import sqlite3
con = sqlite3.connect('data/telemetry.db')
print('devices:', con.execute('SELECT COUNT(*) FROM devices').fetchone()[0])
print('readings:', con.execute('SELECT COUNT(*) FROM telemetry_readings').fetchone()[0])
print('foreign-key violations:', con.execute('PRAGMA foreign_key_check').fetchall())
print('duplicate hashes:', con.execute('SELECT COUNT(*)-COUNT(DISTINCT record_hash) FROM telemetry_readings').fetchone()[0])
PY
```

Expected: 16 devices, 767 readings, no foreign-key violations and zero duplicate hashes.

### 5. Commit Phase 4

```bash
git add sql src/db_loader.py src/sql_runner.py data/telemetry.db logs/analytics_output.txt
git commit -m "Phase 4: normalized SQLite storage and analytics"
```

## One-command end-to-end execution

After understanding the individual phases, run:

```bash
./run_pipeline.sh
```

It runs the C containment, starts and stops the local API, harvests events, checks HTTP 401 handling, validates and quarantines records, tests the circuit breaker without overwriting production outputs, rebuilds SQLite from the validated batch, loads it twice to prove idempotency, executes the SQL analyses, checks database integrity and commits each phase. Rebuilding the generated database prevents newly randomized daemon samples from accumulating across repeated runs. If a command fails, `set -e` stops the pipeline instead of silently continuing.

## Final deliverables checklist

- [ ] `arch.md`
- [ ] C source and compiled binary
- [ ] `logs/daemon.out`, `logs/daemon.err`, `logs/forensics_report.txt`
- [ ] `src/api_harvester.py`, harvested JSON, spool and harvester log
- [ ] `src/quality_gate.py`, clean JSONL and quarantine JSONL
- [ ] `sql/schema.sql`, `src/db_loader.py`, `sql/analytics.sql`
- [ ] `data/telemetry.db`
- [ ] `run_pipeline.sh`
- [ ] Git commits for each phase
- [ ] Circuit-breaker test evidence
- [ ] HTTP 401 authentication test evidence

Keep the original starter files unchanged unless your instructor authorizes modifications. Be prepared to explain the API `active` to `status` mapping and the Phase 1 exit-code discrepancy.
