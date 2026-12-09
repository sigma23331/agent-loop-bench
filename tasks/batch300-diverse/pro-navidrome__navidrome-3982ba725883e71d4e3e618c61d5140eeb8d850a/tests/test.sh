#!/bin/bash
set -euo pipefail
repo=/app
[ -d /app/.git ] || repo=/testbed
cd "$repo"
git config --global --add safe.directory "$repo"
artifact=/logs/artifacts/submission.patch
[[ -f "$artifact" && ! -L "$artifact" ]]
if [[ -s "$artifact" ]]; then
    if ! git apply --whitespace=nowarn "$artifact"; then
        mkdir -p /logs/verifier
        echo 'submission patch did not apply to the frozen starter' > /logs/verifier/submission-error.txt
        echo 0 > /logs/verifier/reward.txt
        exit 0
    fi
fi
exec bash /tests/official-test.sh
