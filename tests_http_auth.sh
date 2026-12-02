#!/usr/bin/env bash
# Verify that a bad Bearer token is reported as exit code 3.
set -u
workdir=$(mktemp -d)
cleanup() { rm -rf "$workdir"; }
trap cleanup EXIT
python3 src/api_harvester.py \
  --token definitely-wrong \
  --output "$workdir/should_not_exist.json" \
  --spool "$workdir/spool.jsonl" \
  --log "$workdir/auth.log"
rc=$?
if [ "$rc" -eq 3 ]; then
  echo 'PASS: invalid Bearer token returned exit code 3.'
  exit 0
fi
echo "FAIL: expected exit 3 for HTTP 401, got $rc"
exit 1
