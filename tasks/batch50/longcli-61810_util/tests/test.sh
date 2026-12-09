#!/bin/bash
set -euo pipefail
exec /opt/pytest-proj/.venv/bin/python /tests/check.py
