#!/usr/bin/env bash
set -eu
cp "$(dirname "$0")/server.py" /app/finance-api
chmod +x /app/finance-api
