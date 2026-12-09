FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_tutao__tutanota-51818218c6ae33de00cbea3a4d30daac8c34142e-vc4e41fd0029957297843cb9dec4a25c7c756f029@sha256:b09f7a0a743973d13c665c6a03cbbefa394f03720a86bbdb7c019c45268e7408
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
