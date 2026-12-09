FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-55730514ea59d5f1d0b8e3f8745569c29bdbf7b4@sha256:0fde27c0fde4c5a733ba1de0af910a1e0ca9e912cbf6bcae9239d5bf78fcde7e
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
