FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-56303cde23a4122d2447cbb266f942601a78d7e4@sha256:e910e8a403de66c3029861c6c16d8474ae665062c34371579e626c91c08c08c7
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
