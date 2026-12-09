FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_flipt-io__flipt-b2393f07d893024ab1e47ea2081e0289e1f9d56f@sha256:331abbb1b4787ad1301a56a423d53971e100eae6e78edeffd9e20c9613f4adc5
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
