#!/bin/bash
set -euo pipefail
cd /testbed
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
baseline="$(cat /opt/smith/baseline)"
/usr/bin/git add -A -- .
mkdir -p /logs/artifacts
/usr/bin/git -c core.quotePath=false diff --cached --binary --no-renames --no-ext-diff --no-textconv "$baseline" -- ':(glob)stackprinter/**/*.py' ':(exclude,glob)**/test/**' ':(exclude,glob)**/tests/**' ':(exclude,glob)**/testing/**' ':(exclude,glob)**/fixtures/**' ':(exclude,glob)**/test_*.py' ':(exclude,glob)**/*_test.py' ':(exclude,glob)**/conftest.py' ':(exclude,glob)**/setup*.py' ':(exclude,glob)**/sitecustomize*.py' ':(exclude,glob)**/usercustomize*.py' > /logs/artifacts/smith.patch
