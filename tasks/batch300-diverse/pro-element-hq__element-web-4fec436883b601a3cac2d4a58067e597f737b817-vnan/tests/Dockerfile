FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-4fec436883b601a3cac2d4a58067e597f737b817-vnan@sha256:70faf2058bbd4c8380bfe83575849c524ae97824ccf4272f327802089b407267
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
