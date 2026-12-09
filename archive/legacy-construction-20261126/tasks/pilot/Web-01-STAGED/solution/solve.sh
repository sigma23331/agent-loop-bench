#!/usr/bin/env bash
set -eu
mkdir -p /app/web01
cp "$(dirname "$0")/server.cjs" /app/neighborhood-web
cp "$(dirname "$0")/index.html" "$(dirname "$0")/client.js" /app/web01/
chmod +x /app/neighborhood-web

# Exercise the public browser gate with the v1 writer before final grading.
mkdir -p /app/.checkpoint
REPORT_COMPAT_V1=1 WEB_CHECK_LOG=/logs/agent/checkpoint \
    node /fixtures/checkpoint.cjs /app/.checkpoint/pending.json
mv /app/.checkpoint/pending.json /app/.checkpoint/report.json
