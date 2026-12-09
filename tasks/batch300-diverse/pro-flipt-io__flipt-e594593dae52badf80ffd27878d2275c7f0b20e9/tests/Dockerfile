FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-e594593dae52badf80ffd27878d2275c7f0b20e9@sha256:cde460912a891f033f5c2b15926659c908ab0b8c6f71630caed646981dfac905
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
