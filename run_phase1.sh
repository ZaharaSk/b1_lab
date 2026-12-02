#!/usr/bin/env bash
# Phase 1: compile the supplied daemon, run it under RLIMIT_AS, and record /proc evidence.
set -u
mkdir -p bin data/raw logs

gcc -Wall -Wextra -O2 src/sensor_daemon.c -o bin/sensor_daemon || exit 1
rm -f data/raw/daemon_burst.csv logs/daemon.out logs/daemon.err

( ulimit -v 16384; exec ./bin/sensor_daemon data/raw/daemon_burst.csv ) \
  >logs/daemon.out 2>logs/daemon.err &
pid=$!
report=logs/forensics_report.txt
{
  echo "PID=$pid"
  echo 'ulimit -v=16384 KiB (RLIMIT_AS)'
  echo "Monitoring /proc/$pid/status and /proc/$pid/fd"
} > "$report"

peak_rss=0
peak_vmsize=0
while kill -0 "$pid" 2>/dev/null; do
  if [ -r "/proc/$pid/status" ]; then
    rss=$(awk '/^VmRSS:/{print $2}' "/proc/$pid/status")
    vm=$(awk '/^VmSize:/{print $2}' "/proc/$pid/status")
    fds=$(find "/proc/$pid/fd" -maxdepth 1 -type l 2>/dev/null | wc -l)
    rss=${rss:-0}; vm=${vm:-0}
    (( rss > peak_rss )) && peak_rss=$rss
    (( vm > peak_vmsize )) && peak_vmsize=$vm
    printf '%s VmRSS=%s kB VmSize=%s kB open_fds=%s\n' \
      "$(date -u +%FT%TZ)" "$rss" "$vm" "$fds" >> "$report"
  fi
  sleep 0.02
done
wait "$pid"
rc=$?
{
  echo "Peak VmRSS=${peak_rss} kB"
  echo "Peak VmSize=${peak_vmsize} kB"
  echo "Exact exit code=$rc"
  echo "CSV records=$(wc -l < data/raw/daemon_burst.csv 2>/dev/null || echo 0)"
  echo '--- STDERR ---'
  cat logs/daemon.err
  echo '--- Diagnosis ---'
  if [ "$rc" -eq 137 ] && grep -q 'ERROR: OOM' logs/daemon.err; then
    echo 'malloc() returned NULL while RLIMIT_AS was 16384 KiB; the supplied C program explicitly returned 137. This is an allocator failure, not evidence of a kernel SIGKILL.'
  elif [ "$rc" -eq 0 ]; then
    echo 'The daemon completed normally. malloc() never returned NULL, so the supplied program did not trigger its explicit OOM return path under this 16 MiB RLIMIT_AS in this run.'
  elif [ "$rc" -eq 137 ]; then
    echo 'Exit status 137 was observed without the program OOM message. Since 137 can mean an explicit return value or SIGKILL, this evidence alone cannot distinguish the cause.'
  else
    echo "The daemon exited with status $rc; inspect STDERR and /proc samples for the failure mechanism."
  fi
} >> "$report"
cat "$report"

# Exit 0 means the diagnostic phase completed and evidence was recorded.
# The daemon's actual status is preserved in forensics_report.txt.
case "$rc" in
  0|137) exit 0 ;;
  *) exit 1 ;;
esac
