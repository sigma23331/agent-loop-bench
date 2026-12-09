#!/usr/bin/env bash
set -eu

log_dir=/logs/verifier
if ! mkdir -p "$log_dir" || ! rm -f "$log_dir/reward.txt"; then
    echo 'ERROR verifier_environment: cannot prepare reward path' >&2
    exit 2
fi

# Validate verifier dependencies before application checks.
for script in check.cjs runtime.cjs; do
    if ! node --check "$(dirname "$0")/$script"; then
        echo "ERROR verifier_environment: invalid verifier script $script" >&2
        exit 2
    fi
done
if ! node -e "require('/opt/web-verifier/node_modules/playwright-core')"; then
    echo 'ERROR verifier_environment: Playwright unavailable' >&2
    exit 2
fi

status=0
node "$(dirname "$0")/check.cjs" || status=$?
case "$status" in
    0) reward=1 ;;
    1) reward=0 ;;
    *) echo "ERROR verifier_environment: checker exited with status $status" >&2
       exit 2 ;;
esac
if ! printf '%s\n' "$reward" > "$log_dir/reward.txt"; then
    echo 'ERROR verifier_environment: cannot write reward' >&2
    exit 2
fi
