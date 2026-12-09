FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-5c7037ececb0bead0a8eb56054e224bcd7ac5922@sha256:85a878553464add3c587db8a90eaf5226e0013fae4b63c49cf46224a7a0fc9dd
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
