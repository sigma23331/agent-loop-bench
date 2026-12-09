FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-29d3f9db40c83434d0e3cc082af8baec64c391a9@sha256:4a97ca2347ca33d5095182bc77dfed7fe57823191a38afc1e7b7b47f988450ac
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
