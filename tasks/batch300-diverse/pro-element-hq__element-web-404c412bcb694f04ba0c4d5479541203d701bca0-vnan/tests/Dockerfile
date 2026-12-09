FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_element-hq__element-web-404c412bcb694f04ba0c4d5479541203d701bca0-vnan@sha256:52f0479ca7ac8549b8e32ae51b904fb16ed7368084ee118bd55f66d7aded801b
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
