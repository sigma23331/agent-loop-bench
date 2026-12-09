FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-3982ba725883e71d4e3e618c61d5140eeb8d850a@sha256:9308e08726041f9823b4834b8746371d285a8fca1dbc107d0532f379347d29ae
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
