FROM --platform=linux/amd64 ghcr.io/scaleapi/swe-bench_pro-v2:instance_navidrome__navidrome-6b3b4d83ffcf273b01985709c8bc5df12bbb8286@sha256:619be6eac43b64b9cbd64709bff5b3467b10cdf001ccc42337cb4b592d9a5d20
USER root
COPY config.json parser.py run_script.sh test_patch.patch /tests/
COPY official-test.sh test.sh /tests/
RUN chmod 755 /tests/test.sh
