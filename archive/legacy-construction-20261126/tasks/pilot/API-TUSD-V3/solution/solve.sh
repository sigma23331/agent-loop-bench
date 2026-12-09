#!/bin/sh
set -eu
solution_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
install -m 644 "$solution_dir/core.py" /app/core.py
install -m 644 "$solution_dir/merge.py" /app/merge.py
install -m 755 "$solution_dir/server.py" /app/upload-api
