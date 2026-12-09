#!/bin/bash
set -eu
mkdir -p /logs/verifier
rm -f /logs/verifier/reward.txt
status=0
python3 -u /tests/verify.py || status=$?
if [ "$status" -gt 1 ]; then echo "verifier infrastructure failed: $status" >&2; exit "$status"; fi
if [ "$status" -eq 0 ]; then echo 1 > /logs/verifier/reward.txt; else echo 0 > /logs/verifier/reward.txt; fi
