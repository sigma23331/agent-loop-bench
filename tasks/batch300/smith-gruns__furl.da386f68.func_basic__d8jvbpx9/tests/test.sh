#!/bin/bash
set -eo pipefail
mkdir -p /logs/verifier
chown root:root /logs/verifier
chmod 755 /logs/verifier
source /opt/miniconda3/bin/activate testbed
python /tests/score.py
