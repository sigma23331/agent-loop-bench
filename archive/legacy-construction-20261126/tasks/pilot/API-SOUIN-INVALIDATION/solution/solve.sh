#!/bin/bash
set -eu
cd /app
git apply /solution/core.patch
cp /solution/fence.go pkg/storage/fence.go
cp /solution/batch.go pkg/api/batch.go
cp /solution/membership.go pkg/surrogate/providers/membership.go
cp /solution/remove_response.go pkg/storage/remove_response.go
gofmt -w pkg/storage/fence.go pkg/storage/remove_response.go pkg/api/batch.go pkg/surrogate/providers/membership.go
