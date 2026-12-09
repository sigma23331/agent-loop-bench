#!/bin/bash
set -u
workspace_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
control_root="$workspace_dir/runs/souin-pilot/controls-v2"
image=agent-loop-pilot-lock:36f90f5302feedca0fe35cc490c885ed06f48577fe790bb6dee8bfa61c702a69
for variant in no_fence old_singleflight partial_validation stale_memberships global_drop break_compatibility; do
  printf 'Checking %s\n' "$variant"
  mkdir -p "$control_root/$variant"
  docker run --rm --network=none --cpus=2 --memory=4g --name "souin-v2-$variant" \
    -v "$workspace_dir/tasks/pilot/API-SOUIN-INVALIDATION/solution:/solution:ro" \
    -v "$workspace_dir/tasks/pilot/API-SOUIN-INVALIDATION/tests:/tests:ro" \
    -v "$workspace_dir/scripts/souin_mutation_check.py:/mutator.py:ro" \
    -v "$control_root/$variant:/logs/verifier" "$image" bash -c '
      /solution/solve.sh && python3 /mutator.py "$1" &&
      gofmt -w pkg/storage/fence.go pkg/api/batch.go pkg/middleware/middleware.go &&
      go build -mod=readonly -o /tmp/cache-gateway /tests/gateway.go &&
      python3 /tests/test_invalidation.py --gateway /tmp/cache-gateway --output /logs/verifier/ftp.json
      ftp_rc=$?
      echo "$ftp_rc" > /logs/verifier/ftp.exit
      if [ "$1" = break_compatibility ]; then
        go test -mod=readonly -count=1 -run="^TestGetCacheKeyFromCtx$" -json ./pkg/rfc > /logs/verifier/p2p.jsonl 2> /logs/verifier/p2p.stderr
        echo $? > /logs/verifier/p2p.exit
      fi
      exit "$ftp_rc"
    ' bash "$variant" > "$control_root/$variant/console.log" 2>&1
  echo $? > "$control_root/$variant/exit"
done
