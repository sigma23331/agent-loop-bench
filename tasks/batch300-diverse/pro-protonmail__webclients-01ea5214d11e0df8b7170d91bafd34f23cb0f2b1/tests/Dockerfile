FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_protonmail__webclients-01ea5214d11e0df8b7170d91bafd34f23cb0f2b1@sha256:84fa9e56b011360705a3996f2459b53228051c0ded8719ddf76823aa97d0000d
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
