FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_qutebrowser__qutebrowser-0d2afd58f3d0e34af21cee7d8a3fc9d855594e9f-vnan@sha256:355990887a9796c9122f4827d9320891ef8429e7bcb8e8632f198868157ebd53
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
