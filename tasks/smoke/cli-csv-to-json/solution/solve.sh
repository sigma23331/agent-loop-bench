#!/usr/bin/env bash
set -eu

cat > /app/csv_to_json.py <<'PY'
import csv
import json
import sys

with open(sys.argv[1], encoding="utf-8", newline="") as source:
    rows = list(csv.DictReader(source))

json.dump(rows, sys.stdout, ensure_ascii=False)
sys.stdout.write("\n")
PY
