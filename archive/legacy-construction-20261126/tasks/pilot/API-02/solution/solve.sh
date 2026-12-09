#!/usr/bin/env bash
set -eu
cp "$(dirname "$0")/server.py" /app/solar-api
chmod +x /app/solar-api
