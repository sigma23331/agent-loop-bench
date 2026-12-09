#!/usr/bin/env bash
set -eu
mkdir -p /app/web01
cp "$(dirname "$0")/server.cjs" /app/neighborhood-web
cp "$(dirname "$0")/index.html" "$(dirname "$0")/client.js" /app/web01/
chmod +x /app/neighborhood-web
