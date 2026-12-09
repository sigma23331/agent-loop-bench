#!/bin/bash
set -euo pipefail
cd /testbed
export PYTHONPATH=/testbed/src:/testbed
artifact=/logs/artifacts/submission.patch
[[ -f "$artifact" && ! -L "$artifact" ]]
if [[ -s "$artifact" ]] && ! git apply --whitespace=nowarn "$artifact"; then
    mkdir -p /logs/verifier
    echo 0 >/logs/verifier/reward.txt
    echo 'submission patch did not apply to pristine source' >/logs/verifier/submission-error.txt
    exit 0
fi
# Original official test patch is only present inside the verifier and after collection.
git apply --whitespace=nowarn /tests/official-tests.patch
exec /opt/diverse/evo-python /tests/check.py
