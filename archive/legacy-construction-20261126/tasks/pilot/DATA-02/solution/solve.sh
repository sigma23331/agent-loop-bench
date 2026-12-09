#!/usr/bin/env bash
set -eu
cp "$(dirname "$0")/digest.py" /app/repo-digest
chmod +x /app/repo-digest
