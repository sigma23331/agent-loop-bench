#!/bin/bash
set -euo pipefail
/usr/local/bin/python /tests/offline-packaging.py
exec /usr/local/bin/python /tests/check.py
