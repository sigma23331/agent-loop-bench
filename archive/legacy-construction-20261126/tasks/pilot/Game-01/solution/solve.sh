#!/usr/bin/env bash
set -eu
source_dir="$(cd "$(dirname "$0")" && pwd)"
mkdir -p /app/site
cp "$source_dir/server.cjs" /app/coloring-web
cp "$source_dir/index.html" "$source_dir/client.js" /app/site/
chmod +x /app/coloring-web
