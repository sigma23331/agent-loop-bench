#!/usr/bin/env bash
set -eu
cp "$(dirname "$0")/workbench.py" /app/http-workbench
chmod +x /app/http-workbench
