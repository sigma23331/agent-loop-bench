#!/usr/bin/env bash
set -eu

mkdir -p /logs/verifier
if python3 "$(dirname "$0")/check.py"; then
    reward=1
else
    reward=0
fi
printf '%s\n' "$reward" > /logs/verifier/reward.txt
