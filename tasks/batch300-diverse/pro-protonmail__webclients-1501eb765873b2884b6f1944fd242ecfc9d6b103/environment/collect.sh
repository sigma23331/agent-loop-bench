#!/bin/bash
set -euo pipefail
repo=/app
[ -d /app/.git ] || repo=/testbed
cd "$repo"
git config --global --add safe.directory "$repo"
base="$(cat /opt/diverse/base-commit)"
mkdir -p /logs/artifacts
git add -A -- .
git -c core.quotePath=false diff --cached --no-ext-diff --no-textconv --binary "$base" -- . > /logs/artifacts/submission.patch
