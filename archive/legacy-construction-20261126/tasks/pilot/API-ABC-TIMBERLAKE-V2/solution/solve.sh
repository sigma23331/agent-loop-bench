#!/bin/sh
set -eu
solution_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
for module in domain history store transport upstream collector webui; do
    install -m 644 "$solution_dir/$module.py" "/app/$module.py"
done
install -m 755 "$solution_dir/server.py" /app/job-tracker
install -m 755 "$solution_dir/notifier.py" /app/job-notifier
install -m 644 "$solution_dir/IMPLEMENTATION.md" /app/IMPLEMENTATION.md
