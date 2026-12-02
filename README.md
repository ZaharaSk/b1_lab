# B1 Comprehensive Integration Lab

This is the complete project folder for the **Comprehensive Integration Lab: End-to-End Telemetry Ingestion, Diagnostics & Storage Engine**.

## Environment

Run in Linux (a school Linux machine or Linux VM), with Python 3, GCC, Git and SQLite available. The lab uses Linux `/proc` and `ulimit`; macOS Terminal by itself is not equivalent.

## Run the project

From this directory:

```bash
chmod +x run_pipeline.sh run_phase1.sh tests_circuit_breaker.sh
./run_pipeline.sh
```

The pipeline runs the four phases in order, starts and stops the local chaos API, verifies the quality circuit breaker, loads SQLite twice to test idempotency, executes all four SQL analyses, checks foreign keys and duplicate hashes, and makes a Git commit for each phase when that phase has staged changes.

The pipeline rebuilds the generated `data/telemetry.db` from the current validated batch on each run, then loads it a second time to prove idempotency. This avoids accumulating new randomized daemon samples across repeated pipeline runs.

## Important interpretation notes

- **Phase 1:** The supplied `sensor_daemon.c` explicitly returns 137 if `malloc()` returns `NULL`. In the recorded run under `ulimit -v 16384`, the process completed normally with exit code 0 and peak `VmSize` of 13,324 KiB. The report preserves that actual result; it does not claim an OOM failure that did not occur. Exit status 137 alone is ambiguous unless the program's `ERROR: OOM` message confirms its explicit `malloc()` failure path.
- **API status mapping:** The supplied API events do not have a `status` property. The quality gate maps boolean `active=true` to `OK` and `active=false` to `ERR`; non-boolean values are rejected. This explicit assumption is documented rather than silently inventing a source field.
- **Ingestion audit:** The assignment's required `telemetry_readings` schema has no per-reading `source_file` column. The fourth SQL query therefore compares cumulative reported insert counts across ingestion runs with the global persisted-reading count; it does not invent per-file attribution.

## Submission contents

Submit this whole `b1_lab` folder, preferably as one ZIP if the course platform accepts a single archive. It includes source code, SQL, input and generated data, logs, the SQLite database, scripts, documentation and the `.git` repository with phase commits. The assignment itself does not explicitly mandate ZIP versus individual uploads; follow any separate platform instructions from the instructor.

See `GUIDE.md` for the step-by-step explanation and commands. The official brief remains the authority if a course-specific instruction differs from this guide.
