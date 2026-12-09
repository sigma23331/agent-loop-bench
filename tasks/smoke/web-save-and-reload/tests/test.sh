#!/usr/bin/env bash
set -eu

mkdir -p /logs/verifier
if node "$(dirname "$0")/check.cjs"; then
    reward=1
else
    reward=0
fi
printf '%s\n' "$reward" > /logs/verifier/reward.txt
